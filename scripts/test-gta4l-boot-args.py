#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Check the gta4l 18.7.12 built-in boot-argument defaults.

The 18.7.12 command line is capped at 1,000 bytes by DarwinBoot/XNU's
1,024-byte CommandLine ABI. Board-stable arguments live in
configs/gta4l_18_bootargs and are compiled into the kernel; the XNU patch
makes PE_parse_boot_argn fall back to them only when a key is absent from
the command line. This gate pins:

  - the defaults file (valid names, unique keys, no dash flags, no
    gta4l-log/gta4l-data-persist, gta4l-cpufreq=1 present);
  - the short 18 command line and its disjointness from the defaults;
  - the effective argument set and command-line precedence semantics;
  - the archive, defconfig force-load, patch series entries and XNU patch.

No kernel, image or device is touched.
"""
import argparse
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BOARD = ROOT / 'board.toml'
DEFAULTS = ROOT / 'configs' / 'gta4l_18_bootargs'
DEFCONFIG = ROOT / 'configs' / 'gta4l_18_defconfig'
PATCH = ROOT / 'patches' / 'xnu' / 'gta4l-builtin-bootargs.patch'
SERIES = [ROOT / 'patches' / 'xnu' / 'series-18',
          ROOT / 'patches' / 'xnu' / 'series-18-core']
SOURCE = ROOT / 'package' / 'Gta4lBootArgs.c'
BUILD = ROOT / 'scripts' / 'build-gta4l-boot-args.py'

DEAD = {'fb-base', 'fb-width', 'fb-height', 'fb-stride', 'panel-rot'}
REQUIRED = {
    'gta4l-cpufreq': '1', 'gta4l-touch': '1', 'gta4l-touch-hid': '1',
    'sheng-touch-hid': '1', 'dk': '0',
    'gta4l-backlight': '1', 'gta4l-panel-power': '1',
    'gta4l-legacy-display': '1', 'gta4l-boot-logo': '1',
    'gta4l-buttons-hid': '1', 'gta4l-emmc-block': '3',
    'gta4l-emmc-ddr52': '2', 'sheng-pmgr': '2', 'aks': '1',
    'offline-key-events': '1', 'aks-sls': '3', 'staged-apps': '1', 'sheng-vsync': '60',
    'armcpu-timer-intid': '19', 'armcpu-spi-ipi-base': '536',
    'sheng-smp': '1', 'cpus': '8', 'gta4l-data-persist': '3',
}


def defaults_list():
    args = []
    for number, line in enumerate(DEFAULTS.read_text().splitlines(), 1):
        text = line.split('#', 1)[0].strip()
        if not text:
            continue
        if not re.fullmatch(r'[A-Za-z0-9_.\-]+(=[A-Za-z0-9_.,/\-:=]+)?', text):
            raise ValueError(f'{DEFAULTS}:{number}: bad argument {text}')
        if text.startswith('-'):
            raise ValueError(f'{DEFAULTS}:{number}: dash flag {text}')
        if '=' not in text:
            raise ValueError(f'{DEFAULTS}:{number}: needs key=value {text}')
        args.append(text)
    return args


def lookup(pairs, key):
    """XNU boot-arg lookup: exact key name, first list wins."""
    for pair in pairs:
        name, _, value = pair.partition('=')
        if name == key:
            return value if '=' in pair else '1'
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--require', action='store_true')
    args = parser.parse_args()
    paths = [BOARD, DEFAULTS, DEFCONFIG, PATCH, SOURCE, BUILD, *SERIES]
    for path in paths:
        if not path.is_file():
            if args.require:
                raise SystemExit(f'missing input: {path}')
            print('SKIP: missing input ' + str(path))
            return
    bad = []
    board = tomllib.loads(BOARD.read_text())
    cmdline = board['os_overrides']['ipados-18.7.12-22H390']['payload']['kernel_args']
    defaults = defaults_list()
    keys = [arg.partition('=')[0] for arg in defaults]
    if len(set(keys)) != len(keys):
        bad.append('duplicate default keys')
    cmd_keys = [arg.partition('=')[0] for arg in cmdline]
    if len(set(cmd_keys)) != len(cmd_keys):
        bad.append('duplicate command-line keys')
    overlap = set(keys) & set(cmd_keys)
    if overlap:
        bad.append('default duplicates command line: ' + ', '.join(sorted(overlap)))
    if set(cmd_keys) & DEAD or set(keys) & DEAD:
        bad.append('dead framebuffer argument still present')
    if any(key in ('gta4l-log', 'gta4l-data-persist', 'gta4l-boot-logo')
           for key in keys):
        bad.append('gta4l-log/gta4l-data-persist/gta4l-boot-logo must stay on the command line')
    if cmd_keys != ['serial', 'gta4l-boot-logo', 'cpus', 'gta4l-data-persist',
                    'debug', 'keepsym', '-no_corpses']:
        bad.append('unexpected 18 command line: ' + ' '.join(cmdline))
    if lookup(defaults, 'gta4l-cpufreq') != '1':
        bad.append('gta4l-cpufreq=1 missing from defaults')
    effective = cmdline + defaults
    for key, value in REQUIRED.items():
        if lookup(effective, key) != value:
            bad.append(f'effective {key}={value} missing')
    # Precedence: command-line value wins over the default; =0 opts out.
    override = ['gta4l-touch-hid=0'] + defaults
    if lookup(override, 'gta4l-touch-hid') != '0':
        bad.append('command line does not override default')
    if lookup(override, 'gta4l-touch') != '1':
        bad.append('unrelated default changed by override')
    # Exact key names: touch does not match touch-hid and vice versa.
    if lookup(['gta4l-touch=0'], 'gta4l-touch-hid') is not None:
        bad.append('prefix collision')
    if lookup(defaults, 'disable-jobs') != (
            'com.apple.locationd,com.apple.identityservicesd,'
            'com.apple.fairplayd.A2'):
        bad.append('comma value not preserved')
    if len(' '.join(effective)) > 1000:
        bad.append('effective arguments exceed 1000 bytes')
    # A diagnostic payload prepends its own switches to the explicit command
    # line. The kernel appends defaults into the 1024-byte GTA4L_BOOT_LINE_LENGTH
    # buffer (the XNU CommandLine hard limit). Keep the full diagnostic
    # effective line below it so trailing defaults are never truncated.
    diagnostics = ['gta4l-log=1', 'gta4l-usb=31', 'gta4l-r1=1',
                   'gta4l-usb-return=600', 'gta4l-usb-stack=1',
                   'gta4l-usb-delay=150']
    payload_cmd = [a for a in diagnostics
                   if a.partition('=')[0] not in set(cmd_keys)] + cmdline
    payload_keys = {a.partition('=')[0] for a in payload_cmd}
    payload_effective = payload_cmd + [
        d for d in defaults if d.partition('=')[0] not in payload_keys]
    source_text = SOURCE.read_text()
    touch_c = (ROOT / 'package' / 'Gta4lHimaxTouch.c').read_text()
    if 'static uint32_t gta4l_touch_mode = 3u;' not in touch_c:
        bad.append('Himax touch code default is no longer SPI mode 3')
    if (lookup(defaults, 'gta4l-legacy-display') != '1' or
            lookup(defaults, 'offline-mobile-graphics-load') != '1'):
        bad.append('legacy display probe path lost gta4l-legacy-display/mobile-graphics-load')
    if lookup(defaults, 'offline-legacy-register') is not None:
        bad.append('offline-legacy-register is redundant with gta4l-legacy-display')
    if lookup(defaults, 'gta4l-touch-spimode') is not None:
        bad.append('gta4l-touch-spimode=3 is redundant with the Himax code default')
    match = re.search(r'#define\s+GTA4L_BOOT_LINE_LENGTH\s+(\d+)u?', source_text)
    if not match:
        bad.append('Gta4lBootArgs.c lacks GTA4L_BOOT_LINE_LENGTH')
    else:
        line_limit = int(match.group(1))
        if len(' '.join(payload_effective)) >= line_limit:
            bad.append(
                f'diagnostic effective arguments {len(" ".join(payload_effective))} B '
                f'exceed GTA4L_BOOT_LINE_LENGTH {line_limit}')
    for key, value in (('gta4l-boot-logo', '1'), ('gta4l-buttons-hid', '1'),
                       ('gta4l-chg-persist', '1')):
        if lookup(payload_effective, key) != value:
            bad.append(f'diagnostic effective {key}={value} missing')
    cmd17 = board['payload']['kernel_args']
    if len(' '.join(cmd17)) > 1000:
        bad.append('17 command line exceeds 1000 bytes')
    diagnostic17 = ' '.join(cmd17 + ['gta4l-log=1'])
    if len(diagnostic17) >= 1024:
        bad.append(f'17 diagnostic arguments {len(diagnostic17)} B exceed 1024')
    keys17 = [arg.partition('=')[0] for arg in cmd17]
    if len(set(keys17)) != len(keys17):
        bad.append('duplicate 17 command-line keys')
    if any(key in DEAD for key in keys17):
        bad.append('17 command line still has a dead framebuffer argument')
    for key, value in {
        'gta4l-cpufreq': '1', 'aks-sls': '3', 'cpus': '8',
        'gta4l-data-persist': '3', 'gta4l-usb': '31',
        'gta4l-usb-stack': '1', 'gta4l-usb-delay': '150',
        'gta4l-usb-return': '600', 'gta4l-r1': '1',
        'gta4l-chg-persist': '1',
        'gta4l-touch': '1', 'gta4l-touch-hid': '1', 'dk': '0',
        'offline-legacy-gop': '1', 'sheng-vsync': '60',
    }.items():
        if lookup(cmd17, key) != value:
            bad.append(f'17 {key}={value} missing')
    if lookup(cmd17, 'disable-jobs') != (
            'com.apple.locationd,com.apple.identityservicesd,'
            'com.apple.fairplayd.A2'):
        bad.append('17 disable-jobs missing or changed')
    archives = board['os_overrides']['ipados-18.7.12-22H390']['kernel']['archives']
    if 'build-gta4l-boot-args.py' not in archives:
        bad.append('archive missing from 18 archives')
    if 'build-gta4l-boot-args.py' in board['kernel']['archives']:
        bad.append('archive must not enter the 17 kernel')
    if 'libGta4lBootArgs.a' not in DEFCONFIG.read_text():
        bad.append('force-load missing from gta4l_18_defconfig')
    if 'libGta4lBootArgs.a' in (ROOT / 'configs' / 'gta4l_defconfig').read_text():
        bad.append('force-load must not enter the 17 defconfig')
    for series in SERIES:
        if 'gta4l-builtin-bootargs.patch' not in series.read_text():
            bad.append(f'{series.name} lacks the patch')
    patch = PATCH.read_text()
    for needle in ('gta4l_boot_args_effective', 'pexpert/arm/pe_bootargs.c',
                   'gta4l_boot_args_log', 'bsd/kern/bsd_init.c'):
        if needle not in patch:
            bad.append(f'patch lacks {needle}')
    source = SOURCE.read_text()
    if 'gta4l_boot_args_effective' not in source:
        bad.append('source lacks gta4l_boot_args_effective')
    if 'gta4l_boot_args_has_key' not in source:
        bad.append('source lacks command-line key filter')
    if 'PE_parse_boot_argn_internal' in patch:
        bad.append('patch must not duplicate the parser fallback')
    if bad:
        raise SystemExit('boot-args gate failed: ' + '; '.join(bad))
    print(f'PASS gta4l 18/17 boot args: 18 cmdline {len(cmdline)} args '
          f'{len(" ".join(cmdline))} B, defaults {len(defaults)} args '
          f'{len(" ".join(defaults))} B; 17 cmdline {len(cmd17)} args '
          f'{len(" ".join(cmd17))} B, diagnostic {len(diagnostic17)} B')


if __name__ == '__main__':
    main()
