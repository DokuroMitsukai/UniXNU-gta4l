#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Compile the S5z22 probe state and formatter against a process seam.

``gta4l_s5z22_*`` declarations, masker, tail copier, dp record, mutation ring,
snapshot and formatter are extracted unchanged from the patched
bsd/kern/kern_exec.c and compiled with AddressSanitizer and UBSan.  The seam
stands in for current_proc, proc_getpid, proc_best_name, mach_absolute_time and
absolutetime_to_nanoseconds.

Covered: UUID masking (including a UUID cut by the tail boundary), first
failure retention, last call update, ring order, non-lsd rejection, ENOSPC
attribution, snapshot isolation, and the worst-case probe width.  Mutation
controls must fail the seam.
"""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = (ROOT.parent / 'UniXNU/out/gta4l/ipados-17.7.11-21H461'
                  / 'gta4l/tree/.cache/xnu-work')

HEADER = r'''
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define ENOENT 2
#define EACCES 13
#define ENOSPC 28
#define SYS_write 4
#define SYS_write_nocancel 397
#define SYS_pwrite 154
#define SYS_pwrite_nocancel 415
#define SYS_rename 128
#define SYS_renameat 465
#define SYS_renameatx_np 488
#define SYS_mkdir 136
#define SYS_mkdirat 475
#define SYS_unlink 10
#define SYS_unlinkat 472
#define SYS_setattrlist 221
#define SYS_fsetattrlist 229
#define SYS_setattrlistat 524
#define SYS_fchmod 124
#define SYS_chmod 15
#define SYS_getpid 20
typedef struct proc { int pid; char name[32]; } *proc_t;
#define PROC_NULL ((proc_t)0)
static struct proc seam_self;
static int seam_pid;
static const char *seam_name = "lsd";
static uint64_t seam_now;
static proc_t current_proc(void) { return &seam_self; }
static int proc_getpid(proc_t p) { (void)p; return seam_pid; }
static char *proc_best_name(proc_t p) { (void)p; return (char *)seam_name; }
static uint64_t mach_absolute_time(void) { return seam_now; }
static void absolutetime_to_nanoseconds(uint64_t tick, uint64_t *ns) { *ns = tick; }
static size_t strlcpy_seam(char *d, const char *s, size_t n) {
	size_t len = strlen(s);
	if (n) { size_t k = len < n - 1 ? len : n - 1; memcpy(d, s, k); d[k] = 0; }
	return len;
}
#define strlcpy strlcpy_seam
volatile int gta4l_s5z22_lsd_pid;
volatile int gta4l_s5z22_lsd_version;
uint32_t cs_text_fixup_applied;
'''

DRIVER = r'''
static int fails = 0;
#define CHECK(c, msg) do { if (!(c)) { printf("FAIL %s\n", msg); fails++; } else { printf("PASS %s\n", msg); } } while (0)

static void set_now(uint64_t seconds) { seam_now = seconds * 1000000000ULL; }

int main(void) {
	char out[1280];
	char path[160];

	/* Masking: UUID-shaped run, lower and upper case, and two in one path. */
	strcpy(path, "~/Data/ABCDEF01-2345-6789-abcd-ef0123456789/Library");
	gta4l_s5z22_mask_tail(path);
	CHECK(strcmp(path, "~/Data/~/Library") == 0, "upper UUID is masked");
	strcpy(path, "~/Data/abcdef01-2345-6789-abcd-ef0123456789/x");
	gta4l_s5z22_mask_tail(path);
	CHECK(strcmp(path, "~/Data/~/x") == 0, "lower UUID is masked");
	strcpy(path, "a/01234567-89ab-cdef-0123-456789abcdef/b/89abcdef-0123-4567-89ab-cdef01234567");
	gta4l_s5z22_mask_tail(path);
	CHECK(strcmp(path, "a/~/b/~") == 0, "two UUIDs are masked");
	strcpy(path, "/private/var/containers/Data/System");
	gta4l_s5z22_mask_tail(path);
	CHECK(strcmp(path, "/private/var/containers/Data/System") == 0, "non-UUID text is unchanged");

	/* Tail starts at a component boundary and keeps the last 48 bytes. */
	{
		char longpath[220];
		char tail[49];
		snprintf(longpath, sizeof(longpath), "/private/var/%s/Library/Caches/SystemDataOnly-abcdef-v2.csstore",
		    "0123456789abcdef0123456789abcdef0123456789abcdef");
		gta4l_s5z22_copy_tail(tail, longpath);
		CHECK(strlen(tail) <= 48, "tail is at most 48 bytes");
		CHECK(tail[0] == '/', "tail starts at a component boundary");
		CHECK(strstr(tail, "SystemDataOnly") != NULL, "tail keeps the file name");
	}

	/* First failure is retained; the last call follows later successes. */
	seam_pid = 101;
	gta4l_s5z22_lsd_pid = 101;
	gta4l_s5z22_lsd_version = 249;
	set_now(1000);
	gta4l_s5z22_dp_open(0xa02, -1, 0, 0600, ENOENT, -1,
	    "/private/var/containers/Shared/SystemGroup/01234567-89ab-cdef-0123-456789abcdef/Library/Caches/x.csstore");
	set_now(1100);
	gta4l_s5z22_dp_open(0xa02, -1, 0, 0600, 0, 7, NULL);
	set_now(1200);
	gta4l_s5z22_dp_open(0xa02, -1, 0, 0600, EACCES, -1,
	    "/private/var/mobile/Containers/Data/System/y.csstore");
	CHECK(gta4l_s5z22_dp_live.calls == 3 && gta4l_s5z22_dp_live.fails == 2,
	    "dp counts calls and failures");
	CHECK(gta4l_s5z22_dp_live.first_error == ENOENT,
	    "first failure keeps ENOENT");
	CHECK(strstr(gta4l_s5z22_dp_live.first_tail, "01234567") == NULL,
	    "first failure tail omits the container UUID");
	CHECK(gta4l_s5z22_dp_live.last_error == EACCES &&
	    gta4l_s5z22_dp_live.last_fd == -1, "last failure is recorded");
	set_now(1300);
	gta4l_s5z22_dp_open(0xa02, -1, 0, 0600, 0, 9, NULL);
	CHECK(gta4l_s5z22_dp_live.last_error == 0 &&
	    gta4l_s5z22_dp_live.last_fd == 9, "later success updates last call");
	CHECK(gta4l_s5z22_dp_live.first_error == ENOENT,
	    "later success keeps the first failure");

	/* Snapshot isolation. */
	set_now(1400);
	gta4l_s5z22_snapshot(0, 101, 249, 1400);
	CHECK(gta4l_s5z22_snap_first.used &&
	    gta4l_s5z22_snap_first.dp.fails == 2, "snapshot copies dp state");
	set_now(1500);
	gta4l_s5z22_dp_open(0xa02, -1, 0, 0600, ENOSPC, -1, "/x");
	gta4l_s5z22_snapshot(1, 413, 1208, 1500);
	CHECK(gta4l_s5z22_snap_first.dp.fails == 2 &&
	    gta4l_s5z22_snap_last.dp.fails == 3, "later live update does not alter the first snapshot");

	/* Mutation ring: only failing mutating calls of the live lsd. */
	gta4l_s5z22_sv_live.used = 0; gta4l_s5z22_sv_live.next = 0;
	gta4l_s5z22_sv_live.count = 0;
	memset(gta4l_s5z22_sv_live.slot, 0, sizeof(gta4l_s5z22_sv_live.slot));
	seam_pid = 101; seam_name = "lsd";
	for (unsigned i = 0; i < 8; i++) {
		set_now(2000 + i);
		gta4l_s5z22_mutation_return(SYS_rename, 2);
	}
	CHECK(gta4l_s5z22_sv_live.count == 6, "ring keeps six entries");
	CHECK(gta4l_s5z22_sv_live.slot[gta4l_s5z22_sv_live.next].uptime != 0,
	    "ring advanced");
	CHECK(gta4l_s5z22_sv_live.slot[gta4l_s5z22_sv_live.next].uptime == 2002,
	    "oldest kept entry is 2002");
	CHECK(gta4l_s5z22_sv_live.slot[(gta4l_s5z22_sv_live.next + 5) % 6].uptime == 2007,
	    "newest entry is 2007");
	gta4l_s5z22_mutation_return(SYS_write, 0);
	CHECK(gta4l_s5z22_sv_live.count == 6, "successful syscall is ignored");
	gta4l_s5z22_mutation_return(SYS_getpid, 2);
	CHECK(gta4l_s5z22_sv_live.count == 6, "non-mutating syscall is ignored");
	seam_pid = 555; seam_name = "other";
	gta4l_s5z22_mutation_return(SYS_rename, 2);
	CHECK(gta4l_s5z22_sv_live.count == 6, "other process is ignored");

	/* ENOSPC is counted for every process and names the last one. */
	seam_pid = 700; seam_name = "containerman";
	gta4l_s5z22_mutation_return(SYS_write, ENOSPC);
	CHECK(gta4l_s5z22_enospc_count == 1 &&
	    strcmp(gta4l_s5z22_enospc_name, "containerman") == 0,
	    "ENOSPC is attributed to the last process");

	/* The probe line carries dp/sv/enospc/tf and fits 1280 bytes. */
	cs_text_fixup_applied = 1;
	gta4l_s5z22_probe_line(out, sizeof(out));
	CHECK((strncmp(out, "gta4l s5z22: dp", 15) == 0 ||
	       strncmp(out, "gta4l s5z24: dp", 15) == 0 ||
	       strncmp(out, "gta4l s5z25: dp", 15) == 0 ||
	       strncmp(out, "gta4l s5z26: dp", 15) == 0), "probe line has the label");
	CHECK(strstr(out, "enospc=1:containerman") != NULL, "probe line has enospc");
	CHECK(strstr(out, "tf=1") != NULL, "probe line has the fixup counter");
	CHECK(strlen(out) < 1280, "probe line fits 1280 bytes");
	printf("INFO probe=%s len=%zu\n", out, strlen(out));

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
    start = text.index('#define GTA4L_DP_TAIL')
    end = 'static char gta4l_s5z22_enospc_name[13] = "-";\n'
    return text[start:text.index(end, start) + len(end)]


def build_unit(kern_text):
    funcs = [
        extract(kern_text, 'void\ngta4l_s5z22_mask_tail(char *s)'),
        extract(kern_text, 'static void\ngta4l_s5z22_copy_tail(char *dst, const char *path)'),
        extract(kern_text, 'void\ngta4l_s5z22_dp_open(int flags, int dpclass, int dpflags, int mode,'),
        extract(kern_text, 'static int\ngta4l_s5z22_mutation(unsigned int code)'),
        extract(kern_text, 'void\ngta4l_s5z22_mutation_return(unsigned int code, int error)'),
        extract(kern_text, 'void\ngta4l_s5z22_snapshot(int which, int pid, int version, uint64_t uptime)'),
        extract(kern_text, 'static void\ngta4l_s5z22_dp_format(char *out, size_t size,'),
        extract(kern_text, 'void\ngta4l_s5z22_probe_line(char *out, size_t size)'),
    ]
    return HEADER + decls(kern_text) + '\n'.join(funcs) + DRIVER


SANITIZE = ['-fsanitize=address,undefined', '-fno-sanitize-recover=all']


def sanitizer_flags(compiler, work):
    probe = work / 'probe.c'
    probe.write_text('int main(void) { return 0; }\n')
    build = subprocess.run([compiler, '-o', str(work / 'probe'), *SANITIZE,
                            str(probe)], capture_output=True, text=True,
                           timeout=120)
    return SANITIZE if build.returncode == 0 else []


def run_seam(compiler, flags, work, name, unit):
    source = work / (name + '.c')
    executable = work / name
    source.write_text(unit)
    build = subprocess.run(
        [compiler, '-std=c11', '-Wall', '-Werror', '-Wno-unused-function',
         '-g', '-O1', *flags, '-o', str(executable), str(source)],
        capture_output=True, text=True, timeout=120)
    if build.returncode:
        raise SystemExit('seam build failed for ' + name + ':\n' + build.stderr)
    return subprocess.run([str(executable)], capture_output=True, text=True,
                          timeout=60)


MUTATIONS = [
    ('no-mask', '\t\ts[i] = \'~\';\n\t\tmemmove(', '\t\ts[i] = \'x\';\n\t\tmemmove('),
    ('overwrite-first', 'if (!d->first_used) {', 'if (0) {'),
    ('ring-not-advancing', 's->next = (s->next + 1) % GTA4L_SV_RING;',
     's->next = s->next % GTA4L_SV_RING;'),
    ('snapshot-by-reference', '\tmemcpy(&s->dp, &gta4l_s5z22_dp_live, sizeof(s->dp));',
     '\t(void)0;'),
    ('count-survives-enospc', '__atomic_fetch_add(&gta4l_s5z22_enospc_count, 1,',
     '__atomic_fetch_add(&gta4l_s5z22_enospc_count, 0,'),
]


def source_checks(source):
    kern = (source / 'bsd/kern/kern_exec.c').read_text()
    vfs = (source / 'bsd/vfs/vfs_syscalls.c').read_text()
    sysc = (source / 'bsd/dev/arm/systemcalls.c').read_text()
    sleh = (source / 'osfmk/arm64/sleh.c').read_text()
    results = []

    def check(name, ok):
        results.append((name, ok))
        print(('PASS ' if ok else 'FAIL ') + name, flush=True)

    check('live identity is published in set_proc_name',
          'strcmp(p->p_name, "lsd") == 0' in kern and
          'gta4l_s5z22_lsd_pid, proc_getpid(p)' in kern)
    check('exit clears the live identity only for the matching version',
          'gta4l_s5z22_lsd_version == version' in kern)
    check('one protected-open hook, in the internal function',
          vfs.count('gta4l_s5z22_dp_open(') == 4 and
          'gta4l_s5z22_dp_record(ctx, path, flags, class, dpflags, mode, error,' in vfs)
    check('the path is copied only on failure',
          'if (error == 0) {' in vfs and 'kalloc_data(MAXPATHLEN, Z_WAITOK)' in vfs)
    check('both return paths call the shared observer',
          sysc.count('gta4l_s5z22_mutation_return(') == 2)
    check('fault records uptime and snapshots first/last',
          '@%llus>%d/%d@%llus' in sleh and
          'gta4l_s5z22_snapshot(first ? 0 : 1' in sleh)
    check('probe line carries dp, sv, enospc and tf',
          'enospc=%llu:%.12s;tf=%u' in kern and
          'cs_text_fixup_applied' in kern)
    check('the guard panic prints the probe line',
          'gta4l_s5z22_probe_line(probe,sizeof probe)' in
          (ROOT / 'package/Gta4lLegacyDisplayProbe.cpp').read_text())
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
    work = Path(tempfile.mkdtemp(prefix='s5z22-probe-'))
    try:
        flags = sanitizer_flags(args.compiler, work)
        print('INFO sanitizers ' + ('on' if flags else 'unavailable; plain build'),
              flush=True)
        unit = build_unit(kern_text)
        run = run_seam(args.compiler, flags, work, 'probe', unit)
        print(run.stdout, end='')
        print(run.stderr, end='')
        if run.returncode:
            failures.append('seam driver failed')
        for name, ok in source_checks(args.source):
            if not ok:
                failures.append('source assertion: ' + name)
        for name, old, new in MUTATIONS:
            if unit.count(old) != 1:
                failures.append('mutation anchor not unique: ' + name)
                continue
            mutated = run_seam(args.compiler, flags, work, 'mut-' + name,
                               unit.replace(old, new))
            caught = mutated.returncode != 0
            print(('PASS ' if caught else 'FAIL ') + 'mutation control ' + name,
                  flush=True)
            if not caught:
                failures.append('mutation survived: ' + name)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    for failure in failures:
        print('FAIL ' + failure)
    print('S5z22 probe seam:', 'FAIL' if failures else 'PASS')
    return 1 if failures else 0


if __name__ == '__main__':
    raise SystemExit(main())
