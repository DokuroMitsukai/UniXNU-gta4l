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

Follow-up history searches found record-introduction/change commits for all
71 entries. These are candidate provenance, not automatically tested source
revisions. Three seed-check entries could be repaired against the actual
preserved passing preflash reports: S5z4
`179a4242e870b32fe026e9fe2400d4f20d7006b2` and S5z5
`10e1d7bb7934b2441e126a2b311a1571633c83f6`. Their reported test invocations
were checked before adding revision fields. **68 entries remain incomplete.**
No original device command is inferred from an unrelated documentation commit.
Recovery proposals and history candidates are stored locally in
`evidence-recovery-proposals.json` and `evidence-origins.json`.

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

Follow-up: [the second-hop record](census-second-hop.md) traces the
non-initproc exec/exit drains and thread-held task references, implements
that restricted scope, and records compiled rejecting tests. It supersedes
the implementation hold above for this scope only; no kernel build,
real-scheduler test or hard latency guarantee is claimed.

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

### Exact-target follow-up

The 21H461 Objective-C metadata was decoded using its shared selector base
(`__objc_opt_ro` version 16), not by treating optimized selector offsets as
ordinary PC-relative strings. The relevant methods are:

| Class / method | Unslid implementation |
| --- | --- |
| `MCMContainerCache entryForContainerIdentity:error:` | `0x1cec05d1c` |
| `MCMContainerCache entryForContainerIdentity:classCache:error:` | `0x1cebeafc0` |
| `MCMContainerClassCache cacheEntryForIdentifier:` | `0x1cebeb28c` |
| `MCMContainerClassCache waitForSynchronizationToComplete` | `0x1cebeb40c` |
| `MCMContainerClassCache asyncStartSynchronization` | `0x1cebeb46c` |
| `MCMContainerClassCache _queue_syncWithDisk` | `0x1cebf26e8` |
| `MCMContainerCacheEntry metadataWithError:` | `0x1cec05e64` |
| `MCMContainerCacheEntry _readMetadataForIdentifier:containerPath:error:` | `0x1cec8f438` |
| `MCMMetadataMinimal initByReadingAndValidatingMetadataAtContainerPath:userIdentity:containerClass:userIdentityCache:error:` | `0x1cec333dc` |

The cache-entry path calls `waitForSynchronizationToComplete` before
`lock_cache` / `objectForKeyedSubscript:`. The wait method invokes
`asyncStartSynchronization` and passes the queue at receiver offset 64 to
an imported call with a static block. The synchronization path includes
`_queue_syncWithDisk`, directory/metadata repair and processing of URL and
corrupt-entry lists. This establishes a **cache-readiness dependency**, not
PID 61's actual wait or a proven queue cycle.

`metadataWithError:` checks cached metadata, reads it through
`_readMetadataForIdentifier:containerPath:error:`, and handles a type-108
failure with the original `_metadataFromContainerPath:...` path. The read
path reaches `MCMMetadataMinimal`'s validating file reader and the original
permissions-error repair block. Do not translate that original fallback
into permission to invent board seed metadata.

Named hypotheses for the next observation:

- **Cache synchronization/readiness stall:** its initialization queue has not
  finished directory/metadata work when the client requests an entry.
- **Deeper metadata/repair dependency:** that work itself waits on another
  process or filesystem operation.

Neither warrants a functional seed, AKS, deadline or daemon-policy change
yet. The second-hop's supported IPC/other wait classes can help distinguish
these cases; it cannot name a vnode lock from an unclassified wait.

Local parsed metadata and call-prefix reports are
`container-methods.json`, `container-deeper-calls.json`,
`container-metadata-reader-calls.json` and
`container-sync-and-file-reader.json` under the host-audit evidence
directory. Prefix traces stop at the first return/restored-stack tail call
or a byte cap; they are not whole-CFG proofs. At that stage linkedit metadata
was still compressed, so imported names were not guessed from stub addresses.
The read-only prefix helper is outside the repository at
`/tmp/opencode/gta4l-container-call-prefix.py`.

### Linkedit recovery and confirmed queue APIs

Direct `7z` extraction failed with `Unsupported Method` (exit 2). Its partial
output was **not** used as a cache file. The retained APFS type-14 resource
forks were then decoded with MIT-licensed
[libzbitmap](https://github.com/eafer/libzbitmap) revision
`2fcb0809f5879697c6f97df8058e9f7b1df96e0d`, C-source SHA-256
`364cc02c00b138241b57d4f0fe512e7c6ec5de4c6f8d4de47df494636f7585cd`.
It was compiled only in the external temporary directory, not installed
or vendored. Three synthetic round trips pass; every decoded 64 KiB block
(or final remainder) has the declared length.

| Subcache | Decoded bytes | SHA-256 |
| --- | ---: | --- |
| `.34.dyldlinkedit` | 27,410,432 | `2ca97d9b160600576700f7f3097a1a4aa5f5fd4409e23e5ba821f3b9d883221f` |
| `.52.dyldlinkedit` | 404,865,024 | `5da109fd9ea4f3d62b90dfb0699c03be56adea6ee5d36c6b9bbe5f5a588390ea` |

Both decoded headers match the main cache's subcache UUID, suffix and VM
offset entries. This is format/size and cross-metadata validation, not an
independent Apple-decoder byte comparison.

The recovered export trie confirms:

- `waitForSynchronizationToComplete` calls `asyncStartSynchronization`,
  then **`dispatch_sync`** (`0x18f5c4704`, resolver `0x18f5b4230`).
- `asyncStartSynchronization` uses **`dispatch_async`**
  (`0x18f5c3fe4`, resolver `0x18f5b2b38`) on the same receiver queue field.
  Its block at `0x1cebf2f68` checks scan UUIDs and conditionally calls
  `_queue_syncWithDisk`.

Recovered `LC_FUNCTION_STARTS` bounds replace the earlier prefix-only
assumption for these scans. Reports: `dispatch-exports.json`,
`container-function-bounded-calls.json` and
`container-queue-initialization.json`. They establish static control flow,
not a live wait or an executed branch.

An important negative finding: the normal creation path
`_queue_containerClassCacheForContainerClassPath:` at `0x1cebf6a64` passes
**NULL in x4 (`targetQueue`)** at `0x1cebf6af8`. The initializer at
`0x1cec319c0` uses `dispatch_queue_create` for that case rather than its
non-NULL `dispatch_queue_create_with_target` branch. A simple "the scan
queue targets the caller's queue" deadlock is therefore **not established
by this path**. Do not change queue targeting or disable synchronization
to manufacture progress.

External decoder/trace commands:

```sh
python3.11 -I -B /tmp/opencode/gta4l-decode-linkedit.py
python3.11 -I -B /tmp/opencode/gta4l-container-full-calls.py \
  0x1cebeb40c 0x1cebeb46c 0x1cebf2f68 0x1cebf26e8
```

The decoder intentionally refuses to overwrite outputs. Decoder provenance:
`/tmp/opencode/gta4l-cmc-linkedit-20261122/decode-result.json`;
cross-validation: `linkedit-subcache-validation.json` in the host-audit
evidence directory. Original source/cache files remain unchanged.

No flash helper was run. Existing image reports must be re-bound after
the source commits; a historical preflash pass is not a current Git-head
qualification.
