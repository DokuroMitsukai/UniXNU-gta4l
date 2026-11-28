# S5z29: eMMC settle fix and diagnostics on the timer PPI

Status: **flashed once (BOOT-only, p69); the single boot is pending and is
started by the owner.** S5z28 is consumed (one boot: eMMC identification
passed, the S1 speed path failed; see `docs/s5z28-build.md`). Do not
reboot or reflash S5z28.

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
   inhibit clear before the status poll. The wait is tolerant: on timeout it
   falls through to the existing CMD13 poll, so no previous path is
   reordered.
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
