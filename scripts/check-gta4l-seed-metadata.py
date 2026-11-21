#!/usr/bin/env python3
"""Verify a DBRDISK1 Data seed against an S5z4 target metadata manifest.

Linux host check; requires 7z with APFS support.  Reads only the seed, the
manifest and an optional macOS repair report.  No image is written.
"""
import argparse
import hashlib
import json
import os
import struct
import subprocess
import sys
from pathlib import Path

FIELDS = ('Mode', 'User ID', 'Group ID', 'Size', 'Symbolic Link')
POLICY = 'db/com.apple.xpc.launchd/disabled.plist'
POLICY_SHA256 = '015edbb5239dddf5c99326c6c84691eb6d3a311e78501819504303ee3a6419f4'


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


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
        if (not length or offset % page or length % page or offset < end or
                offset > logical or length > logical - offset or
                length > len(blob) - cursor):
            raise SystemExit('invalid DBR extent')
        raw[offset:offset + length] = blob[cursor:cursor + length]
        cursor += length
        end = offset + length
    if cursor != len(blob):
        raise SystemExit('trailing DBR bytes')
    return blob, bytes(raw)


def list_seed(raw):
    fd = os.memfd_create('gta4l-seed-check')
    os.write(fd, raw)
    try:
        result = subprocess.run(['7z', 'l', '-slt', '-tAPFS',
                                 f'/proc/self/fd/{fd}'],
                                pass_fds=(fd,), capture_output=True, text=True,
                                check=True, timeout=300)
        records = {}
        for block in result.stdout.split('\n\n'):
            d = dict(line.split(' = ', 1) for line in block.splitlines()
                     if ' = ' in line)
            if 'Mode' not in d:
                continue
            path = d.get('Path', '')
            if path and not path.startswith('/'):
                records[path] = d
        return records
    finally:
        os.close(fd)


def extract_policy(raw):
    fd = os.memfd_create('gta4l-policy-check')
    os.write(fd, raw)
    try:
        data = subprocess.run(['7z', 'e', '-so', '-tAPFS',
                               f'/proc/self/fd/{fd}', POLICY],
                              pass_fds=(fd,), capture_output=True,
                              check=True, timeout=300).stdout
    finally:
        os.close(fd)
    start = data.find(b'bplist00')
    if start < 0 or len(data) < start + 127:
        raise SystemExit('cannot locate the policy plist')
    return data[start:start + 127]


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
    return sha256_bytes(json.dumps(data, sort_keys=True,
                                   separators=(',', ':')).encode())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seed', type=Path, required=True)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--report', type=Path)
    parser.add_argument('--volume-uuid',
                        help='volume UUID expected by the payload')
    parser.add_argument('--expect-fail', action='store_true')
    parser.add_argument('--json', type=Path)
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text())
    blob, raw = decode_dbr(args.seed)
    entries = list_seed(raw)
    problems = []
    if set(entries) != set(manifest['entries']):
        problems.append('path set differs')
    for path, target in manifest['entries'].items():
        actual = entries.get(path)
        if actual is None:
            problems.append(f'{path}: missing')
            continue
        for key in FIELDS:
            if target['Mode'].startswith('l') and key in ('Mode', 'Size'):
                continue
            if actual.get(key, '') != target.get(key, ''):
                problems.append(f'{path}: {key} {actual.get(key)!r} != {target.get(key)!r}')
    policy = extract_policy(raw)
    if sha256_bytes(policy) != POLICY_SHA256:
        problems.append('policy content hash differs')
    report = None
    root = None
    if args.report:
        report = json.loads(args.report.read_text())
        root = report.get('root_after')
    if manifest.get('root') is not None:
        if root is None:
            problems.append('volume root is not verified by a report')
        elif root != manifest['root']:
            problems.append(f'volume root {root} != {manifest["root"]}')
    inventory = canonical(entries, root)
    if inventory != manifest['target_inventory_sha256']:
        problems.append(f'inventory {inventory} != {manifest["target_inventory_sha256"]}')
    report_checks = []
    if report is not None:
        report_checks = [
            ('verified', report.get('verified') is True),
            ('manifest_sha256', report.get('manifest_sha256') ==
             sha256_bytes(args.manifest.read_bytes())),
            ('output_dbr_sha256', report.get('output_dbr_sha256') == sha256_bytes(blob)),
            ('output_raw_sha256', report.get('output_raw_sha256') == sha256_bytes(raw)),
            ('output_inventory_sha256', report.get('output_inventory_sha256') == inventory),
            ('target_inventory_sha256', report.get('target_inventory_sha256') == manifest['target_inventory_sha256']),
            ('source_dbr_sha256', report.get('source_dbr_sha256') == manifest['source_dbr_sha256']),
            ('source_raw_sha256', report.get('source_raw_sha256') == manifest['source_raw_sha256']),
            ('volume_uuid', args.volume_uuid is None or
             report.get('volume_uuid') == args.volume_uuid),
            ('root_changed', manifest.get('root') is None or
             report.get('root_changed') is True),
            ('changes_applied', report.get('changes_applied') == len(manifest['changes'])),
            ('fixture_only', report.get('fixture_only') == manifest['fixture_only']),
            ('policy_sha256', report.get('policy_sha256') == POLICY_SHA256),
        ]
        for name, ok in report_checks:
            if not ok:
                problems.append(f'report: {name}')
    result = {
        'pass': not problems,
        'seed': str(args.seed),
        'manifest_sha256': sha256_bytes(args.manifest.read_bytes()),
        'dbr_sha256': sha256_bytes(blob),
        'raw_sha256': sha256_bytes(raw),
        'inventory_sha256': inventory,
        'target_inventory_sha256': manifest['target_inventory_sha256'],
        'entries': len(entries),
        'changes_expected': len(manifest['changes']),
        'fixture_only': manifest['fixture_only'],
        'policy_sha256': sha256_bytes(policy),
        'report_checks': dict(report_checks),
        'problems': problems[:40],
    }
    if args.json:
        args.json.write_text(json.dumps(result, indent=2) + '\n')
    if args.expect_fail:
        if not problems:
            raise SystemExit('gate did not fail on the supplied seed')
        print(f'PASS: rejected the seed with {len(problems)} findings')
        return 0
    if problems:
        for problem in problems[:10]:
            print('FAIL', problem)
        raise SystemExit(f'{len(problems)} seed metadata problems')
    print(f'PASS: {len(entries)} entries, inventory {inventory[:12]}, policy exact')
    return 0


if __name__ == '__main__':
    sys.exit(main())
