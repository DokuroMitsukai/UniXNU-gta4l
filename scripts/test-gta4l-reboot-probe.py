#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Static checks for the gta4l Rung R1.0 read-only reboot probe.

The probe must stay read-only (the SPMI observer command word is the only
MMIO store), 18-only, and cover the PSCI, PON, IMEM/tcsr and SMMU addresses
from docs/usb-and-recovery-reboot-plan.md section 6.1/4.1.
"""
import argparse
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'package/Gta4lRebootProbe.c'
BUILD = ROOT / 'scripts/build-gta4l-reboot-probe.py'
PATCH = ROOT / 'patches/xnu/gta4l-reboot-probe.patch'
BOARD = ROOT / 'board.toml'
DEFCONFIG = ROOT / 'configs/gta4l_18_defconfig'
SERIES18 = [ROOT / 'patches/xnu/series-18', ROOT / 'patches/xnu/series-18-core']
SERIES17 = [ROOT / 'patches/xnu/series']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--require', action='store_true')
    args = parser.parse_args()
    for path in [SRC, BUILD, PATCH, BOARD, DEFCONFIG, *SERIES18, *SERIES17]:
        if not path.is_file():
            if args.require:
                raise SystemExit(f'missing input: {path}')
            print('SKIP: missing input ' + str(path))
            return
    s = SRC.read_text()
    for needle in ('GTA4L_RP_ARG "gta4l-reboot-probe"',
                   '0x84000000', '0x8400000a', '0x84000008', '0x84000009',
                   '0x84000012', '0xc4000012', 'smc #0',
                   '0x01c40000', '0x01c0a000', '0x03e00000',
                   '0x0700u', '0x008u', '0x05u', '0x8fu', '0x5au', '0x5bu',
                   '0x0c125000', '0x65cu', '0x01cu', '0x66cu',
                   '0x003d3000', 'ml_io_map_unmappable',
                   '0x0c600000', '0x80000', '0x0800u', '0x0c00u',
                   'CB_TTBR0', 'cb1 cbar=', 'GTA4L-REBOOT', 'kernel_thread_start',
                   'IOSleep(2000)', 'psci-done', 'pon-done', 'imem-done'):
        assert needle in s, needle
    assert 'rp_spmi_read8' in s and 'pon subtype=' in s
    assert 'gta4l_reboot_probe_start' in s
    # Read-only: only the observer command store is present.
    stores = re.findall(r'\*\(volatile uint32_t \*\)\([^;]+\)\s*=\s*([^;]+);', s)
    assert len(stores) == 1 and 'command' in stores[0], stores
    assert not re.search(r'rp_write|\*\s*\(volatile[^)]*\)\s*=\s*(?!command)', s)
    assert 'PE_halt_restart' not in s and 'reboot_kernel' not in s
    assert 'SYSTEM_RESET, 0, 0)' in s  # features query only
    assert '0x77665502' not in s, 'no IMEM cookie write in R1.0'
    assert 'BATT_SPMI_CHNLS' not in s and 'chnls' not in s.lower()
    # 18-only wiring.
    assert 'build-gta4l-reboot-probe.py' in BOARD.read_text()
    assert 'gta4l-reboot-probe/libGta4lRebootProbe.a' in DEFCONFIG.read_text()
    assert 'gta4l-reboot-probe/libGta4lRebootProbe.a' not in (ROOT / 'configs/gta4l_defconfig').read_text()
    for series in SERIES18:
        assert 'gta4l-reboot-probe.patch' in series.read_text(), series.name
    for series in SERIES17:
        assert 'gta4l-reboot-probe.patch' not in series.read_text(), series.name
    assert 'gta4l_reboot_probe_start();' in PATCH.read_text()
    print('PASS gta4l R1.0 reboot probe: read-only PSCI/PON/IMEM/SMMU, 18-only wiring')


if __name__ == '__main__':
    main()
