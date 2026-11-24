#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Compile the S5z11 turnstile-owner helper against a guarded lock seam.

The helper body is compiled unchanged from osfmk/kern/turnstile.c. The seam
checks the lock order that matters: a waitq lock is never taken while a thread
lock is held, and a thread lock may be taken under the waitq lock (waitq ->
thread).  A one-shot hook runs inside the unlocked window between the first
thread read and the waitq lock, so the generation, waiting-turnstile, and hint
rechecks are exercised.  Every turnstile and owner reference taken must be
released by the helper or by its caller.  Default mode applies nothing;
``--require`` checks candidate source that must already contain the helper.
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

MARKER = 'gta4l_thread_turnstile_owner(thread_t thread'

SEAM = r'''
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stddef.h>
#define CHECK(x) do { if (!(x)) { \
    fprintf(stderr, "owner seam: %s\n", #x); exit(1); } } while (0)
#define TH_WAIT 1
#define TH_WAKING 2
#define WQT_TURNSTILE 2
#define TURNSTILE_INHERITOR_NULL NULL
#define TURNSTILE_INHERITOR_THREAD 0x4
#define TURNSTILE_INHERITOR_TURNSTILE 0x8
#define TURNSTILE_INHERITOR_WORKQ 0x40
#define TURNSTILE_NULL NULL
#define THREAD_NULL NULL
#define ts_inheritor ts_waitq.inh
typedef int spl_t;
typedef unsigned int turnstile_update_flags_t;
typedef void *turnstile_inheritor_t;
struct waitq { int type; void *inh; };
struct turnstile {
    struct waitq ts_waitq;
    turnstile_update_flags_t ts_inheritor_flags;
    uint32_t gen;
    int refs;
};
typedef struct turnstile *turnstile_t;
struct waitq_ref { struct waitq *wq_q; };
struct thread { unsigned state; unsigned block_hint; int refs; struct waitq_ref waitq; void *task; };
typedef struct thread *thread_t;
static bool thread_locked, waitq_locked;
static int splsched_depth;
static void (*window_hook)(void);
static uint32_t turnstile_get_gencount(turnstile_t t) { return t->gen; }
spl_t splsched(void) { CHECK(!waitq_locked); splsched_depth++; return 0; }
void splx(spl_t s) { (void)s; splsched_depth--; }
void thread_lock(thread_t t) { CHECK(!thread_locked); (void)t; thread_locked = true; }
void thread_unlock(thread_t t) { CHECK(thread_locked); (void)t; thread_locked = false; }
void thread_reference(thread_t t) { CHECK(t->refs > 0); t->refs++; }
void thread_deallocate(thread_t t) { CHECK(t->refs > 0 && !thread_locked); t->refs--; }
bool waitq_is_null(struct waitq_ref q) { return q.wq_q == NULL; }
int waitq_type(struct waitq_ref q) { return q.wq_q->type; }
#define waitq_to_turnstile(w) ((turnstile_t)(w))
void waitq_lock(struct waitq *q) {
    CHECK(!thread_locked && !waitq_locked);
    (void)q;
    if (window_hook != NULL) {
        void (*hook)(void) = window_hook;
        window_hook = NULL;
        hook();
    }
    waitq_locked = true;
}
void waitq_unlock(struct waitq *q) { (void)q; CHECK(waitq_locked); waitq_locked = false; }
void turnstile_reference(turnstile_t t) { CHECK(t->refs > 0); t->refs++; }
void turnstile_deallocate_safe(turnstile_t t) { CHECK(t->refs > 0); t->refs--; }
#define GTA4L_SEAM_THREAD_MAX 4
static struct thread owners[GTA4L_SEAM_THREAD_MAX];
static struct thread waiters[GTA4L_SEAM_THREAD_MAX];
static struct turnstile turnstiles[GTA4L_SEAM_THREAD_MAX];
static void seam_setup(void) {
    memset(owners, 0, sizeof(owners)); memset(waiters, 0, sizeof(waiters));
    memset(turnstiles, 0, sizeof(turnstiles));
    thread_locked = waitq_locked = false; splsched_depth = 0;
    window_hook = NULL;
    for (unsigned i = 0; i < GTA4L_SEAM_THREAD_MAX; i++) {
        owners[i].refs = 1; waiters[i].refs = 1; turnstiles[i].refs = 1;
        turnstiles[i].ts_waitq.type = WQT_TURNSTILE;
    }
}
static void seam_balanced(void) {
    CHECK(!thread_locked && !waitq_locked && splsched_depth == 0);
    for (unsigned i = 0; i < GTA4L_SEAM_THREAD_MAX; i++) {
        CHECK(owners[i].refs == 1 && waiters[i].refs == 1 && turnstiles[i].refs == 1);
    }
}
'''

