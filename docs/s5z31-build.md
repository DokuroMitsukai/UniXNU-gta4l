# S5z31: low-clock settles and CMD6 attribution

Status: **consumed (one owner boot; live SpringBoard).** The boot reached
SpringBoard, so the S1 high-speed entry and the later storage path work with
the 40 us/1 ms settles and `armcpu-timer-intid=19`. The Apple logo does not
appear on this legacy display path; that is expected. Deadline telemetry is
pending. S5z30 is consumed: identification and the revert passed, but its
speed entry timed out. See `docs/s5z30-build.md`. Do not reboot or reflash
S5z28, S5z29, S5z30 or S5z31.

## Why this rung

The single S5z30 boot proved:

- eMMC identification and the revert path: `rc=0 stop=0 blocks=61071360`,
  `revert=1 rverified=1 rstatus=0 rclk=400000`.
- The timer fix: `ti=19 n=359@29s`, `cl=12%`.
- The remaining stop: `gta4l s5z29: fst=3 frc=-11`. `fst=3` is
  `GTA4L_EMMC_BLOCK_SPEED_STAGE_HS`; `frc=-11` is
  `GTA4L_EMMC_ERR_DATA_TIMEOUT`. `hsrb=0 hsa=0 rcg=00000000` places it before
  the 50 MHz switch, still at 400 kHz, inside `gta4l_emmc_set_hs_timing()`.
  The timeout can only come from one of that function's two CMD8 EXT_CSD
  reads. `hsrb=0` cannot identify which one: a real byte 185 of 0 looks the
  same as an unwritten field.

The leading explanation is the missing 400 kHz interrupt-clear settle:

- Samsung's SM6115 `sdhci.c` adds `udelay(40)` after the status clear when
  `clock <= 400000` (`SDHCI_QUIRK2_SLOW_INT_CLR`, set for vendor version
  0x2B controllers in `sdhci-msm.c`). Whether this controller matches 0x2B
  is not yet checked.
- The baseline CMD8 is followed immediately by the second CMD8 in
  `set_hs_timing()`. The historical TC-only single-block CMD17 timeouts have
  the same shape; the INTID-27 storm stretched every gap and hid the race.
- Secondary: both CMD6 sites use R1 (`RESP_SHORT`), so CC can precede the
  card's DAT0 busy indication. `wait_busy_release()` can sample DAT0 high and
  return immediately, letting CMD13 and the readback CMD8 follow at once.

## Changes

1. **Low-clock settle (`package/Gta4lEmmc.h/.c`).**
   `GTA4L_EMMC_LOW_CLK_SETTLE_US = 40` and a
   `gta4l_emmc_low_clk_settle()` helper. It runs after the successful PIO
   read status clear (`gta4l_emmc_read_data()`), and after CMD2, CMD3 and
   CMD9 in init. The 50 MHz ADMA2 block-read path is untouched.
2. **Post-CMD6 settle.** `GTA4L_EMMC_CMD6_SETTLE_US = 1000`; both
   `gta4l_emmc_set_hs_timing()` and `gta4l_emmc_switch_byte()` wait 1 ms
   after a clean CMD6 R1 and before the DAT0 busy check, then 40 us after
   the TRAN wait before the readback.
3. **Attribution (`package/Gta4lEmmcBlock.cpp`).** The panic line becomes
   `gta4l s5z29: fst=%u frc=%d hss=%x hf=%u/%u/%x/%x/%x/%u`:
   `speedHs.switch_status`, then `host.fail_valid/index/error/normal/
   present/step` captured before `speedRecover()` clears the host tuple. The
   tested P5 report format is unchanged; only the extra panic line grows.
4. **Tests.** A `read-pio-settle` core scenario checks the 40 us gap between
   back-to-back PIO reads; `success` checks the CMD2/CMD3/CMD9 gaps;
   `hs-timing-enter` checks the 1 ms CMD6 gap. Mutation controls remove the
   helper body and the CMD6 delay.
5. **Preflight.** New rung `s5z31-owner-read`; the label gate accepts the
   reused `gta4l s5z26:` label and the timer gate runs `--timer-only`.

Unchanged: the 1 GiB seed `9f652bad…`, the 60 s display wait, the
console-base mask, `-no_corpses`, the five text fixups,
`gta4l-deadline=2400`, `gta4l-sample=570`, 16 KiB stacks, GopFramebuffer
`f035c47`, the slot-345 guard, the DAT0 polarity fix, the tolerant CMD7
settle, the 1 ms RCG settle, `armcpu-timer-intid=19` (no self-IPI), the six
S5z25 arguments, the `gta4l s5z26:` timer line and every existing field. The
kernel is rebuilt because the eMMC archive is linked into it; the kernel
source and boot arguments do not change.

