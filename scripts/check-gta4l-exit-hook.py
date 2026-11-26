#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Fail unless the final kernel actually calls the wired lsd exit hook.

S5z19 defined ``gta4l_note_lsd_exit()`` but never called it, so ``xe=`` was
dead code.  This gate reads the final prelinked kernel, finds the hook and
``proc_prepareexit``, and requires a direct ``bl`` to the hook inside
``proc_prepareexit``.  It is deliberately independent of the source tree.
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

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--kernel', type=Path, default=KERNEL)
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
    hook = symbols.get('_gta4l_note_lsd_exit')
    caller = symbols.get('_proc_prepareexit')
    require(hook is not None, 'kernel lacks _gta4l_note_lsd_exit')
    require(caller is not None, 'kernel lacks _proc_prepareexit')

    disassembly = subprocess.run(
        [tool('llvm-objdump'), '-d',
         '--disassemble-symbols=_proc_prepareexit', str(kernel)],
        capture_output=True, text=True)
    require(disassembly.returncode == 0, disassembly.stderr.strip())
    calls = [line.strip() for line in disassembly.stdout.splitlines()
             if '_gta4l_note_lsd_exit' in line and
             re.search(r'\bbl\b', line)]

    result = {
        'pass': bool(calls),
        'kernel_sha256': sha(kernel),
        'hook_address': hex(hook),
        'caller_address': hex(caller),
        'calls': calls[:4],
    }
    if args.json:
        args.json.write_text(json.dumps(result, indent=2) + '\n')
    print(('PASS' if calls else 'FAIL') +
          ' exit hook is called from proc_prepareexit')
    if not calls:
        raise SystemExit('proc_prepareexit has no bl to _gta4l_note_lsd_exit')


if __name__ == '__main__':
    main()
