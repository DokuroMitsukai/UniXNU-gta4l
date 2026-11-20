#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Static host check of the S5y panic-suffix budget and field order.

The panic suffix is built by ``gta4l_build_summary`` into the callers'
1024-byte buffers, so ``snprintf`` can emit at most 1023 characters plus the
NUL.  S5x reached exactly that cap and lost its tail.  This check uses the
real S5x transcription as a negative control, keeps a worst-case S5y fixture
under 900 characters, and requires the abnormal-exit tail to survive.

It also checks the fields that S5y removed from the assembled string: the
old test looked only at the kern_exec format, so it could not see ``sel=``,
``err=`` or ``p=`` arriving through the display probe's ``dsp=%s`` argument.
"""
import argparse
import re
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
parser.add_argument('--key-store-probe', type=Path,
                    default=(DEVICE / 'kits/gta4l/Gta4lKeyStoreProbe.cpp'
                             if IN_TREE else
                             DEVICE / 'package/Gta4lKeyStoreProbe.cpp'))
args = parser.parse_args()

# The actual S5x line was exactly 1023 characters: the snprintf cap cut the
# tail after abn4.  It is the negative control for the fixture below.
S5X_LINE = (
    'gta4l s5x: cache=0/0/6 data=0/4 up=931 ready=298 pid1=launchd pb=1 '
    'ram=89/8716/0 emmc=203878 vrfy=1004474 np=167 bad=0 sr=1/3/0/0/54 '
    'union=1/14809021 ex=3/392 xh=266 ns=1/2/8/9/o=0/1/0/0/125 '
    'j=0/0/0/-1/none mem=5146/87172/0 ml=69 pg=114070/63681/211506 '
    'm0=256/450471/60510/0 a=11111 w=2/1,2/1 '
    'dsp=10/0/1/1/1/1/0 1200x2000 s0/1 p0/0 w0/0/0 f0 '
    'v0/60/0/0/0/1/0 xffffffff/0/0 c=4/0 n=4 '
    'C55:backboar:0:15/12/0 F57/2c7 L50/2c7 '
    'C90:MobileGe:0:2/1/0 F28/2f0 L28/2f0 C82:IOMFB_FD:0:0/0/0 '
    'C70:PerfPowe:0:0/0/0 '
    'h=4:0/0,5:0/0,6:1/0,72:0/0,79:2/2,12:1/1,15:1/1,22:1/1,27:1/1,'
    '28:1/1,29:1/1,33:1/1,8:2/0,88:1/0+4 '
    'pw=1/1 pm=1/1/4/0/4/1 aks=3/0/0/111/557/28 '
    'sel=7:109/0,14:1/0,17:298/0,35:8/0 err=10:20,31:8 '
    'f10=118:security/20/e00002c7 f31=176:profiled/8/e00002c7 '
    'u=107/546/28 p=89:containe:1/3/0+3 pres=cd1/la1/cs1/loc0/ids0/kbd1 '
    'brk=SB:none;LA:none;X:none sb=1/0/0/0/0 data=16384/7348 '
    'owner-root: trust=1 apple=80 decision=1 accepted=1 ro=1 '
    'mdev=100005a sdev=100005a drv=online=1 win=2 errors=0 recov=0 '
    'offline=0 mount=1 abn4=sysstatusch')

# Worst-case S5y fixture from the same boot: stable prefixes removed, sel=/p=/
# err=/pw=/pm=/mdev=/sdev= dropped, zero-call clients and the stable transfer
# triple omitted, wait classes added, and the full abnormal tail retained.
S5Y_FIXTURE = (
    'gta4l s5y: up=931 ready=298 pid1=launchd pb=1 '
    'ram=89/8716/0 emmc=203878 vrfy=1004474 np=167 bad=0 '
    'sr=1/3/0/0/54 union=1/14809021 ex=3/392 xh=266 '
    'ns=1/2/8/9/o=0/1/0/0/125 s2=sysstatusch/95/9 j=0/0/0/-1/none '
    'mem=5146/87172/0 ml=69 pg=114070/63681/211506 '
    'm0=256/450471/60510/0 a=11111 w=2/1/S,2/1/S '
    'dsp=10/0/1/1/1/1/0 1200x2000 s0/1 p0/0 w0/0/0 f0 '
    'v0/60/0/0/0/1/0 c=4/0 n=4 '
    'C55:backboar:0:15/12 F57/2c7 L50/2c7 '
    'C90:MobileGe:0:2/1 F28/2f0 L28/2f0 '
    'h=4:0/0,5:0/0,6:1/0,72:0/0,79:2/2,12:1/1,15:1/1,22:1/1,27:1/1,'
    '28:1/1,29:1/1,33:1/1,8:2/0,88:1/0+4 '
    'aks=3/0/0/111/557/28 f10=118:security/20/e00002c7 '
    'f31=176:profiled/8/e00002c7 u=107/546/28 '
    'pres=cd1/la1/cs1/loc0/ids0/kbd1 brk=SB:none;LA:none;X:none '
    'sb=1/0/0/0/0 data=16384/7348 '
    'owner-root: trust=1 apple=80 decision=1 accepted=1 ro=1 '
    'drv=online=1 win=2 errors=0 recov=0 offline=0 mount=1 '
    'abn4=sysstatusch/95/1/2/9;backboar/55/0/2/b objc=none/0 tramp=0')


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
    key_store = read(args.key_store_probe)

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
    fmt_start = kern_exec.index('"gta4l s5y:')
    fmt_end = kern_exec.index('"abn4=', fmt_start)
    fmt = kern_exec[fmt_start:fmt_end]
    for field in ('mem=%u', 'ml=%u', 'pg=%u', 'm0=%llu', 'j=%llu',
                  'w=%u', 's2=%s', 'dsp=%s', 'pres=%s', 'brk=%s'):
        require(field in fmt, f'format lacks {field}')
    require(fmt.index('s2=%s') < fmt.index('j=%llu') <
            fmt.index('mem=%u') < fmt.index('ml=%u') <
            fmt.index('pg=%u') < fmt.index('m0=%llu') <
            fmt.index('w=%u') < fmt.index('dsp=%s') <
            fmt.index('pres=%s') < fmt.index('brk=%s'),
            'signal/jetsam/wait/memory/display fields are not before brk')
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
    require('pres=' in fmt and 'wait=' not in fmt,
            'presence field was not renamed to pres')

    # The assembled S5y string, not just the kern_exec format, must be free of
    # the removed fields.  sel=/err=/p= come from the key-store probe and
    # pw=/pm= from the display probe through dsp=%s.
    require('sel=' not in key_store and ' err=' not in key_store and
            ' p=' not in key_store,
            'key-store summary still prints sel=/err=/p=')
    require('pw=' not in probe and 'pm=' not in probe,
            'display summary still prints pw=/pm=')
    require('mdev=' not in bsd_init and 'sdev=' not in bsd_init,
            'owner-root summary still prints mdev=/sdev=')
    require('sig=%s' not in fmt,
            'signal-top field is redundant with s2= and still present')
    require('reg=%u' not in probe and 'blk=%llx' not in probe,
            'display summary still prints the registration/block fields')
    for stale in ('sel=', 'err=', ' p=', 'pw=', 'pm=', 'mdev=', 'sdev='):
        require(stale not in fmt, f'stale summary field in format: {stale}')

    # Removed stable display detail, but transfers are still reported when
    # they happen.
    require(' xffffffff/0/0' not in fmt and
            'x%x/%llu/%u' in probe,
            'transfer detail is not conditional')

    # Budget: the real S5x line is the negative control for the fixture.
    require(len(S5X_LINE) == 1023,
            f'S5x control changed: {len(S5X_LINE)} characters')
    require(len(S5X_LINE) > 900, 'S5x control is not over the S5y budget')
    require(len(S5Y_FIXTURE) <= 900,
            f'S5y fixture is {len(S5Y_FIXTURE)} characters, over 900')
    for needed in ('abn4=', 'objc=', 'tramp=', 's2=', 'w=2/1/S'):
        require(needed in S5Y_FIXTURE,
                f'S5y fixture lost {needed}')
    labels = set(re.findall(r'[a-z][a-z0-9]*=', fmt.replace('%s', ' ')))
    for label in labels:
        require(label in S5Y_FIXTURE,
                f'fixture lacks format label {label}')

    # S5y abnormal ring prints newest-first and keeps the last signal exit.
    require('GTA4L_EXIT_RING - 1 - i' in kern_exec,
            'abnormal-exit ring is not printed newest-first')
    require('gta4l_sig_last_pid' in kern_exec and
            'gta4l_sig_last_code = code' in kern_exec and
            'if (ns == 2)' in kern_exec,
            'last signal-exit identity is not recorded')

    # S5y memory/exit/wait instrumentation: counts and classes only.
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
    require('waitq_type(thread->waitq)' in thread and
            'WQT_PORT_SET' in thread and 'WQT_PORT' in thread and
            'ip_specialreply' in thread,
            'wait-class helper lacks the port/port-set/special-reply class')
    require('thread_lock(thread);' in thread and
            'thread_unlock(thread);' in thread,
            'wait-class helper does not hold the thread lock')
    wait_source = (kern_exec[kern_exec.index('gta4l_proc_wait_class'):
                              kern_exec.index('gta4l_leading_name')] +
                   thread[thread.index('gta4l_thread_wait_class'):
                          thread.index('kern_return_t\nthread_info_internal')])
    for forbidden in ('backtrace_user', 'stack_snapshot', 'task_suspend',
                      'thread_suspend'):
        require(forbidden not in wait_source,
                f'wait observation unexpectedly uses {forbidden}')

    print('PASS: S5y suffix is bounded, the S5x 1023-character line is '
          'rejected by the fixture budget, abn4/objc/tramp survive, and '
          'sel=/err=/p=/pw=/pm=/mdev=/sdev= are absent from the assembled '
          'sources; signal and waitq classes are present')
    return 0


if __name__ == '__main__':
    sys.exit(main())
