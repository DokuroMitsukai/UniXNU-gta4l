#!/usr/bin/env python3
"""Patch the prelinked AMFI CoreEntitlements stack guard for 4 KiB kernels.

AMD64-agnostic: the 22H390 AMFI checks `(SP + frame) & (PAGE_SIZE - 1) < 0x80`
before every recursive DER descent.  Apple's kernel uses 16 KiB pages, so on
the gta4l 4 KiB-page kernel the check fires in the middle of a healthy stack.
Replace the mask computation with a call to the source helper
`sheng_ce_stack_remaining`, keeping Apple's 0x80 threshold and failure branch.

The site is located by pattern, and the original instruction words are checked
before anything is written.  Exactly one site must match.
"""
import argparse
import struct
import subprocess
import sys
from pathlib import Path

LC_SEGMENT_64 = 0x19
ADD_X9_SP_0X50 = 0x910143E9  # add x9, sp, #0x50
AND_X8_X8_X9 = 0x8A090108    # and x8, x8, x9
ADD_X8_X8_0X50 = 0x91014108  # add x8, x8, #0x50
CMP_X8_0X80 = 0xF102011F     # cmp x8, #0x80


def segments(data):
    ncmds, = struct.unpack_from('<I', data, 16)
    at = 32
    out = []
    for _ in range(ncmds):
        cmd, size = struct.unpack_from('<II', data, at)
        if cmd == LC_SEGMENT_64:
            name = data[at + 8:at + 24].rstrip(b'\0').decode()
            va, vs, fo, fs = struct.unpack_from('<QQQQ', data, at + 24)
            out.append((name, va, fo, fs))
        at += size
    return out


def v2f(segs, va):
    for _, base, fo, fs in segs:
        if base <= va < base + fs:
            return fo + va - base
    return None


def symbols(path):
    out = {}
    for line in subprocess.check_output(['llvm-nm', str(path)], text=True).splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[0].startswith('fffffff0'):
            out.setdefault(parts[2], int(parts[0], 16))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('kernel', type=Path)
    ap.add_argument('--check', action='store_true', help='report, write nothing')
    ap.add_argument('--restore', action='store_true', help='put the original guard words back')
    args = ap.parse_args()
    data = bytearray(args.kernel.read_bytes())
    segs = segments(data)
    text = next((s for s in segs if s[0] == '__PLK_TEXT_EXEC'), None)
    if text is None:
        raise SystemExit('no __PLK_TEXT_EXEC segment')
    syms = symbols(args.kernel)
    for name in ('_PAGE_SHIFT_CONST', '_sheng_ce_stack_remaining'):
        if name not in syms:
            raise SystemExit(f'{name} missing from the kernel')
    page_shift = syms['_PAGE_SHIFT_CONST']
    helper = syms['_sheng_ce_stack_remaining']

    # Every GOT slot holding PAGE_SHIFT_CONST (each prelinked module has one)
    gots = set()
    for name, base, fo, fs in segs:
        if name not in ('__DATA_CONST', '__PLK_DATA_CONST', '__PRELINK_DATA'):
            continue
        for off in range(0, fs, 8):
            if struct.unpack_from('<Q', data, fo + off)[0] == page_shift:
                gots.add(base + off)
    if not gots:
        raise SystemExit('PAGE_SHIFT_CONST GOT slot not found')

    # adrp/ldr loading that GOT slot, then cmp x8,#0x80 nearby
    ava, afo, afs = text[1], text[2], text[3]
    code = data[afo:afo + afs]
    sites = []
    for i in range(0, len(code) - 64, 4):
        w, w2 = struct.unpack_from('<II', code, i)
        if (w & 0x9F000000) != 0x90000000 or (w2 & 0xFFC00000) != 0xF9400000:
            continue
        immlo = (w >> 29) & 3
        immhi = (w >> 5) & 0x7FFFF
        imm = (immhi << 2) | immlo
        if imm & (1 << 20):
            imm -= 1 << 21
        pc = ava + i
        slot = (pc & ~0xFFF) + (imm << 12) + ((w2 >> 10) & 0xFFF) * 8
        if slot not in gots:
            continue
        for k in range(2, 16):
            word, = struct.unpack_from('<I', code, i + 4 * k)
            if word == CMP_X8_0X80:
                sites.append(i)
                break
    if len(sites) != 1:
        raise SystemExit(f'expected one AMFI stack guard, found {len(sites)}')
    i = sites[0]
    gua, gfo = ava + i, afo + i
    cmp_k = next(k for k in range(2, 16)
                 if struct.unpack_from('<I', data, gfo + 4 * k)[0] == CMP_X8_0X80)
    add_fo = gfo + 4 * (cmp_k - 2)
    and_fo = gfo + 4 * (cmp_k - 1)
    add_at = gua + 4 * (cmp_k - 2)
    and_at = gua + 4 * (cmp_k - 1)
    add_word, and_word = struct.unpack_from('<II', data, add_fo)
    if args.check:
        print(f'site {gua:#x} add {add_at:#x} and {and_at:#x} helper {helper:#x}')
        print('current words', hex(add_word), hex(and_word))
        if (add_word, and_word) != (0x94000000 | ((helper - add_at) >> 2 & 0x3FFFFFF),
                                    ADD_X8_X8_0X50):
            raise SystemExit('kernel does not carry the patched guard')
        return 0
    if args.restore:
        if (add_word, and_word) != (0x94000000 | ((helper - add_at) >> 2 & 0x3FFFFFF),
                                    ADD_X8_X8_0X50):
            raise SystemExit('kernel does not carry the patched guard')
        struct.pack_into('<II', data, add_fo, ADD_X9_SP_0X50, AND_X8_X8_X9)
        args.kernel.write_bytes(data)
        print('restored the original AMFI stack guard')
        return 0
    if (add_word, and_word) == (0x94000000 | ((helper - add_at) >> 2 & 0x3FFFFFF),
                                ADD_X8_X8_0X50):
        print('already patched')
        return 0
    if (add_word, and_word) != (ADD_X9_SP_0X50, AND_X8_X8_X9):
        raise SystemExit('the guard sequence is not add/and as expected')
    delta = (helper - add_at) >> 2
    if not -0x2000000 <= delta < 0x2000000:
        raise SystemExit('helper is out of bl range')
    bl = 0x94000000 | (delta & 0x3FFFFFF)
    print(f'site {gua:#x} add {add_at:#x} and {and_at:#x} helper {helper:#x} bl {bl:#x}')
    struct.pack_into('<I', data, add_fo, bl)
    struct.pack_into('<I', data, and_fo, ADD_X8_X8_0X50)
    args.kernel.write_bytes(data)
    print('patched: bl sheng_ce_stack_remaining; add x8, x8, #0x50; cmp x8, #0x80')
    return 0


if __name__ == '__main__':
    sys.exit(main())