MAIN = r'''
static void bump_generation(void) { turnstiles[0].gen++; }
static void retarget_waiter(void) { waiters[0].waitq.wq_q = &turnstiles[1].ts_waitq; }
static void change_hint(void) { waiters[0].block_hint = 0x10; }

int main(void) {
    thread_t owner;
    int kind;

    /* 1. User-lock wait; thread inheritor owners[0]. */
    seam_setup();
    waiters[0].state = TH_WAIT; waiters[0].block_hint = 0x0a;
    waiters[0].waitq.wq_q = &turnstiles[0].ts_waitq;
    turnstiles[0].ts_inheritor = &owners[0];
    turnstiles[0].ts_inheritor_flags = TURNSTILE_INHERITOR_THREAD;
    kind = gta4l_thread_turnstile_owner(&waiters[0], 0x0a, &owner);
    CHECK(kind == 1 && owner == &owners[0] && owners[0].refs == 2);
    owners[0].refs--;                 /* caller releases the owner */
    seam_balanced();

    /* 2. Workloop sync wait; workqueue inheritor, sentinel must not be read. */
    seam_setup();
    waiters[1].state = TH_WAIT; waiters[1].block_hint = 0x10;
    waiters[1].waitq.wq_q = &turnstiles[1].ts_waitq;
    turnstiles[1].ts_inheritor = &owners[2];
    turnstiles[1].ts_inheritor_flags = TURNSTILE_INHERITOR_WORKQ;
    owner = THREAD_NULL;
    kind = gta4l_thread_turnstile_owner(&waiters[1], 0x10, &owner);
    CHECK(kind == 2 && owner == THREAD_NULL && owners[2].refs == 1);
    seam_balanced();

    /* 3. Turnstile-chained inheritor. */
    seam_setup();
    waiters[2].state = TH_WAIT; waiters[2].block_hint = 0x0a;
    waiters[2].waitq.wq_q = &turnstiles[2].ts_waitq;
    turnstiles[2].ts_inheritor = &turnstiles[3];
    turnstiles[2].ts_inheritor_flags = TURNSTILE_INHERITOR_TURNSTILE;
    owner = THREAD_NULL;
    kind = gta4l_thread_turnstile_owner(&waiters[2], 0x0a, &owner);
    CHECK(kind == 3 && owner == THREAD_NULL);
    seam_balanced();

    /* 4. Turnstile with no inheritor at all. */
    seam_setup();
    waiters[2].state = TH_WAIT; waiters[2].block_hint = 0x0a;
    waiters[2].waitq.wq_q = &turnstiles[2].ts_waitq;
    owner = THREAD_NULL;
    kind = gta4l_thread_turnstile_owner(&waiters[2], 0x0a, &owner);
    CHECK(kind == 5 && owner == THREAD_NULL);
    seam_balanced();

    /* 5. Not waiting, or waking: no inheritor is read, no reference leaks. */
    seam_setup();
    waiters[3].state = 0; waiters[3].block_hint = 0x0a;
    waiters[3].waitq.wq_q = &turnstiles[3].ts_waitq;
    kind = gta4l_thread_turnstile_owner(&waiters[3], 0x0a, &owner);
    CHECK(kind == 0 && owner == THREAD_NULL && turnstiles[3].refs == 1);
    seam_balanced();
    seam_setup();
    waiters[3].state = TH_WAIT | TH_WAKING; waiters[3].block_hint = 0x0a;
    waiters[3].waitq.wq_q = &turnstiles[3].ts_waitq;
    turnstiles[3].ts_inheritor = &owners[3];
    turnstiles[3].ts_inheritor_flags = TURNSTILE_INHERITOR_THREAD;
    kind = gta4l_thread_turnstile_owner(&waiters[3], 0x0a, &owner);
    CHECK(kind == 0 && owner == THREAD_NULL && owners[3].refs == 1);
    seam_balanced();

    /* 6. Hint at the first read differs from the one the caller observed. */
    seam_setup();
    waiters[3].state = TH_WAIT; waiters[3].block_hint = 0x10;
    waiters[3].waitq.wq_q = &turnstiles[3].ts_waitq;
    turnstiles[3].ts_inheritor = &owners[3];
    turnstiles[3].ts_inheritor_flags = TURNSTILE_INHERITOR_THREAD;
    kind = gta4l_thread_turnstile_owner(&waiters[3], 0x0a, &owner);
    CHECK(kind == 0 && owner == THREAD_NULL && owners[3].refs == 1);
    seam_balanced();

    /* 7. Turnstile generation changes in the unlocked window: inconclusive. */
    seam_setup();
    waiters[0].state = TH_WAIT; waiters[0].block_hint = 0x0a;
    waiters[0].waitq.wq_q = &turnstiles[0].ts_waitq;
    turnstiles[0].ts_inheritor = &owners[0];
    turnstiles[0].ts_inheritor_flags = TURNSTILE_INHERITOR_THREAD;
    window_hook = bump_generation;
    owner = THREAD_NULL;
    kind = gta4l_thread_turnstile_owner(&waiters[0], 0x0a, &owner);
    CHECK(kind == 4 && owner == THREAD_NULL && owners[0].refs == 1);
    seam_balanced();

    /* 8. Waiter moves to another turnstile in the window: inconclusive. */
    seam_setup();
    waiters[0].state = TH_WAIT; waiters[0].block_hint = 0x0a;
    waiters[0].waitq.wq_q = &turnstiles[0].ts_waitq;
    turnstiles[0].ts_inheritor = &owners[0];
    turnstiles[0].ts_inheritor_flags = TURNSTILE_INHERITOR_THREAD;
    turnstiles[1].ts_inheritor = &owners[1];
    turnstiles[1].ts_inheritor_flags = TURNSTILE_INHERITOR_THREAD;
    window_hook = retarget_waiter;
    owner = THREAD_NULL;
    kind = gta4l_thread_turnstile_owner(&waiters[0], 0x0a, &owner);
    CHECK(kind == 4 && owner == THREAD_NULL && owners[0].refs == 1 && owners[1].refs == 1);
    seam_balanced();

    /* 9. Waiter's hint changes in the window: inconclusive. */
    seam_setup();
    waiters[0].state = TH_WAIT; waiters[0].block_hint = 0x0a;
    waiters[0].waitq.wq_q = &turnstiles[0].ts_waitq;
    turnstiles[0].ts_inheritor = &owners[0];
    turnstiles[0].ts_inheritor_flags = TURNSTILE_INHERITOR_THREAD;
    window_hook = change_hint;
    owner = THREAD_NULL;
    kind = gta4l_thread_turnstile_owner(&waiters[0], 0x0a, &owner);
    CHECK(kind == 4 && owner == THREAD_NULL && owners[0].refs == 1);
    seam_balanced();

    /* 10. Null thread is harmless. */
    seam_setup();
    CHECK(gta4l_thread_turnstile_owner(THREAD_NULL, 0x0a, &owner) == 0 && owner == THREAD_NULL);
    seam_balanced();
    return 0;
}
'''

