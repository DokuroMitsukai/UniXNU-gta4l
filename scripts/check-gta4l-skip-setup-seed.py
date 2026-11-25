#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Verify an S5z5 Skip-Setup Data seed against the S5z4 seed.

Linux host check; requires 7z with APFS support and the emitted additions.
The seed must contain exactly the 208 S5z4 entries, unchanged and
byte-identical, plus the 12 reference additions, the unchanged launchd
policy and the 0:0 0755 volume root reported by the macOS apply step.
Read-only: no image is written.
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

POLICY = 'db/com.apple.xpc.launchd/disabled.plist'
POLICY_SHA256 = '015edbb5239dddf5c99326c6c84691eb6d3a311e78501819504303ee3a6419f4'
ROOT = {'Mode': 'drwxr-xr-x', 'User ID': '0', 'Group ID': '0', 'Size': '',
        'Symbolic Link': ''}


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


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
    fd = os.memfd_create('gta4l-skip-setup-check')
    os.write(fd, raw)
    try:
        result = subprocess.run(['7z', 'l', '-slt', '-tAPFS',
                                 f'/proc/self/fd/{fd}'],
                                pass_fds=(fd,), capture_output=True, text=True,
                                check=True, timeout=300)
    finally:
        os.close(fd)
    records = {}
    for block in result.stdout.split('\n\n'):
        entry = dict(line.split(' = ', 1) for line in block.splitlines()
                     if ' = ' in line)
        if 'Mode' in entry and entry.get('Path'):
            records[entry['Path']] = entry
    return records


def extract(raw, paths):
    """Return {path: bytes} for the regular files among paths."""
    out = {}
    with tempfile.TemporaryDirectory(prefix='gta4l-skip-setup-') as work:
        fd = os.memfd_create('gta4l-skip-setup-extract')
        os.write(fd, raw)
        try:
            subprocess.run(['7z', 'x', '-y', '-o' + work, '-tAPFS',
                            f'/proc/self/fd/{fd}'] + list(paths),
                           pass_fds=(fd,), capture_output=True, check=True,
                           timeout=600)
        finally:
            os.close(fd)
        for path in paths:
            full = Path(work) / path
            if full.is_file():
                out[path] = full.read_bytes()
    return out


def regular_files(entries):
    return sorted(path for path, entry in entries.items()
                  if entry['Mode'].startswith('-'))


