#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Verify the S5z23 1 GiB plain-framebuffer Data seed.

Linux host check; requires 7z with APFS support. The seed must be the S5z12
seed plus exactly three new preference files, with the mobile global
preferences merged in place; every other S5z12 entry must keep its metadata
and content, and the launchd policy must stay unchanged. Read-only.

Usage: check-gta4l-s5z23-seed.py --seed SEED.dbr --manifest seed.json \
           --report seed-build.json --base-seed SEED-S5Z12.dbr \
           [--base-manifest s5z4-seed-manifest.json] [--json OUT]
"""
import argparse
import hashlib
import json
import os
import stat
import struct
import subprocess
import tempfile
from pathlib import Path
import plistlib

POLICY = 'db/com.apple.xpc.launchd/disabled.plist'
POLICY_SHA256 = '015edbb5239dddf5c99326c6c84691eb6d3a311e78501819504303ee3a6419f4'
VARIANT = 's5z23-grow-1024-plainfb'
RAW_SHA256 = '6533d83e9dd006be5bc1bef73eebe98ac01f016d66ac2e7240aa23c951b35c70'
DBR_SHA256 = '9f652bad500a6414356b1c2cbb0e64bffe640165b38c0eab4d082bb98b56ec49'
DBR_BYTES = 2556144
LOGICAL_BYTES = 1024 * 1024 ** 2
TREE_SHA256 = 'fdb1e51234f572a7e80edeedfb1e500dcf67b56730621f6f1109a95bd2126029'
TREE_ENTRIES = 224
REGULAR_FILES = 48
REGULAR_BYTES = 613250
VALUES = {
    'CAEnableDeepFramebuffer': False,
    'CAEnableFramebufferCompression': False,
    'CAEnableIOSurfaceCompression': False,
}
PREF_FILES = {
    'root/Library/Preferences/backboardd.plist': (
        'fd296e4e9288a53160f03a4ceaa7df47ee08a8d829b1b0aca0373569f8b18baf',
        0, 0, '-rw-r--r--', 143),
    'root/Library/Preferences/.GlobalPreferences.plist': (
        'fd296e4e9288a53160f03a4ceaa7df47ee08a8d829b1b0aca0373569f8b18baf',
        0, 0, '-rw-r--r--', 143),
    'mobile/Library/Preferences/backboardd.plist': (
        'fd296e4e9288a53160f03a4ceaa7df47ee08a8d829b1b0aca0373569f8b18baf',
        501, 501, '-rw-------', 143),
    'mobile/Library/Preferences/.GlobalPreferences.plist': (
        'c3d813d4a20bc93f61c00fa15e65e274db9e3d002a489885eb0f430d5c3edec2',
        501, 501, '-rw-------', 190),
}
CHANGED = {'mobile/Library/Preferences/.GlobalPreferences.plist'}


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
    fd = os.memfd_create('gta4l-s5z23-seed-check')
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
    out = {}
    with tempfile.TemporaryDirectory(prefix='gta4l-s5z23-seed-') as work:
        fd = os.memfd_create('gta4l-s5z23-seed-extract')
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seed', type=Path, required=True)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--base-seed', type=Path, required=True)
    parser.add_argument('--base-manifest', type=Path)
    parser.add_argument('--json', type=Path)
    parser.add_argument('--expect-fail', action='store_true')
    args = parser.parse_args()

    manifest = json.loads(args.manifest.read_text())
    report = json.loads(args.report.read_text())
    problems = []
    blob, raw = decode_dbr(args.seed)
    base_blob, base_raw = decode_dbr(args.base_seed)
    entries = list_seed(raw)
    base_entries = list_seed(base_raw)

    def need(condition, message):
        if not condition:
            problems.append(message)

    need(sha256_bytes(blob) == DBR_SHA256, 'DBR hash differs')
    need(len(blob) == DBR_BYTES, 'DBR length differs')
    need(sha256_bytes(raw) == RAW_SHA256, 'raw hash differs')
    need(len(raw) == LOGICAL_BYTES, 'raw length differs')

    need(manifest.get('variant') == VARIANT, 'manifest variant differs')
    need(manifest.get('sha256') == RAW_SHA256 and
         manifest.get('bytes') == LOGICAL_BYTES, 'manifest raw identity differs')
    packed = manifest.get('packed_metadata') or {}
    need(packed.get('sha256') == RAW_SHA256 and
         packed.get('encoded_sha256') == DBR_SHA256 and
         packed.get('encoded_bytes') == DBR_BYTES and
         packed.get('packed') is True, 'manifest packed metadata differs')
    growth = manifest.get('growth') or {}
    need(growth.get('tree_inventory_sha256') == TREE_SHA256 and
         growth.get('tree_entries') == TREE_ENTRIES,
         'manifest tree identity differs')

    need(report.get('variant') == VARIANT, 'report variant differs')
    need(report.get('pass') is True and
         report.get('remount_verified') is True and
         report.get('mounted_with_owners') is True,
         'report did not pass a read-only owners-on remount')
    need(report.get('output_raw_sha256') == RAW_SHA256 and
         report.get('output_dbr_sha256') == DBR_SHA256 and
         report.get('output_dbr_bytes') == DBR_BYTES,
         'report output identity differs')
    need(report.get('tree_inventory_after_sha256') == TREE_SHA256 and
         report.get('tree_entries') == TREE_ENTRIES and
         report.get('output_regular_files') == REGULAR_FILES and
         report.get('output_regular_bytes') == REGULAR_BYTES,
         'report tree totals differ')
    need(report.get('plain_framebuffer') == manifest.get('plain_framebuffer'),
         'report and manifest plain_framebuffer differ')

    new_paths = set(PREF_FILES)
    expected = set(base_entries) | new_paths
    need(set(entries) == expected,
         'path set differs: extra %s missing %s'
         % (sorted(set(entries) - expected)[:5],
            sorted(expected - set(entries))[:5]))
    for path, target in base_entries.items():
        actual = entries.get(path)
        if actual is None:
            continue
        for field in ('Mode', 'User ID', 'Group ID', 'Size',
                      'Symbolic Link'):
            if path in CHANGED and field in ('Mode', 'User ID'):
                continue
            if path in CHANGED and field in ('Size',):
                continue
            if actual.get(field, '') != target.get(field, ''):
                problems.append(f'{path}: {field} differs')
    for path, (digest, uid, gid, mode, size) in PREF_FILES.items():
        actual = entries.get(path)
        if actual is None:
            problems.append(f'{path}: missing')
            continue
        if (actual.get('Mode') != mode or
                actual.get('User ID') != str(uid) or
                actual.get('Group ID') != str(gid) or
                actual.get('Size') != str(size)):
            problems.append(f'{path}: metadata differs')
        if path in CHANGED:
            if actual.get('User ID') != str(uid) or \
                    actual.get('Group ID') != str(gid):
                problems.append(f'{path}: owner differs')

    base_regular = [path for path in regular_files(base_entries)
                    if path != 'mobile/Library/Preferences/.GlobalPreferences.plist']
    base_actual = extract(base_raw, base_regular)
    seed_actual = extract(raw, base_regular)
    if set(base_actual) != set(base_regular) or set(seed_actual) != set(base_regular):
        problems.append('could not extract the base regular files')
    for path in sorted(set(base_actual) & set(seed_actual)):
        if base_actual[path] != seed_actual[path]:
            problems.append(f'{path}: content changed')
    if sha256_bytes(seed_actual.get(POLICY, b'')) != POLICY_SHA256:
        problems.append('launchd policy content differs')

    pref_actual = extract(raw, list(PREF_FILES))
    for path, (digest, uid, gid, mode, size) in PREF_FILES.items():
        data = pref_actual.get(path, b'')
        if sha256_bytes(data) != digest:
            problems.append(f'{path}: content hash differs')
            continue
        try:
            values = plistlib.loads(data)
        except Exception as error:
            problems.append(f'{path}: not a plist: {error}')
            continue
        for key, value in VALUES.items():
            if values.get(key) is not value:
                problems.append(f'{path}: {key} is not false')
    mobile_path = 'mobile/Library/Preferences/.GlobalPreferences.plist'
    mobile = plistlib.loads(pref_actual.get(mobile_path, b''))
    if mobile.get('AppleLocale') != 'en_US' or \
            mobile.get('AppleLanguages') != ['en']:
        problems.append('mobile global preferences lost the locale keys')

    result = {
        'pass': not problems,
        'seed': str(args.seed),
        'dbr_sha256': sha256_bytes(blob),
        'raw_sha256': sha256_bytes(raw),
        'entries': len(entries),
        'base_entries': len(base_entries),
        'added': sorted(set(entries) - set(base_entries)),
        'changed': sorted(CHANGED),
        'policy_sha256': sha256_bytes(seed_actual.get(POLICY, b'')),
        'problems': problems[:40],
    }
    if args.json:
        args.json.write_text(json.dumps(result, indent=2) + '\n')
    if args.expect_fail:
        if not problems:
            raise SystemExit('expected failure but the seed passed')
        print('PASS: expected failure reproduced')
        return
    print(('PASS' if not problems else 'FAIL') + ' s5z23 seed')
    print(json.dumps(result, indent=2))
    if problems:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
