# S5z30: DAT0 polarity and a tolerant R1b wait

Status: **flashed once (BOOT-only, p69); the single boot is pending and is
started by the owner.** S5z30 fixes the S5z29 eMMC stop while keeping the
timer fix (`armcpu-timer-intid=19`). S5z29 is consumed: the timer storm is
gone, but the new busy-release wait required DAT0 low and one call was not
tolerant. See `docs/s5z29-build.md`. Do not reboot or reflash S5z28 or S5z29.

## Why this rung

The single S5z29 boot proved the timer change on hardware:

- `ti=19 n=347@29s` is about 12 timer interrupts/s instead of the
  ~500,000/s storm on INTID 27, and `cl=12%` instead of 98%.
- The eMMC stopped at `stage=11 code=-14` (`GTA4L_EMMC_ERR_CARD_NOT_READY`)
  inside `gta4l_emmc_send_command()` for CMD7.

The cause is the S5z29 settle code, not the card:

- SDHCI `PRESENT_STATE` bit 20 is the DAT0 line level: **1 = high = idle,
  0 = low = busy**. The helper waited for `DAT0 == 0`, so an idle card spun
  the full 1 s and returned -14. The hardware reports DAT[3:0] high when
  idle (`present=0x03f800f0`/`0x03f801f6`).
- The R1b call inside `send_command()` returned its timeout, while the three
  calls after CMD6/CMD7 were already tolerant.
- The host simulator never modeled DAT0, so every suite passed.

## Changes

1. **Polarity (`package/Gta4lEmmc.c`).** `gta4l_emmc_wait_busy_release()` is
   ready only when both inhibits are clear **and** DAT0 is high.
2. **Tolerant CMD7 settle.** The R1b call inside
   `gta4l_emmc_send_command()` falls through on timeout like the other three.
   The caller repeats the wait and then runs its CMD13 TRAN poll, so the
   helper can never again be the only cause of an init failure.
3. **Simulator model.** The core and probe simulators report DAT0 high on an
   idle card and low while the card drives busy. A test-only seam exercises
   the real bounded helper directly.
4. **Tests.** New core scenarios: `busy-release-idle` (passes on the first
   sample), `busy-release-polls` (released after the modeled polls),
   `busy-release-stuck` (full timeout, -14) and `cmd7-dat0-late-release`
   (CMD7 completes, DAT0 stays low just past the helper bound, init still
   succeeds through CMD13). Mutation controls reject inverted polarity and a
   non-tolerant CMD7 call.
5. **Preflight.** New rung `s5z30-owner-read`; the label gate accepts the
   reused `gta4l s5z26:` label and the timer gate runs `--timer-only`.

Unchanged: the 1 GiB seed `9f652bad…`, the 60 s display wait, the
console-base mask, `-no_corpses`, the five text fixups,
`gta4l-deadline=2400`, `gta4l-sample=570`, 16 KiB stacks, GopFramebuffer
`f035c47`, the slot-345 guard, `gta4l s5z29: fst=/frc=`, the
`gta4l s5z26:` timer line, the xnu patch series and every existing field.
The kernel is rebuilt because the eMMC archive is linked into it; the kernel
source and boot arguments do not change.

## Host verification

| Check | Result |
| --- | --- |
| eMMC core | PASS: 225 scenarios, 139 mutation controls |
| eMMC probe | PASS: 196 scenarios, 100 mutation controls, 13 width-bound materializations |
| eMMC block | PASS: 47 scenarios, 35 mutation controls |
| Kernel | `4ac60b24…`, 51,982,336 bytes; audit `storage-abi-4ac60b24a1680e`; label `gta4l s5z26:` |
| Fixed point | PASS; bootstrap audit `storage-abi-19549469f3567e` produced `4ac60b24…`; rebuild under the new audit reproduced it; ABI controls pass |
| Legacy display gate | PASS in the preflight |
| Payload | `37b9a697…`, 83,886,080 bytes; seed `9f652bad…`; the six S5z25 args plus `armcpu-timer-intid=19` |
| BOOT | `c886e2b5…`, 85,688,320 bytes; first 4 KiB `14a87894…` |
| Preflight | 40/40 at rung `s5z30-owner-read` (HEAD `04e6cbb`), including `s5z30-kernel-label`, `s5z30-armcpu-timer` and `s5z30-seed` |

## How S5z30 decides

- **Lock Screen with `ti=19`, a sane `n=` and `cl=` well below 98%:** the
  storm is gone. The boot now reaches eMMC initialization at full CPU speed.
- **eMMC identification passes:** the DAT0 polarity and the tolerant call are
  correct; `fst=`/`frc=` then name any remaining speed-path failure.
- **eMMC stops at CMD7 again:** the report's `fail=`/`present=` fields show
  whether DAT0 was high; the delay is bounded and cannot be the sole cause.
- **eMMC stops in the speed path:** compare `fst=`/`frc=` with S5z28's
  `hs=0`, `rcg=00000000`, `rcmd6=2 rstatus=-7`.

## Device gate

Read-only S5z29 close-out first: full p69 `6fb3358f…`, image `5acaa267…`,
first 4 KiB `7acf4ced…`, after-image `ad7facb2…`, last partition block
`575bebc5…`, RECOVERY `14e11370…`, EFS `51fa824c…`, sec_efs `3a265d58…`,
userdata manifest `3ddf4d4f…`, OS.vroot `5f14cb46…`, SystemOS.vroot
`e3cbe583…`. One BOOT-only write, then the owner starts the single boot; the
agent never reboots the tablet.

## Device write (2026-11-28)

Battery 80% (charging, above the 60% floor). TWRP 3.7.1, userdata unmounted.

- The read-only S5z29 close-out passed before the write: full p69
  `6fb3358f…`, image `5acaa267…`, first 4 KiB `7acf4ced…`, after-image
  `ad7facb2…`, last partition block `575bebc5…`, RECOVERY `14e11370…`, EFS
  `51fa824c…`, sec_efs `3a265d58…`, userdata manifest `3ddf4d4f…`, OS.vroot
  `5f14cb46…` and SystemOS.vroot `e3cbe583…`.
- Preflight passed 40/40 at HEAD `04e6cbb`; the report's BOOT hash
  `c886e2b5…`, payload `37b9a697…` and kernel `4ac60b24…` matched the local
  files.
- Bridge and device staging hashed `c886e2b5…`; 20,920 blocks (85,688,320
  bytes) written to p69 and synced.
- Readback: image `c886e2b5…`, first 4 KiB `14a87894…`, last image block
  `0c78f1b7…`, after-image block `ad7facb2…`, last partition block
  `575bebc5…`, full p69 `500f5d7a…` (the predicted image plus the read-only
  device tail), protected partitions, userdata manifest and both vroots
  unchanged.
- Staging removed. **The owner starts the single boot; the agent does not
  reboot the tablet.**

If it boots, `ti=19 n=` should stay at about 12 interrupts/s and the eMMC
should pass identification; `fst=`/`frc=` then name any remaining speed-path
failure.
