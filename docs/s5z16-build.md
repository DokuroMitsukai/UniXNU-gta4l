# S5z16 host candidate: bounded BSD counters and a spaced-PC timeline

Status: **flashed once (BOOT-only, p69) and booted once; consumed.** The write
is recorded under [Device write](#device-write-2026-11-26) and the boot under
[Owner boot result](#owner-boot-result-2026-11-26). S5z15 is consumed (see
`docs/s5z15-build.md`). Do not reboot or reflash S5z16.

## Why this rung

S5z15 showed SpringBoard waiting on an lsd state-2 reply while lsd used CPU
and made syscalls. S5z16 adds two things so the next boot can tell a retry
loop from bursts of work:

1. exact, bounded counts of BSD completions for the lsd owner;
2. three extra saved-PC samples between the first sample and the deadline.

Every existing diagnostic field is kept.

## Changes

1. **Completion hook (`bsd/dev/arm/systemcalls.c`).** **Corrected after the
   boot:** the hook was placed in `unix_syscall_return()` only. Ordinary
   syscalls return directly from `unix_syscall()` through
   `arm_prepare_syscall_return()` and never reach it, so S5z16 counted only
   continuation-style returns. See S5z17. The hook is NULL until the
   deadline arms it.
2. **Arming (`bsd/kern/kern_exec.c`).** The first deadline sample arms the
   counters only when the SpringBoard state-2 owner's process name is `lsd`.
   Arming zeroes the counters and records the pid and pidversion. Counting is
   filtered on the current proc's pid and pidversion, so another process or a
   reused pid is not counted.
3. **Bounded tables.** 512 code slots for completions and failures, 64 errno
   buckets, and two unbucketed counters. Updates are relaxed atomic
   increments; the dispatch path takes no lock and allocates nothing.
4. **Classification.** `ERESTART` counts as a completion and a restart, not a
   failure. `EJUSTRETURN` counts as a success. Any other nonzero error counts
   as a failure in its code slot and in its errno bucket.
5. **Summary field `bs=`.** After `ls=` and before `brk=`:
   `c<code>:<done>/<fail>` for the top three codes by completions, then
   `;r=` (restarts), `;o=` (unbucketed), `;e=<errno>:<count>` for the most
   frequent errno. `-` means never armed; `g` means the owner identity no
   longer matches; `none` means armed with no completions.
6. **Timeline.** Three thread calls sample the armed lsd owner's saved user PC
   at 1/4, 2/4 and 3/4 of the span from the first sample to the deadline.
   Each entry is `<uptime>:<pc>`, joined by `/`; an identity mismatch is `g`.
   Only user PCs are kept, never stack memory. The uptime is clamped to five
   digits so the field always fits `tl[64]`. Field `tl=` sits between `bs=`
   and `brk=`; `-` means no slot was set.
7. **Deadline buffer.** `gta4l_deadline_fire()` uses `char line[1280]` (was
   1024). The old cap was the buffer itself: `snprintf` emitted at most 1023
   characters, which is what cut the S5x tail.
8. **Label `gta4l s5z16:`** in its own patch.

Patches: `patches/xnu/gta4l-s5z16-diagnostics.patch` and
`patches/xnu/gta4l-s5z16-label.patch`, appended to `patches/xnu/series` after
`gta4l-s5z15-label.patch`. Applying both to the S5z15 patched tree reproduces
the built sources byte for byte.

## Host verification

| Check | Result |
| --- | --- |
| Patch stack on the S5z15 state | PASS; applied tree is byte-identical to the built sources |
| Bootstrap build with the `6b6b5d76` audit | PASS, exit 0 |
| Kernel | `a4a9100d…`, 51,941,376 bytes; label `gta4l s5z16:` present, `s5z15` absent; counter and timeline symbols present |
| Storage-ABI audit (`out/gta4l/storage-abi-a4a9100d4ce657`) | PASS: candidate matches, 190 slots, native 4K |
| Fixed-point rebuild with that audit | PASS; kernel remains `a4a9100d…` |
| `scripts/test-gta4l-bsd-counts.py` | PASS: 35 checks, source assertions, mutation controls caught. Sanitizers were unavailable here, so the build is plain. |
| `scripts/test-gta4l-panic-bound.py` | PASS: 1280-byte buffer, `bs=` and `tl=` in the worst-case fixture, argument order matches |
| `scripts/test-gta4l-census-hints.py` budget | PASS: fixed prefix 1147/1279 |
| `scripts/test-gta4l-display-diagnostics.py`, `check-gta4l-legacy-display.py` | PASS: label accepts `s5z15`/`s5z16`, tail variant with `bs=`/`tl=` recognised |

The seam drives the extracted counter and timeline code through the hook:
unarmed, pid and pidversion mismatch, `ERESTART`, `EJUSTRETURN`, errno 2,
errno 200, out-of-range code, `PROC_NULL`, ties, the none case, timeline
`g`/`-` entries and the saturated worst case (62-byte `bs=`, under 64-byte
`tl=`).

## Preflash and gate

`out/gta4l/s5z16-host-qualification-20261126/` holds the S5z16 gate driver
and the qualification record. The preflash gates add an
`s5z16-kernel-label` check, the owner-n1 gate and a `bsd-counts-runtime` gate.
Result is recorded in `out/gta4l/ram-root-emmc-s5z16-owner-read-evidence/`
(gitignored).

## Device write (2026-11-26)

Authorized by the owner, who again chose read-only hash verification over
backups. One BOOT-only write to `/dev/block/mmcblk0p69` in TWRP 3.7.1
(battery 100% and charging, userdata unmounted).

- Preflight matched the S5z15 state: full p69 `6b19cdc4…`, image region
  `f98725c6…`, first 4 KiB `eee83c65…`, after-image block `ad7facb2…`, last
  partition block `575bebc5…`, RECOVERY `14e11370…`, EFS `51fa824c…`,
  sec_efs `3a265d58…` and userdata manifest `3ddf4d4f…`.
- The image was staged to the bridge and device, and both copies hashed
  `31f5918a…`. Exactly 20,920 blocks (85,688,320 bytes) were written with
  `dd` and synced.
- Readback: image region `31f5918a…`, first 4 KiB `df94034f…`, last image
  block `0c78f1b7…`, after-image block `ad7facb2…`, last partition block
  `575bebc5…`, full p69 `d2208247…` (the predicted image plus read-only
  device tail), protected partitions and userdata manifest unchanged.
- Staging was removed from device and bridge. The device was **not
  rebooted**.
- Record: `out/gta4l/ram-root-emmc-s5z16-owner-read-evidence/flash-record.json`
  (gitignored).

## Owner boot result (2026-11-26)

One owner boot, consumed. The screen reached the deliberate deadline
(`up=933`, `ready=269`, `@kern_exec.c:9681`); the early storage panic did not
recur (`bad=0`, `errors=0 recov=0 offline=0`, `vrfy=1033618`).

| Field | Reading |
| --- | --- |
| `m1=10/1/-`, `w=10/1/-,2/1/S` | The selected SpringBoard thread sampled on hint 10 (`0x0a`, user lock); backboardd 2/1/S. Not the S5z15 state-2 reply wait. No thread identity is recorded, so neither a continuous wait nor the same thread or lock is established. |
| `l=none`, `lc=-/-`, `lw=-/-`, `lo=-`, `ln=g/-/-`, `ls=g/g/19k` | No reply owner at either sample; these fields are missing evidence, not reuse or zero work. |
| `bs=-`, `tl=-` | Neither collector armed: both depended on the reply owner. |
| `data=65536/16598/16598` | ~65 MiB free, about 28 MiB less than S5z15 at the deadline. Unexplained. |
| `abn4=…;prng_seedctl/21/3328/0/` | Exit status 3328 is exit 13, not a signal or errno. Significance unknown. |
| `dsp=10/0/1/1/1/1/0` | Display stall unchanged. |

The panel rendered through `brk=` and the `@kern_exec.c` suffix. The photo is
not an exact byte count and does not exercise a line beyond 1023 characters.

## Not done (stated, not hidden)

- **Device behaviour.** The image has not been booted.
- **Panel rendering.** The 1280-byte line is proven on the host only. Whether
  the panel shows the whole line needs an owner photo.
- **Timeline sampling caveats.** Three samples of one owner thread, each a
  saved-state read, not a call stack and not a continuous trace.
- **Backups.** The S5z15 gate reused the S5z15 payload inputs. Any S5z16 write
  needs a new authorization and a fresh backup decision, not the S5z15
  read-only choice carried forward.

## Symbols for the S5z15 screen addresses (host, read-only)

The S5z15 `ln=` addresses were decoded against the iPadOS 17.7.11 (21H461)
SystemOS cache (main cache UUID `590d839a…`). The local-symbol file for that
cache came from the restore image, not from the earlier Linux extraction,
which had no `.symbols` file. Its UUID matches the main cache header.

| Screen address | Symbol |
| --- | --- |
| PC `0x187e747a0` (+`0x1c`) | `___CFStringEqual` |
| LR `0x187e74690` (+`0xa8`) | `-[__NSCFString isEqual:]` |

The instruction before the LR is a `BL` to `__CFStringEqual`, which
tail-branches into `___CFStringEqual`. So the sampled lsd thread was in a
string equality check, not in `CFEqual`. One sample does not show whether the
comparisons repeat, and it does not identify the caller beyond the one saved
frame.
