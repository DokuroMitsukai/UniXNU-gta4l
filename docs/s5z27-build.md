# S5z27: the S5z25 boot arguments on the S5z26 kernel

Status: **flashed once (BOOT-only, p69); the single boot is pending and is
started by the owner.** S5z26 is consumed (three boots, all stopped
instantly at the same eMMC init timeout; see `docs/s5z26-build.md`). Do not
reboot or reflash S5z26.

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
