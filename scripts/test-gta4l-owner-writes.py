#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Compile the S5z12 owner logical-writes helper against a guarded process seam.

``gta4l_owner_logical_mib()`` is compiled unchanged from bsd/kern/kern_exec.c.
The seam stands in for proc_find/proc_rele, proc_pidversion, proc_task and the
kernel's get_task_logical_writes. It fails when the task is used after its
process reference was released (the helper must read the ledger first), when a
process reference leaks, and when the generation check or saturation is
dropped. Each broken variant must fail through the seam's own message. No
kernel, image, seed or device is touched.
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

MARKER = 'gta4l_owner_logical_mib(int pid'

SEAM = r'''
#include <stdbool.h>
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
static int proc_live, proc_version_now, proc_has_task, proc_refs, task_valid;
static uint64_t fake_bytes;
proc_t proc_find(int pid) {
    if (!proc_live || (pid != 77 && pid != 1)) return PROC_NULL;
    proc_refs++;
    task_valid = 1;
    return (proc_t)1;
}
void proc_rele(proc_t p) { (void)p; CHECK(proc_refs > 0); proc_refs--; task_valid = 0; }
int proc_pidversion(proc_t p) { (void)p; return proc_version_now; }
task_t proc_task(proc_t p) { (void)p; return proc_has_task ? (task_t)2 : TASK_NULL; }
uint64_t get_task_logical_writes(task_t t, bool external) {
    (void)external;
    CHECK(t == (task_t)2 && task_valid);
    return fake_bytes;
}
static void seam_setup(void) {
    proc_live = 1; proc_version_now = 5; proc_has_task = 1; proc_refs = 0;
    task_valid = 0; fake_bytes = 0;
}
'''

MAIN = r'''
int main(void) {
    unsigned long long mib = 99;

    /* Live owner, same generation: MiB from the ledger bytes. */
    seam_setup(); fake_bytes = 5ULL * 1048576ULL + 123ULL;
    CHECK(gta4l_owner_logical_mib(77, 5, &mib) == 1 && mib == 5 && proc_refs == 0);

    /* Saturation at 99999 MiB. */
    seam_setup(); fake_bytes = 200000ULL * 1048576ULL;
    CHECK(gta4l_owner_logical_mib(77, 5, &mib) == 1 && mib == 99999 && proc_refs == 0);

    /* Pid floor: launchd is never sampled. */
    seam_setup(); mib = 99;
    CHECK(gta4l_owner_logical_mib(1, 5, &mib) == 0 && mib == 0 && proc_refs == 0);

    /* Process gone. */
    seam_setup(); proc_live = 0; mib = 99;
    CHECK(gta4l_owner_logical_mib(77, 5, &mib) == 0 && mib == 0 && proc_refs == 0);

    /* PID reused: generation differs, reference released. */
    seam_setup(); proc_version_now = 6; mib = 99;
    CHECK(gta4l_owner_logical_mib(77, 5, &mib) == 0 && mib == 0 && proc_refs == 0);

    /* No task: reference released. */
    seam_setup(); proc_has_task = 0; mib = 99;
    CHECK(gta4l_owner_logical_mib(77, 5, &mib) == 0 && mib == 0 && proc_refs == 0);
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
    ('release-before-ledger-read',
     '\tbytes = get_task_logical_writes(task, false);\n\tproc_rele(p);\n',
     '\tproc_rele(p);\n\tbytes = get_task_logical_writes(task, false);\n'),
    ('final-release-dropped',
     '\tbytes = get_task_logical_writes(task, false);\n\tproc_rele(p);\n',
     '\tbytes = get_task_logical_writes(task, false);\n'),
    ('saturation-dropped',
     '\tif (*mib > 99999ULL) {\n\t\t*mib = 99999ULL;\n\t}\n',
     ''),
)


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
                        help='require the helper in candidate source; never self-apply')
    args = parser.parse_args()
    kern_exec = (args.source / 'bsd/kern/kern_exec.c').read_text()
    if MARKER not in kern_exec:
        raise SystemExit('candidate source lacks gta4l_owner_logical_mib')
    body = owner.function(kern_exec, MARKER, 'static int')
    compiler = shlex.split(os.environ.get('CC', 'cc'))
    with tempfile.TemporaryDirectory(prefix='gta4l-owner-writes-') as directory:
        work = Path(directory)
        result = compile_and_run(compiler, work, 'positive', body)
        if result.returncode:
            raise SystemExit('positive owner-writes test failed:\n' + result.stdout + result.stderr)
        rejected = []
        for name, old, new in CONTROLS:
            if body.count(old) != 1:
                raise SystemExit(f'{name}: mutation site not unique ({body.count(old)})')
            result = compile_and_run(compiler, work, name, body.replace(old, new, 1))
            if result.returncode == 0 or 'owner seam:' not in result.stderr:
                raise SystemExit(f'{name}: missing seam rejection\n{result.stdout}{result.stderr}')
            rejected.append(name)
    print('PASS owner logical writes: live, saturation, pid floor, gone, reused, '
          'no-task, reference balance, ledger read before release; runtime controls '
          f'rejected: {", ".join(rejected)}')


if __name__ == '__main__':
    main()
