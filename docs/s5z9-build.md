# S5z9 host candidate: why are lsd's threads waiting?

Status: **consumed; read-only close-out passed.** Flashed once to p69 (BOOT
`f235c846…`, post-write `e3764697…`) and booted once; the owner transcription
is in the section below. The post-boot read-only close-out passed on 2026-11-25
in TWRP 3.7.1 (battery 66%, full p69 `e3764697…`, image region `f235c846…`,
protected partitions unchanged). Never reboot or reflash S5z9. Its diagnosis is
superseded by S5z11 ([docs/s5z11-build.md](s5z11-build.md)). S5z8 is consumed
(see its record).

## Motivation from the S5z8 owner boot

Owner transcription of the S5z8 panic line (summary; full table belongs in
the S5z8 record once its close-out is done):

- SpringBoard still holds a state-2 special reply owned by `lsd`
  (`m1=2/1/R/2:94:lsd`, same at the final sample). This dependency has been
  present in every rung since S5z3.
- lsd's threads sampled entirely in the census "other" class:
  `l0=7:0/0/0/7`, `l=6:0/0/0/6`. No special-reply wait, so the S5z8 second hop
  was correctly not taken. S5z6's `r=2:61:contai` did not reproduce.
- Selectors 4/5/72, prepare/swap and frames remain zero.
- mobileactivationd's `main+0x1eecc0` trap returned once (see below).

`osfmk/kern/thread.c:gta4l_thread_wait_class()` assigns class 0 ("other") to
threads not in `TH_WAIT`, waking threads, and waits on any non-port waitq
(turnstiles/ulocks, semaphores, parked workqueue threads, kernel locks,
sleep-with-inheritor). It already reads `block_hint` under the thread lock;
the census discarded it. `osfmk/kern/block_hint.h` defines hints
0x00–0x14 (`UserLock 0x0a`, `PThreadMutex 0x0b`, `PThreadCondVar 0x0e`,
`ParkedWorkQueue 0x0f`, `WorkloopSyncWait 0x10`, `SleepWithInheritor 0x12`,
…).

## Host audit findings (read-only)

### lsd services

The original `com.apple.lsd.plist` lists one daemon (`/usr/libexec/lsd`) with
13 Mach services, including `com.apple.lsd.mapdb`, `.modifydb`, `.rebuild`,
`.open`, `.xpc`. The state-2 linkage names lsd's workloop, not the service, so
which request SpringBoard waits on is not recoverable from the panic line.
Because RAM Data is re-seeded each boot, a LaunchServices database rebuild on
every boot is a plausible reason for a long lsd dependency. Unverified: S5z9
can distinguish "lsd threads running" (`n`) from lock waits (`0a`/`0b`) and
idle parked workqueue threads (`0f`).

### mobileactivationd container-path trap

Original 21H461 `usr/libexec/mobileactivationd` (`9eccf095…`):

- `_main.cold.10` logs `"Failed to copy container path(s)."` and `os_crash`es
  (`brk #1` at `0x1001eecc0`).
- `_copy_system_container_path` (`0x1000367d0`) runs once per process
  (`dispatch_once`) and caches the result in a static, so one failure is
  permanent for that process. It calls
  `container_system_path_for_identifier(NULL, &err)` and discards the error.
  `_copy_group_container_path` calls
  `container_system_group_path_for_identifier(NULL, group, &err)` likewise.
- `libsystem_containermanager.dylib` (shared cache, decoded linkedit exports):
  the lookup builds a `container_query` inside `os_activity_apply` and calls
  `container_query_get_single_result`. Its only send sites use
  `xpc_connection_send_message_with_reply_sync` (or the async variant); no
  semaphore or timeout is on the query path.

So a NULL path means containermanagerd returned an error, or the XPC
connection failed. It is **not** a client timeout: a merely slow
containermanagerd would block mobileactivationd, not crash it.

Cross-boot history with the same S5z5 seed `575026c2…`: S5z5 none, S5z6 none,
S5z8 one trap. Without the container directories: S5z3 none, S5z4 six. The
S5z5 conclusion "container hypothesis confirmed" is therefore not supported;
the directories may be necessary but are not sufficient, and the trap is
intermittent. S5z5 and S5z6 stalled without the trap, so it is not the display
cause. Correcting the S5z5 record is part of the deferred record work.

