# S5z6 build record: full fork sync, software key wrapping and the lsd census

Date: 2026-11-21. Scope: bring the shared UniXNU fork to upstream main,
upgrade AppleKeyStoreState to the software-wrapping component, and add a
bounded one-hop census of the `lsd` threads that own SpringBoard's state-2
special reply. The kernel is `b6e90cc3`'s successor `cb44c9f6` and the label
is `gta4l s5z6:`.

**Consumed: flashed and booted once; read-only close-out passed. Never boot
or reflash S5z6 or an earlier consumed image.** Software wrapping calls
succeeded, but selectors 4/5/72 and frames remained zero. See the result below
and [the subsequent host-only traversal repair](census-bounded-walk.md).

## Why this rung

S5z5 cleared the mobileactivationd container trap but left the display stall
exactly where it was: SpringBoard still waited at 602 s and 932 s for a
state-2 special reply owned by `lsd`, and selectors 4/5/72 and frames stayed
zero. Two independent gaps were visible in the same line:

- every rung since S5u had selector 10 (key wrapping) refused, so the
  keychain could not create or read keys; and
- the summary named `lsd` but not what `lsd` itself was waiting on.

Upstream fixed the first in `5454637`/`634caf7` ("wrap keys in software").
The second needs one more hop, bounded to a single process and one instant.

## Shared fork sync

The fork was 47 commits ahead of upstream `16e592a` and upstream main was
814 commits ahead. The sync is a merge, not a rebase, so the fork commits
keep their identities:

| Field | Value |
| --- | --- |
| Upstream merge | `b1ce461` (upstream main `8542980d`, 2026-11-19) |
| Working-tree edits preserved | `2e48201` (storage audit, driver builder, RAM-root fixture, timer hold) |
| Follow-up component/test commit | `f7b0c1c` |
| External backup bundle | `$HOME/unixnu-backups/unixnu-fork-20261121-wip.bundle` (all refs, verified) |

Conflict resolutions that matter to the board:

- `bootimg` keeps the fork's `/chosen` `linux,initrd-start/end` nodes,
  `append_dtb` and `kernel_compression`, and takes upstream's template
  transport, ramdisk encoding, v3/v4 verify and atomic publish. The initrd
  nodes are load-bearing: Mu-Silicium's gta4l config has no ramdisk PCD
  fallback.
- `userdata` keeps board.toml `[userdata] objects` (the two `.vroot` data
  objects) and adds upstream's `--object` and optional windows.
- `profiles` allows arm64e and macOS while keeping the package-contract and
  profile-name guards.
- `ArmCpu` and `DarwinBoot` keep the fork pins: the GICv2 and
  compressed-kernel work is not upstream.
- AppleKeyStoreState moves to `6ff4f11`. Upstream's catalog records
  `8c70daf8`, but that commit is not reachable from `origin/main`; the
  recorded gitlink and the branch both name `6ff4f11`.

Upstream's newer component set assumes kernel interfaces this branch does
not carry (the first link failure was RamBlock's
`_ml_static_mfree_prepare`/`_native_ufs_store_write_cached`). The qualified
pins are therefore retained for ArmCpu, GopFramebuffer, RamBlock, Adreno740,
AdrenoMetal, ArmSmmu4K, VerifiedRoot and XnuPrelink. GopFramebuffer is also
a hard pin: upstream `b0d812d` adds about 770 lines to the display driver and
its `NativeLegacyDisplay.cpp` crashes the available clang-24 in `ParseAST`;
the crash reproducer is `/tmp/NativeLegacyDisplay-f285b6.cpp`, not tracked.

The upstream unit suite passes except the four `boot_template` errors that
fail identically on a pristine `upstream/main` worktree on this host.

## Component: AppleKeyStoreState software wrapping

`package/Gta4lKeyStoreProbe.cpp` now defines
`native_aks_device_id(uint8_t *, size_t)`, the hook the upstream component
calls for its software wrap key. It reads `/chosen/unique-chip-id`, requires
at least 8 non-zero bytes within the caller's capacity and returns 0
otherwise. The payload's chip id is the placeholder `0x1122334455667788`, so
the key is public and predictable; **this is not hardware data protection**
and nothing persists because RAM Data is discarded each boot.

