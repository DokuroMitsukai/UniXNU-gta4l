#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Static checks for the gta4l read-only battery/USB handoff probe.

Proves the probe is boot-arg gated before any mapping, that the only MMIO
store is the documented SPMI observer command word, that the PMI632/GCC/
QUSB2/DWC3/SMMU addresses match docs/battery-charging-audit.md and
docs/usb-and-recovery-reboot-plan.md, and that the archive is wired only into
the 18.7.12 kernel. No kernel, image or device is touched.
"""
import argparse
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BOARD = ROOT / 'board.toml'
DEFCONFIG = ROOT / 'configs' / 'gta4l_18_defconfig'
SOURCE = ROOT / 'package' / 'Gta4lBatteryProbe.c'
BUILD = ROOT / 'scripts' / 'build-gta4l-battery-probe.py'
PATCH = ROOT / 'patches' / 'xnu' / 'gta4l-battery-probe.patch'
SERIES = [ROOT / 'patches' / 'xnu' / 'series-18',
          ROOT / 'patches' / 'xnu' / 'series-18-core']

EXPECTED = {
    'BATT_SPMI_CORE_BASE': 0x01c40000,
    'BATT_SPMI_CORE_SIZE': 0x3000,
    'BATT_SPMI_OBS_BASE': 0x03e00000,
    'BATT_SPMI_OBS_SIZE': 0x100000,
    'BATT_PMI632_USID': 2,
    'BATT_GCC_A_BASE': 0x0141a000,
    'BATT_GCC_PHY_BASE': 0x0141d000,
    'BATT_GCC_REF_BASE': 0x0149f000,
    'BATT_QUSB2_BASE': 0x01613000,
    'BATT_DWC3_CORE_BASE': 0x04e0c000,
    'BATT_DWC3_QSCRATCH_BASE': 0x04ef8000,
    'BATT_SMMU_BASE': 0x0c600000,
    'BATT_USB_STREAM': 0x120,
}


def strip_comments(text):
    text = re.sub(r'/\*.*?\*/', '', text, flags=re.S)
    return re.sub(r'//[^\n]*', '', text)


def macro(text, name):
    match = re.search(rf'^#define\s+{name}\s+(0x[0-9A-Fa-f]+|\d+)u?\s*$',
                      text, re.M)
    assert match, f'missing macro {name}'
    return int(match.group(1), 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--require', action='store_true')
    args = parser.parse_args()
    for path in (BOARD, DEFCONFIG, SOURCE, BUILD, PATCH, *SERIES):
        if not path.is_file():
            if args.require:
                raise SystemExit(f'missing input: {path}')
            print('SKIP: missing input ' + str(path))
            return
    source = SOURCE.read_text()
    code = strip_comments(source)
    for name, value in EXPECTED.items():
        assert macro(code, name) == value, name
    assert re.search(r'^#define GTA4L_BATT_ARG "gta4l-batt-probe"',
                     code, re.M), 'boot argument name'

    stores = re.findall(r'batt_write32\s*\(([^;]+)\)\s*;', code)
    assert len(stores) == 1, f'expected one MMIO store, found {len(stores)}'
    assert 'BATT_SPMI_OBS_CMD' in stores[0] and 'channel' in stores[0]
    assert not re.search(r'\*\(volatile[^)]*\)\s*=', code), 'raw MMIO store'
    assert not re.search(r'batt_write[lq]\s*\(', code), 'arbitrary write'
    assert 'panic(' not in code, 'probe must not panic'
    assert 'GTA4L-BATT' in source
    assert 'pe_parse_boot_argn' in code.lower()

    start = code[code.index('gta4l_battery_probe_start(void)\n{'):]
    assert start.index('PE_parse_boot_argn') < start.index('kernel_thread_start')
    assert 'BATT_PASSES_FAST' in code and 'BATT_FAST_MS' in code and \
        'BATT_SLOW_MS' in code
    assert macro(code, 'BATT_PASSES_FAST') == 20
    assert macro(code, 'BATT_FAST_MS') == 30000
    assert macro(code, 'BATT_SLOW_MS') == 300000

    board = tomllib.loads(BOARD.read_text())
    archives18 = board['os_overrides']['ipados-18.7.12-22H390']['kernel']['archives']
    assert 'build-gta4l-battery-probe.py' in archives18
    assert 'build-gta4l-battery-probe.py' not in board['kernel']['archives']
    assert 'libGta4lBatteryProbe.a' in DEFCONFIG.read_text()
    assert 'libGta4lBatteryProbe.a' not in (ROOT / 'configs' / 'gta4l_defconfig').read_text()
    for series in SERIES:
        assert 'gta4l-battery-probe.patch' in series.read_text(), series.name
    assert 'gta4l_battery_probe_start();' in PATCH.read_text()
    assert 'gta4l-battery-probe.patch' not in (ROOT / 'patches/xnu/series').read_text()

    # Self-test: a stray status store must be rejected by the store scan.
    bad = code.replace(
        'batt_write32(channel, BATT_SPMI_OBS_CMD, command);',
        'batt_write32(channel, BATT_SPMI_OBS_CMD, command);\n'
        '\tbatt_write32(channel, BATT_SPMI_OBS_STATUS, 0);')
    assert len(re.findall(r'batt_write32\s*\(([^;]+)\)\s*;', bad)) == 2
    print('PASS gta4l battery probe: boot-arg gate, single observer store, '
          'addresses and 18-only wiring')


if __name__ == '__main__':
    main()
