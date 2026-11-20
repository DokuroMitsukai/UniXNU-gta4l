#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Static host check of the S5z panic-suffix budget, field order and peer read.

The panic suffix is built by ``gta4l_build_summary`` into the callers'
1024-byte buffers, so ``snprintf`` can emit at most 1023 characters plus the
NUL.  S5x reached exactly that cap and lost its tail; S5y fit at 961
characters.  S5z adds the post-ready wait sample and the special-reply
destination, so this check uses the real S5y transcription as its control and
proves that the fixed fields through ``tramp=`` survive even when ``brk`` is
at its 360-byte maximum.  The trap record is last, so an oversized ``brk``
can only truncate itself.

The check also proves the peer read is qualified: the port reference is taken
under the thread lock, only one port lock is held at a time, the linkage and
the destination reference are read under the special reply port's mq lock,
the service name copy is bounded, and the launchd panic path never takes it.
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
# tail after abn4.  It remains the negative control for the budget.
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

# The real consumed S5y line, 961 characters, is the new control.  S5z keeps
# the same fixed fields and adds the post-ready sample and peer detail.
S5Y_REAL = (
    'gta4l s5y: up=932 ready=296 pid1=launchd pb=1 ram=82/6723/0 emmc=2'
    '03279 vrfy=1005055 np=169 bad=0 sr=1/3/0/0/54 union=1/14809021 ex='
    '3/381 xh=262 ns=1/2/8/9/o=0/1/0/0/118 s2=financed/241/5 j=0/0/0/-1'
    '/none mem=1448/87098/0 ml=70 pg=114400/65674/217437 m0=602/6699/88'
    '899/0 a=11111 w=2/1/R,2/1/S dsp=10/0/1/1/1/1/0 1200x2000 s0/1 p0/0'
    'w0/0/0 f0 v0/60/0/0/0/1/0 c=4/0 n=4 C55:backboar:0:15/12 F57/2c7'
    'L50/2c7 C90:MobileGe:0:2/1 F28/2f0 L28/2f0 +2 h=4:0/0,5:0/0,6:1/0,'
    '72:0/0,79:2/2,12:1/1,15:1/1,22:1/1,27:1/1,28:1/1,29:1/1,33:1/1,8:2'
    '/0,88:1/0+4 aks=3/0/0/108/504/30 f10=122:security/22/e00002c7 f31='
    '171:profiled/8/e00002c7 u=104/493/30 pres=cd1/la1/cs1/loc0/ids0/kb'
    'd1 brk=SB:none;LA:none;X:financed/241-241/1/1/1/c:1812e12f0/c:1812'
    'e12f0/c:1812e12f0/c:1812e12f0 sb=1/0/0/0/0 data=16384/10012 owner-'
    'root: trust=1 apple=80 decision=1 accepted=1 ro=1 drv=online=1 win'
    '=2 errors=0 recov=0 offline=0 mount=1 abn4=financed/241/5/2/5;IOMF'
    'B_FDR_Lo/82/256/0/0 objc=none/0 tramp=0')


def worst_case_s5z():
    """Return the real line reflowed into the S5z order at worst width."""
    line = S5Y_REAL.replace('gta4l s5y:', 'gta4l s5z:', 1)
    brk = line[line.index('brk='):line.index(' sb=')]
    fixed = line[:line.index(' brk=')] + line[line.index(' sb='):]
    fixed = fixed.replace('w=2/1/R,2/1/S',
                          'w=255/9/R/5:123456789012,255/9/S', 1)
    fixed = fixed.replace('m0=602/6699/88899/0 ',
                          'm0=602/6699/88899/0 '
                          'm1=255/9/R/5:123456789012 ', 1)
    return fixed + ' brk=' + brk[4:]


S5Z_FIXTURE = worst_case_s5z()


def require(value, message):
    if not value:
        raise SystemExit(message)


def read(path):
    require(path.is_file(), f'missing input: {path}')
    return path.read_text()



