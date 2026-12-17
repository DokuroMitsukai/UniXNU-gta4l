#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Static and host tests for the gta4l read-only battery service.

The reader samples PMI632 QGauge/SMB5 through the SPMI observer and only
writes the observer command word. The pure-C model is compiled on the host
with real raw conversions, the OCV table, coulomb counting, charger stages,
the full latch and unplug behavior. No kernel, image or device is touched.
"""
import argparse
import re
import shutil
import subprocess
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BOARD = ROOT / 'board.toml'
DEFAULTS = ROOT / 'configs' / 'gta4l_18_bootargs'
DEFCONFIG = ROOT / 'configs' / 'gta4l_18_defconfig'
HEADER = ROOT / 'package' / 'Gta4lBattery.h'
CORE = ROOT / 'package' / 'Gta4lBatteryCore.c'
MAIN = ROOT / 'package' / 'Gta4lBattery.c'
SERVICE = ROOT / 'package' / 'Gta4lBatteryService.cpp'
BUILD = ROOT / 'scripts' / 'build-gta4l-battery.py'
TEST_C = ROOT / 'scripts' / 'test-gta4l-battery-core.c'
PATCH = ROOT / 'patches' / 'xnu' / 'gta4l-battery.patch'
SERIES = [ROOT / 'patches' / 'xnu' / 'series-18',
          ROOT / 'patches' / 'xnu' / 'series-18-core']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--require', action='store_true')
    args = parser.parse_args()
    paths = [BOARD, DEFAULTS, DEFCONFIG, HEADER, CORE, MAIN, SERVICE,
             BUILD, TEST_C, PATCH, *SERIES]
    for path in paths:
        if not path.is_file():
            if args.require:
                raise SystemExit(f'missing input: {path}')
            print('SKIP: missing input ' + str(path))
            return
    header = HEADER.read_text()
    core = CORE.read_text()
    main_c = MAIN.read_text()
    service = SERVICE.read_text()
    assert '#define GTA4L_BATTERY_ARG "gta4l-battery"' in header
    assert 'struct gta4l_battery_sample' in header
    assert 'void gta4l_battery_report(' in header

    for needle in ('194637', '152588', '305176', '7040', '4377700',
                   '3866700', '3000000', '0x8000'):
        assert needle in core, needle
    assert 'Gta4lBattery.h' in core and 'IOKit' not in core
    assert 'panic(' not in core
    assert '#include <sys/types.h>' in main_c
    assert 'clock_get_uptime' in main_c
    stores = re.findall(r'batt_write32\s*\(([^;]+)\)\s*;', main_c)
    assert len(stores) == 3, f'expected observer + B3a write stores, found {len(stores)}'
    assert 'BATT_SPMI_OBS_CMD' in stores[0] and 'channel' in stores[0]
    assert 'BATT_SPMI_WDATA0' in stores[1]
    assert 'BATT_SPMI_OBS_CMD' in stores[2]
    assert not re.search(r'\*\(volatile[^)]*\)\s*=', main_c), 'raw MMIO store'
    assert not re.search(r'batt_write[lq]\s*\(', main_c), 'arbitrary write'
    for needle in ('BATT_SPMI_CHNLS_BASE 0x01e00000u',
                   'BATT_SPMI_CHNLS_SIZE 0x1000u',
                   'BATT_SPMI_CHNLS_STRIDE 0x10000u',
                   'BATT_MISC_WDOG_PET 0x43u',
                   'BATT_SMB5_CHG_ENABLE_CMD 0x42u',
                   'batt_ee0_apid(0x210u)', 'batt_ee0_apid(0x216u)',
                   'owner == 0u', 'BATT_SPMI_STATUS_ERRORS',
                   'persist != 0 && persist != 1',
                   'GTA4L_BATTERY_PERSIST_ARG', 'batt_persist_disabled'):
        assert needle in main_c, needle
    assert 'channel == batt_spmi_ctx.ch216 && offset == BATT_MISC_WDOG_PET' in main_c
    assert 'channel == batt_spmi_ctx.ch210 &&' in main_c
    assert 'batt_spmi_write8(batt_spmi_ctx.ch216,\n\t\t    BATT_MISC_WDOG_PET, 1u)' in main_c
    assert 'batt_spmi_write8(batt_spmi_ctx.ch210,\n\t\t    BATT_SMB5_CHG_ENABLE_CMD, 0u)' in main_c
    assert 'batt_spmi_write8(batt_spmi_ctx.ch210,\n\t\t\t    BATT_SMB5_CHG_ENABLE_CMD, 1u)' in main_c
    assert 'panic(' not in main_c
    assert 'setNumber(fFullyCharged' not in service, 'FullyCharged must be a boolean'
    assert 'setFlag(fFullyCharged' in service
    assert 'BATT_RESISTANCE_UOHM 350000' in core and 'GTA4L_BATTERY_POLL_MS 3000u' in header
    assert 'gta4l_battery_persist_step' in core and 'GTA4L_BATTERY_PERSIST_MAX 1' in header
    for needle in ('BATT_SPMI_CNFG_BASE 0x01c0a000u',
                   'BATT_SPMI_CNFG_SIZE 0x1000u', 'BATT_SPMI_OWNERSHIP 0x0700u',
                   'batt_log_ownership(0x210u)', 'batt_log_ownership(0x213u)',
                   'batt_log_ownership(0x216u)', 'batt_log_u8()'):
        assert needle in main_c, needle
    assert 'batt_write32(batt_spmi_ctx.cnfg' not in main_c
    for needle in ('kprintf("GTA4L-BATT u8 wd=%02x/%02x',
                   'batt_spmi_read8(0x15u, 0x44u)',
                   'batt_spmi_read8(0x15u, 0x0bu)',
                   'IOSleep(100);', 'batt_pet_logged'):
        assert needle in main_c, needle
    assert 'IODelay(100000)' not in main_c
    assert 'gta4l_battery_persist_step' in main_c and 'batt_persist_apply' in main_c
    assert 'GTA4L_BATTERY_PERSIST_ARG' in header
    assert 'gta4l_battery_start' in main_c and 'gta4l_battery_report' in main_c
    assert 'gta4l_battery_step' in main_c
    assert 'CW2017' not in core + main_c + service
    assert 'BATT_SE2' not in core + main_c + service
    assert 'class Gta4lBattery : public IOPMPowerSource' in service
    assert 'OSDefineMetaClassAndStructors(Gta4lBattery, IOPMPowerSource)' in service
    for needle in ('setExternalConnected', 'setExternalChargeCapable',
                   'setBatteryInstalled', 'setIsCharging',
                   'setCurrentCapacity', 'setMaxCapacity', 'setVoltage',
                   'setAmperage', 'setTimeRemaining', 'DesignCapacity',
                   'FullyCharged', 'registerService', 'updateStatus',
                   'gta4l_battery_report', 'AppleRawExternalConnected',
                   'AppleRawCurrentCapacity', 'AppleRawMaxCapacity',
                   'NominalChargeCapacity', 'setFlag(fRawExternal'):
        assert needle in service, needle
    assert not re.search(r'\*\(volatile|ml_io_map|SPMI', service)

    board = tomllib.loads(BOARD.read_text())
    archives18 = board['os_overrides']['ipados-18.7.12-22H390']['kernel']['archives']
    assert 'build-gta4l-battery.py' in archives18
    assert 'build-gta4l-battery.py' not in board['kernel']['archives']
    defconfig = DEFCONFIG.read_text()
    assert 'build/gta4l-battery/libGta4lBattery.a' in defconfig
    assert 'libGta4lBattery.a' not in (ROOT / 'configs' / 'gta4l_defconfig').read_text()
    defaults = [line.split('#', 1)[0].strip()
                for line in DEFAULTS.read_text().splitlines()]
    assert 'gta4l-chg-persist=1' in defaults
    assert 'gta4l-battery=0' not in defaults
    for series in SERIES:
        assert 'gta4l-battery.patch' in series.read_text(), series.name
    patch = PATCH.read_text()
    assert 'gta4l_battery_start();' in patch
    assert 'gta4l-battery.patch' not in (ROOT / 'patches/xnu/series').read_text()
    assert not (ROOT / 'package' / 'Gta4lBatteryProbe.c').exists()

    compiler = shutil.which('cc') or shutil.which('gcc') or shutil.which('clang')
    assert compiler, 'host C compiler required for the battery core test'
    with tempfile.TemporaryDirectory(prefix='gta4l-battery-') as tmp:
        exe = Path(tmp) / 'test-gta4l-battery-core'
        subprocess.run([compiler, '-std=c11', '-Wall', '-Wextra', '-Werror',
                        '-I', str(ROOT / 'package'), str(TEST_C), str(CORE),
                        '-o', str(exe)], check=True)
        result = subprocess.run([str(exe)], check=True, text=True,
                                stdout=subprocess.PIPE)
        assert result.stdout.startswith('PASS gta4l battery core')
    print('PASS gta4l battery service: read-only SPMI, QGauge model, '
          'IOPMPowerSource publication, defaults and 18-only wiring')


if __name__ == '__main__':
    main()
