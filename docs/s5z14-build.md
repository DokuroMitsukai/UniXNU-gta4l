# S5z14 host candidate: locate lsd's active thread and measure syscall/eMMC progress

Status: **consumed (flashed once, booted once, panicked early).** The write is
recorded under [Device write](#device-write-2026-11-25) and the boot result under
[S5z14 boot result](#s5z14-boot-result-2026-11-25). S5z12 is consumed after two
boots and is not booted again. Do **not** reboot or reflash S5z14. The read-only
close-out is pending. S5z15 supersedes this rung; see `docs/s5z15-build.md`.

## Why this rung

S5z12 boot #2 reached the 933 s deadline with the 256 MiB Data seed:
`data=65536/24088/24088` (94.1 MiB free) and no traps or signal exits. So the
space exhaustion is fixed, but SpringBoard is still waiting on lsd's state-2
reply (`m1=2/1/R/2:97:lsd`) and lsd burns 36 CPU s in 363 s with `lw=2/2`
(<1 MiB of logical writes). `lo=0a>n` names a non-owner-tracked ulock wait
(`UL_COMPARE_AND_WAIT*`, `bsd/kern/sys_ulock.c:534-553`: `set_owner == false`).

Two hypotheses remain: lsd's single non-waiting thread (`n1`) is either slowly
seeding its database from an empty `/private/var/db/lsd`, or stuck in a userland
loop or failing-syscall retry while holding a `0x0a` gate. S5z14 adds the fields
that distinguish them.

## Changes

All S5z12/S5z13 diagnostic fields are **kept**, including `tramp=`, `lw=`, `lo=`
and `data=/bavail`.

1. **`ln=<pc1>/<pc2>/<lr2>`** — the `n1` thread's saved user instruction pointer
   at both samples and its return address at the final sample. Formatted by
   `gta4l_format_brk_addr()` as `c:<unslid-dsc>` or `m:<main-off>`, so an offset
   can be decoded directly against the local 21H461 OS/SystemOS image. A changed
   owner prints `g/<pc2>/<lr2>`.
2. **`ls=<unix>/<mach>/<emmc>`** — deltas of lsd's Unix syscall count, Mach trap
   count (both summed from `task->syscalls_*` and each referenced thread) and
   the lifetime eMMC read-request counter between 570 s and 933 s. A compact
   formatter prints `0..9999` directly or `NNNk` up to `999k` (four characters
   max). A changed owner prints `g/g`.
3. **New helpers in `osfmk/arm64/sleh.c`:** `gta4l_thread_user_pc_lr()` and
   `gta4l_task_syscall_counts()`. They live there because `struct thread` and
   `struct task` are opaque in `kern_exec.c`. The PC/LR reader checks
   `get_user_regs()` for a non-null 64-bit state; `upcb` is only freed in
   `machine_thread_destroy()`, which cannot run while the census holds its
   `+1` thread reference.
4. **Label `gta4l s5z14:`**, in its own patch; `gta4l-s5z13-label.patch` is
   retained as a file but deselected.
5. **Carried forward unchanged:** the S5z13 eMMC driver stack-overflow fix
   (`6afdfe7`, `e09ff84`), 16 KiB kernel stacks, and the 256 MiB Data seed
   (`ce13aaf5…`).

### Panic-line budget

`gta4l_deadline_fire()` uses `char line[1024]`. Keeping every existing field and
adding `ln=`/`ls=` makes the *synthetic worst-case* fixed prefix 1,028 characters,
so the fixture bound in `test-gta4l-panic-bound.py` and
`test-gta4l-census-hints.py` was raised from 1,000 to 1,035. `brk=` is last and
truncates first in that synthetic case. The real S5z12 fixed prefix was 899
characters, so the real S5z14 line with both new fields is about 979 and fits.

## Commits

| Commit | Content |
| --- | --- |
| `7a60cb7` | S5z12 boot #2 deadline result (C0) |
| `631b3bd` | S5z14 kernel diagnostics, patches, label, tests and preflash rung (C1/C2) |
| `d2c0556` | Align the census-hints budget with the kept fields |

## Host verification

| Check | Result |
| --- | --- |
| Patch series reproduces the S5z14 source; format gate (12 files, `-Werror=format`) | PASS |
| `test-gta4l-owner-n1.py` (new: n1 choice, null upcb, pid floor/gone/reused/no-task, counter sum, compact k formatter, six rejecting controls), cc and clang | PASS |
| `test-gta4l-panic-bound.py`, `test-gta4l-census-hints.py` (cc and clang), `test-gta4l-display-diagnostics.py`, `test-gta4l-panic-format.py` | PASS |
| `test-gta4l-census-owner-lock.py`, `test-gta4l-owner-cpu.py`, `test-gta4l-owner-writes.py`, `test-gta4l-census-owner.py`, `test-gta4l-census-walk.py`, `test-gta4l-s5z6-census-variant.py` | PASS |
| `test-gta4l-diagnostic-payload.py`, `test-gta4l-seed-growth.py`, `test-gta4l-skip-setup.py` | PASS |
| Preflash `stack-frames` on the S5z13 kernel | FAIL as expected: 416 B frame and `withAddress` call |
| Preflash `stack-frames` on the S5z14 kernel | PASS: 208 B `verifiedWindowRead`, zero per-read wiring |

## Qualification

Run by `out/gta4l/s5z14-host-qualification-20261125/` (gitignored drivers and logs).

| Item | Result |
| --- | --- |
| Preserved S5z13 kernel | `3f5f3289…`, `preserved-s5z13/` |
| Bootstrap audit | `storage-abi-3f5f32890bbd6a` (the S5z13 kernel on disk) |
| Storage-ABI fixed point | bootstrap build -> audit -> build; rebuilt kernel equals its audited kernel; pass |
| Kernel | `a729c871f28f5ff3…`, 51,957,760 bytes; label `gta4l s5z14:` present |
| Storage-ABI audit | `out/gta4l/storage-abi-a729c871f28f5f`; controls pass |
| Patch series | `series` SHA-256 `52b4106f…` |
| Source manifest | 13 patched files, SHA-256 `12a9132f…` (`s5z14-source-manifest.json`) |
| Compiled stack | `verifiedWindowRead` 208 B, zero per-read wiring calls (S5z13 fix kept) |
| Payload | `9bfd9793…`, 83,886,080 bytes; packed kernel `1186b05a…`; ramdisk = grown Data seed `ce13aaf5…`; same arguments, trust and additions as S5z12/S5z13 |
| BOOT | `beea8c87…` (85,688,320 bytes), first 4 KiB `b7aab3a1…`; packaged against the pinned v5 baseline; **18/18** checks; only the ramdisk differs |
| Preflash | **42/42** gates pass at `git_head` `d2c0556`; report `out/gta4l/ram-root-emmc-s5z14-owner-read-evidence/preflash-report.json`, SHA-256 prefix `56220fc1`. Rerun at the final `HEAD` before any device write. |

## Limits (stated, not hidden)

- **The saved user state is not an atomic live snapshot.** `upcb` is updated on
  exception, syscall and timer-IRQ entry. If `n1` is running in userland on
  another core at sample time, `pc` and `lr` come from its most recent kernel
  entry and are two separate 64-bit loads. Good enough to identify a loop or a
  slow subsystem, not proof of an exact simultaneous pair.
- **Syscall summing can race.** A thread exiting mid-walk can be missed or
  double-counted. Adequate for order-of-magnitude deltas (`0` vs thousands).
- **Only the first `n1` thread is sampled.** `l=` has reported `n1` = 1 on every
  boot since S5z9.
- **The synthetic worst-case line is 1,028 characters**, not 1,000. The real
  line is about 979. The 24-frame panic screen has room for it on this board.
- **The S5z12 stack-overflow margin is still estimated**, not hardware-measured.
- Host results and device results are reported separately. This record has host
  results only.

## Device gate (not started)

1. Re-run the read-only S5z12 close-out in TWRP: S5z12 was booted a second time
   after the previous close-out. Confirm full p69 `565f33b5…`, image region
   `e48c5f6e…`, protected partitions and userdata manifest.
2. Verified backups of efs, sec_efs and the current BOOT (`boot-before-s5z14.img`).
3. Rerun preflash at the final `HEAD` if any commit moved it after step 1.
4. The owner's explicit go, then one BOOT-only write to p69 with readback. Do not
   reboot the device.

No device write has been made. Do not reboot or reflash S5z8, S5z9, S5z10,
S5z11, S5z12 or S5z13.

## Device write (2026-11-25)

Authorized by the owner. One BOOT-only write to `/dev/block/mmcblk0p69` in TWRP
3.7.1 (battery 100%, userdata unmounted).

- The owner explicitly waived EFS/sec_efs/BOOT backups for this write. Pre-write
  hashes were verified read-only instead: full p69 `565f33b5…`, image region
  `e48c5f6e…`, first 4 KiB `7af594a6…`, after-image block `ad7facb2…`, last
  partition block `575bebc5…`, recovery / efs / sec_efs and the userdata
  manifest all matched. The second S5z12 read-only close-out had passed just
  before.
- Preflash was rerun at the final `HEAD` `8f6e907` (42/42 gates).
- The image was staged to the bridge and device and its hash checked
  (`beea8c87…`). Exactly 20,920 blocks (85,688,320 bytes) were written with
  `dd` and synced.
- Post-write readback verified: image region `beea8c87…`, first 4 KiB
  `b7aab3a1…`, last image block `0c78f1b7…`, after-image block `ad7facb2…`, last
  partition block `575bebc5…`, full p69 `936a80c2…` (the expected value: the
  S5z14 image plus the read-only pre-write tail), protected partitions and
  userdata manifest unchanged.
- Staging files removed from device and bridge. The device was **not rebooted**.
- Record: `out/gta4l/ram-root-emmc-s5z14-owner-read-evidence/flash-record.json`
  (gitignored).

The single owner boot is recorded below. Do not reboot or reflash S5z14.

## S5z14 boot result (2026-11-25)

The single owner boot panicked early, before the deadline summary, so there is
**no `ln=`/`ls=` reading** from S5z14. The two lsd hypotheses are still open.

Panic (owner photo, transcribed):

```
IOMemoryDescriptor.cpp:2618 Assertion failed: false : writeBytes exceeds length
(0x0, 0xffffffffd83c0000) > 0x1000
pages=0x0000000000079bce
free=0x0000000000043c68
```

Symbolized read-only against the S5z14 kernel `a729c871…`:

| Frame | Symbol | Interpretation |
| --- | --- | --- |
| `#00` | `IOMemoryDescriptor::writeBytes` (tail) | the `writeBytes exceeds length` assert |
| `#01` | `Gta4lEmmcBlock::verifiedWindowRead + 0x47c` | virtual `buffer->writeBytes(...)` call (`blr x8`, vtable `+0xd0`) |
| `#02` | `Gta4lEmmcBlock::doAsyncReadWrite + 0x388` | storage request |
| `#03–#05` | `IOStorageFamily +0x4de4/+0x7998/+0xde44` | I/O kit storage |
| `#06–#07` | `_spec_strategy + 0x420` ← `_VNOP_STRATEGY + 0x3c` | VFS strategy |
| `#08–#12` | `com.apple.filesystems.apfs +0x106f0/+0x107cc/+0x103dc/+0xab9dc/+0x49600` | APFS |
| `#13–#23` | `_cluster_io` ← `_cluster_pagein_ext` ← `_cluster_pagein` ← `_VNOP_PAGEIN` ← `_vnode_pagein` ← `_vm_fault_internal` | ordinary page-in from the verified OS volume |

`free=0x43c68` (≈1 GiB free) is consistent with an early-boot page-in.

**Root cause (confirmed in source):** in S5z13 the 9-element `spans[]` array was
moved off the stack into a per-window member `verifySpans` to save stack. The
plan assumed it was used only under `verifyLock`, but
`package/Gta4lEmmcBlock.cpp:12252` fills it **before** `IOLockLock(verifyLock)`
at `:12258`. Two concurrent page-ins on the same window can overwrite
`verifySpans` while one waits for the lock; the waiter then copies using the
other thread's span addresses, so `copyEnd - copyStart` underflows to the
negative length in the assert. The single-threaded host harness could not
reproduce this. A second race on the `lifetimeRootFailure` retry path (`:12308`)
reuses `verifySpans` after re-locking without recomputing it. The stack-depth
reduction itself is correct; only the shared span array is wrong. S5z15 fixes
both races and adds defensive copy bounds. The audit is recorded in the
untracked S5z15 plan (kept outside the repository).
