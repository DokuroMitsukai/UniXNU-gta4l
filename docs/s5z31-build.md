# S5z31: low-clock settles and CMD6 attribution

Status: **consumed (one owner boot; live Lock Screen + full deadline
telemetry).** The boot reached the live Lock Screen (`Wednesday, November 25`,
`8:51`, battery icon, `"Press Home to Open"`) with the first retired frame at
**635 s** (10.6 min, down from 1,698 s / 28.3 min in S5z27) and ran cleanly to
the 2,400 s deadline (`up=2432`). The timer storm is gone (`ti=19
n=443723@2432s`, ~182 IRQ/s vs ~500,000/s on 27; `cl=43%` vs 98%), and eMMC
ran 405,935 operations / 1,336,437 verified blocks with zero errors and zero
recoveries. Touch is not enabled yet (all three SPI touch nodes are disabled
in `board.toml`). S5z30 is consumed; see `docs/s5z30-build.md`. Do not reboot
or reflash S5z28, S5z29, S5z30 or S5z31.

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

## Boot result (2026-11-28, owner observation + deadline photo)

S5z31 is consumed. The owner observed the live Lock Screen (`Wednesday,
November 25`, `8:51`, battery icon, `"Press Home to Open"`, no Apple logo —
expected on the legacy GOP display path; no touch yet because all three SPI
touch nodes are disabled in `board.toml` and no touch/HID driver is enabled)
and left it running to the intentional 2,400 s deadline.

Captured deadline report:

```
gta4l s5z26: dp=93/228@2432s:34/0;1@527s:e0:fa02/4/0/660/fd3;sv=2:
  475:17@216s,475:17@217s;enospc=0;-;tf=5
gta4l s5z26: up=2432 ready=166 pid1=launchd pb=1 ram=3785/25760/0
  emmc=405935 vrfy=1336437 np=260 bad=0 sr=1/3/0/0/54 union=1/14809021
  ex=3/1229 xh=721 ns=1/2/8/9/o=0/1/0/0/500 s2=com.apple.mo/389/9
  j=0/0/0/-1/none mem=1074/184984/0 ml=39 pg=99721/99372/1093
  m0=602/1405/149149/0 a=11111 m1=6/1/- w=2/1/S,2/1/S l=none
  dsp=10/0/1/1/1/1/0 1200x2000 s0/1 sw=2581/0/1 p90/0 w45/45/0 f32
  v0/60/0/0/0/1/0 x0/9600000/45 c=13/0 n=8 C55:backboar:0:205/60 ...
  C278:PosterBo:0:1/0 ... oo=5 aks=3/0/0/168/1908/44
  f31=45:keybagd/3/e00002c7 w=31/0/10/0 u=164/1893/41
  pres=cd1/la1/cs1/loc0/ids0/kbd1 data=262144/165436/165436
  owner-root: trust=1 apple=80 decision=1 accepted=1 ro=1 drv=online=1
  win=2 errors=0 recov=0 offline=0 mount=1
  abn4=ProactiveSha/426/9/15/0;mount_hfs/439/256/0/0
  lc=-/- lw=-/- lo=- tramp=0 ln=g/-/- ls=g/g/123k
  bs=c75:430/0,c375:322/0,c368:283/0;r=0;o=0;e=2:48
  tl=1059:-/1517:-/1974:- sbo=-/- brk=SB:none;LA:none;X:none
gta4l s5z26: fa=- xe=- cf=-
gta4l s5z26: ti=19 n=443723@2432s sgi=0/0 spi=0/0 cl=43%/243119
  tv=a/0ms g=800ff/8200000/0 st=173/633/635 x=45/45/45 v=0
  @kern_exec.c:10367
```

Comparison with S5z27 (INTID-27 storm, 1 CPU):

| Metric | S5z27 (`ti=27`, 1 CPU) | S5z31 (`ti=19`, 1 CPU) |
| --- | --- | --- |
| Timer interrupts | `1,217,982,976` (~500,000/s) | **`443,723`** (~182/s, **2,745× fewer**) |
| Cumulative CPU busy (`cl=`) | `98%` | **`43%`** (`243119`) |
| GIC state (`g=`) | `80000ff/8200000/0` (bit 27 stuck) | **`800ff/8200000/0`** (bit 19 clean) |
| `IOCoreSurfaceRoot` wait (`sw=`) | `5,880 ms` | **`2,581 ms`** (2.3× faster) |
| Kernel `ready=` | `~268 s` | **`166 s`** |
| First SpringBoard (`st[0]`) | `288 s` | **`173 s`** (2.9 min) |
| First accepted swap (`st[1]`) | `1,690 s` (28.2 min) | **`633 s`** (10.5 min, **2.7× faster**) |
| First retired frame (`st[2]`) | `1,698 s` (28.3 min) | **`635 s`** (10.6 min, **2.7× faster**) |
| Swaps / retired (`x=`, `w`) | `33/33/33`, `w33/33/0`, `cf=-` | **`45/45/45`**, **`w45/45/0`**, `p90/0`, `cf=-` |
| eMMC & verified root | clean (`errors=0 recov=0 bad=0`) | **`emmc=405935`**, **`vrfy=1336437`**, `errors=0 recov=0 offline=0 bad=0` |
| Data free / daemons | `~762 MiB`, `enospc=0`, `fa=- xe=- j=0` | **`~646 MiB`** (`165436`), `enospc=0`, `dp=34/0`, `tf=5`, `fa=- xe=- brk=none j=0` |

This proves end to end:

- **The INTID-27 timer storm is completely eliminated**, cutting single-CPU
  time to the first retired Lock Screen frame from 28.3 min to 10.6 min.
- **The S5z30/S5z31 eMMC settles work cleanly under full-speed CPU
  execution:** 405,935 eMMC operations and 1,336,437 verified blocks with
  zero errors, zero recoveries and zero offline events.
- **Display, storage, trust, space and text fixups all hold** with 45/45
  clean swaps and zero daemon faults or jetsams.

S5z31 has used its single boot and must not be reflashed. The next work is
SMP (`cpus=4` / `cpus=8` + ArmCpu SMP bring-up) to reduce the 10.6 min
single-CPU boot time further, and input (SPI touch controller + Home button
unlock).
