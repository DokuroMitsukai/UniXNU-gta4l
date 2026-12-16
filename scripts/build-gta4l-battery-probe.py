#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Build the board-only gta4l read-only battery/USB-handoff probe archive.

The source is compiled with the exact compile record of bsd_init.o so it uses
the same XNU headers, target and ABI as the kernel that calls it. The archive
contains only the observation probe; no framework or vendor code is linked.
"""
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'build/gta4l-battery-probe'
OUT.mkdir(parents=True, exist_ok=True)

SOURCE = ROOT / 'kits/gta4l/Gta4lBatteryProbe.c'
OBJECT = OUT / 'Gta4lBatteryProbe.o'
ARCHIVE = OUT / 'libGta4lBatteryProbe.a'
SYMBOL = 'gta4l_battery_probe_start'
RECORD = (ROOT / 'build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837'
          / 'bsd/DEVELOPMENT/bsd_init.o.json')

if not SOURCE.is_file():
    raise SystemExit(f'missing source: {SOURCE}')

if not RECORD.is_file():
    stub = OUT / 'FirstPassStub.c'
    stub.write_text('// Bootstrap only: the next kernel build links the real probe.\n'
                    f'void {SYMBOL}(void);\n'
                    f'void {SYMBOL}(void)\n{{\n}}\n')
    subprocess.run(['xcrun', '--sdk', 'iphoneos', 'clang', '-arch', 'arm64',
                    '-mkernel', '-miphoneos-version-min=18.0', '-Os', '-c',
                    str(stub), '-o', str(OUT / 'FirstPassStub.o')], check=True)
    ARCHIVE.unlink(missing_ok=True)
    subprocess.run(['xcrun', 'ar', 'rcs', str(ARCHIVE),
                    str(OUT / 'FirstPassStub.o')], check=True)
    report = {
        'mode': 'bootstrap no-op; rerun the kernel build to link the real probe',
        'archive_sha256': hashlib.sha256(ARCHIVE.read_bytes()).hexdigest(),
        'runtime_qualified': False,
    }
    (OUT / 'build-report.json').write_text(json.dumps(report, indent=2) + '\n')
    print('gta4l battery probe: no compile record yet; linked a no-op bootstrap archive')
    raise SystemExit(0)

record = json.loads(RECORD.read_text().strip().rstrip(','))
arguments = list(record['arguments'])
try:
    arguments[arguments.index(record['file'])] = str(SOURCE)
except ValueError:
    raise SystemExit('compile record has no source path')
try:
    arguments[arguments.index('-o') + 1] = str(OBJECT)
except (ValueError, IndexError):
    raise SystemExit('compile record has no output path')
arguments += ['-Wall', '-Wextra', '-Wno-missing-include-dirs',
              '-Wno-cast-qual', '-Wno-unsafe-buffer-usage',
              '-Wno-shadow-header', '-Werror']
subprocess.run(arguments, cwd=record['directory'], check=True)
ARCHIVE.unlink(missing_ok=True)
subprocess.run(['ar', 'rcs', str(ARCHIVE), str(OBJECT)], check=True)
report = {
    'source': SOURCE.name,
    'source_sha256': hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
    'object_sha256': hashlib.sha256(OBJECT.read_bytes()).hexdigest(),
    'archive_sha256': hashlib.sha256(ARCHIVE.read_bytes()).hexdigest(),
    'compile_record': str(RECORD),
    'mode': ('opt-in read-only PMI632/GCC/USB/SMMU probe; one SPMI observer '
             'command write per PMIC read, no PMIC/GCC/PHY/DWC3/SMMU writes'),
    'runtime_qualified': False,
}
(OUT / 'build-report.json').write_text(json.dumps(report, indent=2) + '\n')
print(f'built {ARCHIVE} sha256 {report["archive_sha256"]}')
