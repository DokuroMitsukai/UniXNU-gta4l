#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Compile the S5z16 BSD completion counters against a process seam.

``gta4l_bsd_completion()``, ``gta4l_bsd_arm()``, ``gta4l_bsd_format()`` and
``gta4l_format_compact()`` are extracted unchanged from the patched
bsd/kern/kern_exec.c and compiled with AddressSanitizer and UBSan. The seam
stands in for current_proc, proc_pid, proc_pidversion and the os_atomic
operations. Each completion goes through the hook pointer that
unix_syscall_return() calls, so the hook path itself is exercised.

Covered: exactly-once counting, identity mismatch, unarmed state, ERESTART,
EJUSTRETURN, errno buckets, out-of-range codes, top-three ordering with ties,
the none case and the worst-case summary bound. Mutation controls must fail
the seam, and source assertions pin the hook call site and summary field.

No kernel, image, seed or device is touched.
"""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = ROOT.parent / 'UniXNU/out/gta4l/ipados-17.7.11-21H461/gta4l/tree/.cache/xnu-work'

HEADER = r'''
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define ERESTART (-1)
#define EJUSTRETURN (-2)
typedef struct proc { int unused; } *proc_t;
#define PROC_NULL ((proc_t)0)
static struct proc seam_self;
static int seam_pid = 0, seam_version = 0, seam_has_proc = 1;
static proc_t current_proc(void) { return seam_has_proc ? &seam_self : PROC_NULL; }
static int proc_pid(proc_t p) { (void)p; return seam_pid; }
static int proc_pidversion(proc_t p) { (void)p; return seam_version; }
#define relaxed 0
#define acquire 0
#define release 0
#define os_atomic_load(p, m) __atomic_load_n((p), __ATOMIC_SEQ_CST)
#define os_atomic_store(p, v, m) __atomic_store_n((p), (v), __ATOMIC_SEQ_CST)
#define os_atomic_inc(p, m) ((void)__atomic_add_fetch((p), 1, __ATOMIC_SEQ_CST))
void (*gta4l_bsd_completion_hook)(unsigned int, int) = NULL;
'''

DRIVER = r'''
static int fails = 0;
#define CHECK(c, msg) do { if (!(c)) { printf("FAIL %s\n", msg); fails++; } else { printf("PASS %s\n", msg); } } while (0)
static void complete(unsigned int code, int err) {
	if (gta4l_bsd_completion_hook != NULL) {
		gta4l_bsd_completion_hook(code, err);
	}
}
static int seam_ok = 1;
static void format(char *out, size_t size) {
	gta4l_bsd_format(out, size, seam_ok);
}
int main(void) {
	char out[80];

	/* Unarmed: completions are ignored and the summary reads "-". */
	gta4l_bsd_completion(5, 0);
	CHECK(gta4l_bsd_done[5] == 0, "unarmed completion is ignored");
	format(out, sizeof(out));
	CHECK(strcmp(out, "-") == 0, "unarmed summary is dash");

	/* Armed: exactly one count per completion; ERESTART is a restart. */
	seam_pid = 7; seam_version = 3;
	gta4l_bsd_arm(7, 3);
	complete(5, 0); complete(5, 0);
	complete(5, ERESTART);
	CHECK(gta4l_bsd_done[5] == 3, "three completions counted once each");
	CHECK(gta4l_bsd_fail[5] == 0, "ERESTART is not a failure");
	CHECK(gta4l_bsd_restart == 1, "ERESTART is counted as a restart");

	/* Identity mismatch: no count, summary reports g. */
	seam_pid = 8;
	seam_ok = 0;
	complete(5, 0);
	CHECK(gta4l_bsd_done[5] == 3, "other pid is not counted");
	format(out, sizeof(out));
	CHECK(strcmp(out, "g") == 0, "identity mismatch summary is g");
	seam_ok = 1;
	seam_pid = 7;

	/* Pid reuse with a new version is also a mismatch. */
	seam_version = 4;
	complete(5, 0);
	CHECK(gta4l_bsd_done[5] == 3, "other pidversion is not counted");
	seam_version = 3;

	/* EJUSTRETURN completes successfully; errno 2 is a failure bucket. */
	complete(5, EJUSTRETURN);
	CHECK(gta4l_bsd_done[5] == 4 && gta4l_bsd_fail[5] == 0, "EJUSTRETURN is success");
	complete(6, 2);
	CHECK(gta4l_bsd_done[6] == 1 && gta4l_bsd_fail[6] == 1, "errno 2 counts done and fail");
	CHECK(gta4l_bsd_errno[2] == 1, "errno 2 lands in its bucket");

	/* A valid high code is counted (515 ulock_wait); codes above 599 and
	 * errnos above 127 are unbucketed. */
	complete(515, 0);
	CHECK(gta4l_bsd_done[515] == 1, "valid code 515 is counted");
	complete(700, 0);
	CHECK(gta4l_bsd_unbucketed == 1, "code above 599 is unbucketed");
	complete(6, 200);
	CHECK(gta4l_bsd_fail[6] == 2 && gta4l_bsd_unbucketed == 2, "errno 200 is unbucketed");
	complete(6, 105);
	CHECK(gta4l_bsd_errno[105] == 1, "errno 105 (EOWNERDEAD) is bucketed");

	/* A dead proc reference is ignored. */
	seam_has_proc = 0;
	complete(6, 0);
	CHECK(gta4l_bsd_done[6] == 3, "PROC_NULL is ignored");
	seam_has_proc = 1;

	seam_ok = 0;
	format(out, sizeof(out));
	CHECK(strcmp(out, "g") == 0, "identity loss summary is g");
	seam_ok = 1;
	format(out, sizeof(out));
	CHECK(strcmp(out, "c5:4/0,c6:3/3,c515:1/0;r=1;o=2;e=2:1") == 0, "summary lists top codes, buckets and errno");

	/* Ties keep the lower code first. */
	gta4l_bsd_arm(7, 3);
	complete(9, 0); complete(4, 0); complete(9, 0); complete(4, 0);
	format(out, sizeof(out));
	CHECK(strcmp(out, "c4:2/0,c9:2/0;r=0;o=0;e=-") == 0, "ties keep the lower code first");

	/* No completions yet: none, with the buckets still shown. */
	gta4l_bsd_arm(7, 3);
	format(out, sizeof(out));
	CHECK(strcmp(out, "none;r=0;o=0;e=-") == 0, "no completions reads none");

	/* Worst case: every count saturated, must fit the 80-byte field. */
	{
		unsigned int i;

		for (i = 1; i <= 3; i++) {
			gta4l_bsd_done[i] = 18446744073709551615ULL;
			gta4l_bsd_fail[i] = 18446744073709551615ULL;
		}
		gta4l_bsd_errno[63] = 18446744073709551615ULL;
		gta4l_bsd_restart = 18446744073709551615ULL;
		gta4l_bsd_unbucketed = 18446744073709551615ULL;
		format(out, sizeof(out));
		CHECK(strlen(out) < 80, "worst-case summary fits 80 bytes");
		printf("INFO worst=%s len=%zu\n", out, strlen(out));
	}
	/* S5z16 timeline: slots print as sec:pc, identity loss as g, unset as -. */
	gta4l_tl[0].state = 0; gta4l_tl[1].state = 0; gta4l_tl[2].state = 0;
	gta4l_timeline_format(out, sizeof(out));
	CHECK(strcmp(out, "0:-/0:-/0:-") == 0, "unset timeline keeps slot positions");
	gta4l_tl[0].up = 653; gta4l_tl[0].state = 1; strcpy(gta4l_tl[0].pc, "c:187e747a0");
	gta4l_tl[1].up = 703; gta4l_tl[1].state = 3; strcpy(gta4l_tl[1].pc, "-");
	gta4l_tl[2].up = 753; gta4l_tl[2].state = 2; strcpy(gta4l_tl[2].pc, "-");
	gta4l_timeline_format(out, sizeof(out));
	CHECK(strcmp(out, "653:c:187e747a0/703:?/753:g") == 0, "timeline lists pc, no-usable-pc and identity loss");
	gta4l_tl[0].up = 99999; gta4l_tl[1].up = 99999; gta4l_tl[2].up = 99999;
	gta4l_tl[0].state = 1; gta4l_tl[1].state = 1; gta4l_tl[2].state = 1;
	strcpy(gta4l_tl[0].pc, "c:fffffffff"); strcpy(gta4l_tl[1].pc, "c:fffffffff"); strcpy(gta4l_tl[2].pc, "c:fffffffff");
	gta4l_timeline_format(out, sizeof(out));
	CHECK(strlen(out) < 64, "worst-case timeline fits tl[64]");
	printf("%s\n", fails ? "SEAM FAIL" : "SEAM PASS");
	return fails ? 1 : 0;
}
'''


def extract(text, marker):
    start = text.index(marker)
    brace = text.index('{', start)
    depth = 0
    for index in range(brace, len(text)):
        if text[index] == '{':
            depth += 1
        elif text[index] == '}':
            depth -= 1
            if depth == 0:
                return text[start:index + 1] + '\n'
    raise SystemExit('unterminated function: ' + marker)


def decls(text):
    start = text.index('#define GTA4L_BSD_CODES')
    end_marker = 'static int gta4l_bsd_version = 0;\n'
    return text[start:text.index(end_marker, start) + len(end_marker)]


def timeline_decls(text):
    start = text.index('#define GTA4L_TL_SLOTS')
    end = 'static struct gta4l_tl_sample gta4l_tl[GTA4L_TL_SLOTS];\n'
    return text[start:text.index(end, start) + len(end)]


def build_unit(kern_text):
    funcs = [
        extract(kern_text, 'static void\ngta4l_timeline_format(char *out, size_t size)'),
        extract(kern_text, 'static void\ngta4l_format_compact(unsigned long long value'),
        extract(kern_text, 'static void\ngta4l_bsd_completion(unsigned int code, int error)'),
        extract(kern_text, 'static void\ngta4l_bsd_arm(int pid, int version)'),
        extract(kern_text, 'static void\ngta4l_bsd_format(char *out, size_t size, int ok)'),
    ]
    return HEADER + decls(kern_text) + timeline_decls(kern_text) + '\n'.join(funcs) + DRIVER


SANITIZE = ['-fsanitize=address,undefined', '-fno-sanitize-recover=all']


def sanitizer_flags(compiler, work):
    probe = work / 'probe.c'
    probe.write_text('int main(void) { return 0; }\n')
    build = subprocess.run([compiler, '-o', str(work / 'probe'), *SANITIZE, str(probe)],
                           capture_output=True, text=True, timeout=120)
    return SANITIZE if build.returncode == 0 else []


def run_seam(compiler, flags, work, name, unit):
    source = work / (name + '.c')
    executable = work / name
    source.write_text(unit)
    build = subprocess.run(
        [compiler, '-std=c11', '-Wall', '-Werror', '-Wno-unused-function', '-g', '-O1', *flags,
         '-o', str(executable), str(source)],
        capture_output=True, text=True, timeout=120)
    if build.returncode:
        raise SystemExit('seam build failed for ' + name + ':\n' + build.stderr)
    return subprocess.run([str(executable)], capture_output=True, text=True, timeout=60)


MUTATIONS = [
    ('drop-pid-identity', '(proc_pid(p) != gta4l_bsd_pid) ||', '0 ||'),
    ('drop-version-identity', '(proc_pidversion(p) != gta4l_bsd_version)) {', '0) {'),
    ('erestart-as-failure', 'if (error == ERESTART) {', 'if (0) {'),
    ('ejustreturn-as-failure', '(error != 0) && (error != EJUSTRETURN)', '(error != 0)'),
    ('double-count', 'os_atomic_inc(&gta4l_bsd_done[code], relaxed);',
     'os_atomic_inc(&gta4l_bsd_done[code], relaxed); os_atomic_inc(&gta4l_bsd_done[code], relaxed);'),
    ('no-code-bound', 'if (code >= GTA4L_BSD_CODES) {', 'if (0) {'),
    ('unarmed-counts', 'if ((os_atomic_load(&gta4l_bsd_armed, acquire) == 0) ||',
     'if ((0) ||'),
]


def source_checks(source):
    kern = (source / 'bsd/kern/kern_exec.c').read_text()
    sysc = (source / 'bsd/dev/arm/systemcalls.c').read_text()
    results = []

    def check(name, ok):
        results.append((name, ok))
        print(('PASS ' if ok else 'FAIL ') + name, flush=True)

    flat = ' '.join(sysc.split())
    hook = ('gta4l_bsd_completion_hook((unsigned int)uthread->syscall_code,'
            ' error);')
    check('exactly one observer call site, in the shared return helper',
          flat.count('gta4l_bsd_completion_hook(') == 1 and
          flat.index(hook) > flat.index('arm_prepare_syscall_return(const struct sysent *callp, '
                                         'struct arm_saved_state *state, uthread_t uthread, int error) {') and
          flat.index(hook) < flat.index('if (is_saved_state32(state)) {',
                                        flat.index(hook)))
    check('observer runs before the 32/64 return dispatch',
          flat.index(hook) < flat.index('if (is_saved_state32(state)) {',
                                        flat.index('arm_prepare_syscall_return(const struct sysent *callp, '
                                                   'struct arm_saved_state *state, uthread_t uthread, int error) {')))
    check('both return paths call the shared helper once each',
          flat.count('arm_prepare_syscall_return(callp, state, uthread, error)') == 1 and
          flat.count('arm_prepare_syscall_return(callp, regs, uthread, error)') == 1)
    check('tables cover syscalls.master 555 and ELAST 106',
          '#define GTA4L_BSD_CODES 600' in kern and
          '#define GTA4L_BSD_ERRNOS 128' in kern)
    check('arming resolves lsd by name and pidversion, not the reply owner',
          'gta4l_proc_ident_named("lsd", &lsd_pid, &lsd_version)' in kern and
          'gta4l_first_sample.sb_owner_pid, owner_name' not in kern)
    check('bs=, tl= and sbo= sit after ls= and before the trap record',
          '"ln=%s ls=%s bs=%s tl=%s sbo=%s brk=%s",' in kern and
          'ln, ls, bs, tl, sbo, brk);' in kern)
    check('timeline is gated on the armed identity only',
          'os_atomic_load(&gta4l_bsd_armed, acquire) == 0)) {' in kern and
          'os_atomic_store(&s->state, 1, release);' in kern)
    check('timeline samples are clamped to five digits and scheduled between the samples',
          '99999u :' in kern and 'GTA4L_TL_SLOTS + 1u' in kern)
    check('deadline panic line buffer is 1280 bytes',
          'char line[1280];' in kern and 'char line[1024];' not in kern)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--source', type=Path, default=DEFAULT_SOURCE)
    parser.add_argument('--compiler', default='cc')
    args = parser.parse_args()

    kern_text = (args.source / 'bsd/kern/kern_exec.c').read_text()
    if shutil.which(args.compiler) is None:
        raise SystemExit('compiler not found: ' + args.compiler)
    failures = []
    work = Path(tempfile.mkdtemp(prefix='s5z16-bsd-'))
    try:
        flags = sanitizer_flags(args.compiler, work)
        print('INFO sanitizers ' + ('on' if flags else 'unavailable; plain build with the seam checks'),
              flush=True)
        unit = build_unit(kern_text)
        run = run_seam(args.compiler, flags, work, 'bsd-counts', unit)
        print(run.stdout, end='')
        if run.returncode:
            failures.append('seam driver failed: ' + run.stderr[-400:])
        for name, ok in source_checks(args.source):
            if not ok:
                failures.append('source assertion: ' + name)
        for name, old, new in MUTATIONS:
            if unit.count(old) != 1:
                failures.append('mutation anchor not unique: ' + name)
                continue
            mutated = run_seam(args.compiler, flags, work, 'mut-' + name, unit.replace(old, new))
            caught = mutated.returncode != 0
            print(('PASS ' if caught else 'FAIL ') + 'mutation control ' + name, flush=True)
            if not caught:
                failures.append('mutation survived: ' + name)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    for failure in failures:
        print('FAIL ' + failure)
    print('S5z16 BSD counter seam:', 'FAIL' if failures else 'PASS')
    return 1 if failures else 0


if __name__ == '__main__':
    raise SystemExit(main())
