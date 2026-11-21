# Census traversal bound: host-only repair

Date: 2026-11-21. Source baseline:
`a5a3948510e78ca3fc35efed4d4066d77e5edf3c` (board), shared UniXNU
`f7b0c1c473652537311683cfdd9b067875bb9431`, XNU
`d8b80295118ef25ac3a784134bcf95cd8e88109f` (10063.141.1).
The repair is an uncommitted additive board patch, not part of the consumed
S5z6 kernel. No candidate image or new hardware result is claimed.

## Defect and change

S5z6's `gta4l_task_thread_refs()` retained at most 32 thread references but
still iterated the entire task thread list while holding the task lock.
The old source gate accepted `count < max` as proof of a bounded walk.

`patches/xnu/gta4l-census-bounded-walk.patch` now:

- snapshots `task->thread_count` under the task lock, following the existing
  `task_threads_internal()` total-count pattern;
- does not enter the queue loop for a zero limit;
- breaks immediately after retaining the requested number of threads, with
  no extra entry visited to discover truncation;
- preserves inactive/null-task behavior, caller-owned thread references and
  the existing lock/release contract. The summary's total and `+` truncation
  marker keep their meaning.

Patch SHA-256:
`70af93a701dc78e817796d9ac1518060fc04588a6de70ad00cd0e0cd6b967ecd`.
It is last in the board series, after the historical S5z6 census patch.

## Host verification

The new `scripts/test-gta4l-census-walk.py` extracts and compiles the actual
helper body against a guarded C queue/lock/reference seam. It counts entries
visited, not merely retained references, and checks caller cleanup.

Before applying the repair, this command rejected the generated S5z6 source
with `positive helper failed: census seam: visits <= budget`:

```sh
TMPDIR=/tmp/opencode python3.11 -B scripts/test-gta4l-census-walk.py \
  --source out/gta4l/census-owner-host-build-20261121/baseline --require
```

An isolated copy of seven prepared XNU files was then patched, leaving the
generated S5z6 tree and image artifacts unchanged. Reproduction from the
device repository, using the preserved S5z6 baseline. Apply both additive
repairs because the current gates also require per-call owner identity:

```sh
TMPDIR=/tmp/opencode python3.11 -I -B - <<'PY'
from pathlib import Path
import shutil, subprocess, sys, tempfile
board = Path.cwd()
source = board / 'out/gta4l/census-owner-host-build-20261121/baseline'
files = ('bsd/kern/kern_exec.c', 'bsd/kern/kern_exit.c',
         'bsd/kern/bsd_init.c', 'bsd/kern/kern_event.c',
         'osfmk/kern/thread.c', 'osfmk/kern/task.c', 'osfmk/ipc/ipc_pset.c')
with tempfile.TemporaryDirectory(prefix='gta4l-census-bound-', dir='/tmp/opencode') as work:
    root = Path(work)
    for name in files:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / name, target)
    for name in ('gta4l-census-bounded-walk.patch', 'gta4l-census-owner-identity.patch'):
        patch = board / 'patches/xnu' / name
        subprocess.run(['git', 'apply', '--check', str(patch)], cwd=root, check=True)
        subprocess.run(['git', 'apply', str(patch)], cwd=root, check=True)
    for script in ('test-gta4l-census-walk.py', 'test-gta4l-census-owner.py',
                   'test-gta4l-panic-bound.py',
                   'test-gta4l-s5z6-census-variant.py'):
        cmd = [sys.executable, '-B', str(board / 'scripts' / script), '--source', str(root)]
        if script != 'test-gta4l-panic-bound.py':
            cmd.append('--require')
        subprocess.run(cmd, cwd=board, check=True)
PY
```

Results:

- `git apply --check` and application: PASS on the isolated baseline.
- Compiled helper: PASS, 36 active/inactive size/limit combinations plus null
  task. Sizes 0/1/31/32/33/4096; limits 0/1/32; exact traversal, references,
  totals, output bounds and caller reference cleanup checked.
- Seven compiled runtime controls rejected: actual legacy full-list walk,
  missing break, off-by-one bound, zero-limit walk, missing thread reference,
  missing unlock and false total. A control must compile and then fail the
  seam; a compiler error does not count as a behavioral rejection.
- The compiled helper and all seven runtime controls also passed with Clang
  selected through `CC`, independently of the default host C compiler.
- Updated panic-summary/lock/reference gate: PASS on isolated candidate.
- Updated six-variant census gate: PASS on isolated candidate.

The runtime check is now required by `scripts/check-gta4l-preflash.py`.
The gates reject the old S5z6 source; canonical kernel preparation has since
been started to regenerate the tree with both repairs. Do not use the isolated
host pass to qualify the consumed kernel or its historical preflash report.

## Seed-audit correction

The production seed checker extracts files into a temporary directory, not
concatenated `7z -so` streams. It already passes unchanged. The earlier false
content mismatches came from a temporary in-memory audit replacement that
used `-so` and included APFS alternate streams; that is not an established
defect in the tracked checker. No checker or seed change is justified by it.

The actual production command was rerun:

```sh
TMPDIR=/tmp/opencode python3.11 -B scripts/check-gta4l-skip-setup-seed.py \
  --seed out/gta4l/owner-data-fixture-s5z5/owner-data-64-s5z5.dbr \
  --base-seed out/gta4l/owner-data-fixture-s5z4/owner-data-64-s5z4.dbr \
  --base-manifest out/gta4l/owner-data-fixture-s5z4/s5z4-seed-manifest.json \
  --additions out/gta4l/owner-data-fixture-s5z5/additions \
  --report out/gta4l/owner-data-fixture-s5z5/seed-build.json
```

Result: `PASS: 220 entries (208 + 12), base content byte-identical, policy exact`.
No raw image, seed, policy or emitted preference was changed.

## Remaining limits

- The shared PID relay and ambiguous container-manager label are addressed by
  [the subsequent owner-identity repair](census-owner-identity.md), including
  generation checks and compiled interleaving/reuse controls.
- The compiled seam is not the XNU scheduler or a kernel ABI test. No kernel
  rebuild, QEMU run, preflash report, device operation or frame is claimed.
- The six-thread S5z6 snapshots did not hit the traversal cap; this is a
  diagnostic safety correction, not an established fix for the display stall.
- Keep S5z6 consumed. A future device image needs an evidence-backed functional
  hypothesis, regenerated source, rebuilt kernel/payload/BOOT and all fresh
  hash-bound gates. No boot arguments, daemon policy, trust/root/storage
  behavior, special-reply lock rules or deadline were changed here.
- The porting-record checker still fails first on an existing configuration
  evidence entry lacking a command. Do not fabricate commands/revisions or
  mark repository-wide record validation as passing.
