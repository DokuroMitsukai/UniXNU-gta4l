#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Check the gta4l HID ABI against the final kernel.

Reads the 207-slot IOHIDDevice vtable and the pinned constructor,
handleStart and handleReport instructions at the kernelcache addresses in
scripts/gta4l_hid_abi.py. This is the same table the IOHIDFamily kext was
built with, so a mismatch means the HID archive would bind the wrong code.
"""
import argparse
import os
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent / 'UniXNU' / 'kits' / 'XnuPrelink'))
sys.path.insert(0, str(ROOT / 'scripts'))

from native_prelink import macho  # noqa: E402


def read_va(blob, image, va, size):
    for segment in image['segments']:
        if segment['va'] <= va and va + size <= segment['va'] + segment['size']:
            offset = segment['fileoff'] + (va - segment['va'])
            return blob[offset:offset + size]
    raise SystemExit(f'0x{va:x} is not mapped in the kernel')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernel', type=Path, required=True)
    parser.add_argument('--build', choices=('21H461', '22H390'), default=None)
    args = parser.parse_args()
    build = args.build
    if build is None:
        profile = os.environ.get('UNIXNU_OS_PROFILE', '')
        build = '22H390' if (
            os.environ.get('UNIXNU_IPSW_BUILD') == '22H390' or
            'ipados-18.7.12-22H390' in profile) else '21H461'
    if build == '22H390':
        from gta4l_hid_abi_22H390 import CODE, KEXT_SLOTS, SLOTS, VPTR
    else:
        from gta4l_hid_abi import CODE, KEXT_SLOTS, SLOTS, VPTR
    blob = args.kernel.read_bytes()
    image = macho(blob)
    methods = struct.unpack('<' + 'Q' * SLOTS,
                            read_va(blob, image, VPTR, SLOTS * 8))
    for slot, address in sorted(KEXT_SLOTS.items()):
        if methods[slot] != address:
            raise SystemExit(
                f'slot {slot}: 0x{methods[slot]:x} != 0x{address:x}')
    for address, expected in CODE.items():
        raw = read_va(blob, image, address, len(expected) // 2)
        if raw.hex() != expected:
            raise SystemExit(f'instruction bytes at 0x{address:x} changed')
    print(f'PASS gta4l HID ABI ({build}): {SLOTS} slots, '
          f'{len(KEXT_SLOTS)} original methods, {len(CODE)} code points')


if __name__ == '__main__':
    main()