## Host verification

| Check | Result |
| --- | --- |
| eMMC core | PASS: 226 scenarios, 141 mutation controls |
| eMMC probe | PASS: 196 scenarios, 100 mutation controls, 13 width-bound materializations |
| eMMC block | PASS: 47 scenarios, 35 mutation controls |
| Kernel | `d3ca43d5…`, 51,982,336 bytes; audit `storage-abi-d3ca43d5dba824`; label `gta4l s5z26:` |
| Fixed point | PASS; bootstrap audit `storage-abi-4ac60b24a1680e` produced `d3ca43d5…`; rebuild under the new audit reproduced it; ABI controls pass |
| Legacy display gate | PASS in the preflight |
| Payload | `bb7311b1…`, 83,886,080 bytes; seed `9f652bad…`; the six S5z25 args plus `armcpu-timer-intid=19` |
| BOOT | `dafb74ad…`, 85,688,320 bytes; first 4 KiB `4b8780fa…` |
| Preflight | 40/40 at rung `s5z31-owner-read` (HEAD `9e3d81a`), including `s5z31-kernel-label`, `s5z31-armcpu-timer` and `s5z31-seed` |

## How S5z31 decides

- **`fst=0`, the boot continues past S1:** the settles fixed the speed path;
  `st=` gives the first storm-free Lock Screen timeline.
- **`fst=3` again:** `hss=`/`hf=` name which CMD8 failed and the raw
  `error/normal/present` tuple. If it is the post-CMD6 read, make CMD6 R1b
  next.
- **Any other `fst=`:** that stage is the next target; the earlier stages
  are proven.

## Device gate

Read-only S5z30 close-out first: full p69 `500f5d7a…`, image `c886e2b5…`,
first 4 KiB `14a87894…`, after-image `ad7facb2…`, last partition block
`575bebc5…`, RECOVERY `14e11370…`, EFS `51fa824c…`, sec_efs `3a265d58…`,
userdata manifest `3ddf4d4f…`, OS.vroot `5f14cb46…`, SystemOS.vroot
`e3cbe583…`. One BOOT-only write, then the owner starts the single boot; the
agent never reboots the tablet.

## Device write (2026-11-28)

Battery 100% (full, above the 60% floor). TWRP 3.7.1, userdata unmounted.

- The read-only S5z30 close-out passed before the write: full p69
  `500f5d7a…`, image `c886e2b5…`, first 4 KiB `14a87894…`, after-image
  `ad7facb2…`, last partition block `575bebc5…`, RECOVERY `14e11370…`, EFS
  `51fa824c…`, sec_efs `3a265d58…`, userdata manifest `3ddf4d4f…`, OS.vroot
  `5f14cb46…` and SystemOS.vroot `e3cbe583…`.
- Preflight passed 40/40 at HEAD `9e3d81a`; the report's BOOT hash
  `dafb74ad…`, payload `bb7311b1…` and kernel `d3ca43d5…` matched the local
  files.
- Bridge and device staging hashed `dafb74ad…`; 20,920 blocks (85,688,320
  bytes) written to p69 and synced.
- Readback: image `dafb74ad…`, first 4 KiB `4b8780fa…`, last image block
  `0c78f1b7…`, after-image block `ad7facb2…`, last partition block
  `575bebc5…`, full p69 `c3969d6d…` (the predicted image plus the read-only
  device tail), protected partitions, userdata manifest and both vroots
  unchanged.
- Staging removed. **The owner starts the single boot; the agent does not
  reboot the tablet.**

If it boots, watch `fst=`: `fst=0` means the settles fixed the S1 entry; a
repeat `fst=3` now carries `hss=` and `hf=` to separate the pre-CMD6 CMD8
from the readback CMD8.

## Boot result (2026-11-28, owner observation)

S5z31 is consumed. The owner reports a **live SpringBoard**; the normal Apple
logo did not appear. The legacy display path publishes the framebuffer
directly and does not render the boot logo, so its absence is expected.

This boot proves end to end:

- eMMC identification and the S1/S2 speed path passed; the root data is
  readable, because SpringBoard is running from it.
- The 40 us PIO/init settles and the 1 ms post-CMD6 settle are compatible
  with the full boot.
- `armcpu-timer-intid=19` (no self-IPI) works through the whole boot with no
  storm.
- The console-base mask, 60 s display wait, seed and text fixups still work.

Deadline telemetry (`ti=`, `n=`, `cl=`, `sw=`, `st=`, `fst=`, storage fields)
is not captured yet; it prints only on the deadline panic. The image has
used its single boot and must not be reflashed.
