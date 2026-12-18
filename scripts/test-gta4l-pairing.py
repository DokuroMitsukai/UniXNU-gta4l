#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Static checks for the gta4l U4 native Apple USB pairing prerequisites.

Covers the ADT identity a Mac looks up in MobileDevice's device map (chip-id
from [payload.adt], board-id and security-domain from /chosen), the lock state
default (aks-sls=3), the one-fsid statfs patch and the 18 prelink roots for
IOUSBDeviceFamily and AppleUSBDeviceMux. No kernel or device is touched.
"""
import argparse
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BOARD = ROOT / 'board.toml'
DEFAULTS = ROOT / 'configs' / 'gta4l_18_bootargs'
PATCH = ROOT / 'patches' / 'xnu' / 'gta4l-union-statfs-fsid.patch'
SERIES = [ROOT / 'patches' / 'xnu' / 'series-18',
          ROOT / 'patches' / 'xnu' / 'series-18-core']
PROFILE = ROOT.parent / 'UniXNU' / 'profiles' / 'os' / 'ipados-18.7.12-22H390' / 'profile.toml'
OS18 = 'ipados-18.7.12-22H390'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--require', action='store_true')
    args = parser.parse_args()
    for path in (BOARD, DEFAULTS, PATCH, *SERIES):
        if not path.is_file():
            if args.require:
                raise SystemExit(f'missing input: {path}')
            print('SKIP: missing input ' + str(path))
            return
    board = tomllib.loads(BOARD.read_text())
    adt = board['payload']['adt']
    o18 = board['os_overrides'][OS18]
    assert int(adt['chip_id'], 16) == 0x8011, adt['chip_id']
    assert int(o18['payload']['adt']['chip_id'], 16) == 0x8010, o18['payload']['adt']['chip_id']
    chosen = board['adt']['chosen']['u32']
    assert chosen['board-id'] == 12 and chosen['security-domain'] == 1, chosen
    o18chosen = o18['adt']['chosen']['u32']
    assert o18chosen['board-id'] == 28 and o18chosen['security-domain'] == 1, o18chosen
    defaults = [line.split('#', 1)[0].strip() for line in DEFAULTS.read_text().splitlines()]
    assert 'aks-sls=3' in defaults and any(x.startswith('aks-sls=') for x in defaults)
    roots = o18['kernel']['prelink']['roots']
    assert 'com.apple.iokit.IOUSBDeviceFamily' in roots
    assert 'com.apple.driver.AppleUSBDeviceMux' in roots
    if PROFILE.is_file():
        prof = tomllib.loads(PROFILE.read_text())
        expected = prof['kernel']['prelink']['roots']
        assert roots[:len(expected)] == expected, '18 prelink roots must keep the profile roots'
        assert roots[len(expected):] == ['com.apple.iokit.IOUSBDeviceFamily',
                                         'com.apple.driver.AppleUSBDeviceMux']
    patch = PATCH.read_text()
    assert 'sfs->f_fsid = mp->mnt_vnodecovered->v_mount->mnt_vfsstat.f_fsid;' in patch
    assert 'MNT_UNION' in patch and 'MNT_ROOTFS' in patch
    for series in SERIES:
        lines = series.read_text().splitlines()
        assert 'device:patches/xnu/gta4l-union-statfs-fsid.patch' in lines, series.name
        assert lines[-1].endswith('gta4l-usb.patch'), f'{series.name}: USB patch must be last'
        assert lines.index('device:patches/xnu/gta4l-union-statfs-fsid.patch') < lines.index(
            'device:patches/xnu/gta4l-reset.patch'), series.name
    print('PASS gta4l U4 pairing: chip-id 0x8010/0x8011, board-id/security-domain, '
          'aks-sls=3, union statfs fsid, USB device prelink roots')


if __name__ == '__main__':
    main()
