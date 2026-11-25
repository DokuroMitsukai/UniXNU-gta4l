#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Measure a source and a grown Data seed on macOS (unprivileged, read-only).

Both raw images are attached read-only with owners on and inventoried: every
path with type, mode, owner, mtime and either size+content hash or link target.
The grown image is also packed into DBRDISK1 with the seed packer and decoded
back, and the decoded bytes must equal the image. Nothing is written to either
image. Output contains relative paths and hashes only.

Usage: measure-gta4l-seed-growth.py --before SRC.raw --after GROWN.raw \
           --packed packed_ramdisk.py --work DIR --out measure.json --tree-out tree.json
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import plistlib
import stat
import struct
import subprocess

VOLUME_ROLE_EXPECT = 'APFS'


def sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_sha(obj):
    blob = json.dumps(obj, sort_keys=True, separators=(',', ':')).encode()
    return hashlib.sha256(blob).hexdigest()


def container_capacity(ref):
    listing = plistlib.loads(subprocess.check_output(
        ['diskutil', 'apfs', 'list', '-plist']))
    for container in listing.get('Containers', []):
        if container.get('ContainerReference') == ref:
            return container['CapacityCeiling']
    raise SystemExit('container %s not found' % ref)


def attach_readonly(raw, mount):
    mount.mkdir(parents=True, exist_ok=True)
    result = plistlib.loads(subprocess.check_output([
        'hdiutil', 'attach', '-readonly', '-imagekey', 'diskimage-class=CRawDiskImage',
        '-nobrowse', '-owners', 'on', '-mountpoint', str(mount), '-plist', str(raw)]))
    volumes = [e for e in result.get('system-entities', [])
               if e.get('mount-point') and
               Path(e['mount-point']).resolve() == mount.resolve()]
    if len(volumes) != 1:
        raise SystemExit('expected exactly one mounted volume')
    return volumes[0]['dev-entry']


def detach(device):
    subprocess.run(['hdiutil', 'detach', device],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def walk(root):
    out = {}

    def record(full, rel):
        st = os.lstat(full)
        entry = {'mode': oct(stat.S_IMODE(st.st_mode)), 'uid': st.st_uid,
                 'gid': st.st_gid, 'mtime': int(st.st_mtime)}
        if stat.S_ISDIR(st.st_mode):
            entry['type'] = 'dir'
        elif stat.S_ISLNK(st.st_mode):
            entry['type'] = 'link'
            entry['target'] = os.readlink(full)
        elif stat.S_ISREG(st.st_mode):
            entry['type'] = 'file'
            entry['size'] = st.st_size
            entry['sha256'] = sha256(full)
        else:
            entry['type'] = 'other'
        out[rel] = entry

    record(root, '.')
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        for name in dirnames + filenames:
            full = os.path.join(dirpath, name)
            record(full, os.path.relpath(full, root))
    return out


def measure(raw, mount):
    device = attach_readonly(raw, mount)
    try:
        info = plistlib.loads(subprocess.check_output(
            ['diskutil', 'info', '-plist', device]))
        ref = info.get('APFSContainerReference')
        if not ref or ref in ('disk0', 'disk3'):
            raise SystemExit('refusing: unexpected container %s' % ref)
        tree = walk(mount)
        policy = None
        policy_file = mount / 'db' / 'com.apple.xpc.launchd' / 'disabled.plist'
        if policy_file.is_file():
            policy = plistlib.loads(policy_file.read_bytes())
        return {
            'raw_sha256': sha256(raw),
            'raw_bytes': raw.stat().st_size,
            'volume_uuid': info.get('VolumeUUID'),
            'container_capacity': container_capacity(ref),
            'entries': len(tree),
            'tree_sha256': canonical_sha(tree),
            'root': tree['.'],
            'launchd_disabled': policy,
            'tree': tree,
        }
    finally:
        detach(device)


def decode(source, out):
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


def load(path):
    spec = importlib.util.spec_from_file_location('packed_ramdisk', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--before', type=Path, required=True)
    parser.add_argument('--after', type=Path, required=True)
    parser.add_argument('--packed', type=Path, required=True)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--tree-out', type=Path, required=True)
    args = parser.parse_args()
    args.work.mkdir(parents=True, exist_ok=True)

    before = measure(args.before, args.work / 'ro-before')
    after = measure(args.after, args.work / 'ro-after')
    before_tree = before.pop('tree')
    after_tree = after.pop('tree')
    diffs = []
    for key in sorted(set(before_tree) | set(after_tree)):
        if key not in before_tree:
            diffs.append({'change': 'added', 'path': key})
        elif key not in after_tree:
            diffs.append({'change': 'removed', 'path': key})
        elif before_tree[key] != after_tree[key]:
            diffs.append({'change': 'changed', 'path': key})

    packed = load(args.packed)
    dbr = args.work / 'grown.dbr'
    rebuilt = args.work / 'rebuilt.raw'
    for path in (dbr, rebuilt):
        if path.exists():
            path.unlink()
    meta = packed.pack(args.after, dbr)
    decode(dbr, rebuilt)
    roundtrip = sha256(rebuilt) == sha256(args.after)
    rebuilt.unlink()

    result = {
        'tool': 'scripts/measure-gta4l-seed-growth.py',
        'tool_sha256': sha256(Path(__file__)),
        'packer_sha256': sha256(args.packed),
        'before': before,
        'after': after,
        'tree_diffs': diffs,
        'grown_dbr': {'bytes': dbr.stat().st_size, 'sha256': sha256(dbr),
                      'logical_bytes': meta['bytes'],
                      'logical_sha256': meta['sha256']},
        'roundtrip': roundtrip,
        'pass': (diffs == [] and roundtrip and
                 before['volume_uuid'] == after['volume_uuid'] and
                 before['tree_sha256'] == after['tree_sha256']),
    }
    args.out.write_text(json.dumps(result, indent=2) + '\n')
    args.tree_out.write_text(json.dumps({'before': before_tree,
                                         'after': after_tree},
                                        indent=2, sort_keys=True) + '\n')
    print(json.dumps({k: v for k, v in result.items() if k not in ('before', 'after')},
                     indent=2))


if __name__ == '__main__':
    main()