The boot arguments follow the component's current names: `aks=1` enables the
state answers and wrapping, `aks-sls=<0..7>` overrides the reported lock
state. The lock state stays **0** (the board's existing convention); upstream
sheng's `aks-sls=3` is not copied. The `sheng-aks*` names were renamed with
the component. Selector 31 stays refused, as do keybag, passcode and
reference-key operations.

The panic summary now also prints `w=<calls10>/<errors10>/<calls11>/<errors11>`
when selector 10 or 11 was used, so a successful wrap is visible.

## Diagnostic: bounded one-hop lsd census

At the 570 s sample and at the deadline, only when SpringBoard's wait is a
state-2 special reply with a resolved knote owner:

1. `proc_find(owner_pid)`, then `gta4l_task_thread_refs` in `osfmk/kern/task.c`
   takes `task_lock`, checks `task->active`, walks `task->threads` with
   `queue_iterate`, calls `thread_reference` on at most 32 threads into a
   fixed array and reports the total, then unlocks. This is the
   `task_threads_internal` pattern. BSD cannot see `struct task`, so the walk
   lives in `task.c` rather than `kern_exec.c`.
2. With no task lock held, each referenced thread is classified with the
   existing `gta4l_thread_wait_class`, then `thread_deallocate`d.
3. The summary prints `l0=<census>` for the 570 s sample and `l=<census>` for
   the deadline: `<total>:<R>/<P>/<S>/<O>[+]` plus `r=<link>:<pid>:<name>`
   for the first lsd thread in a special-reply wait.

No stack walking, stackshot, task suspension, kmsg read or second hop is
used. The census buffer is 48 bytes and the worst-case line with both
censuses remains under 1000 characters.

The new patch is `patches/xnu/gta4l-s5z6-lsd-census.patch` and is last in
`patches/xnu/series`. The `gta4l-s5z3-knote-owner.patch` now also records the
resolved knote owner PID for the census. The label is `gta4l s5z6:`.

## Kernel and storage ABI

| Field | Value |
| --- | --- |
| Kernel | `cb44c9f6ea6761077b96743269739946cecc2b7d88bafe92851ff6bfa416d066` |
| Kernel bytes | 51,937,280 |
| Label | `gta4l s5z6:` |
| Storage-ABI audit | `out/gta4l/storage-abi-cb44c9f6ea6761`, 190 slots / 181 bindings / live native 4K |
| Fixed point | rebuilt with the new audit, same kernel hash |

The audit was regenerated with the board's Linux/QEMU path against the new
candidate, then the kernel was rebuilt with that audit. The second build
produced the same hash, so the block archive and audit agree.

## Payload and BOOT

| Field | Value |
| --- | --- |
| Payload | `622c6d61b8a9b39b9206cf2fc7428bfaf351bc3f621792feeadb7ca7d6a699f3` |
| Payload size | 80 MiB |
| Diagnostic | `emmc-block-3-root-data` |
| Arguments | `sheng-pmgr=2 gta4l-deadline=900 gta4l-sample=570 offline-key-events=1 aks=1` plus the five `gta4l-emmc-*` root tokens |
| Data seed | S5z5 `575026c2…` packed / `8f7de1ee…` raw, unchanged |
| Trust | original static system bundle `7416ca4f…` |
| BOOT | `b5518be409d3c68ada1a2afc4eae616ee8786ee56406732495f5bc664721e9d8` |
| BOOT bytes / blocks | 85,688,320 / 20,920 |
| First 4 KiB | `2bbced58f382bb186e50041437b7d54f0011339aeafadf80d6bc1efb99108a2a` |
| Baseline | S5r `241cc740…`, only the ramdisk differs |

The seed, trust bundle, firmware, DTB and all five root tokens are unchanged
from S5z5. The only payload differences are the kernel and the `aks=1`
argument name.

## Gates

`out/gta4l/ram-root-emmc-s5z6-census-evidence/preflash-report.json` contains
30 gate/check records and an overall passing result, bound to
`4e7d2ab455b7555b7cabdc451ba94f764a2acbb8`:

- format and the negative control, full summary pairing/argument table,
  display diagnostics, panic format, storage-ABI positive/negative, payload
  builder, packager, BOOT image, display post-link with the key-store
  archive, the S5z6 census variant test, and the S5z5 seed gates.
- `test-gta4l-s5z6-census-variant.py --require` rejects six broken variants
  (unbounded walk, missing reference, lock nesting, missing release, ungated
  census, owner not recorded) and accepts the unmutated sparse tree.
  This was the historical gate: its "unbounded walk" mutation changed the
  reference cap, but did not detect the original full-list traversal. The
  subsequent compiled traversal test rejects that actual legacy body.
- the upstream AppleKeyStoreState `test_closed_boundary.py` passes: closed by
  default, state mode answers state/bookkeeping and wraps/unwraps keys, and
  every other selector is rejected. The test's generated `test.cpp` needs
  `-Wno-misleading-indentation` on this host's GCC 11 and lacks `<cstdint>`
  under clang 22; that is the upstream harness, not the component.
- eMMC core 221/137, probe 196/100 and block 527/201/3/52 pass. The documented
  current block count moved 523 -> 527 and the historical snapshots are
  unchanged.
- `scripts/check-gta4l-legacy-display.py` now takes `--source-root` so it
  checks the tree that produced the archive report; the default still names
  the old `gta4l_fullroot` profile.

## What this rung can and cannot show

- If selector-10 failures fall to zero and `w=` shows successful wraps, the
  software wrapping is active. If the `lsd` wait then clears, or selectors
  4/5/72 or frames move, the display path advanced.
- If wrapping works but `lsd` still waits, the census supplies a dependency
  lead, not a causal fix. Its original shared PID relay can race, and its
  short process label cannot distinguish the target's two container-manager
  executables.
- The census is one instant per sample, one process, at most 32 threads. It
  does not prove a request is continuous or that lsd is the display
  dependency.
- No activation record, daemon policy, trust/root/storage path, deadline,
  60 Hz policy or AKS lock state changed. The software key is not secret and
  is not hardware protection.

## Device state

The S5z6 BOOT was written to p69 on 2026-11-21 after the S5z5 close-out
passed, the preflight report matched the current commit and the owner
authorized the single write. The tablet was in TWRP (3.7.1_12-0_YFMARCO,
battery 94% and charging, Data unmounted).

| Region | Value |
| --- | --- |
| Image region | `b5518be409d3c68ada1a2afc4eae616ee8786ee56406732495f5bc664721e9d8` |
| First 4 KiB | `2bbced58f382bb186e50041437b7d54f0011339aeafadf80d6bc1efb99108a2a` |
| Last image / after-image / last partition | `0c78f1b7…` / `ad7facb2…` / `575bebc5…` |
| Full p69 after write | `3bf4dd050f6c79cad0f2ac7b6484bd92c47ca34c53d8f82e4188d45ef946ec2f` |
| RECOVERY / EFS / sec_efs | `14e11370…` / `51fa824c…` / `3a265d58…`, unchanged |
| Userdata manifest / OS.vroot / SystemOS.vroot | `3ddf4d4f…` / `5f14cb46…` / `e3cbe583…`, unchanged |

Exactly 20,920 blocks were written and read back; the device staging copy was
removed. The owner booted it once. The existing read-only TWRP close-out
passed against full p69 `3bf4dd05…`: image, first 4 KiB, boundary blocks,
RECOVERY/EFS/sec_efs, userdata manifest and both vroots matched. Data was
unmounted; the close-out performed no device write or reboot. This is a
record of the already completed operation, not an instruction to repeat it.

## Owner boot result (consumed)

Source: the owner's transcribed panic line, not a newly captured photo or
serial log. The apparent `10=` field is read as `l0=` from the exact format
string in `kern_exec.c`; no other field correction is assumed.

| Field | Result and limit |
| --- | --- |
| Uptime / root ready / first sample | 930 / 295 / 600 seconds |
| SpringBoard dependency | `m1=2/1/R/2:100:lsd` and final `w=2/1/R/2:100:lsd,2/1/S`; same sampled owner, not proof of one continuous request |
| First census | `l0=6:0/0/0/6`; six other-class threads, not necessarily runnable |
| Final census | `l=6:1/0/0/5 r=2:61:contai`; one special-reply wait; PID 61's exact executable/request remains unknown |
| AKS wrapping | `w=11/0/4/0`: 11 wrap and four unwrap calls, zero reported errors; cross-boot persistence not tested |
| Remaining AKS errors | Eight, accounted for by `f31=177:profiled/8/e00002c7`; not demonstrated to cause the `lsd` dependency |
| Display | Selectors 4/5/72, prepare/swap and frames remain zero; no real display frame |
| Root/storage/trust | `bad=0`, root accepted, storage `errors=0 recov=0 offline=0` |
| Memory | 1,588 free pages, matching `free=0x634`; inactive/speculative pages remain and no jetsam exit is recorded; OOM is not established |
| Data | `16384/9917` is cached mount-stat headroom, not a fresh APFS query excluding ENOSPC |
| Traps | SpringBoard/liveactivitiesd buckets empty; financed has the previously observed Swift assertion address `0x1812e12f0` |

The API-level wrapping refusal is removed but was insufficient to explain the
display stall. Link state 2 means a server-dequeued request, not proven
deadlock. Neither changing AKS answers, inventing container metadata,
increasing Data nor extending the deadline follows from this result.

## Revisions

- Board implementation: the commit recorded by
  `preflash-report.json` `git_head`.
- Shared fork: merge `b1ce461`, component/test follow-up `f7b0c1c`.
- The fork branch `gta4l-sync-20261121` is pushed to the owner fork
  (upstream `b1ce461`, pins/tests `f7b0c1c`).
