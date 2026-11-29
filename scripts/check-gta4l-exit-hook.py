#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Fail unless the final kernel actually calls the wired lsd hooks.

S5z19 defined ``gta4l_note_lsd_exit()`` but never called it, so ``xe=`` was
dead code.  This gate reads the final prelinked kernel, finds each hook and
its caller, and requires a direct ``bl`` to the hook inside the caller.

The site list is explicit so a new hook must be added here (and to the
preflash invocation) rather than silently passing.  It is deliberately
independent of the source tree.
"""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

DEVICE = Path(__file__).resolve().parents[1]
SHARED = DEVICE.parent / 'UniXNU'
KERNEL = (SHARED / 'out/gta4l/ipados-17.7.11-21H461/gta4l/kernel'
          / 'kernel.macho')

# site name -> (hook symbol, [candidate caller symbols], require_all)
# A static helper may be inlined into one of its callers, so dp/mutation accept
# any listed caller; exit and probe require every listed caller to reference
# the hook (probe allows an indirect weak-import reference from the guard).
SITES = {
    'exit': ('_gta4l_note_lsd_exit', ['_proc_prepareexit'], True),
    'dp': ('_gta4l_s5z22_dp_open',
           ['_gta4l_s5z22_dp_record', '_openat_dprotected_internal'], False),
    'mutation': ('_gta4l_s5z22_mutation_return',
                 ['_arm_prepare_syscall_return', '_unix_syscall',
                  '_unix_syscall_return'], False),
    'probe': ('_gta4l_s5z22_probe_line',
              ['_gta4l_deadline_fire', '_native_legacy_backend_guard'], True),
}

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--kernel', type=Path, default=KERNEL)
parser.add_argument('--require', action='append', choices=sorted(SITES),
                    help='site to require; default is exit only')
parser.add_argument('--json', type=Path)
args = parser.parse_args()


def require(value, message):
    if not value:
        raise SystemExit(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tool(name):
    found = shutil.which(name)
    require(found, f'{name} is not installed')
    return found


def disassemble(kernel, symbol):
    result = subprocess.run(
        [tool('llvm-objdump'), '-d', f'--disassemble-symbols={symbol}',
         str(kernel)],
        capture_output=True, text=True)
    require(result.returncode == 0, result.stderr.strip())
    return result.stdout


def main():
    kernel = args.kernel
    require(kernel.is_file(), f'missing kernel: {kernel}')
    nm = subprocess.run([tool('llvm-nm'), '-n', str(kernel)],
                        capture_output=True, text=True)
    require(nm.returncode == 0, nm.stderr.strip())
    symbols = {}
    for line in nm.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[0].startswith('ffff'):
            symbols[parts[-1]] = int(parts[0], 16)

    wanted = list(dict.fromkeys(args.require or ['exit']))
    results = {}
    failures = []
    calls_found = []
    for site in wanted:
        hook_name, callers, require_all = SITES[site]
        hook = symbols.get(hook_name)
        require(hook is not None, f'kernel lacks {hook_name}')
        site_ok = False
        site_calls = []
        missing = []
        for caller_name in callers:
            caller = symbols.get(caller_name)
            if caller is None:
                missing.append(f'kernel lacks {caller_name}')
                continue
            text = disassemble(kernel, caller_name)
            if site == 'probe':
                # The display guard reaches the hook through a weak import,
                # so its call is indirect; any symbol reference counts.
                calls = [line.strip() for line in text.splitlines()
                         if hook_name in line]
            else:
                calls = [line.strip() for line in text.splitlines()
                         if hook_name in line and re.search(r'\bbl\b', line)]
            ok = bool(calls)
            site_ok = site_ok or ok
            site_calls.extend(calls)
            results.setdefault(site, []).append({
                'pass': ok,
                'hook': hook_name,
                'hook_address': hex(hook),
                'caller': caller_name,
                'caller_address': hex(caller),
                'calls': calls[:4],
            })
            if ok:
                print(f'PASS {site}: {caller_name} calls {hook_name}')
            elif require_all:
                print(f'FAIL {site}: {caller_name} has no bl to {hook_name}')
            else:
                print(f'INFO {site}: {caller_name} does not call {hook_name} '
                      '(another candidate is used)')
            if not ok and require_all:
                failures.append(
                    f'{caller_name} has no bl to {hook_name}')
        if require_all and missing:
            failures.extend(missing)
        if not require_all and not site_ok:
            failures.append(
                f'{site}: no candidate caller calls {hook_name}')
        calls_found.extend(site_calls)

    result = {
        'pass': not failures,
        'kernel_sha256': sha(kernel),
        'required': wanted,
        'sites': results,
    }
    if args.json:
        args.json.write_text(json.dumps(result, indent=2) + '\n')
    if failures:
        raise SystemExit('; '.join(failures))


if __name__ == '__main__':
    main()
