#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Static host check of the S5x panic-suffix bound and field order.

The panic suffix is built by ``gta4l_build_summary`` into the callers'
1024-byte buffers.  ``snprintf`` therefore cannot emit more than 1023
characters plus the NUL, regardless of the sum of the individual caps.  The
check also proves that the memory, jetsam, wait-class, display, presence and
AKS fields are placed before the long ``brk`` field, so a large trap record
cannot hide them.
"""
import argparse
import os
from pathlib import Path
import sys

DEVICE = Path(__file__).resolve().parents[1]
IN_TREE = (DEVICE / 'kits/XnuPrelink/native_prelink.py').is_file()
if IN_TREE:
    SOURCE = (DEVICE.parent / 'kernel/.cache/xnu-work')
else:
    SOURCE = (DEVICE.parent / 'UniXNU/out/gta4l/ipados-17.7.11-21H461'
              '/gta4l/tree/.cache/xnu-work')

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--source', type=Path, default=SOURCE)
parser.add_argument('--board-probe', type=Path,
                    default=(DEVICE / 'kits/gta4l/Gta4lLegacyDisplayProbe.cpp'
                             if IN_TREE else
                             DEVICE / 'package/Gta4lLegacyDisplayProbe.cpp'))
args = parser.parse_args()


def require(value, message):
    if not value:
        raise SystemExit(message)


def read(path):
    require(path.is_file(), f'missing input: {path}')
    return path.read_text()


def main():
    root = args.source.resolve()
    kern_exec = read(root / 'bsd/kern/kern_exec.c')
    kern_exit = read(root / 'bsd/kern/kern_exit.c')
    bsd_init = read(root / 'bsd/kern/bsd_init.c')
    thread = read(root / 'osfmk/kern/thread.c')
    probe = read(args.board_probe)

    # Both panic suffixes are built into 1024-byte objects.
    require('char line[1024];' in kern_exec,
            'deadline panic buffer is not 1024 bytes')
    require('gta4l_build_summary(line, sizeof(line));' in kern_exec,
            'deadline panic does not use the bounded summary')
    require('char gta4l_suffix[1024];' in kern_exit,
            'launchd panic buffer is not 1024 bytes')
    require('gta4l_panic_suffix(gta4l_suffix, sizeof(gta4l_suffix));'
            in kern_exit,
            'launchd panic does not use the bounded suffix builder')
    require('gta4l_panic_suffix(char *buffer, size_t size)' in kern_exec and
            'gta4l_build_summary(buffer, size);' in kern_exec,
            'launchd suffix does not route through the bounded summary')
    require('snprintf(buffer, size,' in kern_exec and
            'gta4l_build_summary(char *buffer, size_t size)' in kern_exec,
            'summary signature or bound changed')

    # The new fields must precede the long trap record.
    fmt_start = kern_exec.index('"gta4l s5x:')
    fmt_end = kern_exec.index('"abn4=', fmt_start)
    fmt = kern_exec[fmt_start:fmt_end]
    for field in ('mem=%u', 'ml=%u', 'pg=%u', 'm0=%llu', 'j=%llu',
                  'w=%u', 'dsp=%s', 'pres=%s', 'brk=%s'):
        require(field in fmt, f'format lacks {field}')
    require(fmt.index('j=%llu') < fmt.index('mem=%u') <
            fmt.index('ml=%u') < fmt.index('pg=%u') <
            fmt.index('m0=%llu') < fmt.index('w=%u') <
            fmt.index('dsp=%s') < fmt.index('pres=%s') <
            fmt.index('brk=%s'),
            'jetsam/wait/memory/display fields are not before brk')
    for stale in ('sel=', 'err=', 'bbpid='):
        require(stale not in fmt, f'stale summary field retained: {stale}')
    require('char dsp[608]' in kern_exec and 'char pres[96]' in kern_exec,
            'display/presence buffers have unexpected caps')
    require('native_legacy_diagnostics' in bsd_init,
            'display summary does not call the bounded diagnostics')
    require('native_aks_summary' in bsd_init and
            'aks=' in bsd_init and 'cap - 176' in bsd_init,
            'display summary does not append the AKS field with its reserve')
    require('diagAppendf(out,cap,at' in probe and
            'return at;' in probe,
            'board diagnostics is not bounded by its cap')
    require('gta4l_proc_named("chronod") != 0' in kern_exec and
            'gta4l_proc_named("keybagd") != 0' in kern_exec,
            'presence fields do not compare the 0/1 lookup result')
    require('gta4l_proc_named("chronod") >= 0' not in kern_exec,
            'presence fields still use the always-true >= 0 comparison')
    require('pres=' in fmt and 'wait=' not in fmt,
            'presence field was not renamed to pres')
    require(' obj=%llx' not in probe and ' nub=%llx' not in probe,
            'board diagnostics still prints raw object pointers')
    require('gop=%llx' not in probe,
            'board diagnostics still prints a raw GOP pointer')
    require('h=' in probe and '",%u:%u/%u/%u"' not in probe and
            '"%s%u:%u/%u/%u"' not in probe,
            'selector histogram still prints stale in-flight counts')
    require('reg=%u' not in probe and 'blk=%llx' not in probe,
            'display summary still prints the trimmed registration/block fields')

    # S5x memory/exit/wait instrumentation: counts and classes only.
    require('GTA4L_JETSAM_REASONS' in kern_exec and
            'gta4l_jetsam_top_reason' in kern_exec and
            'gta4l_jetsam_name' in kern_exec,
            'jetsam reason/victim attribution missing')
    require('if (ns == 1)' in kern_exec,
            'jetsam namespace is not counted separately')
    require('gta4l_proc_wait_class' in kern_exec and
            'gta4l_thread_wait_class' in thread,
            'qualified first-thread wait-class read missing')
    require('static int gta4l_deadline_context;' in kern_exec and
            'if (gta4l_deadline_context)' in kern_exec and
            'gta4l_deadline_context = 1;' in kern_exec,
            'wait-class sampling is not limited to the deadline path')
    require('thread->state & TH_WAIT' in thread and
            'thread->block_hint' in thread,
            'wait-class helper does not read state/block_hint')
    wait_source = (kern_exec[kern_exec.index('gta4l_proc_wait_class'):
                              kern_exec.index('gta4l_leading_name')] +
                   thread[thread.index('gta4l_thread_wait_class'):
                          thread.index('kern_return_t\nthread_info_internal')])
    for forbidden in ('backtrace_user', 'stack_snapshot', 'task_suspend',
                      'thread_suspend'):
        require(forbidden not in wait_source,
                f'wait observation unexpectedly uses {forbidden}')

    print('PASS: panic suffix is bounded by 1024-byte snprintf buffers; '
          'memory/jetsam/wait/dsp/pres/aks precede brk; '
          'stale fields trimmed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
