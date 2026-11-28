# S5z27: the S5z25 boot arguments on the S5z26 kernel

Status: **consumed (one owner boot, 2026-11-28).** The boot reached the
live Lock Screen and the deadline. Do not boot or reflash S5z27. S5z26 is
consumed (three early eMMC timeouts; see `docs/s5z26-build.md`).

## Why this rung

S5z26 booted three times and every boot stopped at the same early eMMC
failure: `stage=12 code=-7` (CMD13 `gta4l_emmc_wait_tran()` timeout after
CMD7), `online=0`, no block device or root mount. The eMMC packaging and boot
arguments were unchanged from S5z25, which passed, and none of the new
`tm=/cl=/st=` fields printed because the eMMC report panics with its own
buffer.

The only new inputs in S5z26 were the ArmCpu timer selection
(`armcpu-timer-intid=19`, `armcpu-self-ipi=1`) and the `ArmCpu` code that
selects the PPI. This rung keeps the S5z26 kernel (so the diagnostics and the
selectable timer stay) and returns the boot arguments to the exact S5z25 set.

## Changes

1. **Boot arguments (`board.toml`).** Remove `armcpu-timer-intid=19` and
   `armcpu-self-ipi=1`; the list is the S5z25 list again.
2. **Kernel unchanged.** Reuse `96457aee…` with the same
   `storage-abi-96457aeedc0617` audit and the `gta4l s5z26:` label (as S5z18
   reused S5z17 and S5z23 reused S5z22).
3. **Preflight.** New rung `s5z27-owner-read`; the label gate accepts the
   reused `s5z26` label, the `s5z27-armcpu-timer` gate runs the wiring test
   in `--reuse-kernel` mode (the two arguments must be absent), and the
   console-base and seed gates stay.
4. **Unchanged:** the 1 GiB seed `9f652bad…`, the 60 s display wait, the
   console-base mask, `-no_corpses`, the five text fixups,
   `gta4l-deadline=2400`, `gta4l-sample=570`, 16 KiB stacks, GopFramebuffer
   `f035c47`, the slot-345 guard and every field.

## Host verification

| Check | Result |
| --- | --- |
| Kernel | `96457aee…` reused unchanged (51,982,336 bytes, label `gta4l s5z26:`); audit `storage-abi-96457aeedc0617` |
| ArmCpu wiring | PASS in `--reuse-kernel` mode; the two new arguments are absent, the code and GIC sample remain |
| Payload | `6a84a036…`, 83,886,080 bytes; seed `9f652bad…`; args exactly the S5z25 six |
| BOOT | `69470b2a…`, 85,688,320 bytes; first 4 KiB `8270e1b0…` |
| Preflight | 40/40 at rung `s5z27-owner-read`, including `s5z27-kernel-label` (reused `s5z26` label), `s5z27-armcpu-timer` and `s5z25-console-base` |

## How S5z27 decides

- **Boots past eMMC to SpringBoard and the deadline:** the timer selection or
  the new arguments caused the CMD13 timeout. The `gta4l s5z26:` line then
  gives the INTID-27 baseline (`ti=27`, `n=` rate, `cl=`, `st=`), and the
  next rung tests the timer change separately (for example
  `armcpu-timer-intid=19` without `armcpu-self-ipi=1`).
- **Still stops at `stage=12 code=-7` with the S5z25 arguments:** the
  `ArmCpu` code change is implicated (or a persistent controller state);
  the next step is to revert the ArmCpu change in a fresh kernel and retest.

## Device gate

Read-only S5z26 close-out first: full p69 `226c8808…`, image `8c7c4ca3…`,
first 4 KiB `d4a92cb5…`, after-image `ad7facb2…`, last partition block
`575bebc5…`, RECOVERY `14e11370…`, EFS `51fa824c…`, sec_efs `3a265d58…`,
userdata manifest `3ddf4d4f…`, OS.vroot `5f14cb46…`, SystemOS.vroot
`e3cbe583…`. The owner starts the single boot; the agent only writes and
verifies.