### Not done in this pass

The containermanagerd server-side handler for system/system-group lookups was
not traced; whether it can return an error before its class cache finishes
`_queue_syncWithDisk` remains open.

## Changes

- Deselect `gta4l-census-second-hop.patch` and `gta4l-s5z8-label.patch`
  (files retained). Add `gta4l-census-hints.patch` and
  `gta4l-s5z9-label.patch` after the S5z7 series.
- `gta4l_task_census_hints()` sits before `gta4l_task_census()` and uses the
  same bounded reference walk, generation check and release discipline. It is
  called only at the final deadline sample; the first-sample `l0=` census is
  unchanged.
- Final `l=` format: `<total>:<entries>`. An entry is a two-digit hex block
  hint plus the count of waiting threads with that hint (`0f4` = four parked
  workqueue threads), `n<count>` for threads not in `TH_WAIT`, `x<count>` for
  an out-of-range hint (or no helper). Entries are ordered by count; `~` marks
  omitted entries and `+` unsampled threads. Hard cap 40 characters; under 41
  bytes of buffer it fails without output.
- No new lock, reference, stack walk, task suspension or port access beyond
  the existing helper. No policy, seed, AKS, deadline or trust change.
- Preflash rung `s5z9…` requires the `gta4l s5z9:` kernel label and
  `scripts/test-gta4l-census-hints.py --require` against the prepared tree;
  the label predicate and display test accept `s5z9` and reject `s5za`/`s5z90`.

## Host verification

```sh
TMPDIR=/tmp/opencode python3.11 -B scripts/test-gta4l-census-hints.py
TMPDIR=/tmp/opencode CC=clang python3.11 -B scripts/test-gta4l-census-hints.py
```

The suite compiles the actual helper with the guarded owner seam. Cases:
mixed hints with not-waiting and invalid buckets, ordering, hint 0x14,
unsampled `+`, 21 distinct hints overflowing to `~+` within 40 characters,
zero threads, generation mismatch, missing task/process, PID 1, undersized
and null buffers, and an unrelated reentrant sample. Ten compiled runtime
mutations are rejected (origin reuse, missing release, lost not-waiting
bucket, hint range, cap removed, lost `+`, lost `~`, reversed order,
undersized buffer, PID 1). Both `cc` and Clang pass.

On isolated S5z9-applied source the panic-bound, bounded-walk, owner and
six-variant suites also pass, and the target compiler format/syntax check
passes for all 11 patched kernel files. `--require` rejects the S5z8 tree.
Fixed-prefix accounting: first census ≤42, final ≤40, 999/1000 characters
before `brk=`, unchanged from S5z8.

## Reading the S5z9 result

- Mostly `n`: lsd is running (busy, e.g. a database rebuild); look at CPU and
  database work rather than IPC.
- Mostly `0a`/`0b`/`0e`/`12`: lsd is blocked on a user lock or condition; the
  next diagnostic is naming the turnstile inheritor (separate design).
- Mostly `0f` with SpringBoard's request linked to lsd's workloop: the request
  is delivered but no workqueue thread is servicing it.
- `02`/`03`: lsd is waiting for its own Mach messages (idle server).

None of these by itself is a display fix.

## Kernel and image qualification

| Item | Result |
| --- | --- |
| Preserved S5z8 kernel | `9e706482…`, local `preserved-s5z8/` |
| Bootstrap build (S5z8 audit) | exit 0 |
| First ABI audit | failed: QEMU gdb connect refused, empty QEMU logs, no exit code (startup race); log kept as `s5z9-abi-0-failed-qemu-connect.log` |
| Resumed audit → rebuild | same kernel; fixed point pass |
| Kernel | `8ff3c9893890c6eb562730aaf4ab954676727c757d2c9b6d8428bf8f7113cfbd`, 51,937,280 bytes |
| Storage ABI | `out/gta4l/storage-abi-8ff3c9893890c6`, ABI controls pass |
| Payload | `a4d15cf7…`, 80 MiB, same seed `575026c2…`, trust bundle and kernel args as S5z8 |
| BOOT | `f235c8462e2aa840c3ed583dcc5973b51f3cebce1c7a6ca6a9735f12782f25de`, pinned v5 baseline |
| Preflash | 34/34 including `s5z9-kernel-label` and `census-hints-runtime`; report SHA-256 `ecf331ae…`, `git_head` `8b2cb7b` |

