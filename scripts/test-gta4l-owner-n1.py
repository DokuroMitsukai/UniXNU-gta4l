#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Compile the S5z15 owner n1/syscall helpers against a guarded process seam.

``gta4l_owner_n1_syscalls()`` and ``gta4l_format_compact()`` are compiled
unchanged from bsd/kern/kern_exec.c. The seam stands in for proc_find,
proc_rele, proc_pidversion, proc_task, the bounded thread walk, the wait-class
seam and the PC/LR reader. Null upcb, PID reuse, reference balance, the
compact formatter's saturation and the n1 choice are all exercised. Each
broken variant must fail through the seam's own message.

Source assertions cover the S5z15 fixes K3, K4 and K5, which live outside
the compiled helper. No kernel, image, seed or device is touched.
"""
import argparse
import importlib.util
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    'owner_seam', ROOT / 'scripts/test-gta4l-census-owner.py')
owner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(owner)

MARKER = 'gta4l_owner_n1_syscalls(int pid, int version, char *pc_out'
COMPACT = 'gta4l_format_compact(unsigned long long value'

SEAM = r'''
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stddef.h>
#define CHECK(x) do { if (!(x)) { \
    fprintf(stderr, "n1 seam: %s\n", #x); exit(1); } } while (0)
static size_t seam_strlcpy(char *d, const char *s, size_t n) {
    size_t len = strlen(s);
    if (n == 0) return len;
    memcpy(d, s, (len >= n) ? n - 1 : len);
    d[(len >= n) ? n - 1 : len] = '\0';
    return len;
}
#define strlcpy seam_strlcpy
typedef struct proc *proc_t;
typedef struct task *task_t;
typedef struct thread *thread_t;
#define PROC_NULL ((proc_t)0)
#define TASK_NULL ((task_t)0)
#define THREAD_NULL ((thread_t)0)
#define GTA4L_CENSUS_MAX 16
static int proc_live, proc_version_now, proc_has_task, proc_refs;
static unsigned int thread_count, thread_refs_now;
static int thread_waiting[8];
static char thread_pc[8][12], thread_lr[8][12];
static unsigned long long thread_u[8], thread_m[8];
static unsigned long long task_u, task_m;
static int pc_reader_calls, reader_mode;

proc_t proc_find(int pid) {
    if (!proc_live || pid != 77) return PROC_NULL;
    proc_refs++;
    return (proc_t)1;
}
void proc_rele(proc_t p) { (void)p; CHECK(proc_refs > 0); proc_refs--; }
int proc_pidversion(proc_t p) { (void)p; return proc_version_now; }
task_t proc_task(proc_t p) { (void)p; return proc_has_task ? (task_t)2 : TASK_NULL; }
unsigned int gta4l_task_thread_refs(task_t t, thread_t *out, unsigned int max,
    unsigned int *total) {
    unsigned int i;
    (void)t;
    CHECK(max >= thread_count);
    for (i = 0; i < thread_count; i++) {
        out[i] = (thread_t)(uintptr_t)(i + 1);
        CHECK(thread_refs_now < 100);
        thread_refs_now++;
    }
    *total = thread_count;
    return thread_count;
}
void gta4l_thread_wait_class(thread_t t, unsigned *hint, int *waiting,
    unsigned *cls, unsigned *link, char *service, size_t size,
    int *pid, int *version) {
    unsigned i = (unsigned)(uintptr_t)t - 1;
    (void)hint; (void)cls; (void)link; (void)service; (void)size;
    (void)pid; (void)version;
    if (i >= 8) { *waiting = 9; return; }
    *waiting = thread_waiting[i];
}
void gta4l_thread_user_pc_lr(thread_t t, char *pc, size_t pc_size,
    char *lr, size_t lr_size, unsigned long long *u, unsigned long long *m) {
    unsigned i = (unsigned)(uintptr_t)t - 1;
    pc_reader_calls++;
    CHECK(pc_size <= 12);
    CHECK(lr_size <= 12);
    if (i >= 8) return;
    if (reader_mode == 1) {
        snprintf(pc, pc_size, "%s", "");
        snprintf(lr, lr_size, "%s", "");
    } else if (reader_mode == 2) {
        snprintf(pc, pc_size, "%s", "-");
        snprintf(lr, lr_size, "%s", "-");
    } else {
        snprintf(pc, pc_size, "%s", thread_pc[i]);
        snprintf(lr, lr_size, "%s", thread_lr[i]);
    }
    *u = thread_u[i];
    *m = thread_m[i];
}
void gta4l_task_syscall_counts(task_t t, unsigned long long *u,
    unsigned long long *m) {
    (void)t;
    *u = task_u;
    *m = task_m;
}
void thread_deallocate(thread_t t) {
    (void)t;
    CHECK(thread_refs_now > 0);
    thread_refs_now--;
}
static void seam_setup(void) {
    unsigned i;
    proc_live = 1; proc_version_now = 5; proc_has_task = 1; proc_refs = 0;
    thread_count = 0; thread_refs_now = 0; pc_reader_calls = 0;
    reader_mode = 0;
    task_u = 100; task_m = 200;
    for (i = 0; i < 8; i++) {
        thread_waiting[i] = 1;
        snprintf(thread_pc[i], sizeof(thread_pc[i]), "c:%llx",
            (unsigned long long)(0x1812e12f0ULL + i));
        snprintf(thread_lr[i], sizeof(thread_lr[i]), "m:3ef8");
        thread_u[i] = 10; thread_m[i] = 20;
    }
}
extern struct gta4l_deadline_sample {
    int sb_owner_pid;
    int sb_owner_version;
} gta4l_first_sample;
struct gta4l_deadline_sample gta4l_first_sample;
'''

MAIN = r'''
int main(void) {
    char pc[12], lr[12], out[5];
    unsigned long long u, m;

    /* Compact formatter: plain, k-suffix and saturation. */
    seam_setup();
    gta4l_format_compact(0, out, sizeof(out));
    CHECK(!strcmp(out, "0"));
    gta4l_format_compact(9999, out, sizeof(out));
    CHECK(!strcmp(out, "9999"));
    gta4l_format_compact(10000, out, sizeof(out));
    CHECK(!strcmp(out, "10k"));
    gta4l_format_compact(999999, out, sizeof(out));
    CHECK(!strcmp(out, "999k"));
    gta4l_format_compact(2000000, out, sizeof(out));
    CHECK(!strcmp(out, "999k"));

    /* First not-waiting thread is named; task + thread counters are summed. */
    seam_setup();
    thread_count = 3;
    thread_waiting[0] = 1; thread_waiting[1] = 0; thread_waiting[2] = 1;
    CHECK(gta4l_owner_n1_syscalls(77, 5, pc, sizeof(pc), lr, sizeof(lr),
        &u, &m) == 1);
    CHECK(!strcmp(pc, "c:1812e12f1") && !strcmp(lr, "m:3ef8"));
    CHECK(u == 130 && m == 260);
    CHECK(proc_refs == 0 && thread_refs_now == 0);

    /* No not-waiting thread: both fields stay "-" but counters still sum. */
    seam_setup();
    thread_count = 2;
    CHECK(gta4l_owner_n1_syscalls(77, 5, pc, sizeof(pc), lr, sizeof(lr),
        &u, &m) == 1);
    CHECK(!strcmp(pc, "-") && !strcmp(lr, "-"));
    CHECK(u == 120 && m == 240 && proc_refs == 0 && thread_refs_now == 0);

    /* Null upcb: reader returns "-" for that thread (seam models it by pc "-"). */
    seam_setup();
    thread_count = 1; thread_waiting[0] = 0;
    snprintf(thread_pc[0], sizeof(thread_pc[0]), "-");
    CHECK(gta4l_owner_n1_syscalls(77, 5, pc, sizeof(pc), lr, sizeof(lr),
        &u, &m) == 1);
    CHECK(!strcmp(pc, "-") && proc_refs == 0 && thread_refs_now == 0);

    /* Pid floor, gone process, reused generation and no task. */
    seam_setup(); thread_count = 1;
    CHECK(gta4l_owner_n1_syscalls(1, 5, pc, sizeof(pc), lr, sizeof(lr),
        &u, &m) == 0 && proc_refs == 0);
    seam_setup(); proc_live = 0;
    CHECK(gta4l_owner_n1_syscalls(77, 5, pc, sizeof(pc), lr, sizeof(lr),
        &u, &m) == 0 && proc_refs == 0);
    seam_setup(); proc_version_now = 6;
    CHECK(gta4l_owner_n1_syscalls(77, 5, pc, sizeof(pc), lr, sizeof(lr),
        &u, &m) == 0 && proc_refs == 0);
    seam_setup(); proc_has_task = 0;
    CHECK(gta4l_owner_n1_syscalls(77, 5, pc, sizeof(pc), lr, sizeof(lr),
        &u, &m) == 0 && proc_refs == 0);

    /* Reader must be called for at least one thread in a positive sample. */
    seam_setup(); thread_count = 1; thread_waiting[0] = 0;
    CHECK(gta4l_owner_n1_syscalls(77, 5, pc, sizeof(pc), lr, sizeof(lr),
        &u, &m) == 1 && pc_reader_calls >= 1);

    /* K1: an empty pc/lr from the reader must not be published as n1. */
    seam_setup(); thread_count = 1; thread_waiting[0] = 0; reader_mode = 1;
    CHECK(gta4l_owner_n1_syscalls(77, 5, pc, sizeof(pc), lr, sizeof(lr),
        &u, &m) == 1);
    CHECK(!strcmp(pc, "-") && !strcmp(lr, "-"));
    CHECK(u == 110 && m == 220 && proc_refs == 0 && thread_refs_now == 0);
    reader_mode = 0;

    /* K4: a thread whose reader has no saved state still contributes its
     * syscall counters, while its pc/lr stay "-". */
    seam_setup(); thread_count = 1; thread_waiting[0] = 0; reader_mode = 2;
    CHECK(gta4l_owner_n1_syscalls(77, 5, pc, sizeof(pc), lr, sizeof(lr),
        &u, &m) == 1);
    CHECK(!strcmp(pc, "-") && u == 110 && m == 220);
    reader_mode = 0;

    /* K2: a caller-sized scratch buffer cannot overflow the local 12-byte
     * pc/lr; the seam rejects any size above 12. */
    seam_setup(); thread_count = 1; thread_waiting[0] = 0;
    {
        char big_pc[24], big_lr[24];
        CHECK(gta4l_owner_n1_syscalls(77, 5, big_pc, sizeof(big_pc),
            big_lr, sizeof(big_lr), &u, &m) == 1);
        CHECK(!strcmp(big_pc, "c:1812e12f0"));
    }
    return 0;
}
'''

CONTROLS = (
    ('version-check-dropped',
     'if (proc_pidversion(p) != version) {',
     'if (((void)version, 0)) {'),
    ('reused-release-dropped',
     'if (proc_pidversion(p) != version) {\n\t\tproc_rele(p);',
     'if (proc_pidversion(p) != version) {\n\t\t(void)p;'),
    ('no-task-release-dropped',
     'if (task == TASK_NULL) {\n\t\tproc_rele(p);',
     'if (task == TASK_NULL) {\n\t\t(void)p;'),
    ('thread-release-dropped',
     '\t\tthread_deallocate(threads[i]);\n\t}\n\t*unix_out = unix_calls;',
     '\t\t(void)threads[i];\n\t}\n\t*unix_out = unix_calls;'),
    ('n1-pick-dropped',
     "if ((waiting == 0) && (pc[0] != '\\0') &&\n\t\t    (strcmp(pc, \"-\") != 0) &&",
     "if (0 && (waiting == 0) && (pc[0] != '\\0') &&\n\t\t    (strcmp(pc, \"-\") != 0) &&"),
    ('compact-saturation-dropped',
     'snprintf(out, size, "999k");',
     'snprintf(out, size, "%llu", value);'),
    ('k2-caller-size-restored',
     'gta4l_thread_user_pc_lr(threads[i], pc, sizeof(pc),\n\t\t\t    lr, sizeof(lr), &u, &m);',
     'gta4l_thread_user_pc_lr(threads[i], pc, pc_size,\n\t\t\t    lr, lr_size, &u, &m);'),
    ('k1-empty-check-dropped',
     "if ((waiting == 0) && (pc[0] != '\\0') &&\n\t\t    (strcmp(pc, \"-\") != 0) &&",
     'if ((waiting == 0) &&\n\t\t    (strcmp(pc, "-") != 0) &&'),
    ('k5-early-release-dropped',
     '\tproc_rele(p);\n\tfor (i = 0; i < count; i++) {',
     '\t(void)p;\n\tfor (i = 0; i < count; i++) {'),
)


def compile_and_run(compiler, work, name, source):
    unit = work / (name + '.c')
    executable = work / name
    unit.write_text(source)
    build = subprocess.run(compiler + ['-std=c11', '-Wall', '-Wextra', '-Werror',
                                      '-Wno-address', str(unit), '-o', str(executable)],
                           capture_output=True, text=True, timeout=60)
    if build.returncode:
        raise SystemExit(name + ': compilation failed, not a runtime control:\n'
                         + build.stdout + build.stderr)
    return subprocess.run([str(executable)], capture_output=True, text=True, timeout=10)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=owner.SOURCE)
    parser.add_argument('--require', action='store_true',
                        help='require the helpers in candidate source')
    args = parser.parse_args()
    text = (args.source / 'bsd/kern/kern_exec.c').read_text()
    sleh_text = (args.source / 'osfmk/arm64/sleh.c').read_text()
    for needle in (
        'int n1_ok;',
        'gta4l_first_sample.n1_ok = gta4l_owner_n1_syscalls(',
        'strlcpy(gta4l_first_sample.n1_pc, "-",',
        'char pc2[12] = "-", lr2[12] = "-";',
        'gta4l_first_sample_valid && gta4l_first_sample.n1_ok &&',
        'snprintf(ls, sizeof(ls), "g/g/%s", de_buf);',
    ):
        if needle not in text:
            raise SystemExit('K3 source assertion missing: ' + needle)
    for stale in ('static char gta4l_pc2', 'static unsigned long long gta4l_du'):
        if stale in text:
            raise SystemExit('K3 stale global still present: ' + stale)
    helper = owner.function(sleh_text, 'gta4l_thread_user_pc_lr(thread_t thread',
                            'void')
    if helper.index('thread->syscalls_unix') > helper.index('get_user_regs(thread)'):
        raise SystemExit('K4: syscall counters must be read before get_user_regs')
    if 'snprintf(pc_out, pc_size, "-")' not in helper:
        raise SystemExit('K4/K1: sleh must write "-" on an early return')
    n1 = owner.function(text, MARKER, 'static int')
    if n1.rindex('proc_rele(p);') > n1.index('for (i = 0; i < count; i++)'):
        raise SystemExit('K5: proc_rele must run before the thread loop')
    if "char pc[12] = \"-\", lr[12] = \"-\";\n\t\tint waiting = 9;" not in n1:
        raise SystemExit('K1: pc/lr must be reinitialized for every thread')
    summary = owner.function(text, 'gta4l_build_summary(char *buffer',
                             'static void')
    if summary.index('de = (now.emmc_requests') > summary.index(
            'if (sb_owner_pid > 0) {'):
        raise SystemExit('K3: de must be sampled independently of sb_owner_pid')
    if 'if (gta4l_first_sample_valid) {\n\t\tgta4l_format_compact(de,' \
            ' de_buf, sizeof(de_buf));\n\t}' not in summary:
        raise SystemExit('K3: de must be formatted only with a first sample')
    helpers = owner.function(text, MARKER, 'static int') + '\n' + \
        owner.function(text, COMPACT, 'static void')
    compiler = shlex.split(os.environ.get('CC', 'cc'))
    with tempfile.TemporaryDirectory(prefix='gta4l-owner-n1-') as directory:
        work = Path(directory)
        result = compile_and_run(compiler, work, 'positive',
                                 SEAM + '\n' + helpers + '\n' + MAIN)
        if result.returncode:
            raise SystemExit('positive n1 test failed:\n' + result.stdout + result.stderr)
        rejected = []
        for name, old, new in CONTROLS:
            if helpers.count(old) != 1:
                raise SystemExit(f'{name}: mutation site not unique ({helpers.count(old)})')
            result = compile_and_run(compiler, work, name,
                                     SEAM + '\n' + helpers.replace(old, new, 1) + '\n' + MAIN)
            if result.returncode == 0 or 'n1 seam:' not in result.stderr:
                raise SystemExit(f'{name}: missing seam rejection\n{result.stdout}{result.stderr}')
            rejected.append(name)
    print('PASS owner n1/syscall helpers: first non-waiting thread, null upcb, '
          'pid floor/gone/reused/no-task, counter sum, compact k formatter; '
          f'runtime controls rejected: {", ".join(rejected)}')


if __name__ == '__main__':
    main()
