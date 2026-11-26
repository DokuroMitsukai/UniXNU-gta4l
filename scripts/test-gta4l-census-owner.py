#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Compile actual census owner helpers with deterministic interleaving/reuse.

This guarded host seam checks data flow and reference/lock boundaries, not
the XNU scheduler or ABI. No kernel, image, device or seed is modified.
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
#include <string.h>
#define CHECK(x) do { if (!(x)) { \
    fprintf(stderr, "owner seam: %s\n", #x); exit(1); } } while (0)
#define CONFIG_SERVICE_PORT_INFO 0
#define GTA4L_CENSUS_MAX 32
#define PID_MAX 99999
#define TH_WAIT 1
#define TH_WAKING 2
#define WQT_PORT_SET 1
#define WQT_PORT 2
#define PORT_SYNC_LINK_WORKLOOP_KNOTE 2
#define PORT_SYNC_LINK_PORT 3
typedef int spl_t;
typedef struct proc *proc_t;
typedef struct thread *thread_t;
typedef struct task *task_t;
typedef struct port *ipc_port_t;
struct kqueue { proc_t kq_p; };
struct knote { struct kqueue *queue; };
struct waitq { int type; ipc_port_t port; };
struct waitq_ref { struct waitq *wq_q; };
struct thread { unsigned state, block_hint, refs; struct waitq_ref waitq; };
struct task { proc_t owner; thread_t thread; };
struct proc { int pid, version, refs; char p_name[33], p_comm[17];
              thread_t thread; task_t task; };
struct port { bool active, ip_specialreply, ip_service_port;
              unsigned ip_sync_link_state, refs;
              struct knote *ip_sync_inheritor_knote;
              ipc_port_t ip_sync_inheritor_port; void *ip_splabel; };
#define THREAD_NULL NULL
#define PROC_NULL NULL
#define TASK_NULL NULL
#define IPC_PORT_NULL NULL
static struct proc procs[4];
static struct thread threads[4];
static struct task tasks[4];
static struct port ports[4];
static struct waitq queues[4];
static struct kqueue kqueues[4];
static struct knote knotes[4];
static bool port_locked, thread_locked, proc_locked, missing;
static unsigned int enumerations;
static void (*on_deallocate)(void);
int gta4l_knote_owner_last;
size_t strlcpy(char *d, const char *s, size_t n) {
    size_t len = strlen(s), k = len < n ? len : (n ? n - 1 : 0);
    if (n) { memcpy(d, s, k); d[k] = 0; } return len;
}
proc_t proc_find(int pid) {
    CHECK(!port_locked && !thread_locked);
    if (!missing) for (unsigned i = 0; i < 4; ++i) {
        if (procs[i].pid == pid) { ++procs[i].refs; return &procs[i]; }
    }
    return NULL;
}
int proc_rele(proc_t p) { CHECK(p->refs > 0); --p->refs; return 0; }
int proc_getpid(proc_t p) { return p->pid; }
int proc_pidversion(proc_t p) {
    CHECK(port_locked || p->refs > 0); return p->version;
}
char *proc_best_name(proc_t p) { CHECK(p->refs > 0); return p->p_name; }
void proc_name(int pid, char *s, int n) {
    proc_t p = proc_find(pid); CHECK(p != NULL);
    strlcpy(s, p->p_comm, (size_t)n); proc_rele(p);
}
struct kqueue *knote_get_kq(struct knote *kn) {
    CHECK(port_locked); return kn->queue;
}
void proc_lock(proc_t p) {
    CHECK(p->refs > 0 && !port_locked && !proc_locked); proc_locked = true;
}
void proc_unlock(proc_t p) { CHECK(p->refs > 0 && proc_locked); proc_locked = false; }
thread_t proc_thread(proc_t p) { CHECK(proc_locked); return p->thread; }
task_t proc_task(proc_t p) { CHECK(p->refs > 0); return p->task; }
int gta4l_proc_pid_named(const char *name) {
    for (unsigned i = 0; i < 4; ++i) {
        if (!strcmp(procs[i].p_name, name)) return procs[i].pid;
    }
    return -1;
}
void thread_reference(thread_t t) { CHECK(!port_locked); ++t->refs; }
void thread_deallocate(thread_t t) {
    CHECK(t->refs > 0 && !thread_locked && !port_locked); --t->refs;
    if (on_deallocate) { void (*hook)(void) = on_deallocate; on_deallocate = NULL; hook(); }
}
unsigned int gta4l_task_thread_refs(task_t task, thread_t *out,
                                   unsigned int max, unsigned int *total) {
    CHECK(task->owner->refs > 0 && max == 32 && !port_locked);
    ++enumerations; *total = 1; out[0] = task->thread;
    thread_reference(out[0]); return 1;
}
spl_t splsched(void) { return 0; }
void splx(spl_t s) { (void)s; CHECK(!thread_locked); }
void thread_lock(thread_t t) {
    CHECK(t && !thread_locked && !port_locked); thread_locked = true;
}
void thread_unlock(thread_t t) { CHECK(t && thread_locked); thread_locked = false; }
bool waitq_is_null(struct waitq_ref q) { return q.wq_q == NULL; }
int waitq_type(struct waitq_ref q) { return q.wq_q->type; }
ipc_port_t ip_from_waitq(struct waitq *q) { return q->port; }
void ip_reference(ipc_port_t p) { CHECK(p->refs > 0); ++p->refs; }
void ip_release(ipc_port_t p) { CHECK(p->refs > 1 && !port_locked); --p->refs; }
void ip_mq_lock(ipc_port_t p) {
    CHECK(p && !thread_locked && !port_locked); port_locked = true;
}
void ip_mq_unlock(ipc_port_t p) { CHECK(p && port_locked); port_locked = false; }
bool ip_active(ipc_port_t p) { CHECK(port_locked); return p->active; }
bool ip_is_kolabeled(ipc_port_t p) { (void)p; return false; }
/* The seam combines translation units: declare weak linkage before defining
 * the thread helper, as its callers do in their separate kernel unit. */
void gta4l_thread_wait_class(thread_t, unsigned *, int *, unsigned *,
                           unsigned *, char *, size_t, int *, int *)
    __attribute__((weak));
'''

MAIN = r'''
static int nested_pid, nested_version;
static char nested_label[16];
static void sample(const char *name, int *pid, int *version, char *label) {
    unsigned hint = 255, cls = 0, link = 0; int waiting = 9;
    CHECK(gta4l_proc_wait_class(name, &hint, &waiting, &cls, &link,
                              label, 16, pid, version, NULL) == 1);
    CHECK(cls == 3 && waiting == 1 && link == 2);
}
static void interleave(void) {
    sample("backboardd", &nested_pid, &nested_version, nested_label);
}
static void balanced(void) {
    CHECK(!port_locked && !thread_locked && !proc_locked);
    for (unsigned i = 0; i < 4; ++i) {
        CHECK(procs[i].refs == 0 && threads[i].refs == 0 && ports[i].refs == 1);
    }
}
static void setup(void) {
    memset(procs, 0, sizeof(procs)); memset(threads, 0, sizeof(threads));
    memset(ports, 0, sizeof(ports)); missing = false; enumerations = 0;
    port_locked = thread_locked = proc_locked = false; on_deallocate = NULL;
    const char *names[] = {"SpringBoard", "backboardd", "lsd", "containermanagerd_system"};
    const int pids[] = {20, 30, 100, 61};
    for (unsigned i = 0; i < 4; ++i) {
        procs[i].pid = pids[i]; procs[i].version = (int)i + 7;
        strlcpy(procs[i].p_name, names[i], sizeof(procs[i].p_name));
        strlcpy(procs[i].p_comm, names[i], sizeof(procs[i].p_comm));
        procs[i].thread = &threads[i]; procs[i].task = &tasks[i];
        tasks[i].owner = &procs[i]; tasks[i].thread = &threads[i];
        threads[i].state = TH_WAIT; threads[i].block_hint = 2;
        queues[i].type = WQT_PORT; queues[i].port = &ports[i];
        threads[i].waitq.wq_q = &queues[i];
        ports[i].active = ports[i].ip_specialreply = true; ports[i].refs = 1;
        ports[i].ip_sync_link_state = PORT_SYNC_LINK_WORKLOOP_KNOTE;
        ports[i].ip_sync_inheritor_knote = &knotes[i];
        knotes[i].queue = &kqueues[i];
        kqueues[i].kq_p = &procs[i == 0 ? 2 : 3];
    }
}
int main(void) {
    int pid = 999, version = 999; char label[48];
    setup(); on_deallocate = interleave;
    sample("SpringBoard", &pid, &version, label);
    CHECK(pid == 100 && version == 9 && !strcmp(label, "100:lsd"));
    CHECK(nested_pid == 61 && nested_version == 10 && !strcmp(nested_label, "61:mcm-s"));
    balanced();
    CHECK(gta4l_task_census(pid, version, label, sizeof(label)) == 1);
    CHECK(!strcmp(label, "1:1/0/0/0 r=2:61:mcm-s")); balanced();
    ++procs[2].version;
    CHECK(gta4l_task_census(pid, version, label, sizeof(label)) == 0);
    CHECK(!label[0] && enumerations == 1); balanced();
    CHECK(gta4l_knote_owner_string(100, version, label, sizeof(label)) == 0);
    CHECK(!label[0]); balanced();
    setup();
    CHECK(gta4l_knote_owner_string(61, 10, label, sizeof(label)) == 1);
    CHECK(!strcmp(label, "61:mcm-s")); balanced();
    strlcpy(procs[3].p_name, "containermanagerd", sizeof(procs[3].p_name));
    CHECK(gta4l_knote_owner_string(61, 10, label, sizeof(label)) == 1);
    CHECK(!strcmp(label, "61:mcm-u")); balanced();
    strlcpy(procs[3].p_name, "containermanagerd_system_extra", sizeof(procs[3].p_name));
    CHECK(gta4l_knote_owner_string(61, 10, label, sizeof(label)) == 1);
    CHECK(!strcmp(label, "61:other")); balanced();
    strlcpy(procs[3].p_name, "containermanagerd_extra", sizeof(procs[3].p_name));
    CHECK(gta4l_knote_owner_string(61, 10, label, sizeof(label)) == 1);
    CHECK(!strcmp(label, "61:other")); balanced();
    for (size_t n = 0; n < 8; ++n) {
        memset(label, 'X', sizeof(label));
        CHECK(gta4l_knote_owner_string(61, 10, label, n) == 0);
        CHECK(n == 0 ? label[0] == 'X' : label[0] == 0);
        CHECK(label[n] == 'X'); balanced();
    }
    missing = true;
    CHECK(gta4l_knote_owner_string(61, 10, label, sizeof(label)) == 0);
    CHECK(!label[0]); balanced();
    pid = version = 999;
    unsigned hint = 255, cls = 7, link = 7; int waiting = 7;
    CHECK(gta4l_proc_wait_class("SpringBoard", &hint, &waiting, &cls,
          &link, label, sizeof(label), &pid, &version, NULL) == 0);
    CHECK(pid == 0 && version == 0 && !label[0]); balanced();
    CHECK(gta4l_task_census(100, 9, label, sizeof(label)) == 0);
    CHECK(enumerations == 0 && !label[0]); balanced();
    setup(); procs[2].task = NULL;
    CHECK(gta4l_task_census(100, 9, label, sizeof(label)) == 0);
    CHECK(enumerations == 0 && !label[0]); balanced();
    setup(); threads[0].state = 0;
    pid = version = 999;
    gta4l_thread_wait_class(&threads[0], &hint, &waiting, &cls, &link,
                           label, sizeof(label), &pid, &version);
    CHECK(pid == 0 && version == 0 && cls == 0 && !label[0]); balanced();
    pid = version = 999;
    gta4l_thread_wait_class(THREAD_NULL, &hint, &waiting, &cls, &link,
                           label, sizeof(label), &pid, &version);
    CHECK(pid == 0 && version == 0 && !label[0]); balanced();
    setup(); ports[0].active = false; pid = version = 999;
    gta4l_thread_wait_class(&threads[0], &hint, &waiting, &cls, &link,
                           label, sizeof(label), &pid, &version);
    CHECK(pid == 0 && version == 0 && !label[0]); balanced();
    CHECK(gta4l_knote_owner_string(0, 10, label, sizeof(label)) == 0);
    CHECK(gta4l_knote_owner_string(PID_MAX + 1, 10, label, sizeof(label)) == 0);
    CHECK(gta4l_knote_owner_string(61, 10, NULL, sizeof(label)) == 0);
    balanced();
    setup();
    /* No process lookup/reference may occur under the port lock. */
    port_locked = true; pid = version = 0;
    CHECK(gta4l_knote_owner_locked(&knotes[0], &pid, &version) == 1);
    port_locked = false; CHECK(pid == 100 && version == 9); balanced();
    return 0;
}
'''


def function(text, marker, result):
    start = text.index(marker)
    end = text.index('\n}\n', start) + 3
    return result + '\n' + text[start:end]


def bodies(source):
    event = (source / 'bsd/kern/kern_event.c').read_text()
    thread = (source / 'osfmk/kern/thread.c').read_text()
    execute = (source / 'bsd/kern/kern_exec.c').read_text()
    if 'gta4l_knote_owner_last' in event + execute:
        raise SystemExit('shared owner relay is still present')
    return [
        function(event, 'gta4l_knote_owner_locked(struct knote *kn', 'int'),
        function(event, 'gta4l_knote_owner_string(int pid', 'int'),
        function(thread, 'gta4l_thread_wait_class(thread_t thread', 'void'),
        function(execute, 'gta4l_proc_wait_class(const char *name', 'static int'),
        function(execute, 'gta4l_task_census(int pid', 'static int'),
    ]


def changed(parts, index, old, new):
    result = list(parts)
    if result[index].count(old) != 1:
        raise SystemExit(f'missing unique mutation site: {old!r}')
    result[index] = result[index].replace(old, new, 1)
    return result


def variants(parts):
    global_relay = changed(parts, 2, '*owner_pid_out = owner_pid;',
                           '*owner_pid_out = owner_pid; gta4l_knote_owner_last = owner_pid;')
    global_relay = changed(global_relay, 3, 'thread_deallocate(t);',
                           'thread_deallocate(t);\n'
                           '\tif (owner_pid != NULL) *owner_pid = gta4l_knote_owner_last;')
    yield 'shared-relay', global_relay
    for name, index, old, new in (
            ('name-reuse', 1, 'proc_pidversion(p) != version',
             '(proc_pidversion(p) != version) && 0'),
            ('census-reuse', 4, 'proc_pidversion(p) != version',
             '(proc_pidversion(p) != version) && 0'),
            ('short-name', 1, 'strlcpy(name, proc_best_name(p), sizeof(name));',
             'proc_name(pid, name, sizeof(name));'),
            ('prefix-alias', 1, 'strcmp(name, "containermanagerd_system")',
             'strncmp(name, "containermanagerd_system", sizeof("containermanagerd_system") - 1)'),
            ('agent-prefix-alias', 1, 'strcmp(name, "containermanagerd")',
             'strncmp(name, "containermanagerd", sizeof("containermanagerd") - 1)'),
            ('missing-name-release', 1, '\tproc_rele(p);\n\tif (strcmp',
             '\t;\n\tif (strcmp'),
            ('stale-output', 2, '*owner_pid_out = 0;', ';'),
            ('stale-generation-output', 2, '*owner_version_out = 0;', ';'),
            ('lost-generation', 0, '*version = proc_pidversion(kq->kq_p);', '*version = 0;')):
        yield name, changed(parts, index, old, new)


def run(compiler, work, name, parts):
    unit, executable = work / (name + '.c'), work / name
    # GCC does not implement Mach-O weak_import; retain weak-symbol semantics
    # in the host seam, while leaving the actual source untouched.
    body = '\n'.join(parts).replace('__attribute__((weak_import))', '__attribute__((weak))')
    unit.write_text(PRELUDE + '\n' + body + '\n' + MAIN)
    r = subprocess.run(compiler + ['-std=c11', '-Wall', '-Wextra', '-Werror',
                                  str(unit), '-o', str(executable)],
                       capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise SystemExit(name + ': compilation failed, not a runtime control:\n' + r.stdout + r.stderr)
    return subprocess.run([str(executable)], capture_output=True, text=True, timeout=10)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=SOURCE)
    parser.add_argument('--require', action='store_true')
    args = parser.parse_args()
    if not (args.source / 'bsd/kern/kern_event.c').is_file():
        if args.require:
            raise SystemExit('missing applied owner source')
        print('SKIP: missing applied owner source')
        return
    parts = bodies(args.source)
    compiler = shlex.split(os.environ.get('CC', 'cc'))
    with tempfile.TemporaryDirectory(prefix='gta4l-census-owner-') as directory:
        work = Path(directory)
        r = run(compiler, work, 'positive', parts)
        if r.returncode:
            raise SystemExit('positive owner helpers failed:\n' + r.stdout + r.stderr)
        rejected = []
        for name, variant in variants(parts):
            r = run(compiler, work, name, variant)
            if r.returncode != 1 or 'owner seam:' not in r.stderr:
                raise SystemExit(name + ': missing expected runtime rejection:\n' + r.stdout + r.stderr)
            rejected.append(name)
    print('PASS: compiled owner helpers: reentrant sampling, PID reuse, exact '
          'aliases, short buffers, missing process, early-output reset and '
          'reference/lock cleanup; runtime controls rejected: ' + ', '.join(rejected))


if __name__ == '__main__':
    main()
