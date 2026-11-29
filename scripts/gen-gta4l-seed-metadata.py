#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Read-only: build an exact target metadata manifest for a RAM Data seed.

Runs on Linux with 7z.  Decodes the DBRDISK1 seed into an anonymous memfd,
lists it as APFS, streams the pinned OS image listing for the same paths, and
emits a JSON manifest with target uid/gid/mode/symlink and a canonical
inventory hash.  No file is written outside --out.
"""
import argparse
import hashlib
import json
import os
import stat
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

FIELDS = ('Mode', 'User ID', 'Group ID', 'Size', 'Symbolic Link')
POLICY = 'db/com.apple.xpc.launchd/disabled.plist'
POLICY_SHA256 = '015edbb5239dddf5c99326c6c84691eb6d3a311e78501819504303ee3a6419f4'


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def decode_dbr(path):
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
        if not length or offset % page or length % page or offset < end or offset > logical or length > logical - offset or length > len(blob) - cursor:
            raise SystemExit('invalid DBR extent')
        raw[offset:offset + length] = blob[cursor:cursor + length]
        cursor += length
        end = offset + length
    if cursor != len(blob):
        raise SystemExit('trailing DBR bytes')
    return blob, bytes(raw)


def mode_octal(mode):
    kind = mode[0]
    bits = 0
    for index, char in enumerate(mode[1:10]):
        value = {'r': 4, 'w': 2, 'x': 1, '-': 0}.get(char)
        if value is None:
            if char in 'sS':
                value = 1 if index in (2, 5, 8) else 0
                if char == 's':
                    bits |= 0o4000 if index == 2 else 0o2000 if index == 5 else 0
            elif char in 'tT':
                value = 1 if char == 't' else 0
                if char == 't':
                    bits |= 0o1000
            else:
                raise SystemExit(f'unsupported mode {mode!r}')
        bits |= value << (8 - index)
    if len(mode) > 9 and mode[9] in 'sStT':
        pass
    return bits, kind


def list_seed(raw):
    fd = os.memfd_create('gta4l-seed-manifest')
    os.write(fd, raw)
    try:
        result = subprocess.run(['7z', 'l', '-slt', '-tAPFS', f'/proc/self/fd/{fd}'],
                                pass_fds=(fd,), capture_output=True, text=True,
                                check=True, timeout=300)
    finally:
        os.close(fd)
    records = {}
    for block in result.stdout.split('\n\n'):
        d = dict(line.split(' = ', 1) for line in block.splitlines() if ' = ' in line)
        if 'Mode' not in d:
            continue
        path = d.get('Path', '')
        if not path or path.startswith('/'):
            continue
        records[path] = d
    return records


def stream_os_records(image, wanted):
    proc = subprocess.Popen(['7z', 'l', '-slt', str(image)],
                            stdout=subprocess.PIPE, text=True)
    record = {}
    found = {}
    for line in proc.stdout:
        line = line.rstrip('\n')
        if not line:
            path = record.get('Path')
            if path in wanted:
                found[path] = dict(record)
            record = {}
            continue
        if ' = ' in line:
            key, value = line.split(' = ', 1)
            record[key] = value
    if record:
        path = record.get('Path')
        if path in wanted:
            found[path] = dict(record)
    if proc.wait() != 0:
        raise SystemExit('7z listing failed')
    return found


def extract(image, paths, out, apfs=False):
    args = ['7z', 'x', '-y', '-o' + str(out)]
    if apfs:
        fd = os.memfd_create('gta4l-seed-extract')
        os.write(fd, image)
        args += ['-tAPFS', f'/proc/self/fd/{fd}']
        try:
            subprocess.run(args + list(paths), pass_fds=(fd,), check=True,
                           capture_output=True, timeout=600)
        finally:
            os.close(fd)
    else:
        subprocess.run(args + [str(image)] + list(paths), check=True,
                       capture_output=True, timeout=1200)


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
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seed', type=Path, required=True)
    parser.add_argument('--os-image', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--no-content', action='store_true',
                        help='skip regular-file content comparison')
    args = parser.parse_args()

    blob, raw = decode_dbr(args.seed)
    seed = list_seed(raw)
    if len(seed) != 208:
        raise SystemExit(f'expected 208 seed entries, got {len(seed)}')
    wanted = {'private/var/' + path for path in seed} | {'private/var'}
    original = stream_os_records(args.os_image, wanted)
    print(f'seed entries {len(seed)}, original matches {len(original)}')

    entries = {}
    changes = []
    fixture_only = []
    content_mismatch = []
    for path, current in seed.items():
        source = 'original'
        target = original.get('private/var/' + path)
        if target is None:
            source = 'fixture-only'
            target = current
            fixture_only.append(path)
        entry = {k: target.get(k, '') for k in FIELDS}
        entry['source'] = source
        entry['current'] = {k: current.get(k, '') for k in FIELDS}
        entries[path] = entry
        if any(entry[k] != entry['current'][k] for k in FIELDS):
            changes.append(path)

    # The policy file is the one intended content delta; its metadata is fixed.
    if POLICY not in seed:
        raise SystemExit('seed lacks the launchd policy file')
    policy = entries[POLICY]
    policy.update({'Mode': '-rw-r--r--', 'User ID': '0', 'Group ID': '0',
                   'Size': '127', 'Symbolic Link': '', 'source': 'policy'})
    policy['current'] = {k: seed[POLICY].get(k, '') for k in FIELDS}
    if POLICY not in changes and any(policy[k] != policy['current'][k] for k in FIELDS):
        changes.append(POLICY)

    if not args.no_content:
        regular = [path for path, entry in entries.items()
                   if entry['Mode'].startswith('-')]
        with tempfile.TemporaryDirectory(prefix='gta4l-seed-content-') as td:
            seed_root = Path(td) / 'seed'
            os_root = Path(td) / 'os'
            seed_root.mkdir(); os_root.mkdir()
            extract(raw, regular, seed_root, apfs=True)
            extract(args.os_image, ['private/var/' + p for p in regular], os_root)
            for path in regular:
                if path == POLICY:
                    continue
                seed_file = seed_root / path
                os_file = os_root / 'private/var' / path
                if not seed_file.is_file() or not os_file.is_file():
                    content_mismatch.append((path, 'missing'))
                    continue
                if seed_file.stat().st_size != os_file.stat().st_size:
                    content_mismatch.append((path, 'size'))
                    continue
                if sha256_file(seed_file) != sha256_file(os_file):
                    content_mismatch.append((path, 'sha256'))
        if content_mismatch:
            raise SystemExit(f'regular-file content differs: {content_mismatch[:5]}')

    root_target = original.get('private/var')
    if root_target is None:
        raise SystemExit('original OS has no private/var root entry')
    root = {k: root_target.get(k, '') for k in FIELDS}
    target_inventory = canonical(entries, root)
    manifest = {
        'schema_version': 1,
        'source_dbr_sha256': hashlib.sha256(blob).hexdigest(),
        'source_raw_sha256': hashlib.sha256(raw).hexdigest(),
        'os_image': str(args.os_image),
        'os_image_sha256': sha256_file(args.os_image),
        'policy': {'path': POLICY, 'sha256': POLICY_SHA256,
                   'uid': 0, 'gid': 0, 'mode': '0644'},
        'entries': {path: {k: entries[path][k] for k in FIELDS} |
                    {'source': entries[path]['source']} for path in sorted(entries)},
        'current': {path: entries[path]['current'] for path in sorted(entries)},
        'changes': sorted(changes),
        'fixture_only': sorted(fixture_only),
        'target_inventory_sha256': target_inventory,
        'root': root,
        'counts': {'entries': len(entries), 'changes': len(changes),
                   'fixture_only': len(fixture_only)},
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(manifest, indent=2) + '\n')
    print(json.dumps({'changes': len(changes), 'fixture_only': len(fixture_only),
                      'target_inventory_sha256': target_inventory,
                      'dbr': manifest['source_dbr_sha256'],
                      'raw': manifest['source_raw_sha256']}, indent=2))
    for path in changes:
        e, c = entries[path], entries[path]['current']
        print('CHANGE', path,
              'uid', c['User ID'], '->', e['User ID'],
              'gid', c['Group ID'], '->', e['Group ID'],
              'mode', c['Mode'], '->', e['Mode'],
              'link', repr(c['Symbolic Link']), '->', repr(e['Symbolic Link']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
