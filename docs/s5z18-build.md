# S5z18: one longer boot on the S5z17 kernel

Status: **host-built and gated; not flashed.** S5z17 is consumed (see
`docs/s5z17-build.md`). Do not flash S5z18 without a fresh owner go and a
read-only preflight against the S5z17 BOOT state (p69 `0768b6ca…`).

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

## Limits

- One boot; three `tl=` saved-state PCs, not stacks, possibly different
  threads.
- Cumulative counters are not per-interval rates; compare ratios.
- Data had ~57 MiB free at 931 s in S5z17; a 2400 s run may exhaust it, which
  would itself be a finding.
