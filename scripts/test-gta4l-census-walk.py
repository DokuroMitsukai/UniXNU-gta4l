#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Compile the applied census helper and measure its actual list traversal.

The host seam supplies locks, thread references and a guarded task queue. It
does not model XNU scheduling or prove kernel ABI compatibility. Every broken
variant must compile and then fail the runtime checks, not merely a token pin.
"""
import argparse
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT.parent / 'UniXNU/out/gta4l/ipados-17.7.11-21H461'
          '/gta4l/tree/.cache/xnu-work')

PRELUDE = r'''
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

typedef struct thread *thread_t;
typedef struct task *task_t;
struct thread { thread_t next; unsigned int refs; };
struct task { bool active; unsigned int thread_count; thread_t threads; };
#define TASK_NULL NULL
static bool locked;
static unsigned int visits, budget, references, locks, unlocks;
#define CHECK(x) do { if (!(x)) { \
    fprintf(stderr, "census seam: %s\n", #x); exit(1); } } while (0)

void task_lock(task_t task) {
    CHECK(task != NULL && !locked); locked = true; ++locks;
}
void task_unlock(task_t task) {
    CHECK(task != NULL && locked); locked = false; ++unlocks;
}
thread_t visit(thread_t thread) {
    CHECK(locked);
    if (thread != NULL) { ++visits; CHECK(visits <= budget); }
    return thread;
}
#define queue_iterate(queue, thread, type, field) \
    for ((thread) = visit(*(queue)); (thread) != NULL; \
         (thread) = visit((thread)->next))
void thread_reference(thread_t thread) {
    CHECK(locked && thread != NULL); ++thread->refs; ++references;
}
void thread_deallocate(thread_t thread) {
    CHECK(!locked && thread != NULL && thread->refs == 1); --thread->refs;
}
'''

MAIN = r'''
static void scenario(unsigned int size, unsigned int max, bool active) {
    struct thread nodes[4096] = {{0}};
    thread_t held[33];
    struct task task = {active, size, size ? &nodes[0] : NULL};
    unsigned int total = 777;
    unsigned int want = active ? (size < max ? size : max) : 0;
    for (unsigned int i = 0; i < size; ++i) {
        nodes[i].next = i + 1 < size ? &nodes[i + 1] : NULL;
    }
    for (unsigned int i = 0; i < 33; ++i) {
        held[i] = (thread_t)(uintptr_t)1;
    }
    visits = references = locks = unlocks = 0;
    locked = false; budget = want;
    unsigned int count = gta4l_task_thread_refs(&task, held, max, &total);
    CHECK(!locked && locks == 1 && unlocks == 1);
    CHECK(count == want && visits == want && references == want);
    CHECK(total == (active ? size : 0));
    for (unsigned int i = 0; i < want; ++i) {
        CHECK(held[i] == &nodes[i] && nodes[i].refs == 1);
        thread_deallocate(held[i]);
    }
    for (unsigned int i = want; i < 33; ++i) {
        CHECK(held[i] == (thread_t)(uintptr_t)1);
    }
    for (unsigned int i = 0; i < size; ++i) { CHECK(nodes[i].refs == 0); }
}
int main(void) {
    unsigned int total = 777;
    visits = references = locks = unlocks = 0; locked = false;
    CHECK(gta4l_task_thread_refs(TASK_NULL, NULL, 32, &total) == 0);
    CHECK(total == 0 && !locked && locks == 0 && unlocks == 0);
    const unsigned int sizes[] = {0, 1, 31, 32, 33, 4096};
    const unsigned int limits[] = {0, 1, 32};
    for (unsigned int i = 0; i < sizeof(sizes)/sizeof(sizes[0]); ++i) {
        for (unsigned int j = 0; j < sizeof(limits)/sizeof(limits[0]); ++j) {
            scenario(sizes[i], limits[j], true);
            scenario(sizes[i], limits[j], false);
        }
    }
    return 0;
}
'''


def helper(source):
    text = (source / 'osfmk/kern/task.c').read_text()
    start = text.index('unsigned int\ngta4l_task_thread_refs(task_t task')
    end = text.index('\n}\n', start) + 3
    return text[start:end]


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise SystemExit(f'expected one mutation site: {old!r}')
    return text.replace(old, new, 1)


def variants(original):
    start = original.index('\ttask_lock(task);')
    end = original.index('\ttask_unlock(task);', start)
    # Restore the actual S5z6 full-list traversal as a behavioral control.
    legacy = '''\ttask_lock(task);
\tif (task->active) {
\t\tthread_t t;
\t\tqueue_iterate(&task->threads, t, thread_t, task_threads) {
\t\t\t(*total)++;
\t\t\tif (count < max) {
\t\t\t\tthread_reference(t);
\t\t\t\tthreads[count++] = t;
\t\t\t}
\t\t}
\t}
'''
    yield 'legacy-full-list-walk', original[:start] + legacy + original[end:]
    for name, old, new in (
            ('missing-break', 'break;', ';'),
            ('off-by-one', 'count == max', 'count == max + 1'),
            ('zero-limit-walk', 'if (max != 0)', 'if (1)'),
            ('missing-reference', 'thread_reference(t);', ';'),
            ('missing-unlock', 'task_unlock(task);', ';'),
            ('false-total', '*total = task->thread_count;', '*total = count;')):
        yield name, replace_once(original, old, new)


def run(compiler, directory, name, body):
    unit = directory / (name + '.c')
    executable = directory / name
    unit.write_text(PRELUDE + '\n' + body + '\n' + MAIN)
    result = subprocess.run(
        compiler + ['-std=c11', '-Wall', '-Wextra', '-Werror', str(unit),
                    '-o', str(executable)],
        capture_output=True, text=True, timeout=60)
    if result.returncode:
        raise SystemExit(f'{name}: compile failed, not a runtime control:\n'
                         + result.stdout + result.stderr)
    return subprocess.run([str(executable)], capture_output=True, text=True,
                          timeout=10)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=SOURCE)
    parser.add_argument('--require', action='store_true')
    args = parser.parse_args()
    if not (args.source / 'osfmk/kern/task.c').is_file():
        if args.require:
            raise SystemExit('missing applied task.c')
        print('SKIP: missing applied task.c')
        return
    original = helper(args.source)
    compiler = shlex.split(os.environ.get('CC', 'cc'))
    with tempfile.TemporaryDirectory(prefix='gta4l-census-walk-') as work:
        directory = Path(work)
        result = run(compiler, directory, 'positive', original)
        if result.returncode:
            raise SystemExit('positive helper failed:\n' + result.stderr)
        rejected = []
        for name, body in variants(original):
            result = run(compiler, directory, name, body)
            if result.returncode != 1 or 'census seam:' not in result.stderr:
                raise SystemExit(f'{name}: missing expected runtime rejection:\n'
                                 + result.stdout + result.stderr)
            rejected.append(name)
    print('PASS: compiled census helper: 36 active/inactive size/limit cases, '
          'null task, exact visits/references/totals and caller cleanup; '
          'runtime controls rejected: ' + ', '.join(rejected))


if __name__ == '__main__':
    main()
