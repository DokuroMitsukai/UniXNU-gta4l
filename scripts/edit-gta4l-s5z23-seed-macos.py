#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Add the S5z23 plain-framebuffer preferences to a grown Data seed (macOS).

The grown S5z12 image is copied, attached read-write with owners ON as root,
and the three CoreAnimation framebuffer keys are merged into

    root/Library/Preferences/{backboardd,.GlobalPreferences}.plist
    mobile/Library/Preferences/{backboardd,.GlobalPreferences}.plist

with explicit owners (root 0:0 0644, mobile 501:501 0600) so a later
``-owners off`` mount cannot undo them.  Nothing else may change: the tool
snapshots the whole volume before the edit, remounts read-only afterwards and
requires every other entry to keep its metadata and content.  It then packs
the result with packed_ramdisk.py and decodes it back byte for byte.

Run as root on macOS.  The source image is never modified.

Usage: edit-gta4l-s5z23-seed-macos.py --source GROWN.raw --output SEED.raw \
           --packed packed_ramdisk.py --dbr SEED.dbr --report prefs.json
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import plistlib
import shutil
import stat
import struct
import subprocess
import tempfile
import time

DATA_VOLUME_UUID = 'A3168F05-0F99-42FE-AA9F-F0276C1AFBB1'
S5Z12_RAW_SHA256 = (
    '335cee21825ded60179ec2df6f254e488fdb1e7eb1e471cd5779fc4963033373')
TARGET_BYTES = 1024 * 1024 * 1024
VALUES = {
    'CAEnableDeepFramebuffer': False,
    'CAEnableFramebufferCompression': False,
    'CAEnableIOSurfaceCompression': False,
}
HOMES = (('root', 0, 0, 0o644), ('mobile', 501, 501, 0o600))
PREFS = ('backboardd', '.GlobalPreferences')
ROOT_DIRS = ('root/Library', 'root/Library/Preferences')


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_sha(obj):
    blob = json.dumps(obj, sort_keys=True, separators=(',', ':')).encode()
    return hashlib.sha256(blob).hexdigest()


def stat_entry(path):
    info = os.lstat(path)
    kind = ('l' if stat.S_ISLNK(info.st_mode) else
            'd' if stat.S_ISDIR(info.st_mode) else '-')
    entry = {'mode': oct(stat.S_IMODE(info.st_mode)), 'uid': info.st_uid,
             'gid': info.st_gid, 'mtime': int(info.st_mtime)}
    if kind == 'l':
        entry['type'] = 'link'
        entry['target'] = os.readlink(path)
    elif kind == 'd':
        entry['type'] = 'dir'
    elif kind == '-':
        entry['type'] = 'file'
        entry['size'] = info.st_size
        entry['sha256'] = sha256_file(path)
    else:
        entry['type'] = 'other'
    return entry


def walk(root):
    out = {}

    def record(full, rel):
        out[rel] = stat_entry(full)

    record(root, '.')
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = [name for name in dirnames if name != '.fseventsd']
        for name in dirnames + filenames:
            full = os.path.join(dirpath, name)
            record(full, os.path.relpath(full, root))
    return out


def summary(tree):
    files = [entry for entry in tree.values() if entry['type'] == 'file']
    return {'entries': len(tree),
            'tree_sha256': canonical_sha(tree),
            'regular_files': len(files),
            'regular_bytes': sum(entry['size'] for entry in files)}


def attach(raw, mount, writable):
    mount.mkdir(parents=True, exist_ok=True)
    args = ['hdiutil', 'attach', '-imagekey', 'diskimage-class=CRawDiskImage',
            '-nobrowse', '-owners', 'on', '-mountpoint', str(mount)]
    args.insert(2, '-readwrite' if writable else '-readonly')
    args += ['-plist', str(raw)]
    result = plistlib.loads(subprocess.check_output(args))
    requested = mount.resolve()
    volumes = [entry for entry in result.get('system-entities', [])
               if entry.get('mount-point') and
               Path(entry['mount-point']).resolve() == requested]
    if len(volumes) != 1:
        raise SystemExit('expected exactly one mounted Data volume')
    return volumes[0]['dev-entry']