# Variants that must fail at run time (compiled, then rejected by the seam).
# Each old string must occur exactly once in the helper body.
CONTROLS = (
    ('lock-order-held',
     '\tthread_unlock(thread);\n\tif (ts == TURNSTILE_NULL) {',
     '\tif (ts == TURNSTILE_NULL) {'),
    ('missing-turnstile-release',
     '\tturnstile_deallocate_safe(ts);\n', ''),
    ('missing-owner-reference',
     '\t\t\tthread_reference(*owner);\n', ''),
    ('kind-ignores-flags',
     'if ((flags & TURNSTILE_INHERITOR_THREAD) != 0 && inheritor != TURNSTILE_INHERITOR_NULL) {',
     'if (inheritor != TURNSTILE_INHERITOR_NULL) {'),
    ('waiting-check-dropped',
     '((thread->state & TH_WAKING) == 0) &&', '1 &&'),
    ('generation-recheck-dropped',
     'if ((gencount != turnstile_get_gencount(ts)) ||', 'if (((void)gencount, 0) ||'),
    ('waiter-identity-recheck-dropped',
     '\t    (waitq_to_turnstile(thread->waitq.wq_q) != ts) ||\n', ''),
    ('hint-recheck-dropped',
     '((unsigned int)thread->block_hint != hint)) {', '(((void)hint, 0) != 0)) {'),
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
    turnstile_c = (args.source / 'osfmk/kern/turnstile.c').read_text()
    if MARKER not in turnstile_c:
        raise SystemExit('candidate source lacks gta4l_thread_turnstile_owner in turnstile.c')
    body = owner.function(turnstile_c, MARKER, 'int')
    compiler = shlex.split(os.environ.get('CC', 'cc'))
    with tempfile.TemporaryDirectory(prefix='gta4l-owner-lock-') as directory:
        work = Path(directory)
        result = compile_and_run(compiler, work, 'positive', body)
        if result.returncode:
            raise SystemExit('positive owner-lock test failed:\n' + result.stdout + result.stderr)
        rejected = []
        for name, old, new in CONTROLS:
            if body.count(old) != 1:
                raise SystemExit(f'{name}: mutation site not unique ({body.count(old)})')
            result = compile_and_run(compiler, work, name, body.replace(old, new, 1))
            if result.returncode == 0 or 'owner seam:' not in result.stderr:
                raise SystemExit(f'{name}: missing seam rejection\n{result.stdout}{result.stderr}')
            rejected.append(name)
    print('PASS turnstile owner helper: inheritor kinds, not-waiting, waking, '
          'hint mismatch, null input, unlocked-window generation/waiter/hint changes, '
          'lock order and reference balance; runtime controls rejected: '
          f'{", ".join(rejected)}')


if __name__ == '__main__':
    main()
