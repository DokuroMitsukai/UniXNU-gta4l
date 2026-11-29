#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Classify the shipped Himax panel blobs by image layout.

The eight HX83102/02E blobs are not all in one format. Three carry the
HX83102E descriptor this port's parser understands: 16-byte entries starting
at 0, magic 0x87 at byte 0x0e, and a per-entry byte sum of zero. Five start
with little-endian 16-bit words (0x0048, ...) and need a separate mapping
before the driver can use them.

Usage:
    python3 scripts/classify-gta4l-himax-blobs.py [--firmware DIR]

Host-only. Prints one line per blob and fails only when a pinned
classification no longer matches.
"""
import argparse
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIRMWARE_DIR = ROOT / 'out' / 'gta4l' / 'firmware-hx83102e'
MAGIC = 0x87
MAGIC_BYTE = 0x0e
ENTRY = 16
ENTRIES = 0x400

# Classification observed on the 2026-11-29 dump.
EXPECTED = {
    'djn_jdi': 'hx83102e',
    'lide_hsd': 'hx83102e',
    'tianma_tianma': 'hx83102e',
    'hlt_auo': 'word16',
    'inx_fhd': 'word16',
    'txd_auo': 'word16',
    'txd_auo_al': 'word16',
    'txd_inx': 'word16',
}


def classify(data):
    if len(data) >= 0x10 and data[MAGIC_BYTE] == MAGIC and not any(data[:8]):
        total = 0
        for index in range(0, ENTRIES, ENTRY):
            entry = data[index:index + ENTRY]
            if not any(entry):
                break
            if sum(entry) & 0xff:
                return 'descriptor-bad-sum'
            total += 1
        return 'hx83102e' if total else 'descriptor-empty'
    first = int.from_bytes(data[0:2], 'little')
    if first == 0x0048:
        return 'word16'
    return 'unknown'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--firmware', type=Path, default=FIRMWARE_DIR)
    args = parser.parse_args()
    seen = 0
    failures = 0
    for path in sorted(args.firmware.glob('Himax_firmware_*.bin')):
        name = path.stem.removeprefix('Himax_firmware_')
        kind = classify(path.read_bytes())
        digest = hashlib.sha256(path.read_bytes()).hexdigest()[:12]
        expected = EXPECTED.get(name)
        status = 'ok' if expected is None or expected == kind else 'CHANGED'
        if status == 'CHANGED':
            failures += 1
        seen += 1
        print(f'{name:16} {kind:18} {digest} {status}')
    if not seen:
        print('SKIP: no Himax blobs in ' + str(args.firmware))
        return 0
    if failures:
        return 1
    print(f'PASS Himax layouts: {seen} blobs, classification unchanged')
    return 0


if __name__ == '__main__':
    sys.exit(main())
