# S5z22: name the system-content database save failure and bypass its UAF

Status: **consumed (one owner boot, 2026-11-27).** Kernel, payload and BOOT
exist and the preflash report passes 46/46. The write is recorded under
[Device write](#device-write-2026-11-27) and the boot under
[Owner boot result](#owner-boot-result-2026-11-27). No write beyond p69 was
made. Do not reboot or reflash S5z22. S5z23 continues from this result (1 GiB
Data seed, plain-framebuffer preferences, `-no_corpses`, same kernel).

## Why this rung

S5z21 proved the crash chain: `lsd` saves the LaunchServices system-content
database, the save fails, and Apple's failure path stores the `NSError` in
`*outError` after dropping its own reference inside an autorelease pool. The
caller's `objc_storeStrong` then reads freed memory and `SIGSEGV`s. The last
confirmed `lsd` fault (PID 413, version 1208) died at 1975 s of SIGSEGV, and
SpringBoard kept waiting on a replacement `lsd`.

The save failure is the recoverable event; the use-after-free is the fatal
one. This rung separates them:

1. capture the save's `open_dprotected_np` result and the last failing
   mutating syscalls, so the errno and directory are known;
2. keep the freed error away from the caller with one 4-byte signed-text
   fixup, so the same boot can also show where SpringBoard stalls next (and
   exercise the S5z20 `cf=` copy rejection if it reaches swap validation).

The database is a cache on the volatile RAM Data volume, so a failed save
costs nothing across a boot; `lsd` keeps the built database in memory.

## Changes

1. **Live `lsd` identity (`bsd/kern/kern_exec.c`).** `set_proc_name()` publishes
   the current `lsd` PID/version at every exec; `gta4l_note_lsd_exit()` and a
   shadow-safe `gta4l_note_exit()` clear it (the shadow return is taken before
   the clear). No name lookup per syscall.
2. **Protected-open record (`bsd/vfs/vfs_syscalls.c`).**
   `openat_dprotected_internal()` records every `O_CREAT` open of the live
   `lsd`: call/failure counts, first failure and last call with uptime,
   flags, class, dpflags, mode, errno and fd. A path is copied with
   `copyinstr` only after a failure, bounded to 48 bytes starting at a
   component boundary, and UUID-shaped components are replaced with `~`.
   The binary gate accepts the helper or its caller, because the helper may
   be inlined.
3. **Failing-mutation ring (`bsd/kern/kern_exec.c`,
   `bsd/dev/arm/systemcalls.c`).** `gta4l_s5z22_mutation_return()` runs from
   `arm_prepare_syscall_return()` for every return: it counts `ENOSPC` for any
   process (count and last name) and keeps the live `lsd`'s last six failing
   calls among write/pwrite (with `_nocancel`), rename/renameat/renameatx_np,
   mkdir/mkdirat, unlink/unlinkat, setattrlist/fsetattrlist/setattrlistat,
   fchmod/chmod as `code:errno@uptime`.
4. **Fault snapshot (`osfmk/arm64/sleh.c`).** `fa=` gains first/last uptime
   (`pid/ver@<up>s`). At each fault the current dp and sv state is copied into
   a first and a last snapshot, so a later generation cannot overwrite the
   first generation's failure.
5. **Exit ring (`bsd/kern/kern_exec.c`).** `xe=` keeps the last four `lsd`
   exits instead of only the last: `count:pid/ver@up:status/ns/code,...`.
6. **Output.** The deadline panic is
   `probe\nmain line\nfa/xe/cf` with its own 1280-byte probe buffer:
   `gta4l s5z22: dp=<snapshot>;enospc=<count>:<name>;tf=<applied>`.
   `tf` is the kernel's `cs_text_fixup_applied` counter. The slot-345 display
   guard also appends the same probe line to its panic message, so a guard stop
   before 2400 s still reports the save diagnostics.
7. **Signed-text fixup (`board.toml` `[payload] text_fixups`).**
   `dyld_shared_cache_arm64.03,f91bd4,970000b4,04000014` turns the failure
   branch's `cbz x23,#16` into `b #16`, skipping
   `objc_retainAutorelease(cfError)` and the store to `*outError` while keeping
   the `CFRelease(cfError)` balanced. The caller's error stays nil; the
   enclosing routine only logs at fault level and returns. The board list
   replaces the OS profile's, so the profile's four entries are repeated.
   The kernel applies a fixup only after signature validation and only when
   the original bytes match.
8. **Gates.** `scripts/check-gta4l-exit-hook.py` now takes `--require`
   (`exit`, `dp`, `mutation`, `probe`) and accepts an inlined helper or the
   weak-import reference from the guard. `scripts/check-gta4l-text-fixups.py`
   checks the five board entries, the packed-payload ADT strings, and (given an
   extracted cache) the original bytes at every offset. A compiled host seam
   (`scripts/test-gta4l-s5z22-probe.py`) covers UUID masking, first/last
   retention, ring order, ENOSPC attribution, snapshot isolation and the
   worst-case probe width, with mutation controls.

Unchanged: `gta4l-deadline=2400`, `gta4l-sample=570`, 256 MiB seed
`ce13aaf5…`, 16 KiB stacks, GopFramebuffer `f035c47`, the slot-345 guard and
the S5z20 `cf=` capture.

## Host verification (2026-11-27)

| Check | Result |
| --- | --- |
| Kernel | `47746112…`, 51,978,240 bytes; label `gta4l s5z22:`; `dp=`/`sv=`/`enospc=`/`tf=` present |
| Storage-ABI audit | `out/gta4l/storage-abi-4774611252cefd`: PASS, 190 slots, 181 bindings, native 4K |
| Fixed point | PASS; the rebuild under that audit returns `47746112…` |
| Hook gate | PASS: exit in `proc_prepareexit`, dp in `openat_dprotected_internal`, mutation in `arm_prepare_syscall_return`, probe in `gta4l_deadline_fire` and `native_legacy_backend_guard` |
| Text-fixup gate | PASS: five board entries, payload ADT strings, and `970000b4` at `dyld_shared_cache_arm64.03 + f91bd4` |
| Probe seam | PASS; UUID masking, first/last retention, ring order, ENOSPC attribution, snapshot isolation, 1280-byte width, 5 mutation controls |
| Stack frames | PASS (verified read unchanged) |
| Payload | `4ef09027…`, 83,886,080 bytes; args unchanged (`deadline=2400`, `sample=570`); seed `ce13aaf5…` |
| BOOT | `14ed6012…` (85,688,320 bytes), first 4 KiB `ff4fbaa0…` |
| Preflash | 46/46 at rung `s5z22-owner-read`, including `text-fixups` and `exit-hook-call` |

## Reading the next boot

- `tf=0` means the fixup did not apply (wrong cache build, offset or original
  bytes); `dp=`, `sv=` and `enospc=` remain valid.
- `tf>0`, no `fa=` and a guard stop with `cf=`: `lsd` survived and SpringBoard
  reached swap validation; `cf=` names the copy rejection. If it reports the
  compressed two-plane case, the next seed adds the three CoreAnimation
  framebuffer preferences (`CAEnableDeepFramebuffer`,
  `CAEnableFramebufferCompression`, `CAEnableIOSurfaceCompression` = false).
- `tf>0`, no `fa=`, deadline with `cf=-`: another blocker holds SpringBoard;
  `m1=`, `w=`, `lo=`, `ln=` and `dp=` name it.
- `tf>0`, new `fa=`: a second error-path or downstream `lsd` fault; the caller
  and registers in `fa=` name it.
- `dp=0` at a fault: the URL/container lookup failed before any open;
  `enospc=` and the next run's `containermanagerd` record decide the path.
- `data=` still only measures the deadline: a temporary `.csstore` removed on
  error does not show there, which is why `enospc=` exists.

## Open items

- The Data seed still mounts with ownership (`501:501`) rather than UniXNU's
  `-owners off` convention, and its `containers` tree is `0:0 0755`; if the
  open fails with `EACCES`, that is the first seed change.
- The 256 MiB seed is far below the 3–8 GiB seed used by the working
  21H461 ports (`tb128fu`, `sirius`, `alioth`); an `ENOSPC` in `dp=`/`enospc=`
  selects a larger sparse RAM seed (up to 2 GiB before eMMC writes are
  required).
- This rung still boots one CPU with the default timer INTID 27. The
  UniXNU 21H461 ports use INTID 19 (PPI 3) and SMP; that is a separate
  bring-up change and the next place to cut the 40-minute boot.
- `zzyb-native-cryptex-os-view.patch` only runs with `gpu-addon=1`, so the
  `/System/Cryptexes/OS` view is not mounted here. It stays out of this rung.

## Device gate

Read-only S5z21 close-out first: full p69 `e84e2370…`, image `51dd7edc…`,
first 4 KiB `d8beb338…`, RECOVERY `14e11370…`, EFS `51fa824c…`, sec_efs
`3a265d58…`, userdata manifest `3ddf4d4f…`, OS.vroot `5f14cb46…`,
SystemOS.vroot `e3cbe583…`. Then a fresh owner go, the owner's decision on the
Apple-binary text fixup and on backups, and one BOOT-only write.

## Device write (2026-11-27)

Authorized by the owner as a BOOT-only write with no backups; the owner
explicitly waived BOOT/EFS/sec_efs backups and explicitly approved the
4-byte Apple text fixup in the S5z22 flash decision. TWRP 3.7.1, battery 94%
charging, userdata unmounted.

- The read-only S5z21 close-out passed before the write: full p69
  `e84e2370…`, image `51dd7edc…`, first 4 KiB `d8beb338…`, after-image
  `ad7facb2…`, last partition block `575bebc5…`, RECOVERY `14e11370…`, EFS
  `51fa824c…`, sec_efs `3a265d58…`, userdata manifest `3ddf4d4f…`, OS.vroot
  `5f14cb46…` and SystemOS.vroot `e3cbe583…`.
- Preflight passed 46/46 at device commit `f27bc07…`; the report's BOOT hash
  `14ed6012…` and kernel `47746112…` matched the local files.
- Bridge and device staging hashed `14ed6012…`; 20,920 blocks (85,688,320
  bytes) written to p69 and synced.
- Readback: image `14ed6012…`, first 4 KiB `ff4fbaa0…`, last image block
  `0c78f1b7…`, after-image block `ad7facb2…`, last partition block
  `575bebc5…`, full p69 `c55b3602…` (the predicted image plus the read-only
  device tail), protected partitions, userdata manifest and both vroots
  unchanged.
- Staging removed from the device and bridge. Not rebooted; one owner boot
  pending. Do not reboot or reflash S5z22 without a new owner decision.

The owner boot is the single boot for this image. The touchstone is `tf=`:
if it is nonzero, the fixup reached the running kernel; `dp=`/`sv=`/`enospc=`
record the save failure either way. `fa=-` with a guard stop and `cf=` means
`lsd` survived and SpringBoard reached swap validation; `fa=-` with `cf=-`
means another blocker holds SpringBoard.

## Owner boot result (2026-11-27)

One owner boot; S5z22 is consumed. The photo was transcribed read-only and
matched against kernel `47746112…`.

- Top frame `0xfffffff007a84564` is the return after `bl _panic` in
  `_gta4l_deadline_fire`: the intentional 2,400 s deadline (`up=2433`,
  `ready=269`), not an early panic. `bad=0`, `errors=0 recov=0 offline=0`,
  `vrfy=1091500`, `ml=61`, no jetsam, no compressed pages.
- **The fixup works.** `tf=3`: the kernel applied three signed-text fixups and
  reached the UAF bypass page. `fa=-` and `xe=-`: no unresolved `lsd` fault
  and no `lsd` exit for the whole 40 minutes. `dp=95/228@2433s` is a live
  `lsd` PID 95, version 228.
- **The save still fails, now with `ENOSPC`.** `dp=95/228@2433s:124/43`:
  124 protected `O_CREAT` opens, 43 failed. The first failure is
  `e28:fa02/3/0/600@1149s:/var/mobile/tmp/ls-…` and the last is
  `l@1460s:e28:fa02/4/0/660/fd-1:.apple.LaunchServices-5028-v2(425b30dd~).csstore`,
  both under `/var/mobile/tmp`. `sv=6:397:28@1148s,…,136:28@1164s` records
  `write_nocancel` then `mkdir` failing with `ENOSPC` from 1148 s.
  `enospc=25508:launchd` counts 25,508 system-wide `ENOSPC` returns, the last
  from launchd. Permissions and data-protection classes are ruled out: 81 of
  the 124 opens succeeded with classes 3 and 4.
- **The 256 MiB Data volume is full.** Writers fill it from about 1148 s, so
  the effect is not specific to `lsd`. `data=65536/4948/4948` (~19.3 MiB free
  at the deadline) is misleading because failed temporary `.csstore` files are
  removed on error. `ram=499/158934/0` is about 2× the S5z21 RAM-disk writes.
- **SpringBoard still waits on `lsd`.** `m1=` and `w=` are still
  `2/1/R/2:95:lsd` at 603 s and at the deadline; display stays `w0/0/0 f0`,
  `cf=-`. SpringBoard never reached swap validation.
- `tl=1060:c:1cb7862c4/1518:-/1975:-` samples `lsd` in
  `libsystem_kernel +0x72c4` at 1060 s and then has no user PC; `ln=c:187ed7b58`
  is the deadline owner in CoreFoundation `+0x66b58`. `ns=…/39/…` and
  `abn4=suggestd…;pkd/955/6` are 39 signal exits, mostly daemons reacting to the
  full volume (`pkd` SIGABRT, `suggestd`, `biomed` in `libswiftCore +0x312f0`).

Verdict: the use-after-free is fixed, the save failure is `ENOSPC`, and the
seed size is the next lever. Caveat: `ENOSPC` can include APFS reserve behavior
rather than raw block exhaustion; a larger container tests both. S5z23 grows
the seed to 1 GiB, keeps this kernel, adds the three CoreAnimation
plain-framebuffer preferences and `-no_corpses`. See
`docs/s5z23-build.md` (when written) for the next rung.
