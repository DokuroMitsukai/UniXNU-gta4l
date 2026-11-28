# S5z30: DAT0 polarity and a tolerant R1b wait

Status: **consumed (one owner boot).** eMMC identification passed
(`rc=0 stop=0 blocks=61071360`), so the DAT0 polarity fix and the tolerant R1b
wait work. The S1 high-speed path then stopped at `fst=3 frc=-11`
(`GTA4L_EMMC_ERR_DATA_TIMEOUT` inside `gta4l_emmc_set_hs_timing()`, before the
50 MHz switch). S5z31 adds the low-clock settles and the missing failure
fields. S5z29 is consumed: the timer storm is gone, but the new busy-release
wait required DAT0 low and one call was not tolerant. See
`docs/s5z29-build.md`. Do not reboot or reflash S5z28, S5z29 or S5z30.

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

## Boot result (2026-11-28, owner boot)

S5z30 is consumed. The captured report was:

```
GTA4L-EMMC P5 REPORT: rc=0 stop=0 mode=3 blocks=61071360 bs=512
  bytes=31268536320 wid=0 tim=0 clk=400000
GTA4L-EMMC P5 DRV: online=0 wp=1 reads=0 blocks=0 fails=0 max=0
GTA4L-EMMC P5 XFER: req=0 c17=0 c18=0 c18b=0 cfail=0 stops=0 sfail=0
  last_stop=0
GTA4L-EMMC P5 SPEED: hs=0 hsrb=0 hsa=0 rcg=00000000 hispd=00 wtry=8
  wfall=0 wroll=0 wid=1 verified=0 hb=00 ha=00 cmd6=0 base=0 bytes=0
  ticks1=0 hz=0 dig1=000... t1=0 ticks2=0 dig2=000... bytes2=0
  budget=0 partial=0 pub=0 partdiag=0 req=0 fails=0 cancel=0
  revert=1 rverified=1 rhb=00 rha=00 rcmd6=2 rstatus=0 hsrevert=1
  hsverified=1 rhsb=0 rhs=0 rclk=400000 limit=0 seg=0 cap=0
GTA4L-EMMC P5 SPEEDIO: req=0 blk=0 inh=0 cmd=0 dat=0 stop=0 core=0
  bus=0 io=0 win=0 hz=0
GTA4L-EMMC P5 SNAP: locked=1
GTA4L-EMMC P5 FAIL: valid=0 stage=0 code=0 block=0 error=0
gta4l s5z29: fst=3 frc=-11
gta4l s5z26: ti=19 n=359@29s sgi=0/0 spi=0/0 cl=12%/2955 tv=0/0ms
  g=800ff/8200000/0 st=-1/-1/-1 x=0/0/0 v=0
```

- **Identification passes.** `rc=0 stop=0 blocks=61071360` proves the DAT0
  polarity fix and the tolerant CMD7 settle.
- **The revert verifies:** `revert=1 rverified=1 rcmd6=2 rstatus=0
  hsrevert=1 hsverified=1 rhsb=0 rhs=0 rclk=400000`, unlike S5z28's
  `rverified=0 rstatus=-7`.
- **The timer fix held:** `ti=19 n=359@29s`, `cl=12%`.
- **The remaining stop is the S1 high-speed entry:** `fst=3` is
  `GTA4L_EMMC_BLOCK_SPEED_STAGE_HS`, `frc=-11` is
  `GTA4L_EMMC_ERR_DATA_TIMEOUT`. `hsrb=0 hsa=0 rcg=00000000` places it
  before the 50 MHz switch, still at 400 kHz, inside
  `gta4l_emmc_set_hs_timing()`. The timeout can only come from one of its two
  CMD8 EXT_CSD reads. `hsrb=0` does not identify which one: a real byte 185
  of 0 is indistinguishable from an unwritten field.
- `FAIL valid=0` because the speed path does not copy `host.fail_*` or
  `speedHs.switch_status` into the failure report.

The leading hypothesis is the missing 400 kHz interrupt-clear settle: Samsung's
SM6115 `sdhci.c` adds `udelay(40)` after the status clear when
`clock <= 400000` (`SDHCI_QUIRK2_SLOW_INT_CLR`), and the baseline CMD8 is
followed immediately by the second CMD8 in `set_hs_timing()`. The historical
TC-only single-block CMD17 timeouts have the same shape; the INTID-27 storm
stretched every gap and hid the race. A CMD6 R1 race before the busy wait is
the secondary suspect. `docs/s5z31-build.md` implements the settles and the
missing failure fields.
