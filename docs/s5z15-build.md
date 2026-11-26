# S5z15 host candidate: fix the S5z14 verifySpans panic and the n1/ls edge cases

Status: **flashed once (BOOT-only, p69) and booted once; consumed.** The write
is recorded under [Device write](#device-write-2026-11-26) and the boot under
[Owner boot result](#owner-boot-result-2026-11-26). S5z14 is consumed after one
boot and is not booted again. Do not reboot or reflash S5z15.

## Why this rung

S5z14 was flashed once and booted once. It panicked before the deadline
summary, so `ln=`/`ls=` were never read. The panic came from the S5z13 driver
fix that S5z14 carried forward, not from the new diagnostics. See
`docs/s5z14-build.md` for the symbolized frames and the root cause.

The direct cause is a shared `verifySpans` member written before
`verifyLock` is taken (`package/Gta4lEmmcBlock.cpp:12252` in S5z14). Two
concurrent page-ins on one window overwrite it, and the copy length underflows
into `IOMemoryDescriptor.cpp:2618`. A second race on the
`lifetimeRootFailure` retry path reuses `verifySpans` after re-locking without
recomputing it. The single-threaded host harness could not reproduce either.

## Changes

All existing diagnostic fields are **kept**: `tramp=`, `lw=`, `lo=`,
`data=/bavail`, `ln=` and `ls=`.

1. **Driver (`package/Gta4lEmmcBlock.cpp`):**
   - `verifiedWindowRead()` takes `verifyLock` before calling
     `gta4l_emmc_block_verify_spans(...)`, and unlocks on the `count == 0`
     error path.
   - The `lifetimeRootFailure` retry recomputes `verifySpans` after re-locking
     and rejects a changed span count.
   - Before `buffer->writeBytes(...)`, an inconsistent copy range
     (`copyStart` before `start` or the span start, `copyEnd <= copyStart`, or
     an offset beyond `buffer->getLength()`) returns `kIOReturnBadArgument`
     instead of reaching the XNU assert.
   - `copyOutCallback()` rejects a null source and zero length.
   - `dmaAllocate()` prepares the table descriptor before querying its
     physical segment, matching the buffer descriptor.
   - A host-test-only seam can clobber `verifySpans` during the retry so the
     recompute is exercised deterministically. It is compiled out of the
     kernel.
2. **Kernel (`patches/xnu/gta4l-s5z15-diagnostics.patch`), layered on the
   consumed S5z14 patch, which stays immutable:**
   - K1: reinitialize `pc`/`lr` to `"-"` for every thread, write `"-"` in
     `sleh.c` on an early return, and never publish an empty pc. Guard the
     syscall output pointers against NULL.
   - K2: pass `sizeof(pc)`/`sizeof(lr)` for the local 12-byte scratch buffers.
   - K3: add `n1_ok`, initialize the first sample's n1 fields and counters,
     require a valid comparable owner pair, keep per-call values local, and
     sample the eMMC delta only with a valid first sample and independently
     of `sb_owner_pid`, keep `de_buf` as `"-"` when unavailable, and print
     `ls=g/g/<ed>` when the owner changed.
   - K4: read `thread->syscalls_*` before `get_user_regs()` in `sleh.c`.
   - K5: release the process reference before the thread loop.
3. **Label `gta4l s5z15:`**, in its own patch. `gta4l-s5z14-label.patch` is
   retained as a file but deselected.
4. **Carried forward unchanged:** the S5z13/S5z14 eMMC stack fix, 16 KiB
   kernel stacks, the 256 MiB Data seed (`ce13aaf5…`), and every panic-line
   field. The panic-line budget stays at 1,035.

## Commits

| Commit | Content |
| --- | --- |
| `4ee3420` | S5z14 boot panic and root-cause record |
| `8a29083` | Driver fix D1-D3 and DMA prepare order |
| `0f5c280` | S5z15 diagnostics K1-K5, label, rung and tests |
| `6856c08` | Regenerate the S5z15 patches against the actual series state |
| `61e1e2d` / `18732ba` | S5z15 qualification record and final preflash rerun (superseded by `83a95bd`) |
| `83a95bd` | Close the audit findings: `de` gating, per-thread pc/lr, NULL output guards, runtime copy-bounds control |

## Host verification

| Check | Result |
| --- | --- |
| Patch series applies in order; format gate (12 files, `-Werror=format`) | PASS |
| `test-gta4l-owner-n1.py` (cc and clang), including K1/K2/K4 runtime cases and K3/K4/K5 source assertions (non-vacuous `rindex`, `de` gating, per-thread pc/lr) | PASS |
| `test-gta4l-emmc-block.py` (cc and clang): 47 core scenarios, 35 core mutation controls, 31 verified-read scenarios, source lock-order/bounds/recompute controls, retry-clobber and copy-bounds runtime controls | PASS |
| `test-gta4l-display-diagnostics.py`, `test-gta4l-panic-bound.py`, `test-gta4l-panic-format.py`, `test-gta4l-seed-growth.py`, `test-gta4l-diagnostic-payload.py`, census-owner/writes/cpu/lock suites | PASS |
| Preflash `stack-frames` on the S5z15 kernel | PASS: 208 B `verifiedWindowRead`, 1056 B informational chain sum, zero per-read memory wiring |

The clang run of `test-gta4l-emmc-block.py` needs
`-Wno-tautological-pointer-compare` for pre-existing checks in
`adapter_harness.cpp`; the shim is host-only and no tracked file was changed
for it.

## Qualification

Run by `out/gta4l/s5z15-host-qualification-20261125/` (gitignored drivers and
logs).

| Item | Result |
| --- | --- |
| Preserved S5z14 kernel | `a729c871…`, `preserved-s5z14/` |
| Bootstrap audit | `storage-abi-bb697c80250fcd` (the previous S5z15 kernel on disk; the fixed point starts there) |
| Storage-ABI fixed point | bootstrap build -> audit -> build; rebuilt kernel equals its audited kernel; pass |
| Kernel | `30fc2642…`, 51,941,376 bytes; label `gta4l s5z15:` present |
| Storage-ABI audit | `out/gta4l/storage-abi-30fc26420365dd`; controls pass |
| Patch series | `series` SHA-256 `e3397f41…` |
| Source manifest | 13 patched files, SHA-256 `ed314e66…` (`s5z15-source-manifest.json`) |
| Compiled stack | 208 B `verifiedWindowRead`, zero per-read memory wiring calls |
| Payload | `3ea2bd45…`, 83,886,080 bytes; packed kernel `cffbba4b…`; ramdisk = grown Data seed `ce13aaf5…`; same arguments, trust cache and additions as S5z14 |
| BOOT | `f98725c6…` (85,688,320 bytes), first 4 KiB `eee83c65…`; packaged against the pinned v5 baseline; **18/18** checks; only the ramdisk differs |
| Preflash | **42/42** gates pass at `git_head` `83a95bd` (report prefix `554115ac`) in `out/gta4l/ram-root-emmc-s5z15-owner-read-evidence/preflash-report.json`. The pre-audit-fix kernel/payload/BOOT/report are archived under `*-pre-auditfix*` paths. Rerun at the final `HEAD` before any device write. |

## Limits (stated, not hidden)

- The retry-clobber harness is single-threaded. It deterministically
  simulates `verifySpans` corruption between recovery and reuse; it is not a
  multi-threaded stress test. The lock-order source assertion and mutation
  controls enforce that `verifySpans` is never written unlocked.
- The S5z14 `ln=`/`ls=` caveats still apply: the saved user state is not an
  atomic live snapshot, syscall summing can race, only the first `n1` thread
  is sampled, and the synthetic worst-case line is 1,028/1,035 characters
  against a real line near 979.
- The stack-overflow margin is still estimated, not hardware-measured.
- Host results and device results are reported separately. This record has
  host results only.

## Device gate (completed)

1. Read-only S5z14 close-out in TWRP passed: full p69 `936a80c2…`, image
   region `beea8c87…`, first 4 KiB `b7aab3a1…`, boundary blocks, protected
   partitions, userdata manifest and both vroots all matched.
2. The owner gave the explicit go and confirmed read-only hash verification
   again (no backups).
3. Preflash was 42/42 at the final `HEAD` `4b48d7e`.
4. One BOOT-only write to p69 with readback was performed. The device was
   **not rebooted**.

Do not reboot or reflash S5z8, S5z9, S5z10, S5z11, S5z12, S5z13, S5z14 or
S5z15 before the owner boots it.

## Device write (2026-11-26)

Authorized by the owner. One BOOT-only write to `/dev/block/mmcblk0p69` in TWRP
3.7.1 (battery 91% and charging, userdata unmounted).

- The owner again chose read-only hash verification over backups. Pre-write
  hashes matched the S5z14 post-write state: full p69 `936a80c2…`, image
  region `beea8c87…`, first 4 KiB `b7aab3a1…`, after-image block `ad7facb2…`,
  last partition block `575bebc5…`, recovery / efs / sec_efs and the userdata
  manifest. The read-only S5z14 close-out had passed just before.
- Preflash was 42/42 at `HEAD` `4b48d7e`.
- The image was staged to the bridge and device and its hash checked
  (`f98725c6…`). Exactly 20,920 blocks (85,688,320 bytes) were written with
  `dd` and synced.
- Post-write readback verified: image region `f98725c6…`, first 4 KiB
  `eee83c65…`, last image block `0c78f1b7…`, after-image block `ad7facb2…`,
  last partition block `575bebc5…`, full p69 `6b19cdc4…` (the expected value:
  the S5z15 image plus the read-only pre-write tail), protected partitions
  and userdata manifest unchanged.
- Staging files were removed from device and bridge. The device was **not
  rebooted** by the write.
- Record: `out/gta4l/ram-root-emmc-s5z15-owner-read-evidence/flash-record.json`
  (gitignored).

## Owner boot result (2026-11-26)

One owner boot of the S5z15 image, consumed. The screen reached the
deliberate deadline (`up=933`, `ready=269`); the S5z14 early `writeBytes`
panic did not recur.

| Field | Reading |
| --- | --- |
| `bad=0`, `vrfy=1032166`, `drv=online=1`, `errors=0 recov=0 offline=0` | Verified storage stayed online with no root-driver errors or recoveries on this run. |
| `data=65536/23828/23828` | About 93 MiB free (4096-byte blocks). |
| `m0=603`, `m1=2/1/R/2:95:lsd` | First sample at 603 s uptime, not 570 s; SpringBoard waited on the state-2 reply associated with lsd. |
| `lc=17/57`, `lw=2/2` | About 40 CPU s over 330 s; logical writes did not cross a MiB bucket. |
| `lo=0a>n` | Sampled user-lock waiter with no observed turnstile inheritor. |
| `ln=-/c:187e747a0/c:187e74690` | No usable first PC; the second PC/LR is one saved user-state pair from one eligible thread. |
| `ls=52k/7930/19k` | About 52k Unix and 7,930 Mach entries for the sampled owner; about 19k system-wide eMMC reads. |
| `tramp=0`, `brk=SB:none;LA:none;X:none` | No recorded trampoline aborts or tracked user `brk` sites. |

Host symbol check (read-only, UUID-matched cache subcaches): PC `0x187e747a0`
is CoreFoundation `+0x37a0`, in a private function starting at `0x187e74784`.
LR `0x187e74690` is `+0x3690`, in a private function starting at
`0x187e745e8`. Neither address is the exported `_CFEqual` (`0x187e7d26c`) or
`_CFStringCompare` (`0x187e9485c`); both local names are stripped in the
decoded linkedit. The `BL` at `0x187e7468c` targets a different function
entry, so the pair does not show a direct call into the PC's function.

Interpretation. lsd was doing substantial work while SpringBoard stayed
blocked at both samples. Sustained write-heavy seeding is less likely
(`lw` flat). The data does not establish a retry loop: a loop, repeated
bursts, read-heavy processing, or a different thread holding up the reply all
remain possible. One saved-state pair is not an atomic snapshot and not a call
stack.

Read-only TWRP close-out passed afterwards (battery 84%, userdata unmounted,
no write or reboot): full p69 `6b19cdc4…`, image region `f98725c6…`, first
4 KiB `eee83c65…`, last image block `0c78f1b7…`, after-image block `ad7facb2…`,
last partition block `575bebc5…`, RECOVERY `14e11370…`, EFS `51fa824c…`,
sec_efs `3a265d58…`, userdata manifest `3ddf4d4f…`, OS.vroot `5f14cb46…` and
SystemOS.vroot `e3cbe583…` all matched.

Do not reboot or reflash S5z15. The next rung (S5z16) is not built yet.
