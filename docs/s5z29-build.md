# S5z29: eMMC settle fix and diagnostics on the timer PPI

Status: **consumed (one owner boot).** The timer fix works (INTID 19 delivers
about 12 interrupts/s), but the new R1b DAT0 wait was inverted and stopped the
eMMC path at CMD7 with `stage=11 code=-14`. S5z30 fixes the polarity and makes
the wait tolerant. S5z28 is consumed (one boot: eMMC identification passed,
the S1 speed path failed; see `docs/s5z28-build.md`). Do not reboot or reflash
S5z28 or S5z29.

## Why this rung

S5z28 passed eMMC identification (`rc=0 stop=0 blocks=61071360`) but the
S1 speed path failed (`hs=0`, `rcg=00000000`) and the revert timed out
(`revert=1 rverified=0 rcmd6=2 rstatus=-7`). S5z26 failed earlier
(`stage=12 code=-7`, CMD13 after CMD7). Every eMMC qualification (S1, S2,
S3) ran under the INTID-27 storm, where ~98% of the CPU went to interrupts,
so code between explicit delays ran roughly 50× slower in real time. That
likely hid missing settle time after R1b busy commands and clock changes;
with the storm gone the next command arrives while the card is still busy.

## Changes

1. **R1b busy release (`package/Gta4lEmmc.c`).** After CMD7 and CMD6 (HS
   timing and BUS_WIDTH) wait for `PRESENT_STATE` DAT0 high and CMD/DAT
   inhibit clear before the status poll. The wait was intended to be
   tolerant: on timeout it falls through to the existing CMD13 poll, so no
   previous path is reordered. See the boot result below: the CMD7 call was
   not tolerant and the DAT0 test was inverted.
2. **Clock settle.** `gta4l_emmc_program_rcg()` waits 1 ms after a
   successful RCG update, covering every clock change (400 kHz↔50 MHz).
3. **Diagnostics.** The eMMC panic now prints a second line
   `gta4l s5z29: fst=<speed_fail_stage> frc=<speed_fail_status>` and a third
   line with the existing `gta4l s5z26:` timer/CPU/GIC line, through a weak
   C-linkage kernel import. The tested SPEED report lines are unchanged.
4. **Archive gate.** `scripts/build-gta4l-emmc-block.py` allows the weak
   `gta4l_s5z26_probe_line` import, which exists only in the kernel being
   built.
5. **Boot arguments and kernel code:** unchanged from S5z28 (six S5z25 args
   plus `armcpu-timer-intid=19` only; the `gta4l s5z26:` label and line), so
   this rung isolates the eMMC settle fix.

Unchanged: the 1 GiB seed `9f652bad…`, the 60 s display wait, the
console-base mask, `-no_corpses`, the five text fixups,
`gta4l-deadline=2400`, `gta4l-sample=570`, 16 KiB stacks, GopFramebuffer
`f035c47`, the slot-345 guard and every existing field.

## Host verification

| Check | Result |
| --- | --- |
| eMMC core | PASS: 221 scenarios, 137 mutation controls |
| eMMC probe | PASS: 196 scenarios, 100 mutation controls |
| eMMC block | PASS: 47 scenarios, 35 mutation controls |
| Kernel | `19549469…`, 51,982,336 bytes; label `gta4l s5z26:`; new `gta4l s5z29:` line present |
| Storage-ABI audit | `out/gta4l/storage-abi-19549469f3567e`: PASS |
| Fixed point | PASS; the rebuild under that audit returns `19549469…` |
| Legacy display gate | PASS; the labeled display family, `cf=` capture, 60 s wait and key-store archive are unchanged |
| Payload | `ede2640a…`, 83,886,080 bytes; seed `9f652bad…`; the six S5z25 args plus `armcpu-timer-intid=19` |
| BOOT | `5acaa267…`, 85,688,320 bytes; first 4 KiB `7acf4ced…` |
| Preflight | 40/40 at rung `s5z29-owner-read`, including `s5z29-kernel-label`, `s5z29-armcpu-timer` and `s5z25-console-base` |

## How S5z29 decides

- **Lock Screen with `ti=19` and a sane `n=`:** the storm is gone, the timer
  is correct and the settle fix works. Compare `st=` with S5z27's 1,698 s.
- **eMMC stop with `fst=`/`frc=`:** the new line names the failing speed
  stage and code directly; only that settle point needs work.
- **Stop with `ti=19 n≈0`:** 19 is enabled but not delivered; revisit the
  GIC selection.

## Boot result (2026-11-28, owner boot)

S5z29 is consumed. The owner started the single boot; the captured report was:

```
GTA4L-EMMC P5 REPORT: rc=4294967282 stop=11 mode=3 blocks=0 ... clk=400000
GTA4L-EMMC P5 DRV: online=0 ... reads=0
GTA4L-EMMC P5 FAIL: valid=1 stage=11 code=-14 block=0 error=0
gta4l s5z29: fst=0 frc=0
gta4l s5z26: ti=19 n=347@29s sgi=0/0 spi=0/0 cl=12%/2982 tv=0/0ms
  g=800ff/8200000/0 st=-1/-1/-1 x=0/0/0 v=0 @Gta4lEmmcBlock.cpp:13977
```

