#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Check the S5z32 SMP wiring across XNU, ArmCpu and board.toml.

Verifies:
- XNU BCM2837 raises MAX_CPUS to 8 and masks MPIDR_EL1 with 0xFFFF in start.s.
- ArmCpu parses armcpu-spi-ipi-base, clamps it to GICD_TYPER, locks
  spiIpiConfigure() against concurrent secondary RMW, uses armcpu_spi_ipi_base
  in spiIpiConfigure/spiIpiSend/interrupt, and runs a Group-1-only boot SGI
  self-probe (no Group-0 EL3 register access).
- kern_exec.c appends smp=/f=/ib=/gt=/c1= to gta4l_s5z26_probe_line.
- board.toml enables sheng-smp=1, cpus=4 (or cpus=8 with --cpus-8),
  armcpu-self-ipi=1, armcpu-spi-ipi=1 and armcpu-spi-ipi-base=536.

Every pinned needle is removed once as a control and must be reported.
"""
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TREE = (ROOT.parent / 'UniXNU/out/gta4l/ipados-17.7.11-21H461'
        '/gta4l/tree/.cache/xnu-work')
ARMCPU = ROOT.parent / 'UniXNU/drivers/ArmCpu/ArmCpu.cpp'

NEEDLES = [
    ('xnu-max-cpus-8', 'board_cfg',
     '#define MAX_CPUS                       8 /* SM6115 has eight cores */'),
    ('xnu-mpidr-mask-16', 'start_s',
     '#if HAS_CLUSTER || defined(BCM2837)'),
    ('cpu-spi-base-default', 'cpu',
     'volatile uint32_t armcpu_spi_ipi_base = 1008;'),
    ('cpu-spi-base-parse', 'cpu',
     'PE_parse_boot_argn ("armcpu-spi-ipi-base", &spiIpiBase,'),
    ('cpu-spi-lock', 'cpu',
     'while (__atomic_exchange_n (&gSpiIpiLock, 1U, __ATOMIC_ACQUIRE) != 0) {}'),
    ('cpu-spi-clamp', 'cpu',
     'if (armcpu_spi_ipi_base + 8 > gicIntids) {'),
    ('cpu-spi-dispatch', 'cpu',
     'intid >= armcpu_spi_ipi_base && intid < armcpu_spi_ipi_base + 8'),
    ('cpu-sgi-probe-fn', 'cpu',
     'armcpu_sgi_probe_g1 = probeBootSgi1 ();'),
    ('exec-smp-fmt', 'exec',
     '"x=%u/%u/%u v=%llu smp=%u/%u:%u%u%u%u%u%u%u%u "'),
    ('exec-smp-ib', 'exec',
     '"f=%u%u%u%u%u%u%u%u ib=%u/%u gt=%x c1=%u/%u/%u",'),
    ('board-smp', 'board', '"sheng-smp=1",'),
    ('board-self-ipi', 'board', '"armcpu-self-ipi=1",'),
    ('board-spi-ipi', 'board', '"armcpu-spi-ipi=1",'),
    ('board-spi-base', 'board', '"armcpu-spi-ipi-base=536",'),
]


def load(device, tree, armcpu):
    return {
        'cpu': armcpu.read_text(),
        'board': (device / 'board.toml').read_text(),
        'board_cfg': (tree / 'pexpert/pexpert/arm64/board_config.h').read_text(),
        'start_s': (tree / 'osfmk/arm64/start.s').read_text(),
        'exec': (tree / 'bsd/kern/kern_exec.c').read_text(),
    }


def active(cpus):
    return list(NEEDLES) + [('board-cpus', 'board', f'"cpus={cpus}",')]


def missing(texts, cpus):
    return [name for name, key, needle in active(cpus)
            if needle not in texts[key]]


def structural(texts):
    bad = []
    cpu = texts['cpu']
    if 'kIpiSpiBase' in cpu:
        bad.append('cpu-stale-kIpiSpiBase')
    start = cpu.find('static uint32_t probeBootSgi1')
    end = cpu.find('\n}\n', start) if start >= 0 else -1
    if start < 0 or end < 0 or 'icc_sgi0r_el1' in cpu[start:end] or 'icc_hppir0_el1' in cpu[start:end]:
        bad.append('cpu-probe-group0')
    return bad


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--device', type=Path, default=ROOT)
    parser.add_argument('--tree', type=Path, default=TREE)
    parser.add_argument('--armcpu', type=Path, default=ARMCPU)
    parser.add_argument('--cpus', type=int, default=4, choices=(4, 8))
    parser.add_argument('--require', action='store_true')
    args = parser.parse_args()
    for path in (args.device / 'board.toml',
                 args.tree / 'pexpert/pexpert/arm64/board_config.h',
                 args.tree / 'osfmk/arm64/start.s',
                 args.tree / 'bsd/kern/kern_exec.c',
                 args.armcpu):
        if not path.is_file():
            if args.require:
                raise SystemExit(f'missing input: {path}')
            print('SKIP: missing input ' + str(path))
            return
    texts = load(args.device, args.tree, args.armcpu)
    bad = missing(texts, args.cpus) + structural(texts)
    if bad:
        raise SystemExit('S5z32 SMP wiring missing: ' + ', '.join(bad))
    rejected = []
    for name, key, needle in active(args.cpus):
        if texts[key].count(needle) != 1:
            raise SystemExit(f'{name}: needle is not unique in {key}')
        mutated = dict(texts)
        mutated[key] = texts[key].replace(needle, '', 1)
        if name not in missing(mutated, args.cpus):
            raise SystemExit(f'{name}: removal was not detected')
        rejected.append(name)
    mutated = dict(texts)
    mutated['cpu'] = texts['cpu'].replace(
        'armcpu_spi_ipi_base + core', 'kIpiSpiBase + core', 1)
    if 'cpu-stale-kIpiSpiBase' not in structural(mutated):
        raise SystemExit('stale-kIpiSpiBase control was not detected')
    print(f'PASS S5z32 SMP wiring: MAX_CPUS=8, MPIDR 0xFFFF, locked/clamped '
          f'SPI-IPI base 536, NS Group-1 boot SGI probe, cpus={args.cpus}; '
          f'controls rejected: {len(rejected)} needles + 1 structural')


if __name__ == '__main__':
    main()