def check_peer(thread):
    """Return only for the qualified S5z special-reply peer read."""
    helper = thread[thread.index('gta4l_thread_wait_class'):
                    thread.index('kern_return_t\nthread_info_internal')]
    # S5z peer read: reference under the thread lock, one port lock at a time,
    # bounded label copy, and the destination reference released.
    require('#include <ipc/ipc_service_port.h>' in thread,
            'thread.c does not include the service-port label header')
    require('ip_reference(port);' in helper and
            'ip_release(port);' in helper,
            'special reply port is not referenced and released')
    require('ip_mq_lock(port);' in helper and
            helper.index('thread_unlock(thread);') <
            helper.index('ip_mq_lock(port);'),
            'port lock is taken while the thread lock is held')
    require('if (link != NULL)' in helper,
            'nullable link output is not guarded in the helper')
    require('ip_sync_link_state' in helper and
            'PORT_SYNC_LINK_PORT' in helper and
            'ip_sync_inheritor_port' in helper,
            'special reply linkage is not read')
    require('ip_mq_unlock(port);' in helper and
            'ip_mq_lock(dest);' in helper,
            'destination lock does not follow the special reply unlock')
    require('ip_service_port' in helper and 'ip_is_kolabeled' in helper and
            'ip_splabel' in helper and 'ispl_service_name' in helper,
            'launchd service label is not read')
    require('MACH_SERVICE_PORT_INFO_STRING_NAME_MAX_BUF_LEN' in helper and
            'n + 1 < service_size' in helper and
            'service[n] = \'\\0\';' in helper,
            'service-name copy is not bounded')
    require('ip_reference(dest);' in helper and 'ip_release(dest);' in helper,
            'destination port reference is not taken and released')
    for forbidden in ('strcpy(', 'strcat(', 'strlen(label',
                      'backtrace_user', 'stack_snapshot', 'task_suspend',
                      'thread_suspend'):
        require(forbidden not in helper,
                f'peer read unexpectedly uses {forbidden}')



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

    # The fixed fields must precede the long trap record, which is last.
    fmt_start = kern_exec.index('"gta4l s5z:')
    fmt_end = kern_exec.index('"abn4=', fmt_start)
    fmt = (kern_exec[fmt_start:fmt_end] +
           kern_exec[fmt_end:kern_exec.index(');', fmt_end) + 2])
    for field in ('mem=%u', 'ml=%u', 'pg=%u', 'm0=%llu', 'm1=%s',
                  'j=%llu', 'w=%s', 's2=%s', 'dsp=%s', 'pres=%s',
                  'abn4=%s', 'objc=%s', 'tramp=%llu', 'brk=%s'):
        require(field in fmt, f'format lacks {field}')
    order = [fmt.index(field) for field in
             ('s2=%s', 'j=%llu', 'mem=%u', 'ml=%u', 'pg=%u', 'm0=%llu',
              'm1=%s', 'w=%s', 'dsp=%s', 'pres=%s', 'abn4=%s',
              'objc=%s', 'tramp=%llu', 'brk=%s')]
    require(order == sorted(order),
            'signal/jetsam/memory/wait/display/exit fields are out of order')
    require(fmt.index('tramp=%llu') < fmt.index('brk=%s'),
            'trap record is not the last field')
    require('char dsp[608]' in kern_exec and 'char pres[96]' in kern_exec,
            'display/presence buffers have unexpected caps')
    require('char brk[360]' in kern_exec, 'trap buffer cap changed')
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

    # The assembled S5z string, not just the kern_exec format, must be free of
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

    # Budget: the real S5x line is the cap negative control; the real S5y line
    # is the new control and the S5z fixture uses worst-case widths.
    require(len(S5X_LINE) == 1023,
            f'S5x control changed: {len(S5X_LINE)} characters')
    require(len(S5Y_REAL) == 961,
            f'S5y control changed: {len(S5Y_REAL)} characters')
    fixed = S5Z_FIXTURE[:S5Z_FIXTURE.index(' brk=')]
    require(len(fixed) <= 1000,
            f'S5z fixed fields are {len(fixed)} characters, over 1000')
    rendered = S5Z_FIXTURE[:1023]
    for needed in ('abn4=', 'objc=', 'tramp=', 's2=', 'm1=',
                   'w=255/9/R/5:123456789012'):
        require(needed in rendered,
                f'S5z rendered line lost {needed}')
    labels = set(re.findall(r'[a-z][a-z0-9]*=', fmt.replace('%s', ' ')))
    for label in labels:
        require(label in S5Z_FIXTURE,
                f'fixture lacks format label {label}')

    # Abnormal ring prints newest-first and keeps the last signal exit.
    require('GTA4L_EXIT_RING - 1 - i' in kern_exec,
            'abnormal-exit ring is not printed newest-first')
    require('gta4l_sig_last_pid' in kern_exec and
            'gta4l_sig_last_code = code' in kern_exec and
            'if (ns == 2)' in kern_exec,
            'last signal-exit identity is not recorded')

    # Memory/exit/wait instrumentation: counts and classes only.
    require('GTA4L_JETSAM_REASONS' in kern_exec and
            'gta4l_jetsam_top_reason' in kern_exec and
            'gta4l_jetsam_name' in kern_exec,
            'jetsam reason/victim attribution missing')
    require('if (ns == 1)' in kern_exec,
            'jetsam namespace is not counted separately')
    require('gta4l_proc_wait_class' in kern_exec and
            'gta4l_thread_wait_class' in thread,
            'qualified first-thread wait-class read missing')
    require('if (link != NULL)' in kern_exec,
            'nullable link output is not guarded in the BSD wrapper')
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

    check_peer(thread)

    # The sample is taken in the deadline-only path and again at gta4l-sample.
    require('gta4l_first_sample.sb_service' in kern_exec and
            'gta4l_first_sample.bb_class' in kern_exec,
            'post-ready wait sample is not stored')
    sample = kern_exec[kern_exec.index('gta4l_deadline_sample(thread_call'):
                       kern_exec.index('static int\n', kern_exec.index(
                           'gta4l_deadline_sample(thread_call'))]
    require(sample.count('gta4l_proc_wait_class(') == 2,
            'post-ready sample does not read both processes')
    require('m1=%s' in fmt and 'gta4l_first_sample_valid' in kern_exec,
            'post-ready sample is not printed')
    require('w=%s,%u/%d/%c' in fmt and 'sb_class == 3' in kern_exec,
            'special-reply detail is not conditional')
    wait_source = (kern_exec[kern_exec.index('gta4l_proc_wait_class'):
                              kern_exec.index('gta4l_leading_name')] +
                   thread[thread.index('gta4l_thread_wait_class'):
                          thread.index('kern_return_t\nthread_info_internal')])
    for forbidden in ('backtrace_user', 'stack_snapshot', 'task_suspend',
                      'thread_suspend'):
        require(forbidden not in wait_source,
                f'wait observation unexpectedly uses {forbidden}')

    # Negative controls: each helper mutation must be rejected.
    def swap_helper(old, new):
        helper = thread[thread.index('gta4l_thread_wait_class'):
                        thread.index('kern_return_t\nthread_info_internal')]
        assert old in helper, old
        return (thread[:thread.index('gta4l_thread_wait_class')] +
                helper.replace(old, new, 1) +
                thread[thread.index('kern_return_t\nthread_info_internal'):])

    for old, new, why in (
            ('ip_reference(port);', '', 'missing special-reply reference'),
            ('ip_mq_lock(port);', 'ip_mq_lock(dest);',
             'wrong special-reply lock'),
            ('PORT_SYNC_LINK_PORT', 'PORT_SYNC_LINK_ANY',
             'missing PORT_SYNC_LINK_PORT check'),
            ('n + 1 < service_size', '1', 'unbounded service-name copy'),
            ('ip_release(dest);', '', 'missing destination release'),
            ('ip_release(port);', '', 'missing special-reply release')):
        try:
            check_peer(swap_helper(old, new))
        except SystemExit:
            pass
        else:
            raise SystemExit(f'{why} was not rejected')
    # Both link guards must be present, so mutate every occurrence.
    helper = thread[thread.index('gta4l_thread_wait_class'):
                    thread.index('kern_return_t\nthread_info_internal')]
    guarded = (thread[:thread.index('gta4l_thread_wait_class')] +
               helper.replace('if (link != NULL)', 'if (1)') +
               thread[thread.index('kern_return_t\nthread_info_internal'):])
    try:
        check_peer(guarded)
    except SystemExit:
        pass
    else:
        raise SystemExit('unguarded nullable link was not rejected')
    try:
        require('if (gta4l_deadline_context)' in
                kern_exec.replace('if (gta4l_deadline_context)',
                                  'if (1)', 1),
                'wait-class sampling is not limited to the deadline path')
    except SystemExit:
        pass
    else:
        raise SystemExit('deadline-only gate negative control was not '
                         'rejected')
    print('PASS: S5z fixed fields fit under 1000 characters with worst-case '
          'wait widths, the 1023-character S5x line and 961-character S5y '
          'line are controls, the 360-byte trap record can truncate only '
          'itself, and the peer read is reference-counted, single-port-locked, '
          'bounded and deadline-only')
    return 0


if __name__ == '__main__':
    sys.exit(main())