- **The timer fix works on hardware.** INTID 19 delivers about 12
  interrupts/s (`n=347@29s`) instead of the ~500,000/s storm on INTID 27, and
  CPU use is `cl=12%` instead of 98%. `ISENABLER0=0x000800ff` enables bit 19
  plus SGIs 0..7. `ISPENDR0=0x08200000` still shows bits 27 and 21 pending in
  the GIC, now unenabled and harmless; bit 19 is not stuck.
- **The stop is a bug in the S5z29 settle code, not the card.** `code=-14` is
  `GTA4L_EMMC_ERR_CARD_NOT_READY`, the return value of the new
  `gta4l_emmc_wait_busy_release()`. `stage=11` (CMD9 done, CMD7 not yet
  recorded) places it inside `gta4l_emmc_send_command()` for CMD7, where the
  new R1b call is not tolerant, unlike the three `(void)` calls after
  CMD7/CMD6.
- **Root cause: inverted DAT0 polarity.** SDHCI `PRESENT_STATE` bit 20 is the
  DAT[0] line level: 1 = high = card idle, 0 = low = busy. The helper waited
  for `(state & (CMD_INHIBIT | DAT_INHIBIT | PRESENT_DAT0)) == 0`, i.e. for
  DAT0 low, so an idle card spun the full 1 s and returned -14. The real
  controller reports DAT[3:0] high when idle (earlier captures
  `present=0x03f800f0`/`0x03f801f6` have bits 20-23 set). The host simulator
  never modeled DAT0, so the inverted check passed every suite.
- `fst=0 frc=0` is expected: the stop is in identification, before the speed
  path. The new diagnostic line and the timer line both printed on the eMMC
  panic as designed.

## S5z30

1. Fix the polarity: ready when `(state & (CMD_INHIBIT | DAT_INHIBIT)) == 0`
   **and** `(state & PRESENT_DAT0) != 0`.
2. Make the R1b call inside `gta4l_emmc_send_command()` tolerant like the
   other three, so the settle code can never again be the only cause of an
   init failure.
3. Model DAT0 in the core and probe simulators (high when idle, low while
   busy), add idle/release/stuck scenarios and mutation controls for inverted
   polarity and a non-tolerant call.
4. Keep the 1 ms clock settle, the `gta4l s5z29:` line, the
   `gta4l s5z26:` timer line, `armcpu-timer-intid=19` (no self-IPI), the
   S5z25 arguments, seed `9f652bad…` and every other field.

The implementation and host results are in `docs/s5z30-build.md`.


## Device gate

Read-only S5z28 close-out first: full p69 `ca9ff865…`, image `46a0dbfb…`,
first 4 KiB `01a06794…`, after-image `ad7facb2…`, last partition block
`575bebc5…`, RECOVERY `14e11370…`, EFS `51fa824c…`, sec_efs `3a265d58…`,
userdata manifest `3ddf4d4f…`, OS.vroot `5f14cb46…`, SystemOS.vroot
`e3cbe583…`. The owner starts the single boot; the agent only writes and
verifies.


## Device write (2026-11-28)

Battery 73% (above the floor). TWRP 3.7.1, userdata unmounted.

- The read-only S5z28 close-out passed before the write: full p69
  `ca9ff86587acab9a48c3f1d5358f1328064e5ad81a6dc9ba1572f744ab613211`, image
  `46a0dbfb…`, first 4 KiB `01a06794…`, after-image `ad7facb2…`, last
  partition block `575bebc5…`, RECOVERY `14e11370…`, EFS `51fa824c…`,
  sec_efs `3a265d58…`, userdata manifest `3ddf4d4f…`, OS.vroot `5f14cb46…`
  and SystemOS.vroot `e3cbe583…`.
- Preflight passed 40/40 at HEAD `7a9cfeb…`; the report's BOOT hash
  `5acaa267…` and kernel `19549469…` matched the local files.
- Bridge and device staging hashed `5acaa267…`; 20,920 blocks (85,688,320
  bytes) written to p69 and synced.
- Readback: image `5acaa267…`, first 4 KiB `7acf4ced…`, last image block
  `0c78f1b7…`, after-image block `ad7facb2…`, last partition block
  `575bebc5…`, full p69 `6fb3358f…` (the predicted image plus the read-only
  device tail), protected partitions, userdata manifest and both vroots
  unchanged.
- Staging removed. **The owner starts the single boot; the agent does not
  reboot the tablet.**

If it boots, `ti=19 n=` should show a sane timer rate and `st=` the new
timeline. If it stops in eMMC, `fst=`/`frc=` now name the failing speed stage
and code, and the timer line shows the GIC state.
