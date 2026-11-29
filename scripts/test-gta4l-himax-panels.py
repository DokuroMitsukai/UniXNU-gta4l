#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Check the Himax panel table against the vendor panel list.

The SM-T500 family shipped 15 display panels with three touch controllers.
This board supports the Himax HX83102/02E variants; the bootloader names the
fitted panel and the firmware is chosen from that name. The vendor driver
searches the names in a fixed order, which matters because `txd_auo` is a
substring of `txd_auo_al`.

The host-only check has three parts:

* the build script lists exactly the vendor Himax names, in vendor order;
* a present blob is 131072 bytes and matches its pinned hash;
* a built tree's generated header only embeds present panels and keeps the
  verified identity for `djn_jdi`.

Usage:
    python3 scripts/test-gta4l-himax-panels.py [--build DIR]
"""
import argparse
import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD_SCRIPT = ROOT / 'scripts' / 'build-gta4l-himax-touch.py'
FIRMWARE_DIR = ROOT / 'out' / 'gta4l' / 'firmware-hx83102e'
DEFAULT_BUILD = (ROOT.parent / 'UniXNU' / 'out' / 'gta4l' /
                 'ipados-17.7.11-21H461' / 'gta4l' / 'tree' / 'build' /
                 'gta4l-himax-touch')

# Vendor order from himax-hx83102e-spi.c (himax_panel_info[]).
VENDOR = ['inx_fhd', 'txd_inx', 'hlt_auo', 'txd_auo_al', 'txd_auo',
          'lide_hsd', 'tianma_tianma', 'djn_jdi']
DJN_SHA = 'bb4ae5973d32dfffa26506aac0f415e457a4daa3a21eb49da7f6339e9975d286'


def need(condition, message):
    if not condition:
        raise SystemExit(message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', type=Path, default=DEFAULT_BUILD)
    args = parser.parse_args()

    text = BUILD_SCRIPT.read_text()
    names = re.findall(r"^\s+\('([a-z_]+)',\s*(?:None|'[0-9a-f]{64}'),\s*[01]\),",
                       text, re.M)
    need(names == VENDOR, f'panel list {names} != vendor list {VENDOR}')

    embedded = 0
    for name in VENDOR:
        path = FIRMWARE_DIR / f'Himax_firmware_{name}.bin'
        if not path.is_file():
            continue
        embedded += 1
        data = path.read_bytes()
        need(len(data) == 131072, f'{path}: {len(data)} bytes')
        if name == 'djn_jdi':
            need(hashlib.sha256(data).hexdigest() == DJN_SHA,
                 f'{path}: sha256 mismatch')

    header = args.build / 'Gta4lHimaxPanels.h'
    if not header.is_file():
        print(f'SKIP: generated header is not present; {embedded} local blob(s) checked')
        return 0
    generated = re.findall(r'X\("([a-z_]+)"', header.read_text())
    need(generated and set(generated) <= set(VENDOR),
         f'generated panels outside the vendor list: {generated}')
    need(generated == [name for name in VENDOR if name in generated],
         'generated panels are not in vendor order')
    for name in generated:
        need((FIRMWARE_DIR / f'Himax_firmware_{name}.bin').is_file(),
             f'{name} embedded without a blob')
    if 'djn_jdi' in generated:
        need('0x8403u, 0x3307u, 0x34u, "DJ-JDI"' in header.read_text(),
             'djn_jdi identity is not pinned')
    print(f'PASS Himax panel table: {len(VENDOR)} vendor panels, '
          f'{len(generated)} embedded, {embedded} blob(s) present')


if __name__ == '__main__':
    sys.exit(main())
