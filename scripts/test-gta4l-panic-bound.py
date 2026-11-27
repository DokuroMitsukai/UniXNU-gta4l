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
    """Return the real line reflowed into the S5z12 order at worst width.

    S5z15 keeps every S5z12/S5z13 field and adds ln= (the lsd non-waiting
    thread's user pc at both samples and lr at the final sample) and ls= (the
    lsd Unix syscall, Mach trap and eMMC read deltas). All counters use a
    compact formatter capped at four characters (9999 or 999k). The real
    S5z12 line was 899 fixed + 28 brk = 927 characters, so the real S5z15
    line with both new fields is about 984 and fits the S5z15 char line[1024].
    S5z16 adds bs= and raises the buffer to char line[1280]. The
    synthetic worst case exceeds 1000; brk= is last and truncates first.
    """
    line = S5Y_REAL.replace('gta4l s5y:', 'gta4l s5z15:', 1)
    brk = line[line.index('brk='):line.index(' sb=')]
    fixed = line[:line.index('brk=')] + line[line.index(' sb='):]
    fixed = fixed.replace(' sb=1/0/0/0/0', '', 1)
    fixed = fixed[:fixed.index(' objc=none/0')]
    fixed = fixed.replace('data=16384/10012', 'data=16384/99999/99999', 1)
    fixed = fixed.replace('s0/1 p0/0', 's0/1 sw=12345/1/1 p0/0', 1)
    fixed = fixed.replace('w=2/1/R,2/1/S',
                          'w=255/9/R/12345:backbo,255/9/S '
                          'l=' + '0123456789' * 4, 1)
    fixed = fixed.replace('a=11111 w=',
                          'a=11111 m1=255/9/R/12345:backbo w=', 1)
    fixed += (' lc=9999/9999 lw=99999/99999 lo=10>s0fw tramp=99 '
              'ln=c:1812e12f0/c:1812e12f0/m:3ef8 '
              'ls=999k/999k/999k '
              'bs=c511:999k/999k,c510:999k/999k,c509:999k/999k;'
              'r=999k;o=999k;e=63:999k '
              'tl=99999:c:fffffffff/99999:c:fffffffff/99999:g '
              'sbo=1>s0aw/1>f10n')
    return fixed + ' ' + brk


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




STRING_EXPRS = {'boot', 'name', 's2', 'gta4l_jetsam_name', 'm1', 'sbw',
                'census', 'dsp', 'pres', 'summary', 'abn4', 'lc1', 'lc2', 'lw1', 'lw2', 'lo',
                'ln', 'ls', 'bs', 'tl', 'sbo', 'brk'}
EXPECTED_ARGS = [
    'boot',
    '(unsigned long long)(up_ns / 1000000000ULL)',
    '(unsigned long long)(ready_ns / 1000000000ULL)',
    'name',
    'pbin',
    '(unsigned long long)now.ram_reads',
    '(unsigned long long)now.ram_writes',
    '(unsigned long long)now.ram_failures',
    '(unsigned long long)now.emmc_requests',
    '(unsigned long long)now.verify_spans',
    'now.procs',
    'cs_validate_page_bad_hash',
    'native_owner_sr_calls',
    'native_owner_sr_stage',
    'native_owner_sr_error',
    '(unsigned)native_owner_sr_kr',
    'native_owner_sr_files',
    'union_root',
    '(unsigned long long)union_flags',
    '(unsigned long long)gta4l_exec_count',
    '(unsigned long long)gta4l_exit_count',
    '(unsigned long long)gta4l_handoff_count',
    '(unsigned long long)ns_1',
    '(unsigned long long)ns_2',
    '(unsigned long long)ns_8',
    '(unsigned long long)ns_9',
    '(unsigned long long)ns_other',
    's2',
    '(unsigned long long)ns_1',
    '(unsigned long long)jetsam_top',
    '(unsigned long long)gta4l_jetsam_code',
    'gta4l_jetsam_pid',
    'gta4l_jetsam_name',
    'mem_free',
    'mem_wire',
    'mem_compressed',
    'mem_level',
    'mem_active',
    'mem_inactive',
    'mem_spec',
    '(unsigned long long)(first_ns / 1000000000ULL)',
    'gta4l_first_sample.mem_free',
    'gta4l_first_sample.mem_wire',
    'gta4l_first_sample.mem_compressed',
    'alive_logd',
    'alive_configd',
    'alive_backboard',
    'alive_spring',
    'alive_media',
    'm1',
    'sbw',
    'bb_hint',
    'bb_wait',
    'gta4l_wait_char(bb_class)',
    'census',
    'dsp',
    'pres',
    '(unsigned long long)data_blocks',
    '(unsigned long long)data_bfree',
    '(unsigned long long)data_bavail',
    'summary',
    'abn4',
    'lc1',
    'lc2',
    'lw1',
    'lw2',
    'lo',
    '(unsigned long long)((gta4l_tramp_aborts > 99) ? 99 : gta4l_tramp_aborts)',
    'ln',
    'ls',
    'bs',
    'tl',
    'sbo',
    'brk',
]


