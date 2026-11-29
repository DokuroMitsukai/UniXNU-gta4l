#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Prove every S5z6 census pin rejects a broken variant.

The S5z6 one-hop census adds four properties to the deadline summary: the
task lock is held only for a bounded reference walk, every referenced thread
is released, the census runs only for a resolved state-2 knote owner, and the
owner PID is recorded in ``kern_event.c``.  ``test-gta4l-panic-bound.py``
pins those properties, but a pin is only useful if it fails when the property
is broken.  This harness builds a sparse source tree from the applied XNU
work tree, mutates one property at a time, and requires the gate to reject
each variant.  The unmutated sparse tree must pass as the positive control.
"""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
DEVICE = ROOT
SOURCE = (ROOT.parent / 'UniXNU' / 'out' / 'gta4l'
          / 'ipados-17.7.11-21H461' / 'gta4l' / 'tree' / '.cache' / 'xnu-work')
GATE = ROOT / 'scripts' / 'test-gta4l-panic-bound.py'
FILES = (
    'bsd/kern/kern_exec.c',
    'bsd/kern/kern_exit.c',
    'bsd/kern/bsd_init.c',
    'bsd/kern/kern_event.c',
    'osfmk/kern/thread.c',
    'osfmk/kern/turnstile.c',
    'osfmk/kern/task.c',
    'osfmk/ipc/ipc_pset.c',
)
# (name, file, old text, new text, gate message)
MUTATIONS = (
    ('unbounded-walk', 'osfmk/kern/task.c',
     'if (count == max) {', 'if (count > max) {', 'not bounded'),
    ('missing-thread-reference', 'osfmk/kern/task.c',
     'thread_reference(t);\n', '', 'does not reference'),
    ('lock-nesting', 'osfmk/kern/task.c',
     '*total = task->thread_count;',
     'thread_lock(t);\n\t\t*total = task->thread_count;', 'under the task lock'),
    ('missing-thread-release', 'bsd/kern/kern_exec.c',
     'thread_deallocate(threads[i]);\n', '', 'does not release'),
    ('ungated-census', 'bsd/kern/kern_exec.c',
     'if (sb_owner_pid > 0) {', 'if (1) {', 'not gated'),
    ('owner-not-recorded', 'bsd/kern/kern_event.c',
      '*pid = proc_getpid(kq->kq_p);\n', '', 'not recorded'),
)

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--source', type=Path, default=SOURCE)
parser.add_argument('--require', action='store_true',
                    help='fail if the source tree is absent instead of skipping')
args = parser.parse_args()


def run_gate(source):
    result = subprocess.run(
        [sys.executable, '-B', str(GATE), '--source', str(source)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    return result.returncode, result.stdout


def sparse_tree(directory, mutation=None):
    """Symlink the applied tree; copy the one mutated file."""
    root = Path(directory)
    for name in FILES:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        source = args.source / name
        if mutation is not None and name == mutation[1]:
            text = source.read_text()
            old, new = mutation[2], mutation[3]
            if old not in text:
                raise SystemExit(f'{mutation[0]}: mutation text missing in {name}')
            target.write_text(text.replace(old, new))
        else:
            target.symlink_to(source)
    return root


if not (args.source / 'bsd/kern/kern_exec.c').is_file():
    if args.require:
        raise SystemExit(f'missing applied source tree: {args.source}')
    print(f'SKIP: missing applied source tree: {args.source}')
    raise SystemExit(0)

with tempfile.TemporaryDirectory(prefix='gta4l-s5z6-census-') as directory:
    code, output = run_gate(sparse_tree(Path(directory) / 'positive'))
    if code != 0:
        raise SystemExit('positive control failed:\n' + output)

for mutation in MUTATIONS:
    with tempfile.TemporaryDirectory(prefix='gta4l-s5z6-census-') as directory:
        tree = sparse_tree(Path(directory), mutation)
        code, output = run_gate(tree)
        if code == 0:
            raise SystemExit(
                f'{mutation[0]}: gate accepted the broken variant')
        if mutation[4] not in output:
            raise SystemExit(
                f'{mutation[0]}: gate failed for the wrong reason:\n{output}')

print('PASS: S5z6 census variants rejected: '
      + ', '.join(mutation[0] for mutation in MUTATIONS)
      + '; unmutated sparse tree accepted')