The report binds `8b2cb7b`; this docs commit moves HEAD, so preflash must be
regenerated at the final commit before any flash. S5z9's pre-write state
must be S5z8's post-write p69 `0ddef710…`, and the S5z8 read-only close-out is
still pending. Local evidence: `out/gta4l/s5z9-host-qualification-20261124/`
and `out/gta4l/ram-root-emmc-s5z9-block-hint-evidence/`.

No flash helper was run. No device access, flash or owner boot occurred.

## Owner-boot result (consumed, 2026-11-24)

Source: owner transcription of the panic line, not a captured serial log.
Flashed once to p69 and booted once; S5z9 is consumed.

| Field | Value | Reading |
| --- | --- | --- |
| `m1` / `w` | `2/1/R/2:99:lsd` at both samples | SpringBoard still waits on lsd's state-2 reply |
| `l0` (first, classes) | `7:0/0/0/7` | All "other" class |
| `l` (final, hints) | `7:0f3,0a2,101,n1` | 3 parked workers (0x0f), 2 user-lock waits (0x0a), 1 workloop sync wait (hint 0x10), 1 runnable |
| `s2` / `brk X` | `none` / `none` | No mobileactivationd trap this boot |
| `abn4` | `IOMFB_FDR_Lo/82/256`, `prng_seedctl/21/3328` | Plain non-zero exits |
| `data` (cached) | `16384/8072` | Not an ENOSPC test |
| `mem` | free `1183` pages | Lowest so far; pressure not proven |
| AKS | `w=11/0/3/0`, f31 profiled x8 | Unchanged |
| display | selectors 4/5/72, prepare/swap, frames all 0 | No frame |

Interpretation: lsd is neither an idle server nor short of workers. Its
request threads are queued inside it: one busy holder (rebuild-like) or an
intra-lsd chain. Next diagnostic: S5z10 (`lc=` lsd CPU time, `lo=` lock owner),
see the plan file `gta4l-s5z9-result-audit-s5z10-plan.md`.

S5z8 close-out: performed implicitly by S5z9's read-only preflight, which
confirmed p69 held S5z8's post-write state `0ddef710…` before the write.

## Read-only close-out (passed, 2026-11-25)

Device reached in recovery (TWRP 3.7.1_12-0_YFMARCO, battery 66%, userdata
unmounted). Measured values against recorded S5z9 post-write expectations:

- `full p69`: `e376469749ca64f09d5e67c7394f0f5d807de53a80f2c0695ab409b866420252` (match)
- `image region` (20,920 blocks): `f235c8462e2aa840c3ed583dcc5973b51f3cebce1c7a6ca6a9735f12782f25de` (match)
- `first 4 KiB`: `24eaf79c8d7909363cabcec8833bdda27e007f7f817bc192f596baafaaa6e960` (match)
- `last image block`: `0c78f1b7f84cba6d89c4c490a2eaa3bcb49a9b1a697e5019309d65f5732b3730` (match)
- `after-image block`: `ad7facb2586fc6e966c004d7d1d16b024f5805ff7cb47c7a85dabd8b48892ca7` (match)
- `last partition block`: `575bebc549d8bdf8b6e397da0fc13b7a98d4414b67c98be21eac3e4b4c19d71a` (match)
- `recovery` (p68): `14e11370c40fd5b70a3dba1d49283e938001141c9d5f8de6685653e6a793f5ae` (match)
- `efs` (p26): `51fa824c4bea060f6bf42ee9c1a8c95657a35e3f872a8799f5762963a12f37bd` (match)
- `sec_efs` (p27): `3a265d587700b3e4899f7d13617c3cd3ae9aa3c9972d8d47f04f9b13b9c05970` (match)
- `userdata manifest`: `3ddf4d4f494a8e6387da12b5cca9af627119abc1a345a84c867afbae93cf989f` (match)
- `OS.vroot`: `5f14cb46c74da9cfd64a456d589c845d81ffe3e7547fd035ca3a1961c9eefcb8` (match)
- `SystemOS.vroot`: `e3cbe58362060689f806cc81ecd5569debedcfa0b8df4da9875bbd79ba01afc8` (match)

Close-out verdict: PASS. S5z9 is closed out; never reboot or reflash.