def split_top_level(text):
    """Split a C argument list on top-level commas."""
    parts = []
    current = ''
    depth = 0
    quote = False
    for index, char in enumerate(text):
        if char == '"' and (index == 0 or text[index - 1] != '\\'):
            quote = not quote
        if not quote:
            if char in '([':
                depth += 1
            elif char in ')]':
                depth -= 1
            elif char == ',' and depth == 0:
                parts.append(current.strip())
                current = ''
                continue
        current += char
    parts.append(current.strip())
    return parts


def summary_call(kern_exec):
    """Return (format, arguments) for the final chain snprintf call."""
    start = kern_exec.index('gta4l_build_summary(char *buffer, size_t size)')
    call = kern_exec.index('snprintf(buffer, size,', start)
    index = call + len('snprintf(')
    depth = 1
    end = index
    while depth:
        if kern_exec[end] == '(':
            depth += 1
        elif kern_exec[end] == ')':
            depth -= 1
        end += 1
    parts = split_top_level(kern_exec[index:end - 1])
    require(len(parts) >= 3, 'summary snprintf has too few arguments')
    fmt = ''.join(re.findall(r'"((?:[^"\\]|\\.)*)"', parts[2]))
    return fmt, parts[3:]


def summary_pairs(kern_exec):
    """Return [(label, conversion, argument)] for every conversion."""
    fmt, args = summary_call(kern_exec)
    conversions = [match for match in re.finditer(
        r'%[-+ #0]*\d*(?:\.\d+)?(?:ll|l|h)?[diouxXcsp%]', fmt)
        if match.group() != '%%']
    require(len(conversions) == len(args),
            f'summary has {len(conversions)} conversions but {len(args)} '
            'arguments')
    pairs = []
    for match, argument in zip(conversions, args):
        labels = re.findall(r'([a-z0-9]+=)', fmt[:match.start()])
        pairs.append((labels[-1] if labels else '', match.group(), argument))
    return fmt, pairs