## Device write (2026-11-28)

The owner gave broad permission; the 60% battery floor was overridden at the
measured 56% (charging). TWRP 3.7.1, userdata unmounted.

- The read-only S5z26 close-out passed before the write: full p69
  `226c88083dc9743c4e0834b638752663322414ee640b25357e2b6677919d2d10`, image
  `8c7c4ca3…`, first 4 KiB `d4a92cb5…`, after-image `ad7facb2…`, last
  partition block `575bebc5…`, RECOVERY `14e11370…`, EFS `51fa824c…`,
  sec_efs `3a265d58…`, userdata manifest `3ddf4d4f…`, OS.vroot `5f14cb46…`
  and SystemOS.vroot `e3cbe583…`.
- Preflight passed 40/40 at HEAD `df2f8c5…`; the report's BOOT hash
  `69470b2a…` and kernel `96457aee…` matched the local files.
- Bridge and device staging hashed `69470b2a…`; 20,920 blocks (85,688,320
  bytes) written to p69 and synced.
- Readback: image `69470b2a…`, first 4 KiB `8270e1b0…`, last image block
  `0c78f1b7…`, after-image block `ad7facb2…`, last partition block
  `575bebc5…`, full p69 `6b29ba47…` (the predicted image plus the read-only
  device tail), protected partitions, userdata manifest and both vroots
  unchanged.
- Staging removed from the device and bridge. **The owner starts the single
  boot; the agent does not reboot the tablet.**

Success is SpringBoard and the deadline line with `ti=27`; a repeat of
`stage=12 code=-7` with the S5z25 arguments points at the ArmCpu code change.


## Owner boot result (2026-11-28)

One boot; the Lock Screen was live (Wednesday, November 25, 8:52, battery
icon) and the deadline panic fired at `up=2437`. S5z27 is consumed.

- **The S5z25 arguments boot; the S5z26 arguments did not.** With the exact
  S5z25 arguments on the same kernel `96457aee…`, eMMC init passed. The
  instant `stage=12 code=-7` in S5z26 was caused by
  `armcpu-timer-intid=19` and/or `armcpu-self-ipi=1`.
- **The display wait needed 5.880 s.** `sw=5880/0/1`:
  `IOCoreSurfaceRoot` appeared at 5.880 s, 0.88 s after S5z23's 5 s cap and
  well inside S5z24's 60 s. This confirms the S5z24 hypothesis exactly.
- **Timeline:** `st=288/1690/1698` — SpringBoard spawned at 288 s, the first
  swap was accepted at 1,690 s and the first frame retired at 1,698 s
  (~28.3 min).
- **Display is complete:** `p66/0`, `w33/33/0`, `f32`, `x=33/33/33`,
  `cf=-`, `dsp=10/… s0/1`, `1200x2000`. 33 swaps accepted, copied and
  retired; 32 frames presented. `PosterBoard` also opened the display
  (`C437:PosterBo`).
- **The timer is storming.** `ti=27 n=1217982976@2437s` is ~500,000 timer
  interrupts per second for 40 minutes. `cl=98%` shows the single core is
  98% busy, and `g=80000ff/8200000/0` shows INTID 27 pending with bit 27
  set (`0x08000000`) plus bit 21 pending. This is the TB128FU/SM6225
  INTID-27 storm on gta4l and explains the ~28–35 minute boot.
- **Storage, userland, trust and jetsam are clean:** `enospc=0`,
  `dp=98/242@2437s:84/0`, `tf=5`, `fa=-`, `xe=-`, `brk=none`, `bad=0`,
  `j=0/0/0/-1/none`, `data=262144/195201/195201` (~762 MiB free).
- `tv=a/0ms` shows `CNTV_CTL` with enable+masked and no asserted timer,
  while INTID 27 stays pending: the virtual timer is not what 27 carries.

S5z28 tests `armcpu-timer-intid=19` alone (no `armcpu-self-ipi=1`) on the
same kernel to separate the storm fix from the eMMC failure.
