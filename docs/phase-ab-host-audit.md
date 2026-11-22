# Post-S5z7 host audit

Date: 2026-11-22. This is source inspection and local host bookkeeping,
not a new image build, QEMU run, device operation or display result.

## Repository state and privacy

The pending census qualification and payload-tree fixes are committed
locally as `2f41b47` and `5850a9c`; neither was pushed. The inherited privacy
rules were found at `../../.opencode/rules/privacy.md`.

Both prescribed scans were run before each commit. Staged scans had no
matches. The three tracked-scan matches are existing documentation section
numbers, not network addresses. Additional changed-file matches were device
tree node names/address constants and the documented serial boot argument,
not private account names. The owner requested excluding the known eMMC CID
only; that does not exempt other device identifiers. No identifiers were
added to tracked evidence.

Raw scan output is outside the repository under
`/tmp/opencode/gta4l-privacy-audit-20261122/`.

The `configuration`, `display` and `diagnostics` next actions now distinguish
consumed S5z6 from built/unflashed S5z7. Historical evidence still needs
commands and source revisions recovered individually. A documentation
commit is not automatically the source revision a test exercised. Do not
invent a command, or change a device/host entry to source merely to pass
the checker.

The fresh inventory finds **71 entries** with missing command/revision fields:
configuration 3, display 66, diagnostics 2. The record checker still stops
at the first configuration entry. Local inventory and checker output are
`out/gta4l/phase-ab-audit-20261122/evidence-gaps.json` and
`porting-record.log`. Resolving these entries is unfinished, not a passed
check or a reason to falsify provenance.

## Data capacity and memory

The current prepared `kern_exec.c:gta4l_build_summary()` calls
`vfs_statfs(gta4l_owner_data_mount)` and copies `f_blocks` and `f_bfree`.
`bsd/vfs/kpi_vfs.c:vfs_statfs()` simply returns `&mp->mnt_vfsstat`;
it does not issue a filesystem query. The refresh path
`bsd/vfs/vfs_subr.c:vfs_update_vfsstat()` separately requests attributes and
calls `vfs_getattr()`.

Consequently S5z6's `16384/9917` is cached headroom, not proof of fresh
free-space availability or exclusion of ENOSPC. Even fresh `f_bfree`
would need interpretation alongside `f_bavail`, filesystem errors and
metadata allocation/reservations. Do not grow the seed from this value alone.
Calling a potentially blocking filesystem refresh at the deadline would
also require a separate safety design; it is not added by this audit.

The older S5w memory report and current diagnostics must not be conflated:
the current source already has `gta4l_jetsam_reason[]`, namespace counters,
`memorystatus_level`, and free/wired/active/inactive/speculative/compressed
page counts. S5z6 reports 1,588 free pages (6.20 MiB at 4 KiB/page) but also
reclaimable categories. Its recorded lack of jetsam does not establish that
no pressure or other allocation failure occurred. Neither pressure nor
ENOSPC is established as the display cause.

## Process/task lifetime: checked facts and remaining proof

Inspected the prepared XNU 10063.141.1 source:

- `kern_exec.c:gta4l_proc_wait_class()` actually holds `proc_lock(p)` across
  `proc_thread(p)` and `thread_reference(t)`. `kern_proc.c:proc_thread()`
  asserts ownership of `p_mlock`. The previously suspected unlocked
  `proc_thread()` call is **not present**.
- `gta4l_task_census()` holds the process reference across the bounded task
  thread-reference walk, then releases it before classification.
- `kern_proc.c:proc_get_task_raw()` addresses the adjacent task allocation;
  `proc_task()` additionally checks `P_LHASTASK`.
- Process/task storage is jointly allocated, with distinct
  `P_REF_PROC_HOLD`/`P_REF_TASK_HOLD` flags.
- `kern_exit.c:proc_exit()` drains process references before later exit
  cleanup. However, `osfmk/kern/task.c` also destroys the task lock during
  task teardown. Allocation lifetime alone is not a complete proof of
  task-lock lifetime.

The whole exit/exec/task-final-reference ordering still needs a complete
proof against the caller's process-reference interval. This audit does not
claim a use-after-free or a completed concurrency proof. **Park second-hop
implementation until that proof is complete**, rather than extending a
host seam that cannot establish the real scheduler/teardown ordering.

## Second-hop feasibility

The existing sampler distinguishes ordinary port, port-set and special-reply
wait queues; other cases remain unclassified. Its resolved PID/generation
pair is available for special-reply state 2, not arbitrary kernel wait types.

A legitimate follow-up could census the first independently validated
container-manager owner at one additional bounded depth, with PID/generation
reuse and cycle rejection and no recursive traversal. It cannot truthfully
label a generic wait as a vnode lock or an AKS user-client operation using
the currently available fields. Such labels require separately justified
instrumentation, not inference from a process name or wait hint.

Before implementation: finish the lifetime proof; specify both-hop scan
budgets, first/final sample storage and worst-case panic bound; retain
references through sampling; add cycle/reuse/release/limit mutation tests.
This remains diagnostic work, not a demonstrated display fix.

## QEMU inventory

The shared tree already contains
`scripts/check-target-display-discovery-checkpoints.py`. It describes
same-process SpringBoard display queries and backboardd discovery in
historical HVF observations with an exact pinned kernel and reports. Thus
"SpringBoard has never been investigated in QEMU" would be incorrect.

Those required historical inputs are absent here:

- `build/xnu-prelink/native-owner-pgz-fixed-candidate.macho`
- `build/darwinboot-owner-hvf-springboard-display-query/gdb-stop.json`
- `build/darwinboot-owner-hvf-backboard-display-discovery/gdb-stop.json`

The current host is Linux with `qemu-system-aarch64` available, not the
historical HVF host. The old checker does not qualify a current TCG or gta4l
replay. Local inventory: `out/gta4l/phase-ab-audit-20261122/qemu-inventory.json`.
No emulator was launched and no missing checkpoint result is claimed.

Next: locate a reproducible original-userland TCG fixture and its required
signed root/seed inputs, or reconstruct it with an explicit bounded test.
Do not copy historical success claims, add fake hardware nodes, or bypass
trust/root checks to make a replay appear successful.

## Remaining functional investigation

The known `entryForContainerIdentity:error:` / `metadataWithError:` selector
calls are still only a static dependency lead. This pass has not resolved
their deeper implementation or PID 61's live request. Audit those exact-target
methods before selecting any metadata, key-store or seed change.

No flash helper was run. Existing image reports must be re-bound after
the source commits; a historical preflash pass is not a current Git-head
qualification.