def check_pairs(fmt, pairs):
    """G3/G4: exact argument table, text pairing and expression sentinels."""
    actual = [argument for _, _, argument in pairs]
    require(actual == EXPECTED_ARGS,
            'summary argument order changed:\n  expected '
            f'{EXPECTED_ARGS}\n  actual   {actual}')
    for label, conversion, argument in pairs:
        if conversion.endswith('s'):
            require(argument in STRING_EXPRS,
                    f'{label or "first"} {conversion} receives non-string '
                    f'{argument}')

    # One sentinel per argument expression, not per position: a swap moves
    # the wrong sentinel under a label.
    sentinel = {}
    for index, argument in enumerate(EXPECTED_ARGS):
        if argument not in sentinel:
            sentinel[argument] = (f'S{index:02d}' if argument in STRING_EXPRS
                                  else 1000 + index)
    pyfmt = re.sub(r'%(?=[-+ #0]*\d*(?:\.\d+)?)ll([dux])', r'%\1', fmt)
    pyfmt = re.sub(r'%(?=[-+ #0]*\d*(?:\.\d+)?)l([dux])', r'%\1', pyfmt)
    pyfmt = re.sub(r'%(?=[-+ #0]*\d*(?:\.\d+)?)u', '%d', pyfmt)
    try:
        rendered = pyfmt % tuple(sentinel[argument]
                                 for _, _, argument in pairs)
    except (TypeError, ValueError) as error:
        raise SystemExit(f'sentinel render failed: {error}')
    for label, argument in (
            ('pid1=', 'name'), ('s2=', 's2'), ('m1=', 'm1'),
            ('w=', 'sbw'), ('l=', 'census'),
            ('dsp=', 'dsp'), ('pres=', 'pres'),
            ('abn4=', 'abn4'), ('lw=', 'lw1'), ('lo=', 'lo'),
            ('ln=', 'ln'), ('ls=', 'ls'), ('brk=', 'brk')):
        require(f'{label}{sentinel[argument]}' in rendered,
                f'{label} did not print the {argument} sentinel')
    flags = ''.join(str(sentinel[argument]) for argument in
                    ('alive_logd', 'alive_configd', 'alive_backboard',
                     'alive_spring', 'alive_media'))
    require(f'a={flags}' in rendered,
            'a= did not print the five presence sentinels in order')
    return True


def check_census(kern_exec, kern_event, task_c):
    """S5z6: the one-hop census holds the task lock only for the bounded walk."""
    start = kern_exec.index('gta4l_task_census(int pid')
    end = kern_exec.index('static void\ngta4l_build_summary', start)
    census = kern_exec[start:end]
    require('#define GTA4L_CENSUS_MAX 32' in kern_exec,
            'census thread bound is not 32')
    require('thread_t threads[GTA4L_CENSUS_MAX];' in census,
            'census threads are not a fixed array')
    require('gta4l_task_thread_refs(task, threads, GTA4L_CENSUS_MAX' in
            census, 'census does not use the bounded osfmk walk')
    helper = task_c[task_c.index('gta4l_task_thread_refs(task_t task'):]
    helper = helper[:helper.index('\n}\n') + 3]
    walk = helper[helper.index('task_lock(task);'):
                  helper.index('task_unlock(task);')]
    require('queue_iterate(&task->threads' in walk,
            'census does not walk the task thread list')
    require('thread_reference(t);' in walk,
            'census does not reference a thread under the task lock')
    require('if (max != 0)' in walk and
            re.search(r'if \(count == max\)\s*\{\s*break;', walk),
            'census reference walk is not bounded')
    require('*total = task->thread_count;' in walk and
            '(*total)++' not in walk,
            'census total requires a full-list traversal')
    for lock in ('thread_lock(', 'ip_mq_lock(', 'proc_lock('):
        require(lock not in walk, f'census takes {lock} under the task lock')
    require('gta4l_thread_wait_class(threads[i]' in census and
            'task_unlock(task);' not in census,
            'census classifies a thread while holding the task lock')
    require(census.count('thread_deallocate(threads[i]);') == 1,
            'census does not release every referenced thread')
    require('(total > count) ? "+" : ""' in census,
            'census does not mark truncation')
    require("first_owner[0] == '\\0'" in census and 'r=%u:%s' in census,
            'census does not keep the first special-reply chain')
    require('char census[48]' in kern_exec, 'census buffer cap changed')
    require(kern_exec.count('gta4l_task_census_hints(') >= 3,
            'census is not taken at both samples and in the summary')
    require('if (sb_owner_pid > 0) {' in kern_exec and
            'if (gta4l_first_sample.sb_owner_pid > 0) {' in kern_exec,
            'census is not gated on a resolved knote owner')
    require('*pid = proc_getpid(kq->kq_p);' in kern_event,
             'knote owner pid is not recorded for the census')
    require('gta4l_knote_owner_last' not in kern_exec + kern_event,
            'census still uses a shared owner PID relay')
    require('service, service_size, owner_pid, owner_version);' in kern_exec,
            'census owner is not returned per call')
    require('if (proc_pidversion(p) != version)' in census and
            census.index('proc_pidversion(p)') < census.index('proc_task(p)'),
            'census does not reject process-generation mismatch')


