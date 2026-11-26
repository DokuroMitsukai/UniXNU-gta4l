# S5z21: lsd fault caller and live exit correlation

Status: **flashed once (BOOT-only, p69) and booted once; consumed.** Kernel,
payload and BOOT exist and the preflash report passes 45/45. The write is
recorded under [Device write](#device-write-2026-11-27) and the boot under
[Owner boot result](#owner-boot-result-2026-11-27). S5z20 is consumed (see
`docs/s5z20-build.md`); do not reboot or reflash S5z21.

## Why this rung

S5z20 reached the deadline with one unresolved `lsd` abort in each of two
generations (PID 99 and PID 445). The last fault is in libobjc's retain path,
but the record stores only the last PC/LR/ESR and no caller or registers; the
S5z19 `xe=` exit record was never wired. S5z21 captures the caller and the
registers of the last fault, records the first fault's site, and makes every
`lsd` exit visible.

The S5z20 `cf=` copy-rejection capture and the slot-345 guard stay unchanged.

## Changes

1. **Exit record (`bsd/kern/kern_exit.c`, `bsd/kern/kern_exec.c`).**
   `proc_prepareexit()` calls `gta4l_note_lsd_exit()` for a non-shadow `lsd`
   exit with PID, PID version, status, namespace, code and uptime.
   `xe=<count>:<pid>/<version>@<up>s:<status>/<ns>/<code>`.
2. **Fault record (`osfmk/arm64/sleh.c`).** First and last keep uptime, PID,
   version, PC and LR. The last also keeps `x0`, `x16`, `x19`, `x20`, `x21`
   and one caller frame from `[x29+8]`. The caller read is a single 8-byte
   `copyin()` only when the frame pointer is non-zero, 8-byte aligned and
   interrupts are enabled; otherwise it prints `-`. No lock or allocation.
   `fa=<count>:<pid>/<ver>><pid>/<ver>:<pc>/<lr>:<far>:e:<esr>:k:<code>:
   f:<first_pc>/<first_lr>:x:<x0>/<x16>/<x19>/<x20>/<x21>:c:<caller>`.
3. **Binary gate (`scripts/check-gta4l-exit-hook.py`).** The final prelinked
   kernel must contain a `bl` to `_gta4l_note_lsd_exit` inside
   `_proc_prepareexit`. This is a preflash gate (`exit-hook-call`), so a
   defined-but-uncalled hook cannot pass again.
4. **Rung label (`gta4l-s5z21-label.patch`).** The deadline and fault lines
   say `gta4l s5z21:`. The `cf=` capture keeps its original `gta4l s5z20:`
   prefix because the capture code is unchanged.

Integration: GopFramebuffer is pinned to `f035c47…` (the S5z20 rejection
capture) in the shared catalog and submodule gitlink; the shared checkout's
local pin commit is `18a80bf…`. The kernel source patch stack is 31 patches.

## Host verification

| Check | Result |
| --- | --- |
| Kernel | `ae3cb12b…`, 51,961,856 bytes; label `gta4l s5z21:`; `fa=`/`xe=` formats present |
| Storage-ABI audit (`out/gta4l/storage-abi-ae3cb12b91d25f`) | PASS: 190 slots, 181 bindings, native 4K |
| Fixed point | PASS; the rebuild returns `ae3cb12b…` |
| Component | GopFramebuffer `f035c47…`; display archive `479927e5…`; original family unchanged |
| Exit hook | `bl` to `_gta4l_note_lsd_exit` inside `_proc_prepareexit` |
| Format / display / reason / panic / stack | PASS; reason test 1,131 checks |
| Payload | `7b3868c8…`; args unchanged (`deadline=2400`, `sample=570`); seed `ce13aaf5…` |
| BOOT | `51dd7edc…` (85,688,320 bytes, 20,920 blocks, first 4 KiB `d8beb338…`) |
| Preflash | 45/45 at rung `s5z21-owner-read`, including `exit-hook-call` |

## Owner boot result (2026-11-27)

One owner boot, consumed. The intentional 2,400 s deadline fired at
`up=2433 ready=268` (`@kern_exec.c:9877`) with storage and trust clean
(`bad=0`, `errors=0 recov=0 offline=0`, `vrfy=1088999`) and no jetsam
(`ml=60`). The photo's top frame `0xfffffff007a83498` matches
`_gta4l_deadline_fire` in the recorded kernel `ae3cb12b…`.

- `fa=2:101/249>413/1208:c:1800e9068/c:1800edcd4:s:20:e:92000005:k:1:f:c:1800e9068/c:1800edcd4:x:100c41790/0/100c41790/0/16f7953b8:c:c:187d0a924`
- `xe=2:413/1208@1975s:11/2/b`, `cf=-`
- Two unresolved `lsd` aborts, PID 101 version 249 and PID 413 version 1208.
  **Both generations faulted at the same PC/LR** (`0x1800e9068` /
  `0x1800edcd4`), and the last fault and the last exit are the same
  generation: PID 413 died at 1975 s of SIGSEGV (11), namespace 2, code 0xb.
  PID 101's exit signal and time are not printed; `xe=` keeps only the last
  exit. Four signal exits were counted in all: the two `lsd` exits plus two
  privacyaccountingd traps (603 s, signal 5), which is consistent but does not
  prove the split.
- Fault state: `s:20` is FAR `0x20`, an EL0 read, L1 translation fault,
  `k:1` (`KERN_INVALID_ADDRESS`). `x0=x19=0x100c41790` (the new value being
  stored), `x16=0` (raw isa word), `x20=0` (old value nil) and `x21` is a
  stack byref. The caller frame `c:187d0a924` is
  `/System/Library/Frameworks/CoreServices.framework/CoreServices + 0x90924`.
- The crash chain is the LaunchServices **system-content database save**.
  CoreServices `0x187d3d990(store, &err)` saves to
  `SystemDataOnly-…-v2.csstore`; on failure it stores the `NSError` into
  `*outError`, drops Apple's reference, then pops its inner autorelease pool
  before returning, so the caller's `objc_storeStrong(&err, returned)` reads
  freed memory. S5z21 proves the failure path was taken (the `*outError`
  store exists only on `w0 == 0`) and that the fault is at the subsequent
  storeStrong. The retained/pushed/popped/released identities are
  instruction-pattern identifications from the 21H461 dyld cache, not symbol
  lookups.
- Display: `w0/0/0 f0`, `cf=-`; no prepare, no swap validation, no copy
  rejection on this boot. The S5z20 `cf=` capture remains unexercised and the
  S5z19 `copy=e00002c2` is still unexplained.
- `data=65536/10751/10751`: ~42.0 MiB free at the deadline, so the 2,400 s
  deadline has headroom.
- SpringBoard's reply wait was on `lsd` PID 101 at 603 s and on PID 562 at the
  deadline. PID 562 was alive 458 s after PID 413 died; the restart cadence
  and PID 101's fault time are not measured. The two faults are the only
  recorded aborts, so PID 562 had not reached the same failure by 2433 s.
- The corrected reading: two same-site faults and one generation-matched
  SIGSEGV exit are proven; a fixed ~15-minute restart loop is not measured.
  `CSStoreWriteToURL` was a label, not a symbol. The Apple
  use-after-free is not ours to patch; the actionable failure is the save
  itself.

## Reading the next boot

- `fa=` count > 2 means more than two unresolved aborts; the first/last PID
  pair and the per-record versions let the two generations be compared.
  `f:<pc>/<lr>` is the first fault's site; if it differs from the last, the
  two generations failed differently.
- `x:` order is `x0` (object), `x16` (raw isa), `x19` (new value), `x20`
  (old value), `x21` (storage location). At a libobjc retain fault, `x0` is
  the new value being stored. A non-zero `x16` masked into an unmapped class
  pointer is the S5z20 shape; `c:` names the caller frame when readable.
- `xe=` now dates every `lsd` exit. Match its PID/version and uptime to
  `fa=`; a `SIGSEGV`/`SIGBUS` exit shortly after a fault is strong evidence;
  an exit without a fault, or a fault without an exit, is a different path.
- `cf=` is present only if a swap is rejected; `cf=-` means no rejection.
  The display guard still stops immediately if slot 345 is reached.
- If `c=-`, the caller frame was not readable (interrupts disabled, bad
  frame pointer, or `copyin` failed); the registers and first-site record
  remain valid.

## Limits

- The record is diagnostic only. It does not fix the copy, the exit path or
  the slot-345 guard.
- `copyin()` of one caller frame is the only new user-memory read in the
  fault path; its safety is guarded by interrupts-enabled and a bounded
  alignment check, and a failure prints `-`.
- One boot; the first/last record can lose a third generation. The Data
  volume had ~22.0 MiB at 2433 s in S5z20; another 2,400 s run is a headroom
  watch item.
- The libobjc names remain pattern-inferred until the 21H461 `.symbols`
  lookup is recorded.

## Device write (2026-11-27)

Authorized by the owner as a BOOT-only write with no backups; the owner chose
no backups in the S5z21 flash decision. TWRP 3.7.1, battery 99% charging,
userdata unmounted.

- Preflight passed 45/45 at device commit `971b2bd…`, then matched the S5z20
  state read-only: full p69 `5eb3bef8…`, image `734b86ed…`, first 4 KiB
  `91bf0eec…`, after-image `ad7facb2…`, last partition block `575bebc5…`,
  RECOVERY `14e11370…`, EFS `51fa824c…`, sec_efs `3a265d58…`, userdata
  manifest `3ddf4d4f…`, OS.vroot `5f14cb46…` and SystemOS.vroot `e3cbe583…`.
- Bridge and device staging hashed `51dd7edc…`; 20,920 blocks (85,688,320
  bytes) written and synced.
- Readback: image `51dd7edc…`, first 4 KiB `d8beb338…`, last image block
  `0c78f1b7…`, after-image block `ad7facb2…`, last partition block
  `575bebc5…`, full p69 `e84e2370…` (predicted image plus read-only tail),
  protected partitions, userdata manifest and both vroots unchanged.
- Staging removed from the device and bridge. Not rebooted at write time; the
  one owner boot followed (see Owner boot result). Do not reboot or reflash
  S5z21 without a new owner decision.

The owner boot is the single boot for this image. The fault line carries the
first/last sites, the last registers and the guarded caller (`c:`); `xe=`
dates every lsd exit. If a swap is rejected, the guard's `cf=` line still
carries its original `gta4l s5z20:` prefix.
