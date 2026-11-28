#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Check the S5z34 instruction-template and ADT-button wiring.

The Mach-O ARM64 integrated assembler treats a semicolon inside an asm
template as the start of a comment, so `"dsb ishst; msr icc_sgi1r_el1, %0;
isb"` emitted only the `dsb`. S5z34 replaces every such template with real
newlines and adds the per-core PMU clock line. This gate pins:

  - no `__asm__` template in ArmCpu.cpp contains a semicolon;
  - the SGI send, the counter read and the timer-ctl read are present as
    separate instructions;
  - the per-core clock probe exists and its result is printed;
  - the kernel prints the second diagnostic line;
  - the ADT buttons node declares hold/voldown/volup without a menu button
    and sets home-button-type = 2.

Every pinned needle is removed once as a control and must be reported.
No kernel, image or device is touched.
"""
import argparse
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TREE = (ROOT.parent / 'UniXNU/out/gta4l/ipados-17.7.11-21H461'
        '/gta4l/tree/.cache/xnu-work')
ARMCPU = ROOT.parent / 'UniXNU/drivers/ArmCpu/ArmCpu.cpp'
PATCH = ROOT / 'patches/xnu/gta4l-s5z34-clock-probe.patch'
S5Z26 = ROOT / 'patches/xnu/gta4l-s5z26-diagnostics.patch'

NEEDLES = [
    ('cpu-sgi-send', 'cpu', 'dsb ishst\\n\\tmsr icc_sgi1r_el1, %0\\n\\tisb'),
    ('cpu-counter-read', 'cpu', 'isb\\n\\tmrs %0, cntvct_el0'),
    ('kernel-timer-ctl', 'exec', 'isb\\n\\tmrs %0, cntv_ctl_el0'),
    ('cpu-eoi-barrier', 'cpu', 'msr icc_eoir1_el1, %0\\n\\tisb'),
    ('cpu-igrpen-barrier', 'cpu', 'msr icc_igrpen1_el1, %0\\n\\tdsb sy\\n\\tisb'),
    ('cpu-clock-probe', 'cpu', 'static void measureCoreClock (uint32_t core)'),
    ('cpu-clock-call', 'cpu', 'if (clockProbe != 0) { gClockProbe = true; measureCoreClock (logicalId); }'),
    ('cpu-clock-arg', 'cpu', 'PE_parse_boot_argn ("armcpu-clock-probe"'),
    ('cpu-pmccntr', 'cpu', 'mrs %0, pmccntr_el0'),
    ('cpu-pmcnten', 'cpu', 'msr pmcntenset_el0, %0\\n\\tisb'),
    ('cpu-clock-global', 'cpu', 'volatile uint32_t armcpu_core_mhz[8];'),
    ('cpu-atomic-timer', 'cpu',
     '__atomic_fetch_add (&armcpu_timer_interrupts, 1, __ATOMIC_RELAXED);'),
    ('cpu-atomic-ipi', 'cpu',
     '__atomic_fetch_add (&armcpu_ipi_interrupts, 1, __ATOMIC_RELAXED);'),
    ('patch-ctl-newline', 's5z26', 'isb\\n\\tmrs %0, cntv_ctl_el0'),
    ('kernel-clock-extern', 'exec', 'extern volatile uint32_t armcpu_core_mhz[8];'),
    ('kernel-clock-line', 'exec', '"\\ngta4l s5z34: c=%u/%u/%u/%u/%u/%u/%u "'),
    ('kernel-clock-cores', 'exec', '(unsigned int)armcpu_core_timer[7],'),
    ('kernel-clock-values', 'exec', '(unsigned int)armcpu_core_mhz[7],'),
    ('board-buttons-table', 'board', '[adt.buttons]'),
    ('board-buttons-compat', 'board', 'compatible = "buttons"'),
    ('board-button-names', 'board',
     'button-names = ["hold", "voldown", "volup"]'),
    ('board-home-type', 'board', 'home-button-type = 2'),
]

ASM = re.compile(r'__asm__[^"\n]*"(?P<template>[^"\n]*)"')


def load(device, tree, armcpu, patch, s5z26):
    return {
        'cpu': armcpu.read_text(),
        'board': (device / 'board.toml').read_text(),
        'exec': (tree / 'bsd/kern/kern_exec.c').read_text(),
        'patch': patch.read_text(),
        's5z26': s5z26.read_text(),
    }


def templates(text):
    return [match.group('template') for match in ASM.finditer(text)]


def semicolon_templates(texts):
    """Every asm template that still relies on the assembler's comment rule."""
    bad = []
    for key in ('cpu', 'exec'):
        for template in templates(texts[key]):
            if ';' in template:
                bad.append(f'{key}: {template}')
    return bad


def structural(texts):
    bad = []
    if semicolon_templates(texts):
        bad.append('asm-semicolon')
    if ';"' in texts['patch']:
        bad.append('patch-semicolon')
    if 'home-button-type = 2' not in texts['board']:
        bad.append('board-home-type')
    names = re.search(r'button-names\s*=\s*\[([^\]]*)\]', texts['board'])
    if names is not None and 'menu' in names.group(1):
        bad.append('board-menu-button')
    return bad


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--device', type=Path, default=ROOT)
    parser.add_argument('--tree', type=Path, default=TREE)
    parser.add_argument('--armcpu', type=Path, default=ARMCPU)
    parser.add_argument('--require', action='store_true',
                        help='fail when an input is missing')
    args = parser.parse_args()
    inputs = (args.device / 'board.toml',
              args.tree / 'bsd/kern/kern_exec.c',
              args.armcpu, PATCH, S5Z26)
    for path in inputs:
        if not path.is_file():
            if args.require:
                raise SystemExit(f'missing input: {path}')
            print('SKIP: missing input ' + str(path))
            return
    texts = load(args.device, args.tree, args.armcpu, PATCH, S5Z26)
    bad = [name for name, key, needle in NEEDLES
           if needle not in texts[key]] + structural(texts)
    if bad:
        raise SystemExit('S5z34 wiring missing: ' + ', '.join(bad))

    rejected = []
    for name, key, needle in NEEDLES:
        mutated = dict(texts)
        mutated[key] = texts[key].replace(needle, '')
        if name not in [item[0] for item in NEEDLES
                        if item[2] not in mutated[item[1]]]:
            raise SystemExit(f'{name}: removal was not detected')
        rejected.append(name)
    controls = [
        ('semicolon', 'cpu',
         'dsb ishst\\n\\tmsr icc_sgi1r_el1, %0\\n\\tisb',
         'dsb ishst; msr icc_sgi1r_el1, %0; isb'),
        ('menu', 'board',
         'button-names = ["hold", "voldown", "volup"]',
         'button-names = ["hold", "voldown", "volup", "menu"]'),
        ('home-type', 'board', 'home-button-type = 2', 'home-button-type = 1'),
    ]
    for name, key, old, new in controls:
        mutated = dict(texts)
        mutated[key] = texts[key].replace(old, new, 1)
        if not structural(mutated):
            raise SystemExit(f'{name}: control was not detected')
    print('PASS S5z34 instruction templates and ADT buttons: no asm template '
          'contains a semicolon, SGI send/counter/timer-ctl are separate '
          'instructions, the PMU clock probe and the gta4l s5z34 line are '
          f'wired, buttons are hold/voldown/volup with home-button-type 2; '
          f'controls rejected: {len(rejected)} needles + 3 structural')


if __name__ == '__main__':
    main()