def check_summary_call(kern_exec):
    fmt, pairs = summary_pairs(kern_exec)
    return check_pairs(fmt, pairs)


def check_inner_and_owner(kern_exec, bsd_init):
    """Pin the four inner snprintf calls and the owner-root summary order."""
    patterns = (
        r'"%u/%d/%c/%u:%.12s",\s*sb_hint,\s*sb_wait,\s*'
        r'gta4l_wait_char\(sb_class\),\s*sb_link,',
        r'"%u/%d/%c",\s*sb_hint,\s*sb_wait,\s*gta4l_wait_char\(sb_class\)',
        r'"%u/%d/%c/%u:%.12s",\s*gta4l_first_sample\.sb_hint,\s*'
        r'gta4l_first_sample\.sb_wait,\s*'
        r'gta4l_wait_char\(gta4l_first_sample\.sb_class\),\s*'
        r'gta4l_first_sample\.sb_link,',
        r'"%u/%d/%c",\s*gta4l_first_sample\.sb_hint,\s*'
        r'gta4l_first_sample\.sb_wait,\s*'
        r'gta4l_wait_char\(gta4l_first_sample\.sb_class\)',
    )
    for pattern in patterns:
        require(re.search(pattern, kern_exec, re.S),
                f'inner snprintf order changed: {pattern}')
    require(re.search(
        r'"owner-root: trust=%u apple=%d decision=%d accepted=%u ro=%d",\s*'
        r'\(unsigned\)native_owner_root_trust_enabled,\s*'
        r'native_owner_root_apple_autherr,\s*native_owner_root_decision,\s*'
        r'\(unsigned\)native_owner_root_accepted,\s*'
        r'native_owner_root_readonly', bsd_init, re.S),
        'owner-root summary argument order changed')
    return True