def compare(actual, target, fields, skip=()):
    problems = []
    for key in fields:
        if key in skip:
            continue
        if actual.get(key, '') != target.get(key, ''):
            problems.append(f'{key} {actual.get(key)!r} != {target.get(key)!r}')
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seed', type=Path, required=True)
    parser.add_argument('--base-seed', type=Path, required=True)
    parser.add_argument('--base-manifest', type=Path, required=True)
    parser.add_argument('--additions', type=Path, required=True)
    parser.add_argument('--report', type=Path)
    parser.add_argument('--json', type=Path)
    parser.add_argument('--expect-fail', action='store_true')
    args = parser.parse_args()
    base_manifest = json.loads(args.base_manifest.read_text())
    additions_doc = json.loads((args.additions / 'additions.json').read_text())
    additions = {}
    for path in additions_doc['additions']:
        entry = dict(additions_doc['entry_ids'][path])
        entry['path'] = path
        entry['kind'] = entry.pop('kind')
        entry['User ID'] = str(entry.pop('uid'))
        entry['Group ID'] = str(entry.pop('gid'))
        entry['Mode'] = ('d' if entry['kind'] == 'dir' else '-') + \
            stat.filemode(entry.pop('mode'))[1:]
        entry['Symbolic Link'] = ''
        if entry['kind'] == 'file':
            entry['Size'] = str(additions_doc.get('files', {}).get(
                path, {}).get('Size', ''))
        else:
            entry['Size'] = ''
        additions[path] = entry
    problems = []
    blob, raw = decode_dbr(args.seed)
    entries = list_seed(raw)
    base_blob, base_raw = decode_dbr(args.base_seed)
    base_entries = list_seed(base_raw)

    expected_paths = set(base_manifest['entries']) | set(additions)
    if set(entries) != expected_paths:
        problems.append(f'path set differs: extra {sorted(set(entries) - expected_paths)[:5]} '
                        f'missing {sorted(expected_paths - set(entries))[:5]}')
    for path, target in base_manifest['entries'].items():
        actual = entries.get(path)
        if actual is None:
            continue
        for problem in compare(actual, target,
                               ('Mode', 'User ID', 'Group ID', 'Size',
                                'Symbolic Link'),
                               skip=('Mode', 'Size')
                               if target['Mode'].startswith('l') else ()):
            problems.append(f'{path}: {problem}')
        fields = ('Mode', 'User ID', 'Group ID', 'Size', 'Symbolic Link')
        if path in base_entries and any(
                actual.get(k, '') != base_entries[path].get(k, '')
                for k in fields):
            problems.append(f'{path}: base entry metadata changed')
    for path, target in additions.items():
        actual = entries.get(path)
        if actual is None:
            continue
        for problem in compare(actual, target,
                               ('Mode', 'User ID', 'Group ID', 'Size',
                                'Symbolic Link')):
            problems.append(f'{path}: {problem}')

    # Content: the S5z4 regular files must be byte-identical, the five new
    # plists must equal the emitted bytes.
    base_regular = regular_files(base_manifest['entries'])
    base_actual = extract(base_raw, base_regular)
    seed_actual = extract(raw, base_regular)
    if set(base_actual) != set(base_regular) or set(seed_actual) != set(base_regular):
        problems.append('could not extract the S5z4 regular files from both seeds')
    for path in sorted(set(base_actual) & set(seed_actual)):
        if base_actual[path] != seed_actual[path]:
            problems.append(f'{path}: content changed')
    if sha256_bytes(seed_actual.get(POLICY, b'')) != POLICY_SHA256:
        problems.append('launchd policy content differs')
    new_plists = [path for path, entry in additions.items()
                  if entry['kind'] == 'file']
    new_actual = extract(raw, new_plists)
    for path in new_plists:
        emitted = (args.additions / path).read_bytes()
        if new_actual.get(path) != emitted:
            problems.append(f'{path}: differs from the emitted bytes')

    report = json.loads(args.report.read_text()) if args.report else None
    report_checks = []
    if report is not None:
        report_checks = [
            ('verified', report.get('verified') is True),
            # S5z5 was applied by root. The S5z12 grow changed only the container
            # size and was verified read-only as the owning user (no apply step).
            ('run_as_uid', report.get('run_as_uid') == 0 or (
                report.get('variant') == 's5z12-grow-256' and
                report.get('readonly_verification') is True)),
            ('mounted_with_owners', report.get('mounted_with_owners') is True),
            ('base_dbr_sha256', report.get('base_dbr_sha256') == sha256_bytes(base_blob)),
            ('base_raw_sha256', report.get('base_raw_sha256') == sha256_bytes(base_raw)),
            ('output_dbr_sha256', report.get('output_dbr_sha256') == sha256_bytes(blob)),
            ('output_raw_sha256', report.get('output_raw_sha256') == sha256_bytes(raw)),
            ('output_bytes', report.get('output_bytes') == len(raw)),
            ('root', report.get('root') == ROOT),
            ('entries_delta', report.get('entries_after') is not None and
             report.get('entries_before') is not None and
             report['entries_after'] - report['entries_before'] == 12),
            ('entries_before_floor',
             (report.get('entries_before') or 0) >= len(base_entries)),
            ('build', report.get('build') == additions_doc['build']),
            ('no_auto_dim', report.get('no_auto_dim') == additions_doc['no_auto_dim']),
            ('additions', report.get('additions') == additions_doc['additions']),
        ]
        for name, ok in report_checks:
            if not ok:
                problems.append(f'report: {name}')
    result = {
        'pass': not problems,
        'seed': str(args.seed),
        'dbr_sha256': sha256_bytes(blob),
        'raw_sha256': sha256_bytes(raw),
        'base_dbr_sha256': sha256_bytes(base_blob),
        'base_raw_sha256': sha256_bytes(base_raw),
        'entries': len(entries),
        'base_entries': len(base_entries),
        'added': len(additions),
        'regular_files': len(regular_files(entries)),
        'policy_sha256': sha256_bytes(seed_actual.get(POLICY, b'')),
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
        raise SystemExit(f'{len(problems)} S5z5 seed problems')
    print(f'PASS: {len(entries)} entries ({len(base_entries)} + '
          f'{len(additions)}), base content byte-identical, policy exact')
    return 0


if __name__ == '__main__':
    sys.exit(main())
