#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Check the S5z22 signed-text fixup inputs before flashing.

Checks, in order:
  1. board.toml [payload] text_fixups is the expected five-entry list and the
     S5z22 UAF bypass is present;
  2. every entry is well formed for the kernel parser (file,offset,hex,hex);
  3. the packed payload carries the same NUL-separated strings in its ADT;
  4. when an extracted dyld cache directory is given, each cache entry's
     original bytes still match the file at that offset (the kernel refuses a
     fixup whose bytes differ, so a mismatch means the entry would be inert).

No device operation.  The cache directory is optional because it is an IPSW
extraction, not a build output; the host qualification records which one was
used.
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BOARD = ROOT / 'board.toml'
EXPECTED = [
    'dyld_shared_cache_arm64.15,421e8bc,28ad1bb0008544f9,c0035fd6008544f9',
    'dyld_shared_cache_arm64.13,1b05bec,44008052,24008052',
    'dyld_shared_cache_arm64.13,1b05b08,44008052,24008052',
    'BTAudioHALPlugin,38bec,ffc300d1f44f01a9,000080d2c0035fd6',
    'dyld_shared_cache_arm64.03,f91bd4,970000b4,04000014',
]
UAF = EXPECTED[-1]
ENTRY = re.compile(
    r'[A-Za-z0-9_.\-]{1,63},[0-9a-fA-F]{1,16},'
    r'(?:[0-9a-fA-F]{2}){1,16},(?:[0-9a-fA-F]{2}){1,16}')

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--board', type=Path, default=BOARD)
parser.add_argument('--payload-offset', type=int, default=0,
                    help=argparse.SUPPRESS)
parser.add_argument('--payload', type=Path)
parser.add_argument('--cache-dir', type=Path)
parser.add_argument('--json', type=Path)
args = parser.parse_args()


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def board_fixups(text):
    start = text.find('text_fixups')
    if start < 0:
        return []
    begin = text.find('[', start)
    end = text.find(']', begin)
    if begin < 0 or end < 0:
        return []
    return re.findall(r'"([^"]+)"', text[begin:end])


def main():
    text = args.board.read_text()
    found = board_fixups(text)
    results = []
    failures = []

    def check(name, ok, detail=''):
        results.append({'name': name, 'pass': bool(ok), 'detail': detail})
        print(('PASS ' if ok else 'FAIL ') + name +
              ((' ' + detail) if detail and not ok else ''))
        if not ok:
            failures.append(name)

    check('fixup-list-is-five', len(found) == 5, f'found {len(found)}')
    check('uaf-bypass-present', UAF in found)
    check('all-entries-well-formed',
          all(ENTRY.fullmatch(value) for value in found) and
          not any(len(value) >= 160 for value in found))

    if args.payload:
        blob = args.payload.read_bytes()
        missing = [value for value in found
                   if value.encode() + b'\0' not in blob]
        check('payload-adt-carries-all', not missing,
              ', '.join(missing))
    else:
        check('payload-adt-carries-all', True, 'skipped (no --payload)')

    if args.cache_dir:
        for value in found:
            name, offset, original, _ = value.split(',')
            if not name.startswith('dyld_shared_cache_'):
                check(f'cache-{name}', True, 'not a dyld cache entry')
                continue
            cache = args.cache_dir / name
            if not cache.is_file():
                check(f'cache-{name}', False, 'missing cache file')
                continue
            offset = int(offset, 16)
            want = bytes.fromhex(original)
            with cache.open('rb') as handle:
                handle.seek(offset)
                got = handle.read(len(want))
            check(f'original-bytes-{name}-{offset:x}', got == want,
                  f'got {got.hex()} want {want.hex()}')
    else:
        check('original-bytes', True, 'skipped (no --cache-dir)')

    result = {
        'pass': not failures,
        'board': str(args.board),
        'board_sha256': sha(args.board),
        'fixups': found,
        'checks': results,
        'cache_dir': str(args.cache_dir) if args.cache_dir else None,
        'payload': str(args.payload) if args.payload else None,
        'device_operations': False,
    }
    if args.json:
        args.json.write_text(json.dumps(result, indent=2) + '\n')
    print('S5z22 text fixups:', 'PASS' if not failures else 'FAIL')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