def check_knote_owner(thread, kern_event):
    """Pin the S5z3 state-2 owner read: locked, no lifetime guesses."""
    require(re.search(
        r'extern int\s+gta4l_knote_owner_locked\s*\(\s*struct knote \*,\s*'
        r'int \*,\s*int \*\)', thread),
        'thread.c lacks the locked knote-owner declaration')
    require(re.search(
        r'extern int\s+gta4l_knote_owner_string\s*\(\s*int,\s*int,\s*char \*,\s*'
        r'size_t\)', thread),
        'thread.c lacks the knote-owner string declaration')
    helper = thread[thread.index('gta4l_thread_wait_class'):
                    thread.index('kern_return_t\nthread_info_internal')]
    lock = helper.index('ip_mq_lock(port);')
    unlock = helper.index('ip_mq_unlock(port);')
    lookup = helper.index('gta4l_knote_owner_locked(')
    require(lock < lookup < unlock,
            'knote owner is read outside the special-reply port lock')
    require('PORT_SYNC_LINK_WORKLOOP_KNOTE' in helper,
            'state-2 owner read does not test the knote linkage')
    require(helper.count('gta4l_knote_owner_locked(') == 1 and
            helper.count('gta4l_knote_owner_string(') == 1,
            'state-2 owner read is duplicated')
    require(re.search(
        r'if \(\(state == PORT_SYNC_LINK_WORKLOOP_KNOTE\) &&\s*\n?\s*'
        r'\(port->ip_sync_inheritor_knote != NULL\)\) \{\s*\n?\s*'
        r'/\*.*?\*/\s*\n?\s*'
        r'owner_valid = gta4l_knote_owner_locked\(\s*\n?\s*'
        r'port->ip_sync_inheritor_knote, &owner_pid, &owner_version\);', helper, re.S),
        'owner read is not guarded by state 2 and the linked knote')
    require(re.search(
        r'if \(owner_valid\) \{\s*\n?\s*'
        r'owner_valid = gta4l_knote_owner_string\(owner_pid, owner_version,\s*'
        r'service, service_size\);',
        helper),
        'owner name is not guarded or does not use the caller size')
    require(helper.index('gta4l_knote_owner_string(') > unlock,
            'owner name is resolved while the port lock is held')
    require('ip_pid' not in helper,
            'state-2 owner read uses the stale ip_pid field')
    require(len('99999:' + 'backbo') == 12,
            'five-digit pid and six-char name exceed the 12-char field')

    marker = 'gta4l_knote_owner_locked(struct knote *kn, int *pid, int *version)'
    require(marker in kern_event, 'kern_event.c lacks the locked helper')
    start = kern_event.index(marker)
    end = kern_event.index('\n}\n', start) + 3
    locked = kern_event[start:end]
    for token in ('knote_get_kq(kn)', 'kq->kq_p', 'proc_getpid(',
                  '*version = proc_pidversion(kq->kq_p);'):
        require(token in locked, f'locked owner helper lacks {token}')
    for forbidden in ('ip_mq_lock(', 'ip_mq_unlock(', 'proc_lock(',
                      'kqlock(', 'knote_lock(', 'lck_mtx_lock(',
                      'ip_reference(', 'proc_ref('):
        require(forbidden not in locked,
                f'locked owner helper takes {forbidden}')
    require('kn == NULL' in locked and 'pid == NULL' in locked and
            'version == NULL' in locked,
            'locked owner helper does not guard NULL inputs')

    marker = 'gta4l_knote_owner_string(int pid, int version, char *buffer, size_t size)'
    require(marker in kern_event, 'kern_event.c lacks the string helper')
    start = kern_event.index(marker)
    end = kern_event.index('\n}\n', start) + 3
    string = kern_event[start:end]
    require('p = proc_find(pid);' in string and
            'if (proc_pidversion(p) != version)' in string and
            'strlcpy(name, proc_best_name(p), sizeof(name));' in string,
            'owner name lacks a referenced generation-checked long-name lookup')
    require('snprintf(buffer, size, "%d:%.6s", pid, label)' in string and
            '(size_t)used >= size' in string and 'used > 12' in string,
            'owner string is not bounded to pid plus six name characters')
    require('strcmp(name, "containermanagerd") == 0' in string and
            'strcmp(name, "containermanagerd_system") == 0' in string and
            'label = "mcm-u";' in string and 'label = "mcm-s";' in string,
            'owner name does not distinguish exact container-manager names')
    return True



def _function(text, marker):
    start = text.index(marker)
    end = text.index('\n}\n', start) + 3
    return text[start:end]


def mutate_function(text, marker, old, new):
    """Replace text only inside one extracted function."""
    start = text.index(marker)
    end = text.index('\n}\n', start) + 3
    body = text[start:end]
    if old not in body:
        raise AssertionError(f'function lacks {old}')
    return text[:start] + body.replace(old, new, 1) + text[end:]


