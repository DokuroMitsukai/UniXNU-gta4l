# S5z17 host candidate: one return observer, arm by name, sbo=

Status: **flashed once (BOOT-only, p69) and booted once; consumed.** The write
is recorded under [Device write](#device-write-2026-11-26) and the boot under
[Owner boot result](#owner-boot-result-2026-11-26). S5z16 is consumed (see
`docs/s5z16-build.md`). Do not reboot or reflash S5z17.

## Why this rung

S5z16 reached its deadline, but neither new field armed:
`SpringBoard` sampled on a `0x0a` user-lock wait instead of the state-2 `lsd`
reply, and both collectors had been armed from that reply owner. The
post-boot audit also found that the S5z16 hook missed ordinary syscall
returns, because `unix_syscall()` returns directly and never enters
`unix_syscall_return()`.

## Changes

All existing diagnostic fields are kept.

1. **One return observer (`bsd/dev/arm/systemcalls.c`).** The hook moved into
   `arm_prepare_syscall_return()`, which both `unix_syscall()` and
   `unix_syscall_return()` call exactly once, with `uthread->syscall_code`
   still set. Every return attempt is counted once.
2. **Wider tables.** 600 syscall slots and 128 errno buckets (`syscalls.master`
   ends at 555, `ELAST=106`). A valid high code such as 515 (`ulock_wait`)
   is counted; only genuinely out-of-range values reach `o=`.
3. **Arm by name.** `gta4l_proc_ident_named()` resolves `lsd` with its PID and
   pidversion from one process-list observation at the first sample,
   independent of SpringBoard's wait. Duplicate or absent names do not arm.
4. **Deadline identity check.** At the summary the same lookup is compared with
   the armed pair; a mismatch prints `g`, an unarmed collector prints `-`.
5. **Timeline.** Three slots at 1/4, 2/4 and 3/4 of the sample-to-deadline
   span. Each is published once with a release store and read with an acquire
   load; positions are kept. `-` = not sampled, `?` = sampled without a usable
   PC, `g` = identity changed.
6. **`sbo=`.** For SpringBoard's referenced sampled thread, when the wait is
   `0x0a` or `0x10`, `gta4l_thread_turnstile_owner()` classifies the turnstile:
   `1>s<hh><w|n>` for a same-process owner with its wait hint, `1>f…` for a
   foreign task, or the helper's kind (`0`, `2`-`5`). Printed as
   `sbo=<first>/<last>`. No locks are held when names are absent; no stack or
   remote memory is read.
7. **Formatting.** Ranked entries are snapshotted once, so a winner cannot
   change between ranking and printing; appends are bounds-safe.
8. **Label `gta4l s5z17:`** in its own patch.

Patches: `patches/xnu/gta4l-s5z17-diagnostics.patch` and
`patches/xnu/gta4l-s5z17-label.patch`, appended after the two S5z16 patches.
The four-patch stack reproduces the built sources byte for byte.

## Host verification

| Check | Result |
| --- | --- |
| Bootstrap build with the `a4a9100d` audit | PASS |
| Kernel | `5f592308…`, 51,941,376 bytes; `gta4l s5z17:` present, `s5z16` absent |
| Storage-ABI audit (`out/gta4l/storage-abi-5f5923082ea7f9`) | PASS: candidate matches, 190 slots, native 4K |
| Fixed-point rebuild | PASS; kernel remains `5f592308…` |
| `scripts/test-gta4l-bsd-counts.py` | PASS: counter/timeline seam, mutation controls, source assertions |
| `scripts/test-gta4l-panic-bound.py` | PASS: `bs=`, `tl=`, `sbo=` in the worst-case fixture |
| `scripts/test-gta4l-census-hints.py` | PASS: fixed prefix 1165/1279 |
| display and legacy-display checks | PASS with the `s5z17` label and the extended tail |

## Preflash and gate

Rung `s5z17-owner-read`, 43/43 gates at `HEAD` `4f5db53` (dirty tree):
kernel `5f592308…`, payload `5a9d12e4…`, BOOT `ad026f2b…` (85,688,320 bytes,
20,920 blocks, first 4 KiB `2ee78e15…`). The preflash adds
`s5z17-kernel-label` and runs `bsd-counts-runtime`. Rerun at the final `HEAD`
before any device write.

## Device write (2026-11-26)

Authorized by the owner, who again chose read-only hash verification over
backups. One BOOT-only write to `/dev/block/mmcblk0p69` in TWRP 3.7.1
(battery 100% and charging, userdata unmounted). The first attempt stopped at
the recovery check because the tablet was in the bootloader; no write occurred.

- Preflight matched the S5z16 state: full p69 `d2208247…`, image
  `31f5918a…`, first 4 KiB `df94034f…`, after-image `ad7facb2…`, last
  partition block `575bebc5…`, RECOVERY `14e11370…`, EFS `51fa824c…`,
  sec_efs `3a265d58…` and userdata manifest `3ddf4d4f…`.
- Bridge and device copies hashed `ad026f2b…`. Exactly 20,920 blocks
  (85,688,320 bytes) were written and synced.
- Readback: image region `ad026f2b…`, first 4 KiB `2ee78e15…`, last image
  block `0c78f1b7…`, after-image `ad7facb2…`, last partition block
  `575bebc5…`, full p69 `0768b6ca…` (the predicted image plus read-only
  tail), protected partitions and manifest unchanged.
- Staging removed. The device was **not** rebooted.

## Owner boot result (2026-11-26)

One owner boot, consumed. `up=931 ready=266`; storage clean (`bad=0`,
`errors=0 recov=0 offline=0`); the whole 1280-byte line rendered through
`brk=`.

| Field | Reading |
| --- | --- |
| `m1=`, `w=` | `2/1/R/2:101:lsd` at both samples: SpringBoard was back in the state-2 lsd reply wait. `sbo=-/-`: no 0x0a/0x10 wait to classify. |
| `bs=` | `c398:13k/7842,c220:7453/488,c75:6777/0;r=0;o=0;e=2:10k`: `open_nocancel` ~13k completions with 7,842 failures, `getattrlist` 7,453/488, `madvise` 6,777/0. Top errno ENOENT (~10k) is across all syscalls, not attributable to 398. |
| `ln=` | Final PC `_posix_madvise+0x8` (after `svc`), LR `-[_LSDataBackedPropertyList prewarm]+0x74` in CoreServices; first PC `_objc_msgSend$length+0x8`. UUID-matched symbols. |
| `tl=` | `683:c:1cb780c30/766:-/848:c:1cb780b58`: `_mk_timer_create`, no usable PC, `_mach_msg2_trap`; possibly different threads. |
| `lc=`, `lw=`, `ls=` | `16/69` (~53 CPU s, ~16% of a core), `2/2` (no whole-MiB write crossing), `69k/8800/18k` (eMMC count is system-wide). |
| `lo=` | `0a>n`: no turnstile inheritor observed for the sampled user-lock waiter; compare-and-wait can legitimately have none. |
| `data=` | `65536/14607/14607`: ~57 MiB free (S5z16 ~65, S5z15 ~93). |

Interpretation: lsd was doing real LaunchServices work (file probing and
property-list prewarm) while SpringBoard waited, which supports slow seeding
over a tight spin. One 330 s window cannot distinguish a finite first pass
from repeated scanning; S5z18 extends the deadline on the same kernel.

## Not done (stated, not hidden)

- **Device.** No flash or boot. The S5z16 image is untouched.
- **Panel rendering.** Host formatting is proven; the panel is not.
- **Sampling limits.** One boot, one owner thread per sample, saved-state PCs
  rather than stacks. `sbo=` names a turnstile inheritor, which is not proof
  of userspace lock ownership.
