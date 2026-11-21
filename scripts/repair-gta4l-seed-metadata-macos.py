#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Apply the S5z4 owner/mode/symlink manifest to a copy of the RAM Data seed.

Runs on macOS as root.  Expands the packed DBRDISK1 image, mounts it read-write
with owners enabled, applies only the manifest's declared changes, detaches,
repacks, and re-mounts to verify every target metadata field and the policy
content.  It never edits a physical partition, the sealed OS, or the source
DBR in place.

The manifest is produced on Linux by gen-seed-manifest.py from the pinned OS
image.  The source and target hashes are checked before and after the write.
"""
import argparse
import hashlib
import importlib.util
import json
import os
import plistlib
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

FIELDS = ('Mode', 'User ID', 'Group ID', 'Size', 'Symbolic Link')
POLICY = 'db/com.apple.xpc.launchd/disabled.plist'
POLICY_SHA256 = '015edbb5239dddf5c99326c6c84691eb6d3a311e78501819504303ee3a6419f4'


def sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def canonical(entries, root=None):
    data = {}
    for path, entry in entries.items():
        item = {k: entry[k] for k in FIELDS}
        if entry.get('Mode', '').startswith('l'):
            item['Mode'] = 'l---------'  # symlink mode is not portable
            item['Size'] = ''            # derived from the checked target
        data[path] = item
    if root is not None:
        data['/'] = {k: root[k] for k in FIELDS}
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(',', ':'))
                           .encode()).hexdigest()


def load_packed(path):
    spec = importlib.util.spec_from_file_location('packed_ramdisk', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def decode_dbr(module, path, out):
    blob = Path(path).read_bytes()
    magic, version, page, logical, count = struct.unpack_from('<8sIIQQ', blob)
    if (magic, version, page) != (b'DBRDISK1', 1, 4096):
        raise SystemExit('not a DBRDISK1 image')
    if logical % page or count > 65536 or count > (len(blob) - 32) // 16:
        raise SystemExit('invalid DBR header')
    raw = bytearray(logical)
    cursor = 32 + 16 * count
    end = 0
    for index in range(count):
        offset, length = struct.unpack_from('<QQ', blob, 32 + 16 * index)
        if (not length or offset % page or length % page or offset < end or
                offset > logical or length > logical - offset or
                length > len(blob) - cursor):
            raise SystemExit('invalid DBR extent')
        raw[offset:offset + length] = blob[cursor:cursor + length]
        cursor += length
        end = offset + length
    if cursor != len(blob):
        raise SystemExit('trailing DBR bytes')
    Path(out).write_bytes(raw)
    return hashlib.sha256(blob).hexdigest(), hashlib.sha256(raw).hexdigest()


def mode_bits(mode):
    if len(mode) < 10:
        return None
    bits = 0
    for index, char in enumerate(mode[1:10]):
        shift = 6 - 3 * (index // 3)
        if char in 'rwx':
            bits |= {'r': 4, 'w': 2, 'x': 1}[char] << shift
        elif char in 'sS':
            bits |= 0o4000 if index == 2 else 0o2000 if index == 5 else 0o1000
            if char == 's':
                bits |= 1 << shift
        elif char in 'tT':
            bits |= 0o1000
            if char == 't':
                bits |= 1 << shift
        elif char != '-':
            return None
    return bits


def stat_entry(path):
    info = os.lstat(path)
    kind = 'l' if stat.S_ISLNK(info.st_mode) else 'd' if stat.S_ISDIR(info.st_mode) else '-'
    mode = kind + stat.filemode(info.st_mode)[1:]
    target = os.readlink(path) if kind == 'l' else ''
    size = str(info.st_size) if kind == '-' else ''
    return {'Mode': mode, 'User ID': str(info.st_uid),
            'Group ID': str(info.st_gid), 'Size': size,
            'Symbolic Link': target}


def apply_manifest(mount, manifest, run=subprocess.run):
    mount = Path(mount)
    changes = manifest['changes']
    entries = manifest['entries']
    # Files first; directories deepest-first so a narrowing mode never blocks
    # a child that still needs work.  All chown calls precede chmod because
    # chown clears setuid/setgid bits.
    ordered = sorted(changes, key=lambda p: (entries[p]['Mode'].startswith('d'),
                                             -p.count('/')))
    for path in ordered:
        entry = entries[path]
        full = mount / path
        if not full.exists() and not full.is_symlink():
            raise SystemExit(f'missing seed path: {path}')
        uid, gid = int(entry['User ID']), int(entry['Group ID'])
        bits = mode_bits(entry['Mode'])
        if bits is None:
            raise SystemExit(f'bad mode for {path}: {entry["Mode"]}')
        target = entry['Symbolic Link']
        if entry['Mode'].startswith('l'):
            if target:
                if os.path.islink(full):
                    if os.readlink(full) != target:
                        os.unlink(full)
                        os.symlink(target, full)
                else:
                    raise SystemExit(f'expected symlink: {path}')
            os.lchown(full, uid, gid)
            try:
                os.chmod(full, bits, follow_symlinks=False)
            except (NotImplementedError, OSError):
                pass
        else:
            os.chown(full, uid, gid)
            os.chmod(full, bits)
    root = manifest.get('root')
    if root:
        bits = mode_bits(root['Mode'])
        if bits is None:
            raise SystemExit(f'bad root mode: {root["Mode"]}')
        os.chown(mount, int(root['User ID']), int(root['Group ID']))
        os.chmod(mount, bits)
    return len(changes)


def verify_manifest(mount, manifest):
    mount = Path(mount)
    entries = manifest['entries']
    bad = []
    for path, entry in entries.items():
        full = mount / path
        if not full.exists() and not full.is_symlink():
            bad.append((path, 'missing'))
            continue
        actual = stat_entry(full)
        for key in FIELDS:
            if entry['Mode'].startswith('l') and key in ('Mode', 'Size'):
                continue  # symlink mode/size are not portable; target/owner are checked
            if actual[key] != entry[key]:
                bad.append((path, key, actual[key], entry[key]))
    policy = mount / POLICY
    if not policy.is_file() or sha256(policy) != POLICY_SHA256:
        bad.append((POLICY, 'content'))
    root_actual = stat_entry(mount)
    root = manifest.get('root')
    if root:
        for key in FIELDS:
            if root_actual[key] != root[key]:
                bad.append(('/', key, root_actual[key], root[key]))
    inventory = canonical({path: stat_entry(mount / path)
                           for path in entries}, root_actual)
    return bad, inventory


def attach(raw, mount):
    mount.mkdir(parents=True, exist_ok=True)
    result = plistlib.loads(subprocess.check_output(
        ['hdiutil', 'attach', '-imagekey', 'diskimage-class=CRawDiskImage',
         '-nobrowse', '-owners', 'on', '-mountpoint', str(mount),
         '-plist', str(raw)]))
    requested = Path(mount).resolve()
    volumes = [e for e in result.get('system-entities', [])
               if e.get('mount-point') and
               Path(e['mount-point']).resolve() == requested]
    if len(volumes) != 1:
        raise SystemExit('expected exactly one mounted Data volume')
    return result, volumes[0]['dev-entry']


def detach(device):
    subprocess.run(['hdiutil', 'detach', device], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-dbr', type=Path, required=True)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--packed-ramdisk', type=Path, required=True)
    parser.add_argument('--output-dbr', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise SystemExit('run as root on macOS')
    if args.output_dbr.exists() or args.report.exists():
        raise SystemExit('refuse to overwrite an existing output')
    manifest = json.loads(args.manifest.read_text())
    if manifest.get('schema_version') != 1:
        raise SystemExit('unsupported manifest')
    module = load_packed(args.packed_ramdisk)
    work = Path(tempfile.mkdtemp(prefix='gta4l-seed-repair-'))
    report = {'schema_version': 1, 'source_dbr': str(args.source_dbr),
              'manifest_sha256': sha256(args.manifest),
              'target_inventory_sha256': manifest['target_inventory_sha256']}
    try:
        raw = work / 'seed.raw'
        dbr_sha, raw_sha = decode_dbr(module, args.source_dbr, raw)
        report['source_dbr_sha256'] = dbr_sha
        report['source_raw_sha256'] = raw_sha
        if dbr_sha != manifest['source_dbr_sha256'] or raw_sha != manifest['source_raw_sha256']:
            raise SystemExit('source seed identity does not match the manifest')
        mount = work / 'mnt'
        attached, device = attach(raw, mount)
        try:
            info = plistlib.loads(subprocess.check_output(
                ['diskutil', 'info', '-plist', device]))
            report['volume_uuid'] = info.get('VolumeUUID')
            report['filesystem_free_bytes'] = info.get('APFSFreeSpace') or info.get('FreeSpace')
            root = stat_entry(mount)
            report['root_before'] = root
            report['changes_applied'] = apply_manifest(mount, manifest)
            report['root_target'] = manifest.get('root')
            report['root_changed'] = (manifest.get('root') is not None and
                                      root != manifest.get('root'))
            subprocess.run(['sync'], check=True)
        finally:
            detach(device)
        attached, device = attach(raw, mount)
        try:
            bad, inventory = verify_manifest(mount, manifest)
            report['root_after'] = stat_entry(mount)
        finally:
            detach(device)
        report['output_inventory_sha256'] = inventory
        if bad:
            report['verification_failures'] = bad[:20]
            raise SystemExit(f'verification failed: {bad[:5]}')
        if inventory != manifest['target_inventory_sha256']:
            raise SystemExit('target inventory hash mismatch')
        metadata = module.pack(raw, args.output_dbr)
        report['output_dbr_sha256'] = metadata['encoded_sha256']
        report['output_raw_sha256'] = metadata['sha256']
        report['output_bytes'] = metadata['bytes']
        report['output_dbr_bytes'] = metadata['encoded_bytes']
        report['mounted_with_owners'] = True
        report['run_as_uid'] = os.getuid()
        report['fixture_only'] = manifest['fixture_only']
        report['counts'] = manifest['counts']
        report['policy_sha256'] = POLICY_SHA256
        report['verified'] = True
        args.output_dbr.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2) + '\n')
        print(json.dumps(report, indent=2))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
