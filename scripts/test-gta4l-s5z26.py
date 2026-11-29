#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Check the S5z26 timer selection and boot-time measurement wiring.

ArmCpu must keep INTID 27 as the default, accept a PPI in 16..31, and use
that value for the GICv2 and GICv3 enable paths, the redistributor mask and
the dispatch. The board probe must record the first accepted swap and the
first retired frame and print the S5z26 line from the guard. The kernel must
format that line from the ArmCpu/GIC and CPU-load state, record the first
SpringBoard activation, and print it as the fourth panic line.

Every pinned needle is removed once as a control and must be reported. No
kernel, image or device is touched.
"""
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TREE = (ROOT.parent / 'UniXNU/out/gta4l/ipados-17.7.11-21H461'
        '/gta4l/tree/.cache/xnu-work')
ARMCPU = ROOT.parent / 'UniXNU/drivers/ArmCpu/ArmCpu.cpp'

NEEDLES = [
    ('cpu-default-27', 'cpu',
     'volatile uint32_t armcpu_timer_intid = 27;'),
    ('cpu-parse', 'cpu',
     'PE_parse_boot_argn ("armcpu-timer-intid", &timerIntid,'),
    ('cpu-range', 'cpu',
     '(timerIntid >= 16U) && (timerIntid <= 31U)'),
    ('cpu-mask', 'cpu',
     '0xffffU | (1U << (armcpu_timer_intid & 31U))'),
    ('cpu-dispatch', 'cpu',
     'if (intid == armcpu_timer_intid) {'),
    ('cpu-gicv2', 'cpu',
     'const uint32_t timer = armcpu_timer_intid & 31U;'),
    ('cpu-gicv2-priority', 'cpu',
     'dist + 0x400 + timer'),
    ('cpu-sample', 'cpu',
     'armcpu_gic_sample_enable = read32 (gBootSgiFrame, 0x100);'),
    ('cpu-sample-pending', 'cpu',
     'armcpu_gic_sample_pending = read32 (gBootSgiFrame, 0x200);'),
    ('cpu-sample-active', 'cpu',
     'armcpu_gic_sample_active = read32 (gBootSgiFrame, 0x300);'),
    ('probe-first-swap', 'probe',
     'if(accepted && native_legacy_first_swap_us==0)'),
    ('probe-first-retire', 'probe',
     'native_legacy_first_retire_us=probeNowUs();'),
    ('probe-guard-line', 'probe',
     'gta4l_s5z26_probe_line(s26,sizeof s26)'),
    ('kernel-sb-ticks', 'exec',
     'gta4l_s5z26_sb_ticks, &zero, now, 0,'),
    ('kernel-line', 'exec',
     'gta4l_s5z26_probe_line(char *out, size_t size)'),
    ('kernel-load', 'exec',
     'processor_cpu_load_info(current_processor(), ticks);'),
    ('kernel-gic-sample', 'exec',
     'armcpu_gic_sample();'),
    ('kernel-timer-regs', 'exec',
     'mrs %0, cntv_cval_el0'),
    ('kernel-stage', 'exec',
     'native_legacy_first_retire_us / 1000000ULL'),
    ('kernel-deadline', 'exec',
     'gta4l_s5z26_probe_line(timer, sizeof(timer));'),
    ('board-timer-arg', 'board',
     '"armcpu-timer-intid=19",'),
    ('board-self-ipi', 'board',
     '"armcpu-self-ipi=1",'),
]


def load(device, tree, armcpu):
    return {
        'cpu': armcpu.read_text(),
        'board': (device / 'board.toml').read_text(),
        'exec': (tree / 'bsd/kern/kern_exec.c').read_text(),
        'probe': (device / 'package/Gta4lLegacyDisplayProbe.cpp').read_text(),
    }


def active(mode):
    if mode == 'reuse':
        return [item for item in NEEDLES
                if not item[0].startswith('board-')]
    if mode == 'timer':
        return [item for item in NEEDLES if item[0] != 'board-self-ipi']
    return list(NEEDLES)


def missing(texts, mode='both'):
    return [name for name, key, needle in active(mode)
            if needle not in texts[key]]


def structural(texts):
    bad = []
    cpu, exec_c = texts['cpu'], texts['exec']
    if 'if (intid == 27)' in cpu:
        bad.append('cpu-literal-dispatch')
    if '(1U << 27)' in cpu:
        bad.append('cpu-literal-mask')
    # T1 appends the touch line to the same panic.
    if 'panic("%s\\n%s\\n%s\\n%s%s", probe, line, faults, timer, touch);' not in exec_c:
        bad.append('kernel-panic-arity')
    return bad


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--device', type=Path, default=ROOT)
    parser.add_argument('--tree', type=Path, default=TREE)
    parser.add_argument('--armcpu', type=Path, default=ARMCPU)
    parser.add_argument('--require', action='store_true',
                        help='fail when an input is missing')
    parser.add_argument('--reuse-kernel', action='store_true',
                        help='the rung reuses the S5z26 kernel and must NOT '
                             'pass the two new boot arguments')
    parser.add_argument('--timer-only', action='store_true',
                        help='pass armcpu-timer-intid=19 but not '
                             'armcpu-self-ipi=1')
    args = parser.parse_args()
    mode = ('reuse' if args.reuse_kernel else
            'timer' if args.timer_only else 'both')
    for path in (args.device / 'board.toml',
                 args.tree / 'bsd/kern/kern_exec.c',
                 args.device / 'package/Gta4lLegacyDisplayProbe.cpp',
                 args.armcpu):
        if not path.is_file():
            if args.require:
                raise SystemExit(f'missing input: {path}')
            print('SKIP: missing input ' + str(path))
            return
    texts = load(args.device, args.tree, args.armcpu)
    bad = missing(texts, mode) + structural(texts)
    if mode == 'reuse':
        for token in ('"armcpu-timer-intid=19",', '"armcpu-self-ipi=1",'):
            if token in texts['board']:
                bad.append('unexpected ' + token.strip('",'))
    if mode == 'timer' and '"armcpu-self-ipi=1",' in texts['board']:
        bad.append('unexpected armcpu-self-ipi')
    if bad:
        raise SystemExit('S5z26 wiring missing: ' + ', '.join(bad))

    rejected = []
    for name, key, needle in active(mode):
        if texts[key].count(needle) != 1:
            raise SystemExit(f'{name}: needle is not unique in {key}')
        mutated = dict(texts)
        mutated[key] = texts[key].replace(needle, '', 1)
        if name not in missing(mutated):
            raise SystemExit(f'{name}: removal was not detected')
        rejected.append(name)
    controls = [
        ('literal-dispatch', 'cpu', 'if (intid == armcpu_timer_intid) {',
         'if (intid == 27) {'),
        ('literal-mask', 'cpu',
         '0xffffU | (1U << (armcpu_timer_intid & 31U))',
         '0xffffU | (1U << 27)'),
    ]
    for name, key, old, new in controls:
        mutated = dict(texts)
        mutated[key] = texts[key].replace(old, new, 1)
        if not any(item in structural(mutated) for item in (
                'cpu-literal-dispatch', 'cpu-literal-mask')):
            raise SystemExit(f'{name}: control was not detected')
    label = ('reuse-kernel (S5z25 args)' if mode == 'reuse' else
             'timer-only (INTID 19)' if mode == 'timer' else 'S5z26 args')
    print('PASS S5z26 timer/measurement wiring: default 27, 16..31 '
          'selection, GICv2/v3 enable and dispatch use it, probe stage '
          'timestamps, kernel tm=/cl=/st= line with four panic lines, '
          f'{label}; controls rejected: {len(rejected)} needles + 2 literals')


if __name__ == '__main__':
    main()