def check_detach_lifetime(ipc_pset, kern_event):
    """Pin the detach-before-free ordering the owner read relies on."""
    for marker in ('filt_wldetach_sync_ipc(struct knote *kn)',
                   'filt_portdetach(struct knote *kn)',
                   'filt_psetdetach(struct knote *kn)'):
        body = _function(ipc_pset, marker)
        require('filt_machport_turnstile_complete' in body,
                f'{marker} does not complete the sync-IPC linkage')
    complete = _function(
        ipc_pset, 'filt_machport_turnstile_complete_port(struct knote *kn, ipc_port_t port)')
    require('ip_mq_lock(port);' in complete and
            'PORT_SYNC_LINK_WORKLOOP_KNOTE' in complete and
            'ip_sync_inheritor_knote == kn' in complete and
            'ipc_port_adjust_special_reply_port_locked' in complete,
            'linkage is not cleared under the port lock before detach')
    drop = _function(kern_event, 'knote_drop(struct kqueue *kq, struct knote *kn,')
    require(drop.index('f_detach(kn)') < drop.index('knote_free(kn)'),
            'knote is freed before its detach clears the linkage')
    dealloc = _function(kern_event, 'kqueue_dealloc(struct kqueue *kq)')
    require(dealloc.index('knote_drop') < dealloc.index('kqueue_destroy'),
            'kqueue is destroyed before its knotes are dropped')
    return True


def mutate_locked_owner(kern_event, old, new):
    """Replace text only inside the locked-owner helper."""
    marker = 'gta4l_knote_owner_locked(struct knote *kn, int *pid, int *version)'
    start = kern_event.index(marker)
    end = kern_event.index('\n}\n', start) + 3
    locked = kern_event[start:end]
    if old not in locked:
        raise AssertionError(f'locked helper lacks {old}')
    return kern_event[:start] + locked.replace(old, new, 1) + kern_event[end:]


def move_lookup_outside_lock(thread):
    """Negative control: move the owner read before the port lock."""
    begin = thread.index('gta4l_thread_wait_class')
    end = thread.index('kern_return_t\nthread_info_internal')
    helper = thread[begin:end]
    match = re.search(
        r'\n(\s*owner_valid = gta4l_knote_owner_locked\([^;]+;)\n', helper)
    if not match:
        raise AssertionError('owner call not found for negative control')
    call = match.group(1)
    helper = helper[:match.start()] + '\n' + helper[match.end():]
    helper = helper.replace('ip_mq_lock(port);',
                            call + '\n\tip_mq_lock(port);', 1)
    return thread[:begin] + helper + thread[end:]

