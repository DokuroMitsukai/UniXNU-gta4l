# S5z28: the SM6115 timer PPI alone

Status: **in preparation; not flashed.** S5z27 is consumed (live Lock Screen
and the deadline at `up=2437`; see `docs/s5z27-build.md`). Do not reboot or
reflash S5z27.

## Why this rung

S5z27 proved three things:

1. **The S5z25 boot arguments boot on kernel `96457aee…`.** The instant
   `stage=12 code=-7` in S5z26 was caused by `armcpu-timer-intid=19` and/or
   `armcpu-self-ipi=1`, not the eMMC stack.
2. **The display wait needs 5.880 s.** `sw=5880/0/1` confirms the 1 GiB
   RamBlock delayed `IOCoreSurfaceRoot` past S5z23's 5 s cap.
3. **The timer is storming.** `ti=27 n=1217982976@2437s` is ~500,000 timer
   interrupts per second, `cl=98%`, and `g=80000ff/8200000/0` shows INTID 27
   pending (`0x08000000`, plus bit 21). This is the TB128FU/SM6225 INTID-27
   storm and explains the ~28–35 minute boot.

S5z28 passes only `armcpu-timer-intid=19`, without `armcpu-self-ipi=1`, on
the same kernel.

## Changes

1. **Boot argument (`board.toml`).** Add `armcpu-timer-intid=19` only.
2. **Kernel unchanged.** Reuse `96457aee…` with the same
   `storage-abi-96457aeedc0617` audit and `gta4l s5z26:` label.
3. **Preflight.** New rung `s5z28-owner-read`; the label gate accepts the
   reused `s5z26` label, the `s5z28-armcpu-timer` gate runs the wiring test
   in `--timer-only` mode (timer argument present, self-IPI absent), and the
   console-base and seed gates stay.
4. **Unchanged:** the 1 GiB seed `9f652bad…`, the 60 s display wait, the
   console-base mask, `-no_corpses`, the five text fixups,
   `gta4l-deadline=2400`, `gta4l-sample=570`, 16 KiB stacks, GopFramebuffer
   `f035c47`, the slot-345 guard and every field.

## Host verification

| Check | Result |
| --- | --- |
| Kernel | `96457aee…` reused unchanged; audit `storage-abi-96457aeedc0617`; label `gta4l s5z26:` |
| ArmCpu wiring | PASS in `--timer-only` mode; `armcpu-timer-intid=19` present, `armcpu-self-ipi=1` absent |
| Payload | `aa1741b5…`, 83,886,080 bytes; seed `9f652bad…`; the six S5z25 args plus `armcpu-timer-intid=19` |
| BOOT | `46a0dbfb…`, 85,688,320 bytes; first 4 KiB `01a06794…` |
| Preflight | 40/40 at rung `s5z28-owner-read`, including `s5z28-kernel-label` (reused `s5z26` label), `s5z28-armcpu-timer` and `s5z25-console-base` |

## How S5z28 decides

- **Boots past eMMC:** `armcpu-self-ipi=1` caused the CMD13 timeout, and the
  `ti=19 n=` rate should replace the 500 kHz INTID-27 storm. That makes
  INTID 19 the timer and should cut the boot dramatically.
- **Still stops instantly at `stage=12 code=-7`:** `armcpu-timer-intid=19`
  alone breaks eMMC init. Then the next rung wires the S5z26 probe line into
  `Gta4lEmmcBlock::finishReport()` and records the CMD7→CMD13 gap, because
  removing the 500 kHz storm may also remove an accidental settle delay in
  `gta4l_emmc_wait_tran()`.
- **Boots but `ti=19` with a low or zero `n=`:** 19 is enabled but not
  delivered; compare `g=` pending bits and `tv=`.

## Device gate

Read-only S5z27 close-out first: full p69 `6b29ba47…`, image `69470b2a…`,
first 4 KiB `8270e1b0…`, after-image `ad7facb2…`, last partition block
`575bebc5…`, RECOVERY `14e11370…`, EFS `51fa824c…`, sec_efs `3a265d58…`,
userdata manifest `3ddf4d4f…`, OS.vroot `5f14cb46…`, SystemOS.vroot
`e3cbe583…`. The owner starts the single boot; the agent only writes and
verifies.
