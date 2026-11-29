#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Compile-check every patched kernel file and board probe for format errors.

G1/G2 of the S5z2 gate set.  For each source touched by ``patches/xnu/series``
the recorded XNU compile command is replayed with ``-fsyntax-only`` and
``-Werror=format``; no object is written.  The S5z summary bug (``m1=%s``
reading ``alive_media``) is rejected here before any kernel is built.

Use ``--expect-fail`` to prove the gate is not vacuous: it returns success
only when at least one format error is reported.  Point ``--source
kern_exec.c=<path>`` at the saved S5z source for the negative control.
"""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

DEVICE = Path(__file__).resolve().parents[1]
IN_TREE = (DEVICE / 'kits/XnuPrelink/native_prelink.py').is_file()
if IN_TREE:
    ROOT = DEVICE.parent / 'kernel'
    BUILD = ROOT / 'build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837'
else:
    ROOT = (DEVICE.parent / 'UniXNU/out/gta4l/ipados-17.7.11-21H461'
            '/gta4l/tree')
    BUILD = ROOT / 'build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837'

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--source', action='append', default=[],
                    metavar='NAME=PATH',
                    help='compile an alternate source for a patched file')
parser.add_argument('--expect-fail', action='store_true',
                    help='succeed only if at least one format error appears')
parser.add_argument('--json', type=Path,
                    help='write a machine-readable result here')
args = parser.parse_args()

overrides = {}
for item in args.source:
    name, sep, path = item.partition('=')
    if not sep:
        raise SystemExit(f'bad --source: {item}')
    overrides[name] = Path(path)

SERIES = DEVICE / 'patches/xnu/series'
if not SERIES.is_file():
    raise SystemExit(f'missing patch series: {SERIES}')

patched = []
for line in SERIES.read_text().splitlines():
    line = line.strip()
    if not line or line.startswith('#') or not line.endswith('.patch'):
        continue
    patch = DEVICE / 'patches/xnu' / line
    if not patch.is_file():
        raise SystemExit(f'missing patch: {patch}')
    for entry in patch.read_text().splitlines():
        if entry.startswith('+++ b/'):
            path = entry[6:].split('\t')[0]
            if path.endswith(('.c', '.cpp', '.h')):
                patched.append(path)

FORMAT_ERROR = re.compile(r'error: format specifies type|format .*expects argument')
results = []
failures = 0
for target in sorted(set(patched)):
    stem = Path(target).stem
    candidates = [p for p in BUILD.rglob(f'{stem}.o.json')
                  if json.loads(p.read_text().strip().rstrip(','))
                  .get('file', '').endswith(target)]
    if not candidates:
        if stem in {'kern_exec', 'kern_exit', 'bsd_init', 'ubc_subr',
                    'vm_unix', 'thread', 'kern_event', 'sleh',
                    'vm_shared_region'}:
            raise SystemExit(f'no compile record for critical file: {target}')
        print(f'skip {target}: no compile record')
        continue
    record_path = candidates[0]
    record = json.loads(record_path.read_text().strip().rstrip(','))
    arguments = list(record['arguments'])
    source = overrides.get(Path(target).name, Path(record['file']))
    try:
        arguments[arguments.index(record['file'])] = str(source)
    except ValueError:
        raise SystemExit(f'{record_path}: no source path')
    try:
        index = arguments.index('-o')
    except ValueError:
        raise SystemExit(f'{record_path}: no output path')
    del arguments[index:index + 2]
    arguments = [item for item in arguments if item != '-c']
    arguments += ['-I', str(Path(record['file']).parent),
                  '-fsyntax-only', '-Wno-everything', '-Wformat',
                  '-Wformat-extra-args', '-Wformat-insufficient-args',
                  '-Werror=format']
    result = subprocess.run(arguments, cwd=record['directory'],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True)
    errors = [line for line in result.stdout.splitlines()
              if FORMAT_ERROR.search(line)]
    all_errors = [line for line in result.stdout.splitlines()
                  if 'error:' in line]
    entry = {'path': target, 'source': str(source),
             'returncode': result.returncode, 'format_errors': errors}
    results.append(entry)
    if result.returncode != 0:
        failures += 1
        print(f'FAIL {target}')
        for line in (all_errors or result.stdout.splitlines())[:8]:
            print('  ' + line)

# G2: the board probes' variadic helpers must carry the printf attribute,
# otherwise the compiler cannot check any of their call sites.
probes = (DEVICE / 'package/Gta4lLegacyDisplayProbe.cpp',
          DEVICE / 'package/Gta4lKeyStoreProbe.cpp')
attributes = []
for probe in probes:
    if not probe.is_file():
        raise SystemExit(f'missing probe: {probe}')
    text = probe.read_text()
    name = 'diagAppendf' if 'LegacyDisplay' in probe.name else 'aks_appendf'
    present = bool(re.search(
        rf'{name}\s*\([^)]*\)\s*__attribute__\s*\(\(\s*format\s*'
        rf'\(\s*printf\s*,\s*4\s*,\s*5\s*\)\s*\)\)', text, re.S))
    attributes.append({'probe': probe.name, 'helper': name,
                       'attribute': present})
    if not present:
        failures += 1
        print(f'FAIL {probe.name}: {name} lacks format(printf) attribute')

if args.expect_fail:
    if not results:
        raise SystemExit('no patched files checked')
    if not any(entry['format_errors'] for entry in results):
        raise SystemExit('gate did not report a format error on the '
                         'supplied source')
    print(f'PASS: gate rejects {sum(1 for e in results if e["format_errors"])} '
          f'of {len(results)} files with a format error')
else:
    if failures:
        raise SystemExit(f'{failures} format gate failures')
    print(f'PASS: {len(results)} patched kernel files compile with '
          '-Werror=format; both probe helpers carry format(printf)')

if args.json:
    args.json.parent.mkdir(parents=True, exist_ok=True)
    args.json.write_text(json.dumps({'results': results,
                                     'probe_attributes': attributes},
                                    indent=2) + '\n')
sys.exit(0)
