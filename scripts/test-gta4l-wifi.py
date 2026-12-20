#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Static and host tests for the gta4l WCN3990 Wi-Fi core (W0).

Compiles package/Gta4lWifiCore.c with scripts/test-gta4l-wifi-core.c under
ASan/UBSan (clang), runs byte-level SMEM/SMP2P/RPM/GLINK/QRTR/QMI/WLFW/SMMU/
SHA-256 and fuzz tests, and checks the firmware pin manifest and W0 audit
document. No kernel, image or device is touched.
"""
import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEADER = ROOT / 'package' / 'Gta4lWifiCore.h'
CORE = ROOT / 'package' / 'Gta4lWifiCore.c'
TEST_C = ROOT / 'scripts' / 'test-gta4l-wifi-core.c'
INVENTORY = ROOT / 'scripts' / 'inventory-gta4l-wifi-firmware.py'
AUDIT = ROOT / 'docs' / 'wifi-w0-audit.md'
PLAN = ROOT / 'docs' / 'wifi-bringup-plan.md'
BOARD = ROOT / 'board.toml'
DEFAULTS = ROOT / 'configs' / 'gta4l_18_bootargs'

PINS = {
    'wlanmdsp.mbn': (
        3834560,
        'aa262bdc483997a0865041e191220e28de770ae07b9af15e491458c8acc8649d'),
    'bdwlan.bin': (
        26328,
        'a18a7fce954ca5b4e7758a4853844d1bdc48e9dbec793c54356e4667c44834e8'),
    'modemuw.jsn': (
        713,
        'e75d94b61df3e86c5b3f7a976d93f726cb85f2b897a8ea80a0924b9bb9c1a3bf'),
}


def run(argv, **kwargs):
    return subprocess.run(argv, text=True, capture_output=True, **kwargs)


def check_static():
    header = HEADER.read_text()
    core = CORE.read_text()
    test_c = TEST_C.read_text()
    for needle in (
            '#define GTA4L_WIFI_WLAN_BASE 0x0c800000u',
            '#define GTA4L_WIFI_SMMU_BASE 0x0c600000u',
            '#define GTA4L_WIFI_SMMU_SID 0x01a0u',
            '#define GTA4L_WIFI_SMEM_BASE 0x46000000u',
            '#define GTA4L_WIFI_SMP2P_ITEM_IN 435u',
            '#define GTA4L_WIFI_GLINK_ITEM_TX 479u',
            '#define GTA4L_WIFI_RPM_SERVICE_REQUEST 0x00716572u',
            '#define GTA4L_WIFI_RPM_RES_MISC_CLK 0x306b6c63u',
            '#define GTA4L_WIFI_WLFW_SERVICE 0x45u',
            '#define GTA4L_WIFI_WLFW_CLIENT_ID 0x4b4e454cu',
            '#define GTA4L_WIFI_WLFW_BDF_DOWNLOAD_REQ 0x0025u',
            '#define GTA4L_WIFI_WLFW_WLAN_CFG_REQ 0x0023u',
            '#define GTA4L_WIFI_SMMU_PTE_AF (1ull << 10)',
            '#define GTA4L_WIFI_SMMU_PTE_ADDR_MASK 0x0000fffffffff000ull'):
        assert needle in header, needle
    for needle in (
            'gta4l_wifi_smem_parse_layout',
            'gta4l_wifi_smem_find_item',
            'gta4l_wifi_smp2p_parse_inbound',
            'gta4l_wifi_rpm_build',
            'gta4l_wifi_glink_build',
            'gta4l_wifi_qrtr_build',
            'gta4l_wifi_qmi_parse',
            'gta4l_wifi_wlfw_wlan_cfg',
            'gta4l_wifi_wlfw_state_init',
            'gta4l_wifi_smmu_map',
            'gta4l_wifi_firmware_verify'):
        assert needle in header and needle in core + header, needle

    # The core stays portable: no IOKit/XNU/Linux headers or allocation.
    assert core.count('#include') == 2, 'core must include only its header and string.h'
    assert '#include "Gta4lWifiCore.h"' in core
    assert '#include <string.h>' in core
    for banned in ('IOKit', 'mach/', 'sys/', 'linux/', 'panic(', 'malloc(',
                   'calloc(', 'realloc(', 'free(', '/dev/pmem'):
        assert banned not in core, banned
    assert '0x003d3000' not in header + core
    assert '0x003d3000' not in test_c
    # SMEM parser rejects other host pairs before reading a partition.
    assert 'GTA4L_WIFI_SMEM_HOST_GLOBAL' in core
    assert 'GTA4L_WIFI_SMEM_HOST_MODEM' in core
    assert 'GTA4L_WIFI_UNSUPPORTED' in core

    # No boot/gate changes in W0; W1 must add its own default-off argument.
    assert 'gta4l-wifi' not in BOARD.read_text()
    assert 'gta4l-wifi' not in DEFAULTS.read_text()
    # Build-arg buffer invariant must remain untouched.
    assert '1024u' in (ROOT / 'package' / 'Gta4lBootArgs.c').read_text()


def check_audit():
    audit = AUDIT.read_text()
    for name, (size, digest) in PINS.items():
        assert f'`{name}`' in audit, name
        assert digest in audit, name
        assert f'{size:,}' in audit or str(size) in audit, name
    rows = re.findall(
        r'^\| `(bdwlan[^`]*)` \| (\d+) \| `([0-9a-f]{64})` \|$',
        audit, flags=re.M)
    assert len(rows) == 37, len(rows)
    assert all(int(size) == 26328 for _, size, _ in rows)
    assert len({digest for _, _, digest in rows}) == 32
    # The plan must carry the corrected XO resource row.
    plan = PLAN.read_text()
    assert 'QCOM_SMD_RPM_CLK_BUF_A` (`RPM_SMD_XO_CLK_SRC`)' not in plan
    assert 'QCOM_SMD_RPM_MISC_CLK' in plan


def check_binary(binary):
    result = run([binary])
    if result.returncode != 0:
        raise SystemExit(result.stdout + result.stderr)
    match = re.search(r'^PASS gta4l wifi core \((\d+) checks\)$',
                      result.stdout, flags=re.M)
    if not match or int(match.group(1)) < 250:
        raise SystemExit('unexpected core test output: ' + result.stdout)
    pins = run([binary, '--pin-hex'])
    if pins.returncode != 0:
        raise SystemExit(pins.stdout + pins.stderr)
    seen = {}
    for line in pins.stdout.splitlines():
        name, size, digest = line.split()
        seen[name.lower()] = (int(size), digest)
    if seen != PINS:
        raise SystemExit(f'pin manifest mismatch: {seen!r}')


def check_inventory(scratch):
    plain = scratch / 'plain'
    plain.mkdir()
    (plain / 'bdwlan.test').write_bytes(b'abc')
    result = run([sys.executable, '-B', str(INVENTORY), str(plain)])
    if result.returncode != 0:
        raise SystemExit(result.stdout + result.stderr)
    expected = ('bdwlan.test\t3\t'
                'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad'
                '\tUNPINNED')
    assert result.stdout.strip() == expected, result.stdout
    bad = scratch / 'bad'
    bad.mkdir()
    (bad / 'bdwlan.bin').write_bytes(b'not pinned')
    result = run([sys.executable, '-B', str(INVENTORY), str(bad)])
    assert result.returncode != 0 and 'MISMATCH' in result.stdout
    result = run([sys.executable, '-B', str(INVENTORY),
                  '--require-known', str(plain)])
    assert result.returncode != 0 and 'missing pinned' in result.stderr


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--require', action='store_true')
    args = parser.parse_args()
    inputs = [HEADER, CORE, TEST_C, INVENTORY, AUDIT, PLAN, BOARD, DEFAULTS]
    for path in inputs:
        if not path.is_file():
            if args.require:
                raise SystemExit(f'missing input: {path}')
            print('SKIP: missing input ' + str(path))
            return
    check_static()
    check_audit()
    with tempfile.TemporaryDirectory(prefix='gta4l-wifi-') as temp:
        scratch = Path(temp)
        binary = scratch / 'test-wifi-core'
        command = ['clang', '-std=c11', '-Wall', '-Wextra', '-Werror',
                   '-pedantic', '-fsanitize=address,undefined',
                   '-fno-omit-frame-pointer', '-I', str(ROOT / 'package'),
                   str(CORE), str(TEST_C), '-o', str(binary)]
        result = run(command)
        if result.returncode != 0:
            raise SystemExit('compile failed:\n' + result.stdout + result.stderr)
        check_binary(binary)
        check_inventory(scratch)
    print('PASS gta4l wifi host core (static, ASan/UBSan wire tests, fuzz, '
          'pins, audit, inventory)')


if __name__ == '__main__':
    main()
