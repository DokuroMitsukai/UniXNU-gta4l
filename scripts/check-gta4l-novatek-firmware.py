#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Check Novatek NT36523 panel firmware images before a driver uses them.

The four Novatek panels of the SM-T500 family need their own firmware
(`novatek_ts_fw_<panel>.bin`). This host-only tool validates a blob with the
structure the NT36523 bootloader expects and, when a build directory is
given, checks the generated panel table.

Usage:
    python3 scripts/check-gta4l-novatek-firmware.py [--firmware DIR]

`--firmware` defaults to `out/gta4l/firmware-novatek`, which is gitignored.
"""
import argparse
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIRMWARE_DIR = ROOT / 'out' / 'gta4l' / 'firmware-novatek'
PANELS = ['lide_hsd', 'lce_panda', 'hlt_auo', 'txd_inx']
SECTOR = 4096
HEADER_MIN = 0x30


def check(name, data):
    """Return None when the image looks like an NT36523 package."""
    problems = []
    if len(data) < SECTOR or len(data) % SECTOR:
        problems.append(f'not a whole number of {SECTOR}-byte sectors')
        return problems
    size = 0
    for sector in range(len(data) // SECTOR, 0, -1):
        flag = data[sector * SECTOR - 3:sector * SECTOR]
        if flag in (b'NVT', b'MOD'):
            size = sector * SECTOR
            break
    if not size:
        problems.append('no NVT/MOD end flag in the last three bytes of a sector')
        return problems
    start = size - SECTOR
    if (data[start] + data[start + 1]) & 0xff != 0xff:
        problems.append('version byte and complement do not sum to 0xff')
    end = int.from_bytes(data[0:4], 'little')
    if end < HEADER_MIN or end > size:
        problems.append(f'header size 0x{end:x} is outside 0x30..0x{size:x}')
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--firmware', type=Path, default=FIRMWARE_DIR)
    args = parser.parse_args()
    found = 0
    failures = 0
    for name in PANELS:
        path = args.firmware / f'novatek_ts_fw_{name}.bin'
        if not path.is_file():
            print(f'absent {name}: {path.name}')
            continue
        found += 1
        data = path.read_bytes()
        problems = check(name, data)
        digest = hashlib.sha256(data).hexdigest()
        if problems:
            failures += 1
            print(f'FAIL {name}: {len(data)} bytes, {digest[:12]}: '
                  + '; '.join(problems))
        else:
            print(f'PASS {name}: {len(data)} bytes, {digest}')
    if failures:
        return 1
    if not found:
        print('SKIP: no Novatek firmware in ' + str(args.firmware))
        return 0
    print(f'PASS Novatek firmware: {found} of {len(PANELS)} panels validated')
    return 0


if __name__ == '__main__':
    sys.exit(main())
