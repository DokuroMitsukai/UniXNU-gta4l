# S5z11 host candidate: recheck the lsd owner read, bound the summary

Status: **consumed.** One BOOT-only write to p69 on 2026-11-25 (see
[Device write](#device-write-2026-11-25)); the owner boot produced the result in
[S5z11 result](#s5z11-result). The source, host seams and kernel fixed point are
recorded below. Superseded for new work by [docs/s5z12-build.md](s5z12-build.md).
S5z9 is consumed and its read-only close-out
passed on 2026-11-25 (full p69 `e3764697…`, protected partitions unchanged). Never
reboot or reflash S5z8, S5z9 or S5z10 (S5z10 was never flashed, but it is
superseded by this record).

## Why a revision

The S5z10 audit ([S5z10 record](s5z10-build.md), superseded) found three
defects in the diagnostic, not in the display path:

1. **`lo=` could name a wait that had changed.** The waiter's turnstile was
   pinned under the thread lock, but its generation, its waiting state, its
   identity and its block hint were not rechecked after the waitq lock was
   taken. XNU's own path does those checks
   (`turnstile.c`, `thread_update_waiting_turnstile_priority_chain()`).
2. **`lc=` could compare two different owners.** The first and final CPU
   samples were printed side by side with no check that the owner process was
   the same generation.
3. **The 982/1000 budget was not the real worst case.** The census strings
   can reach 40 characters at both samples, and `tramp=` is printed as an
   unbounded `%llu`.

## Changes

- **`osfmk/kern/turnstile.c: gta4l_thread_turnstile_owner(thread, hint,
  &owner)`** (moved from `thread.c`). The thread lock pins the turnstile, its
  generation and the observed hint; the lock is released; the waitq lock is
  taken; the thread lock is retaken under it (waitq -> thread, XNU's order).
  The inheritor is read only if the waiter is still waiting on the same
  turnstile, at the same generation, with the same hint. Return codes:
  `0` not a turnstile wait with that hint at the first read, `1` thread owner,
  `2` workqueue, `3` another turnstile, `4` changed during the read
  (inconclusive), `5` no inheritor.
- **`lo=`** prints `c` for code 4, `x` for code 0 (not a turnstile wait at
  read time), `n` for code 5, and otherwise the hint the helper validated.
- **`lc=`**: when both samples are valid and the owner's PID or generation
  differs, the final value is `g`. Only a same-generation pair is comparable.
- **`tramp=`** saturates at 99. This keeps the field width bounded and the
  display checker's anchors unchanged. (The plan preferred retiring the field;
  saturation was chosen to avoid moving those anchors.)
- Label `gta4l s5z11:`. The label patch is separate; `gta4l-s5z10-label.patch`
  is kept as a file and deselected.

The owner patch `gta4l-census-owner-lock.patch` is revised in place (S5z10 was
never flashed; its source is in commit `f2225c2`). Verified: S5z9 base +
owner patch + label patch reproduces the revised source byte for byte.

## Host verification

Each suite compiles the real code, not a copy, and runs with `cc` and `clang`
where noted.

| Suite | Result |
| --- | --- |
| `test-gta4l-census-owner-lock.py` | Positive plus eight rejecting controls: lock-order, turnstile release, owner reference, flag-ignoring kind, waking check, generation recheck, waiter-identity recheck, hint recheck. Each must fail with the seam's own message. Both compilers. |
| `test-gta4l-owner-cpu.py` (new) | `gta4l_owner_cpu_seconds()` and `gta4l_format_cpu()` from `kern_exec.c`: live, PID floor, gone, PID reuse, no task, 9999 saturation, format; five rejecting controls. Both compilers. |
| `test-gta4l-census-hints.py` | Helper stub takes the hint; `lo=` cases for owner, workqueue, `x`, `t`, `c`, `n`, none. Worst-case fixed prefix **999/1000** (see limits). Both compilers. |
| `test-gta4l-panic-bound.py` | Fixture uses 40-character `l0=` and `l=`, `lo=10>s0fw`, `lc=9999/9999`, `tramp=99`. Checks the `g` marker, the rechecked helper call and the `tramp=` clamp. |
| `test-gta4l-display-diagnostics.py` | Reads the applied `kern_exec.c` and `bsd_init.c` (no longer an old patch file). Accepts `gta4l s5z11:`, rejects `s5z110:`. |
| `test-gta4l-census-walk.py`, `test-gta4l-census-owner.py`, `test-gta4l-s5z6-census-variant.py` | Pass on the revised source. The variant sparse tree now includes `turnstile.c`. |
| `check-gta4l-format.py --source kern_exec.c=... --source turnstile.c=...` | Pass: 12 patched kernel files compile with `-Werror=format`. |
| `check-gta4l-embedded-kernel.py` (new) | Applied to the S5z10 payload: the packed kernel differs from the input by 2,254 bytes, all inside the four hook words and the cave block; every hook branches into the block; a byte flipped outside the regions is rejected. |

## Preflash gates for `s5z11`

`check-gta4l-preflash.py` now requires, for rung `s5z11-owner-recheck`:
the `gta4l s5z11:` label; **`source-binding`** (every file the series patches
must hash to the fixed point's source manifest); `census-owner-lock-runtime`,
`census-owner-cpu-runtime` and `census-hints-runtime` against the prepared
tree; and **`embedded-kernel`**, which binds the payload's packed kernel to
`payload_kernel_sha256` in the copied payload build report and checks the
transformation.

## Limits (stated, not hidden)

- **The 999/1000 figure is a fixture bound**, not proof for every formatter
  input. It holds only while the fields keep these widths: `l0=` and `l=` at
  most 40 characters (the cap in the census helper), `lo=` at most 7,
  `lc=` at most 9999/9999 or `g`, and `tramp=` at most 2 digits.
- `lo=` reports the inheritor's relationship (same task, another task,
  workqueue, another turnstile). It does **not** print the foreign owner's PID
  or name. The owner's hint is read after the helper releases the locks, so it
  is a separate observation.
- `lc=` is a task-wide, whole-second total from the kernel's recount totals.
  A rise shows CPU was used in the interval; a flat pair shows no CPU was
  used in it. Neither identifies the thread that serviced the request, and a
  flat pair does not prove a deadlock.
- The embedded-kernel check proves the payload's Mach-O is the input kernel
  plus the diagnostic hooks and caves. It does not prove the diagnostics
  themselves are correct.
- The source-binding gate hashes the prepared tree that the kernel was built
  from. It does not hash the scratch copy used for seam development.
- No device operation. No flash, boot or BOOT write is authorized by this
  record.

## Qualification

| Item | Result |
| --- | --- |
| Preserved S5z10 kernel | `79cd3a3b…`, `preserved-s5z10/` |
| Bootstrap build (S5z10 audit) | exit 0 |
| Storage-ABI fixed point | audit `storage-abi-79cd3a3b9a4b4f` -> build -> `8cdda5c2…`; same kernel on rebuild; pass |
| Kernel | `8cdda5c2fb7515f445b14425ca8b34f42c03aaa9f1b9acf0d7b65c4ae6e28d1c`, 51,937,280 bytes |
| Storage-ABI audit | `out/gta4l/storage-abi-8cdda5c2fb7515`, 190 slots, 181 bindings, live native 4K; controls pass |
| Patch series | `series` SHA-256 `79b1f938…`; owner patch and `gta4l-s5z11-label.patch` included |
| Source manifest | 13 patched files, SHA-256 `ec7a2ab5…` (`s5z11-source-manifest.json`) |
| Payload | `a848599f98e6e937…`, 80 MiB, same seed `575026c2…`, trust bundle, kernel args and skip-setup additions as S5z10 |
| Embedded packed kernel | SHA-256 `843e3ada…`; 2,254 bytes differ from the input kernel, all in hook words or the cave block; 0 outside; a flipped byte at a control offset is rejected |
| BOOT | `52964a8415645b32…` (85,688,320 bytes), first 4 KiB `976410d3…`; packaged against the pinned v5 baseline; **18/18** checks; only the ramdisk differs |
| Preflash | **38/38** pass at `git_head` `793b606`; report `out/gta4l/ram-root-emmc-s5z11-owner-recheck-evidence/preflash-report.json`, SHA-256 prefix `e595538c` |

## Device write (2026-11-25)

One pre-authorized BOOT-only write to `/dev/block/mmcblk0p69` in TWRP 3.7.1
(battery 68%, charging, userdata unmounted).

- Pre-write state matched S5z9 post-write `e3764697…`.
- Verified backups of `efs`, `sec_efs`, and `boot-before-s5z11.img` taken to
  `/tmp/opencode/gta4l-s5z11-backup-gd7dsrsr` (manifest `65a708bd…`).
- Exactly 20,920 blocks (85,688,320 bytes) written to p69.
- Post-write readback verified: full p69 `46f236e556c6f38d04d66dee4f15a81a12df750753c5a0a78fdea8990a3e0e3d`,
  image region `52964a84…`, first 4 KiB `976410d3…`, boundary blocks matching.
- Protected partitions (`recovery`, `efs`, `sec_efs`) confirmed unchanged.
- Staging files removed from device and bridge.
- Record: `out/gta4l/ram-root-emmc-s5z11-owner-recheck-evidence/flash-record.json`.

One owner boot is now pending. Do not reboot or reflash twice.


## S5z11 result

Owner transcription of the panic screen after the S5z11 boot. This is not a
serial capture. Fields are as transcribed.

- `up=932 ready=295`.
- `m1=2/1/R/2:100:lsd`: `lsd` busy in the sample window.
- `l=8:0f4,0a2,101,n1` at both samples.
- `lc=16/58`: 42 CPU seconds of `lsd` in the interval (a rise, so CPU was used).
- `lo=10>s0aw`: the census named a workloop (0x10) waiter. The 0x0a user-lock
  holder was not named, because the first 0x0a/0x10 thread won. S5z12 fixes this
  preference ([docs/s5z12-build.md](s5z12-build.md)).
- `data=16384/1195`: 1195 free blocks of 16384, about 4.7 MiB of the 64 MiB
  Data seed. Data was nearly full, not empty.
- One trap, not four: `brk X`, `mmaintenance/299 @ m:3ef8`. The 21H461
  `mmaintenanced` binary (sha `bb35a6de…`) creates
  `/private/var/mobile/Library/MemoryMaintenance` and traps when that `mkdir`
  fails with an errno other than EEXIST. The errno is not on the panic line.
- Memory: managed about 1,948 MiB; wired 332 MiB; active 405 MiB; inactive 254 MiB;
  speculative 900 MiB; memory level 71%; no jetsam.

Conclusion: the census still did not name the holder, and Data headroom is the
leading, unproven explanation for the `mmaintenanced` trap. S5z12 is the next
candidate. S5z11 is consumed and is not rebooted or reflashed.

## Read-only close-out (passed, 2026-11-25)

Device in recovery (TWRP 3.7.1_12-0_YFMARCO, battery 75%, userdata unmounted).
Read-only: `dd` reads and `sha256sum` only. Measured against the S5z11
post-write readback:

- full p69 `46f236e5…` (match)
- image region, 20,920 blocks: `52964a84…` (match)
- first 4 KiB: `976410d3…` (match)
- last image block `0c78f1b7…`, after-image block `ad7facb2…`, last partition
  block `575bebc5…` (match; S5z11 wrote the same 20,920 blocks as S5z9, so the
  outside-image blocks are unchanged from the S5z9 close-out)
- recovery `14e11370…`, efs `51fa824c…`, sec_efs `3a265d58…` (match)
- userdata manifest `3ddf4d4f…` and OS.vroot / SystemOS.vroot (match)

Close-out verdict: PASS. S5z11 is closed out; never reboot or reflash it. The
device is in the pre-write state for S5z12 (p69 = S5z11 post-write `46f236e5…`).
