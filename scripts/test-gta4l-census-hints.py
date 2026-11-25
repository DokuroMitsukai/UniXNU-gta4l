#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Compile the S5z9 block-hint census helper against the guarded owner seam.

Default mode applies patches/xnu/gta4l-census-hints.patch to an isolated copy
of the S5z7-baseline source. ``--require`` checks candidate source that must
already contain the helper and never self-applies the patch. No kernel,
image, seed or device is touched.
"""
import argparse
import importlib.util
import os
from pathlib import Path
import runpy
import shlex
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    'owner_seam', ROOT / 'scripts/test-gta4l-census-owner.py')
owner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(owner)


def expected_overflow():
    """Mirror the encoder for 21 distinct hints plus a dominant 0x0f."""
    counts = {h: 1 for h in range(21)}
    counts[0x0f] = 12
    text = '4294967295:'
    entries = []
    remaining = dict(counts)
    while remaining:
        best = max(remaining, key=lambda h: (remaining[h], -h))
        entries.append(f'{best:02x}{remaining.pop(best)}')
    emitted = 0
    for entry in entries:
        piece = (',' if emitted else '') + entry
        if len(text) + len(piece) > 38:
            break
        text += piece
        emitted += 1
    if emitted < len(entries):
        text += '~'
    return text + '+'


EXTRA = r'''
#define hints4(p, v, o, n) gta4l_task_census_hints((p), (v), (o), (n), lo, sizeof(lo))
static int fake_owner_kind;
static unsigned int fake_owner_hint;
int gta4l_thread_turnstile_owner(thread_t t, unsigned int hint, thread_t *o) {
    (void)t; *o = THREAD_NULL; fake_owner_hint = hint;
    if (fake_owner_kind == 1) { *o = &threads[1]; thread_reference(*o); }
    return fake_owner_kind;
}
task_t get_threadtask(thread_t t) { return (task_t)t; }
static char lo[24];
static struct thread extra[32];
static unsigned int fake_total = 1, fake_count = 1, fake_mode;
static void reset(void) {
    setup(); fake_total = 1; fake_count = 1; fake_mode = 2;
    memset(extra, 0, sizeof(extra));
    for (unsigned i = 0; i < 4; ++i) threads[i].waitq.wq_q = NULL;
    threads[0].state = TH_WAIT; threads[0].block_hint = 0x0f;
    threads[1].state = 0;       threads[1].block_hint = 0x0a;
    threads[2].state = TH_WAIT; threads[2].block_hint = 0x0a;
    threads[3].state = TH_WAIT; threads[3].block_hint = 0x99;
    for (unsigned i = 0; i < 32; ++i) {
        extra[i].state = TH_WAIT;
        extra[i].block_hint = i < 21 ? i : 0x0f;
    }
}
static void extra_balanced(void) {
    for (unsigned i = 0; i < 32; ++i) CHECK(extra[i].refs == 0);
    balanced();
}
static void reuse_origin(void) { ++procs[2].version; }
int main(void) {
    CHECK(owner_tests() == 0);
    char out[48];
    reset(); fake_count = 32; fake_total = 32;
    CHECK(hints4(100, 9, out, sizeof(out)) == 1);
    CHECK(!strcmp(out, "32:0f16,0a8,n6,x2")); extra_balanced();
    reset(); fake_count = 32; fake_total = 32; threads[0].block_hint = 0x14;
    CHECK(hints4(100, 9, out, sizeof(out)) == 1);
    CHECK(!strcmp(out, "32:1416,0a8,n6,x2")); extra_balanced();
    reset(); fake_count = 32; fake_total = 40;
    CHECK(hints4(100, 9, out, sizeof(out)) == 1);
    CHECK(!strcmp(out, "40:0f16,0a8,n6,x2+")); extra_balanced();
    reset(); fake_count = 32; fake_total = UINT32_MAX; fake_mode = 1;
    CHECK(hints4(100, 9, out, sizeof(out)) == 1);
    CHECK(strlen(out) <= 40);
    CHECK(!strcmp(out, OVERFLOW_EXPECTED)); extra_balanced();
    reset(); fake_count = 0; fake_total = 0;
    CHECK(hints4(100, 9, out, sizeof(out)) == 1);
    CHECK(!strcmp(out, "0:")); extra_balanced();
    reset();
    CHECK(hints4(100, 99, out, sizeof(out)) == 0);
    CHECK(!out[0] && enumerations == 0); extra_balanced();
    reset(); procs[2].task = NULL;
    CHECK(hints4(100, 9, out, sizeof(out)) == 0);
    CHECK(!out[0] && enumerations == 0); extra_balanced();
    reset(); missing = true;
    CHECK(hints4(100, 9, out, sizeof(out)) == 0);
    CHECK(!out[0] && enumerations == 0); extra_balanced();
    reset(); procs[2].pid = 1;
    CHECK(hints4(1, 9, out, sizeof(out)) == 0);
    CHECK(!out[0] && enumerations == 0); extra_balanced();
    reset(); fake_count = 32; fake_total = UINT32_MAX; fake_mode = 1;
    CHECK(hints4(100, 9, out, 40) == 0);
    CHECK(!out[0] && enumerations == 0); extra_balanced();
    out[0] = 'X';
    CHECK(hints4(100, 9, out, 0) == 0 && out[0] == 'X');
    CHECK(hints4(100, 9, NULL, 48) == 0); extra_balanced();
    reset(); threads[0].block_hint = 0x0a; threads[1].block_hint = 0x0a;
    threads[1].state = 0; fake_owner_kind = 1; fake_count = 1; fake_total = 1;
    fake_mode = 2;
    CHECK(hints4(100, 9, out, sizeof(out)) == 1);
    CHECK(!strcmp(lo, "0a>f0an")); extra_balanced();
    reset(); threads[0].block_hint = 0x10; fake_owner_kind = 2; fake_count = 1;
    fake_total = 1; fake_mode = 2;
    CHECK(hints4(100, 9, out, sizeof(out)) == 1);
    CHECK(!strcmp(lo, "10>w")); extra_balanced();
    reset(); fake_owner_kind = 0; fake_count = 1; fake_total = 1; fake_mode = 2;
    CHECK(hints4(100, 9, out, sizeof(out)) == 1);
    CHECK(!strcmp(lo, "-")); extra_balanced();
    reset(); threads[0].block_hint = 0x0a; fake_owner_kind = 0; fake_count = 1;
    fake_total = 1; fake_mode = 2;
    CHECK(hints4(100, 9, out, sizeof(out)) == 1);
    CHECK(!strcmp(lo, "0a>x") && fake_owner_hint == 0x0a); extra_balanced();
    reset(); threads[0].block_hint = 0x0a; fake_owner_kind = 3; fake_count = 1;
    fake_total = 1; fake_mode = 2;
    CHECK(hints4(100, 9, out, sizeof(out)) == 1);
    CHECK(!strcmp(lo, "0a>t")); extra_balanced();
    reset(); threads[0].block_hint = 0x0a; fake_owner_kind = 4; fake_count = 1;
    fake_total = 1; fake_mode = 2;
    CHECK(hints4(100, 9, out, sizeof(out)) == 1);
    CHECK(!strcmp(lo, "c")); extra_balanced();
    reset(); threads[0].block_hint = 0x0a; fake_owner_kind = 5; fake_count = 1;
    fake_total = 1; fake_mode = 2;
    CHECK(hints4(100, 9, out, sizeof(out)) == 1);
    CHECK(!strcmp(lo, "0a>n")); extra_balanced();
    /* Preference: a 0x0a waiter is named even when a 0x10 waiter comes first. */
    reset(); fake_mode = 1; fake_count = 8; fake_total = 8; fake_owner_kind = 2;
    for (unsigned i = 0; i < 8; ++i) { extra[i].state = 0; extra[i].block_hint = 0x0f; }
    extra[3].state = TH_WAIT; extra[3].block_hint = 0x10;
    extra[7].state = TH_WAIT; extra[7].block_hint = 0x0a;
    CHECK(hints4(100, 9, out, sizeof(out)) == 1);
    CHECK(!strcmp(lo, "0a>w") && fake_owner_hint == 0x0a); extra_balanced();
    /* Fallback: with no 0x0a waiter, the 0x10 waiter is named. */
    reset(); fake_mode = 1; fake_count = 8; fake_total = 8; fake_owner_kind = 2;
    for (unsigned i = 0; i < 8; ++i) { extra[i].state = 0; extra[i].block_hint = 0x0f; }
    extra[3].state = TH_WAIT; extra[3].block_hint = 0x10;
    CHECK(hints4(100, 9, out, sizeof(out)) == 1);
    CHECK(!strcmp(lo, "10>w") && fake_owner_hint == 0x10); extra_balanced();
    reset(); on_deallocate = reuse_origin; fake_count = 32; fake_total = 32;
    CHECK(hints4(100, 9, out, sizeof(out)) == 1);
    CHECK(enumerations == 1); extra_balanced();
    return 0;
}
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=owner.SOURCE)
    parser.add_argument('--require', action='store_true',
                        help='require the helper in candidate source; never self-apply it')
    args = parser.parse_args()
    owner.MAIN = (owner.MAIN.replace('int main(void)', 'int owner_tests(void)', 1) +
                  EXTRA.replace('OVERFLOW_EXPECTED', '"' + expected_overflow() + '"'))
    owner.PRELUDE = owner.PRELUDE.replace(
        '++enumerations; *total = 1; out[0] = task->thread;\n'
        '    thread_reference(out[0]); return 1;',
        '++enumerations; *total = fake_total;\n'
        '    CHECK(fake_count <= max);\n'
        '    for (unsigned i = 0; i < fake_count; ++i) {\n'
        '        out[i] = fake_mode == 1 ? &extra[i] : fake_mode == 2 ? &threads[i < 16 ? 0 : '
        '(i < 24 ? 2 : (i < 30 ? 1 : 3))] : task->thread;\n'
        '        thread_reference(out[i]);\n'
        '    }\n'
        '    return fake_count;')
    assert 'fake_count' in owner.PRELUDE, 'thread_refs stub did not match'
    owner.PRELUDE = owner.PRELUDE.replace(
        'static unsigned int enumerations;',
        'static unsigned int enumerations;\n'
        'static struct thread extra[32];\n'
        'static unsigned int fake_total = 1, fake_count = 1, fake_mode;')
    owner.MAIN = owner.MAIN.replace(
        'static struct thread extra[32];\n'
        'static unsigned int fake_total = 1, fake_count = 1, fake_mode;\n', '')
    owner.PRELUDE += ('\nint gta4l_thread_turnstile_owner(thread_t, unsigned int, thread_t *);\n'
                      'task_t get_threadtask(thread_t);\n')
    compiler = shlex.split(os.environ.get('CC', 'cc'))
    with tempfile.TemporaryDirectory(prefix='gta4l-census-hints-') as directory:
        work = Path(directory)
        source = work / 'source'
        for name in ('bsd/kern/kern_exec.c', 'bsd/kern/kern_event.c',
                     'osfmk/kern/thread.c'):
            target = source / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(args.source / name, target)
        execute = source / 'bsd/kern/kern_exec.c'
        if 'gta4l_task_census_hints(int pid' not in execute.read_text():
            if args.require:
                raise SystemExit('candidate source lacks the block-hint census helper')
            for name in ('gta4l-s5z8-label.patch', 'gta4l-census-second-hop.patch'):
                patch = ROOT / 'patches/xnu' / name
                if subprocess.run(['git', 'apply', '-R', '--check', str(patch)],
                                  cwd=source, capture_output=True).returncode == 0:
                    subprocess.run(['git', 'apply', '-R', str(patch)], cwd=source, check=True)
            patch = ROOT / 'patches/xnu/gta4l-census-hints.patch'
            subprocess.run(['git', 'apply', '--check', str(patch)], cwd=source, check=True)
            subprocess.run(['git', 'apply', str(patch)], cwd=source, check=True)
        text = execute.read_text()
        assert 'gta4l_task_census_hints(sb_owner_pid, sb_owner_version,' in text
        assert 'gta4l_first_sample.wr_ok = gta4l_owner_logical_mib(' in text
        assert '(void)gta4l_task_census_hints(gta4l_first_sample' not in text
        assert 'gta4l_task_census_second' not in text, 'second hop must be deselected'
        assert '#define GTA4L_HINT_BUCKETS 23' in text
        parts = owner.bodies(source)
        parts.append('#define GTA4L_HINT_BUCKETS 23\n' +
                     owner.function(text, 'gta4l_task_census_hints(int pid', 'static int'))
        result = owner.run(compiler, work, 'positive', parts)
        if result.returncode:
            raise SystemExit('positive hints test failed:\n' + result.stdout + result.stderr)
        controls = (
            ('origin-reuse', 'proc_pidversion(p) != version', '(proc_pidversion(p) != version) && 0'),
            ('missing-release', 'thread_deallocate(threads[i]);', '(void)threads[i];'),
            ('lost-not-waiting', 'if (waiting == 0) {', 'if (0) {'),
            ('hint-range', '(hint <= 0x14)', '(hint < 0x14)'),
            ('cap-removed', '> 38))', '> 60))'),
            ('lost-unsampled-marker', 'if (total > count) {', 'if (0) {'),
            ('lost-omitted-marker', "if (emitted < nonzero) {\n\t\tout[used++] = '~';",
             "if (0) {\n\t\tout[used++] = '~';"),
            ('reversed-order', '(buckets[j] > buckets[best])', '(buckets[j] < buckets[best])'),
            ('small-buffer', '(size < 41)', '0'),
            ('initproc', '(pid <= 1)', '0'),
        )
        rejected = []
        for name, old, new in controls:
            variant = owner.changed(parts, len(parts) - 1, old, new)
            result = owner.run(compiler, work, name, variant)
            if result.returncode == 0 or 'owner seam:' not in result.stderr:
                raise SystemExit(f'{name}: missing runtime rejection\n{result.stdout}{result.stderr}')
            rejected.append(name)
    check_budget()
    print('PASS block-hint census actual helper: ordering, not-waiting/invalid buckets, '
          'unsampled and omitted markers, 40-character cap, generation, cleanup; '
          f'runtime controls rejected: {", ".join(rejected)}')


def check_budget():
    """Prove the S5z11 worst-case fixed prefix from the panic-bound fixture."""
    path = ROOT / 'scripts/test-gta4l-panic-bound.py'
    argv = sys.argv
    sys.argv = [str(path)]
    try:
        bounds = runpy.run_path(str(path), run_name='budget')
    finally:
        sys.argv = argv
    fixed = bounds['S5Z_FIXTURE'].split(' brk=', 1)[0]
    assert ' lc=9999/9999 lw=99999/99999 lo=10>s0fw tramp=99' in fixed, 'S5z12 lc/lw/lo/tramp worst case missing'
    assert len(fixed) < 1000, len(fixed)
    print(f'PASS S5z11 worst-case fixed panic prefix {len(fixed)}/1000')


if __name__ == '__main__':
    main()
