# S5z18: one longer boot on the S5z17 kernel

Status: **flashed once (BOOT-only, p69) and booted once; consumed.** The write
is recorded under [Device write](#device-write-2026-11-26) and the boot under
[Owner boot result](#owner-boot-result-2026-11-26). S5z17 is consumed (see
`docs/s5z17-build.md`). Do not reboot or reflash S5z18.

## Why this rung

S5z17 showed lsd doing real LaunchServices work (`open_nocancel`,
`getattrlist`, `madvise`, with `-[_LSDataBackedPropertyList prewarm]` on the
stack) while SpringBoard waited on its state-2 reply. A 330 s window cannot
tell a finite first pass from repeated scanning. S5z18 tests time directly.

## Change

**Kernel unchanged:** S5z17 `5f592308…` and its storage-ABI audit
(`storage-abi-5f5923082ea7f9`). The label stays `gta4l s5z17:`; S5z4 set the
precedent for reusing a consumed kernel and its label.

**One boot argument:** `gta4l-deadline=900` -> `2400`; `gta4l-sample=570`
kept so the first sample is comparable with S5z15-S5z17.

The existing fields become progress checkpoints:

- `tl=` slots land at about **1027 / 1485 / 1942 s**.
- `bs=`, `lc=`, `lw=`, `ls=` are cumulative from 570 s to ~2400 s.
- `m1=` (570 s) against `w=` (deadline) shows whether SpringBoard left the
  lsd reply wait; `dsp=` shows whether a frame or swap ever happened.

## Host verification

| Check | Result |
| --- | --- |
| Kernel | unchanged `5f592308…`, reused audit; no rebuild |
| Qualification record | `s5z18-fixedpoint.json`: 26 patches, 14 sources, kernel/audit bound |
| Payload | `60e25028…`; args differ from S5z17 only in `gta4l-deadline=2400` |
| BOOT | `7ac121dd…` (85,688,320 bytes, 20,920 blocks, first 4 KiB `0e41dd57…`) |
| Preflash | 43/43 at rung `s5z18-long`, including `s5z18-kernel-label` (checks the `s5z17` label) and `bsd-counts-runtime` |

## Reading the result

| Deadline reading | Conclusion |
| --- | --- |
| SpringBoard left the reply wait; swap/frame appears | Seeding was finite and slow (H1); next rung is the display path |
| Wait cleared, no frame | lsd was one blocker, not the last |
| Same wait, `lw` grows, `bs` mix shifts | Still progressing; extend or add checkpoints |
| Same wait, flat `lw`, same ratios, repeating PCs | Repeated scan/retry; add per-interval checkpoints and 398-specific ENOENT |
| Data near full or new jetsam/exits | Long run hit a resource limit; address headroom first |

## Device write (2026-11-26)

Authorized by the owner, who again chose read-only hash verification over
backups. One BOOT-only write to `/dev/block/mmcblk0p69` in TWRP 3.7.1
(battery 96% and charging, userdata unmounted).

- Preflight matched S5z17: full p69 `0768b6ca…`, image `ad026f2b…`, first
  4 KiB `2ee78e15…`, boundaries, RECOVERY `14e11370…`, EFS `51fa824c…`,
  sec_efs `3a265d58…`, userdata manifest `3ddf4d4f…`.
- Bridge and device copies hashed `7ac121dd…`; exactly 20,920 blocks
  (85,688,320 bytes) written and synced.
- Readback: image `7ac121dd…`, first 4 KiB `0e41dd57…`, full p69
  `44ec4aad…` (predicted image plus read-only tail), protected partitions and
  manifest unchanged. Staging removed; not rebooted.

## Owner boot result (2026-11-26)

One owner boot, consumed. `up=2431 ready=266`; storage clean (`bad=0`,
`errors=0 recov=0 offline=0`); no reported jetsam; display unchanged
(`dsp=10/0/1/1/1/1/0`).

- `s2=lsd/555/11`, `abn4=lsd/555/11/2/b`: **one confirmed fatal signal exit
  for lsd**, PID 555, signal 11 (`SIGSEGV`), namespace 2, code `0xb`. The
  bounded lists do not date it or prove other exits did not occur.
- `m1=2/1/R/2:97:lsd` at 601 s, `w=2/1/R/2:698:lsd` at the deadline: the
  sampled reply owner changed, but this is not a lifecycle trace.
- `tl=1058:-/1516:g/1973:g`, `bs=g`, `lc=17/g`, `lw=2/g`, `ls=g/g/47k`: the
  original identity was no longer observable by 1516 s; owners changed, so
  deltas are not comparable. `47k` eMMC requests are system-wide.
- `ln=g/c:1dd56ebfc/c:187e78474`: the deadline owner, not PID 555. Nearest
  symbols `_os_unfair_lock_unlock$VARIANT$mp+0x10` and `__CFRelease+0x4a0`;
  not a backtrace and no fault address.
- `data=65536/9056/9056`: ~35.4 MiB available, ~21.7 MiB below S5z17's endpoint.
- `brk=…X:biomed…c:1812e12f0…`: the known Swift assertion trap; distinct from
  the lsd signal exit.

The long boot established that lsd fails while the stall persists, but not the
fault site, the exit time, or whether the replacement restarts from scratch.
S5z19 captures unresolved lsd faults and correlates them with exits.

## Limits

- One boot; three `tl=` saved-state PCs, not stacks, possibly different
  threads.
- Cumulative counters are not per-interval rates; compare ratios.
- Data had ~57 MiB free at 931 s in S5z17; a 2400 s run may exhaust it, which
  would itself be a finding.
