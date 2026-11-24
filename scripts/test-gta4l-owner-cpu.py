#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Compile the S5z11 owner CPU helpers against a guarded process seam.

``gta4l_owner_cpu_seconds()`` and ``gta4l_format_cpu()`` are compiled unchanged
from bsd/kern/kern_exec.c.  The seam stands in for proc_find/proc_rele,
proc_pidversion, proc_task and recount_task_times, and counts every process
reference, so a leaked reference, a reused PID, a missing task, a dropped
PID floor and a dropped saturation cap each fail a check.  The changed-owner
"g" marker is a summary-level rule and is checked by the panic-bound test.
No kernel, image, seed or device is touched.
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

SEAM = r'''
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stddef.h>
#define CHECK(x) do { if (!(x)) { \
    fprintf(stderr, "owner seam: %s\n", #x); exit(1); } } while (0)
typedef struct proc *proc_t;
typedef struct task *task_t;
#define PROC_NULL ((proc_t)0)
#define TASK_NULL ((task_t)0)
struct recount_times_mach { uint64_t rtm_user, rtm_system; };
static int proc_live;
static int proc_version_now;
static int proc_has_task;
static int proc_refs;
static uint64_t fake_ticks;
proc_t proc_find(int pid) {
    if (!proc_live || (pid != 77 && pid != 1)) return PROC_NULL;
    proc_refs++;
    return (proc_t)1;
}
void proc_rele(proc_t p) { (void)p; CHECK(proc_refs > 0); proc_refs--; }
int proc_pidversion(proc_t p) { (void)p; return proc_version_now; }
task_t proc_task(proc_t p) { (void)p; return proc_has_task ? (task_t)2 : TASK_NULL; }
struct recount_times_mach recount_task_times(task_t t) {
    struct recount_times_mach r;
    (void)t;
    r.rtm_user = fake_ticks;
    r.rtm_system = 0;
    return r;
}
void absolutetime_to_nanoseconds(uint64_t abstime, uint64_t *result) { *result = abstime; }
static void seam_setup(void) {
    proc_live = 1; proc_version_now = 5; proc_has_task = 1; proc_refs = 0;
    fake_ticks = 0;
}
'''

MAIN = r'''
int main(void) {
    unsigned long long s = 99;
    char out[12];

    /* Live owner, same generation: seconds from user + system ticks. */
    seam_setup(); fake_ticks = 3000000000ULL;
    CHECK(gta4l_owner_cpu_seconds(77, 5, &s) == 1 && s == 3 && proc_refs == 0);

    /* Pid floor: pid 1 (launchd) is never sampled. */
    seam_setup(); s = 99;
    CHECK(gta4l_owner_cpu_seconds(1, 5, &s) == 0 && s == 0 && proc_refs == 0);

    /* Process gone. */
    seam_setup(); proc_live = 0; s = 99;
    CHECK(gta4l_owner_cpu_seconds(77, 5, &s) == 0 && s == 0 && proc_refs == 0);

    /* PID reused: generation differs, reference released. */
    seam_setup(); proc_version_now = 6; s = 99;
    CHECK(gta4l_owner_cpu_seconds(77, 5, &s) == 0 && s == 0 && proc_refs == 0);

    /* No task: reference released. */
    seam_setup(); proc_has_task = 0; s = 99;
    CHECK(gta4l_owner_cpu_seconds(77, 5, &s) == 0 && s == 0 && proc_refs == 0);

    /* Saturation at 9999 seconds. */
    seam_setup(); fake_ticks = 20000ULL * 1000000000ULL;
    CHECK(gta4l_owner_cpu_seconds(77, 5, &s) == 1 && s == 9999 && proc_refs == 0);

    /* Format: unavailable and available values. */
    gta4l_format_cpu(0, 42, out, sizeof(out));
    CHECK(strcmp(out, "-") == 0);
    gta4l_format_cpu(1, 42, out, sizeof(out));
    CHECK(strcmp(out, "42") == 0);
    gta4l_format_cpu(1, 9999, out, sizeof(out));
    CHECK(strcmp(out, "9999") == 0);
    return 0;
}
'''

# Variants that must fail at run time through the seam.  Each old string must
# occur exactly once in the extracted helper bodies.
CONTROLS = (
    ('mismatch-release-dropped',
     'if (proc_pidversion(p) != version) {\n\t\tproc_rele(p);',
     'if (proc_pidversion(p) != version) {\n\t\t(void)p;'),
    ('version-check-dropped',
     'if (proc_pidversion(p) != version) {',
     'if (((void)version, 0)) {'),
    ('pid-floor-dropped',
     'if (pid <= 1) {\n\t\treturn 0;\n\t}\n\tp = proc_find(pid);',
     'if (pid < 0) {\n\t\treturn 0;\n\t}\n\tp = proc_find(pid);'),
    ('saturation-dropped',
     '*seconds = 9999ULL;', '*seconds = *seconds + 0;'),
    ('task-release-dropped',
     'if (task == TASK_NULL) {\n\t\tproc_rele(p);', 'if (task == TASK_NULL) {\n\t\t(void)p;'),
)

CPU_MARKER = 'gta4l_owner_cpu_seconds(int pid'
FORMAT_MARKER = 'gta4l_format_cpu(int ok'


def compile_and_run(compiler, work, name, body):
    unit = work / (name + '.c')
    executable = work / name
    unit.write_text(SEAM + '\n' + body + '\n' + MAIN)
    build = subprocess.run(compiler + ['-std=c11', '-Wall', '-Wextra', '-Werror',
                                      str(unit), '-o', str(executable)],
                           capture_output=True, text=True, timeout=60)
    if build.returncode:
        raise SystemExit(name + ': compilation failed, not a runtime control:\n'
                         + build.stdout + build.stderr)
    return subprocess.run([str(executable)], capture_output=True, text=True, timeout=10)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=owner.SOURCE)
    parser.add_argument('--require', action='store_true',
                        help='require the helpers in candidate source; never self-apply')
    args = parser.parse_args()
    kern_exec = (args.source / 'bsd/kern/kern_exec.c').read_text()
    if CPU_MARKER not in kern_exec or FORMAT_MARKER not in kern_exec:
        raise SystemExit('candidate source lacks the S5z11 owner CPU helpers')
    body = (owner.function(kern_exec, CPU_MARKER, 'static int') + '\n' +
            owner.function(kern_exec, FORMAT_MARKER, 'static void'))
    compiler = shlex.split(os.environ.get('CC', 'cc'))
    with tempfile.TemporaryDirectory(prefix='gta4l-owner-cpu-') as directory:
        work = Path(directory)
        result = compile_and_run(compiler, work, 'positive', body)
        if result.returncode:
            raise SystemExit('positive owner CPU test failed:\n' + result.stdout + result.stderr)
        rejected = []
        for name, old, new in CONTROLS:
            if body.count(old) != 1:
                raise SystemExit(f'{name}: mutation site not unique ({body.count(old)})')
            result = compile_and_run(compiler, work, name, body.replace(old, new, 1))
            if result.returncode == 0 or 'owner seam:' not in result.stderr:
                raise SystemExit(f'{name}: missing seam rejection\n{result.stdout}{result.stderr}')
            rejected.append(name)
    print('PASS owner CPU helpers: live, pid floor, gone, reused, no-task, '
          'saturation, format; reference balance; runtime controls rejected: '
          f'{", ".join(rejected)}')


if __name__ == '__main__':
    main()