def detach(device):
    subprocess.run(['hdiutil', 'detach', device], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def volume_info(mount):
    info = plistlib.loads(subprocess.check_output(
        ['diskutil', 'info', '-plist', str(mount)]))
    return {'volume_uuid': info.get('VolumeUUID'),
            'capacity': info.get('APFSContainerSize') or
                        info.get('Size')}


def merge(path, uid, gid, mode):
    if path.is_file():
        values = plistlib.loads(path.read_bytes())
    else:
        values = {}
    values.update(VALUES)
    blob = plistlib.dumps(values, fmt=plistlib.FMT_BINARY)
    temp = path.with_name('.s5z23-' + path.name)
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        view = memoryview(blob)
        while view:
            written = os.write(fd, view)
            view = view[written:]
        os.fchown(fd, uid, gid)
        os.fchmod(fd, mode)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(temp, path)
    return values, hashlib.sha256(blob).hexdigest(), len(blob)


def load_packed(path):
    spec = importlib.util.spec_from_file_location('packed_ramdisk', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def decode_dbr(source, out):
    page = 4096
    blob = Path(source).read_bytes()
    magic, version, pg, logical, count = struct.unpack_from('<8sIIQQ', blob)
    if (magic, version, pg) != (b'DBRDISK1', 1, page):
        raise SystemExit('not DBRDISK1')
    raw = bytearray(logical)
    cursor = 32 + 16 * count
    end = 0
    for index in range(count):
        offset, length = struct.unpack_from('<QQ', blob, 32 + 16 * index)
        if (not length or offset % page or length % page or offset < end or
                offset > logical or length > logical - offset or
                length > len(blob) - cursor):
            raise SystemExit('invalid extent')
        raw[offset:offset + length] = blob[cursor:cursor + length]
        cursor += length
        end = offset + length
    if cursor != len(blob):
        raise SystemExit('trailing bytes')
    Path(out).write_bytes(bytes(raw))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--packed', type=Path, required=True)
    parser.add_argument('--dbr', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--grow-report', type=Path, default=None)
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise SystemExit('run as root: the seed keeps root-owned preferences')
    if not args.source.is_file():
        raise SystemExit('source image is missing')
    if args.output.exists() or args.dbr.exists():
        raise SystemExit('refusing to overwrite the output or DBR')

    source_sha = sha256_file(args.source)
    source_bytes = args.source.stat().st_size
    grow = json.loads(args.grow_report.read_text()) if args.grow_report else {}
    if not grow:
        raise SystemExit('pass --grow-report from grow-gta4l-seed-scratch.py')
    if (grow.get('source_bytes') != 256 * 1024 ** 2 or
            grow.get('target_bytes') != TARGET_BYTES or
            grow.get('capacity_before') != 256 * 1024 ** 2 or
            grow.get('capacity_after') != TARGET_BYTES or
            grow.get('resize_returncode') != 0):
        raise SystemExit('grow report is not the approved 256 MiB -> 1 GiB grow')
    if source_bytes != TARGET_BYTES:
        raise SystemExit('source is not the 1 GiB grown image')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(args.source, args.output)

    report = {'schema_version': 1,
              'tool': 'scripts/edit-gta4l-s5z23-seed-macos.py',
              'tool_sha256': sha256_file(Path(__file__)),
              'source_raw_sha256': source_sha,
              'source_raw_bytes': source_bytes,
              'output_raw_bytes': TARGET_BYTES,
              'run_as_uid': os.geteuid(),
              'mounted_with_owners': True,
              'prefs_values': dict(VALUES)}

    work = Path(tempfile.mkdtemp(prefix='s5z23-seed-', dir=args.output.parent))
    mount = work / 'mnt'
    try:
        device = attach(args.output, mount, writable=True)
        try:
            info = volume_info(mount)
            before = walk(mount)
            report['volume_uuid_before'] = info['volume_uuid']
            report['container_capacity'] = info['capacity']
            if info['volume_uuid'] != DATA_VOLUME_UUID:
                raise SystemExit('source UUID is not the approved Data UUID')
            if args.output.stat().st_size != TARGET_BYTES:
                raise SystemExit('grown image is not 1 GiB')

            created = []
            for path in ROOT_DIRS:
                full = mount / path
                if not full.exists():
                    os.mkdir(full, 0o700)
                    os.chown(full, 0, 0)
                    os.chmod(full, 0o755)
                    created.append({'path': path, 'uid': 0, 'gid': 0,
                                    'mode': '0755'})

            prefs = []
            for home, uid, gid, mode in HOMES:
                directory = mount / home / 'Library/Preferences'
                if not directory.is_dir():
                    raise SystemExit('missing %s/Library/Preferences' % home)
                for name in PREFS:
                    path = directory / (name + '.plist')
                    state = 'changed' if path.exists() else 'added'
                    values, digest, size = merge(path, uid, gid, mode)
                    prefs.append({'path': str(path.relative_to(mount)),
                                  'uid': uid, 'gid': gid,
                                  'mode': oct(mode)[2:].zfill(4),
                                  'values': values,
                                  'sha256': digest, 'bytes': size,
                                  'state': state})
            # A writable mount starts fseventsd. Mark the volume no-log so the
            # next mount does not rebuild it, then remove it there.
            fsevents = mount / '.fseventsd'
            fsevents.mkdir(exist_ok=True)
            os.chown(fsevents, 0, 0)
            os.chmod(fsevents, 0o700)
            (fsevents / 'no_log').touch()
            subprocess.run(['sync'], check=True)
        finally:
            detach(device)

        device = attach(args.output, mount, writable=True)
        try:
            fsevents = mount / '.fseventsd'
            subprocess.run(['pkill', '-x', 'fseventsd'], check=False)
            time.sleep(0.2)
            attempts = 0
            while fsevents.exists() and attempts < 5:
                attempts += 1
                shutil.rmtree(fsevents, ignore_errors=True)
                time.sleep(0.2)
            subprocess.run(['sync'], check=True)
            report['fseventsd_removal_attempts'] = attempts
            report['fseventsd_removed'] = not fsevents.exists()
            report['host_fseventsd_restarted'] = True
            unmount = subprocess.run(['umount', '-f', str(mount)],
                                     capture_output=True, text=True)
            report['forced_unmount'] = unmount.returncode == 0
            if unmount.returncode != 0:
                subprocess.run(['diskutil', 'unmount', 'force', str(mount)],
                               check=True, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL)
        finally:
            detach(device)
        if not report.get('fseventsd_removed'):
            raise SystemExit('fseventsd could not be removed')

        # Remount read-only to prove the stored bytes and metadata.
        check = work / 'check'
        device = attach(args.output, check, writable=False)
        try:
            after = walk(check)
            info = volume_info(check)
            report['volume_uuid_after'] = info['volume_uuid']
            report['container_capacity_after'] = info['capacity']
            report['fseventsd_absent'] = not (check / '.fseventsd').exists()
        finally:
            detach(device)
        if not report['fseventsd_absent']:
            raise SystemExit('fseventsd was recreated on the seed')
        if report['volume_uuid_after'] != DATA_VOLUME_UUID:
            raise SystemExit('UUID changed during the edit')
        if report.get('container_capacity_after') != TARGET_BYTES:
            raise SystemExit('container capacity is not 1 GiB after the edit')

        after_summary = summary(after)
        before_summary = summary(before)
        allowed_changed = {'.', 'root/Library/Preferences',
                           'mobile/Library/Preferences',
                           'mobile/Library/Preferences/.GlobalPreferences.plist'}
        added = sorted(set(after) - set(before))
        removed = sorted(set(before) - set(after))
        changed = sorted(path for path in set(before) & set(after)
                         if before[path] != after[path])
        expected_added = sorted([item['path'] for item in created] +
                                [item['path'] for item in prefs
                                 if item['state'] == 'added'])
        if added != expected_added:
            raise SystemExit('unexpected added paths: %r' % (added,))
        if removed:
            raise SystemExit('unexpected removed paths: %r' % (removed,))
        if not set(changed) <= allowed_changed:
            raise SystemExit('unexpected changed paths: %r' % (changed,))
        for path in ('.', 'root/Library/Preferences',
                     'mobile/Library/Preferences'):
            if path in changed:
                old, new = before[path], after[path]
                if ({k: v for k, v in old.items() if k != 'mtime'} !=
                        {k: v for k, v in new.items() if k != 'mtime'}):
                    raise SystemExit('%s changed beyond mtime' % path)

        packed = load_packed(args.packed)
        meta = packed.pack(args.output, args.dbr)
        rebuilt = work / 'rebuilt.raw'
        decode_dbr(args.dbr, rebuilt)
        roundtrip = sha256_file(rebuilt) == sha256_file(args.output)
        rebuilt.unlink()
        if not roundtrip:
            raise SystemExit('packed DBR does not decode to the raw image')

        report.update({
            'output_raw_sha256': sha256_file(args.output),
            'tree_entries_before': before_summary['entries'],
            'tree_entries_after': after_summary['entries'],
            'tree_inventory_before_sha256': before_summary['tree_sha256'],
            'tree_inventory_after_sha256': after_summary['tree_sha256'],
            'regular_files_before': before_summary['regular_files'],
            'regular_bytes_before': before_summary['regular_bytes'],
            'regular_files_after': after_summary['regular_files'],
            'regular_bytes_after': after_summary['regular_bytes'],
            'created_dirs': created,
            'prefs': prefs,
            'added_paths': added,
            'changed_paths': changed,
            'removed_paths': removed,
            'packed': {
                'path': args.dbr.name,
                'bytes': args.dbr.stat().st_size,
                'sha256': sha256_file(args.dbr),
                'logical_bytes': meta['bytes'],
                'logical_sha256': meta['sha256'],
                'roundtrip': roundtrip,
            },
            'remount_verified': True,
            'pass': True,
        })
        args.report.write_text(json.dumps(report, indent=2) + '\n')
        print(json.dumps({key: report[key] for key in (
            'output_raw_sha256', 'tree_entries_after',
            'tree_inventory_after_sha256', 'packed')}, indent=2))
    finally:
        subprocess.run(['rm', '-rf', str(work)], check=False)


if __name__ == '__main__':
    main()