def main():
    root = args.source.resolve()
    kern_exec = read(root / 'bsd/kern/kern_exec.c')
    kern_exit = read(root / 'bsd/kern/kern_exit.c')
    bsd_init = read(root / 'bsd/kern/bsd_init.c')
    thread = read(root / 'osfmk/kern/thread.c')
    turnstile = read(root / 'osfmk/kern/turnstile.c')
    task_c = read(root / 'osfmk/kern/task.c')
    kern_event = read(root / 'bsd/kern/kern_event.c')
    ipc_pset = read(root / 'osfmk/ipc/ipc_pset.c')
    probe = read(args.board_probe)
    key_store = read(args.key_store_probe)

    # Both panic suffixes are built into 1024-byte objects.
    require('char line[1280];' in kern_exec,
            'deadline panic buffer is not 1280 bytes')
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

    # G3/G4: pair every conversion with its argument and render sentinels.
    check_summary_call(kern_exec)
    check_census(kern_exec, kern_event, task_c)
    check_inner_and_owner(kern_exec, bsd_init)
    fmt, _ = summary_call(kern_exec)
    for field in ('mem=%u', 'ml=%u', 'pg=%u', 'm0=%llu', 'm1=%s',
                  'j=%llu', 'w=%s', 'l=%s', 's2=%s', 'dsp=%s',
                  'pres=%s', 'abn4=%s', 'lc=%s/%s', 'lw=%s/%s', 'lo=%s',
                  'tramp=%llu', 'ln=%s', 'ls=%s', 'sbo=%s', 'brk=%s'):
        require(field in fmt, f'format lacks {field}')
    order = [fmt.index(field) for field in
             ('s2=%s', 'j=%llu', 'mem=%u', 'ml=%u', 'pg=%u', 'm0=%llu',
              'm1=%s', 'w=%s', 'l=%s', 'dsp=%s', 'pres=%s',
              'abn4=%s', 'lc=%s/%s', 'lo=%s', 'tramp=%llu',
              'ln=%s', 'ls=%s', 'sbo=%s', 'brk=%s')]
    require(order == sorted(order),
            'signal/jetsam/memory/wait/display/exit fields are out of order')
    require('snprintf(lc2, sizeof(lc2), "g");' in kern_exec,
            'lc2 does not mark a changed owner as g')
    require('gta4l_thread_turnstile_owner(threads[pick], pick_hint, &owner)' in kern_exec
            and 'gta4l_thread_turnstile_owner(thread_t thread, unsigned int hint'
            in turnstile,
            'lo= does not call the rechecked turnstile helper with its hint')
    require('(gta4l_tramp_aborts > 99) ? 99 : gta4l_tramp_aborts' in kern_exec,
            'tramp= is not bounded at two digits')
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
    # S5z16 raises the deadline buffer to 1280 bytes, so snprintf can emit 1279
    # characters. The fixed fields through bs= must fit; brk= stays last and
    # may truncate alone at its 360-byte maximum.
    fixed = S5Z_FIXTURE[:S5Z_FIXTURE.index(' brk=')]
    require(len(fixed) <= 1279,
            f'S5z16 fixed fields are {len(fixed)} characters, over 1279')
    require(' bs=' in fixed and fixed.index(' bs=') > fixed.index(' ls='),
            'bs= is not after ls= in the worst-case fixture')
    real_plus_new = 899 + len(' ln=c:1812e12f0/c:1812e12f0/m:3ef8') + \
        len(' ls=999k/999k/999k') + 28 + \
        len(' bs=c187:52k/3k,c35:1k/0;r=0;o=0;e=-') + \
        len(' tl=653:c:187e747a0/703:c:187e74690/753:-') + \
        len(' sbo=1>s0aw/1>f10n')
    require(real_plus_new < 1279,
            f'real S5z16 line with new fields is {real_plus_new}, over 1279')
    rendered = S5Z_FIXTURE[:1279]
    for needed in ('abn4=', 'lc=', 'lw=', 'lo=', 'tramp=', 'ln=',
                   'ls=', 'bs=', 'tl=', 'sbo=', 's2=', 'm1=', 'w=255/9/R/12345:backbo'):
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
    check_knote_owner(thread, kern_event)
    check_detach_lifetime(ipc_pset, kern_event)

    # S5z3 negative controls: each broken owner read must be rejected.
    try:
        check_knote_owner(move_lookup_outside_lock(thread), kern_event)
    except SystemExit:
        pass
    else:
        raise SystemExit('owner read outside the port lock was not rejected')
    try:
        check_knote_owner(thread.replace(
            'PORT_SYNC_LINK_WORKLOOP_KNOTE', 'PORT_SYNC_LINK_PORT'),
            kern_event)
    except SystemExit:
        pass
    else:
        raise SystemExit('missing state-2 owner check was not rejected')
    try:
        check_knote_owner(thread.replace(
            'ip_sync_inheritor_knote', 'ip_sync_inheritor_port'),
            kern_event)
    except SystemExit:
        pass
    else:
        raise SystemExit('wrong linkage field was not rejected')
    try:
        check_knote_owner(
            thread.replace('owner_pid, owner_version', 'ip_pid, owner_version', 1),
            kern_event)
    except SystemExit:
        pass
    else:
        raise SystemExit('stale ip_pid use was not rejected')
    try:
        check_knote_owner(
            thread,
            mutate_locked_owner(
                kern_event, 'kq = knote_get_kq(kn);',
                'kq = knote_get_kq(kn); proc_lock(kq->kq_p);'))
    except SystemExit:
        pass
    else:
        raise SystemExit('locked owner helper taking proc_lock was not '
                         'rejected')
    try:
        check_knote_owner(
            thread,
            kern_event.replace('"%d:%.6s"', '"%d:%.12s"', 1))
    except SystemExit:
        pass
    else:
        raise SystemExit('unbounded owner name was not rejected')
    try:
        check_knote_owner(thread.replace(
            'if ((state == PORT_SYNC_LINK_WORKLOOP_KNOTE) &&\n'
            '\t\t    (port->ip_sync_inheritor_knote != NULL)) {',
            'if (1) {', 1), kern_event)
    except SystemExit:
        pass
    else:
        raise SystemExit('unguarded state-2 owner read was not rejected')
    try:
        check_knote_owner(thread.replace(
            'if (owner_valid) {', 'if (1) {', 1), kern_event)
    except SystemExit:
        pass
    else:
        raise SystemExit('unguarded owner string was not rejected')
    try:
        check_knote_owner(thread.replace(
            'gta4l_knote_owner_string(owner_pid, owner_version,\n'
            '\t\t    service, service_size);',
            'gta4l_knote_owner_string(owner_pid, owner_version,\n'
            '\t\t    service, 256);', 1),
            kern_event)
    except SystemExit:
        pass
    else:
        raise SystemExit('wrong owner string size was not rejected')
    try:
        check_detach_lifetime(
            ipc_pset.replace(
                'filt_machport_turnstile_complete_port(kn, port);',
                '', 1), kern_event)
    except SystemExit:
        pass
    else:
        raise SystemExit('missing detach completion was not rejected')
    try:
        check_detach_lifetime(
            ipc_pset.replace(
                '\tip_mq_lock(port);\n\tif (port->ip_specialreply) {',
                '\tif (port->ip_specialreply) {', 1), kern_event)
    except SystemExit:
        pass
    else:
        raise SystemExit('detach without the port lock was not rejected')
    try:
        broken_drop = mutate_function(
            kern_event, 'knote_drop(struct kqueue *kq, struct knote *kn,',
            '\tknote_fops(kn)->f_detach(kn);\n', '')
        broken_drop = mutate_function(
            broken_drop, 'knote_drop(struct kqueue *kq, struct knote *kn,',
            '\tknote_free(kn);',
            '\tknote_free(kn);\n\tknote_fops(kn)->f_detach(kn);')
        check_detach_lifetime(ipc_pset, broken_drop)
    except SystemExit:
        pass
    else:
        raise SystemExit('knote free before detach was not rejected')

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
    # G3/G4 negative controls operate on the parsed pairs.
    fmt2, pairs2 = summary_pairs(kern_exec)
    def swap(index_a, index_b):
        changed = list(pairs2)
        a = list(changed[index_a]); b = list(changed[index_b])
        a[2], b[2] = b[2], a[2]
        changed[index_a] = tuple(a); changed[index_b] = tuple(b)
        return changed
    def pair_index(expression):
        return next(index for index, pair in enumerate(pairs2)
                    if pair[2] == expression)
    for left, right, why in (
            ('m1', 'alive_media', 'm1 before the a= flags'),
            ('mem_free', 'mem_wire', 'same-type mem_free/mem_wire swap'),
            ('dsp', 'pres', 'same-type dsp/pres swap')):
        index_a = pair_index(left)
        index_b = pair_index(right)
        try:
            check_pairs(fmt2, swap(index_a, index_b))
        except SystemExit:
            pass
        else:
            raise SystemExit(f'{why} was not rejected')

    print('PASS: fixed fields through bs= fit under 1279 characters (S5z17 '
          '1280-byte buffer) with worst-case 12-character wait labels, the '
          '1023-character S5x line and '
          '961-character S5y line are controls, the 360-byte trap record can '
          'truncate only itself, the peer read is reference-counted, '
          'single-port-locked, bounded and deadline-only, and the state-2 '
          'knote owner is read under the port lock with no lock or reference '
          'and named only after unlock; the one-hop census holds the task lock '
          'only for the bounded walk, releases every reference and is gated on '
          'a resolved state-2 owner')
    return 0


if __name__ == '__main__':
    sys.exit(main())
