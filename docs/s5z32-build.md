# S5z32: staged 4-core SMP with Bengal SPI-IPI (MAX_CPUS=8 ready)

Status: **consumed (one owner boot, 900 s deadline).** All four cores came up
(`smp=3/1:07770000 f=00000000`), native SGIs are dropped (`ib=536/0`, so the
SPI-IPI path was required), and the Lock Screen retired its first frame at
429 s (7.15 min) instead of S5z31's 635 s (10.6 min). S5z33 keeps the same
kernel and flips `cpus=4` to `cpus=8`. S5z32 was built for staged 4-core SMP
on the boot A53 cluster while preparing XNU (`MAX_CPUS=8`, 16-bit MPIDR match
in `start.s`). At the owner's request the deadline was reduced from 2,400 to
**900 s**; the first S5z32 image (2,400 s, BOOT `e3dbe394…`) was written but
never booted and is superseded. S5z31 is consumed (live Lock Screen at 635 s /
10.6 min on 1 CPU, timer storm eliminated, 405,935 eMMC reads with zero
errors; see `docs/s5z31-build.md`). Do not reboot or reflash S5z28–S5z31.

## Why this rung

S5z31 proved the two prerequisites for SMP on hardware:

- **No timer storm:** `ti=19 n=443723@2432s` (~182 IRQ/s vs ~500,000/s on 27),
  `cl=43%` (was 98%), `g=800ff/8200000/0`.
- **Clean eMMC under full-speed CPU:** `emmc=405935`, `vrfy=1336437`,
  `errors=0 recov=0 offline=0 bad=0`.
- **Single-CPU baseline:** `ready=166`, `sw=2581/0/1`, `st=173/633/635`
  (first retired frame at 10.6 min on 1 CPU, down from 28.3 min in S5z27).

`sm6115.dtsi` already exports all 8 CPUs (`0..3`, `0x100..0x103`), `/psci`
(`smc`), and all 8 GICv3 redistributors (`stride=0x20000`). `bengal.dtsi`
uses SPIs through 429 (max INTID 461), matching TB128FU (SM6225, 544 INTIDs,
`armcpu-spi-ipi-base=536`).

## Changes

1. **ArmCpu (`../UniXNU/drivers/ArmCpu/ArmCpu.cpp`, local uncommitted
   modification because that component repository has no author identity):**
   - Replace the hardcoded `kIpiSpiBase = 1008` with boot-arg
     `armcpu-spi-ipi-base` (default `1008`, range `32..1012`).
   - Clamp `armcpu_spi_ipi_base` against `GICD_TYPER.ITLinesNumber` on the
     boot CPU before configuring any core, so it can never write past the
     implemented SPI range.
   - Protect `spiIpiConfigure()` with an atomic spinlock (`gSpiIpiLock`) so
     concurrent secondary cores cannot race on shared `GICD_IGROUPR` /
     `GICD_ICFGR` read-modify-writes.
   - Run a Non-Secure Group-1-only boot-CPU SGI 0 self-probe
     (`probeBootSgi1()`, no Group-0 / EL3 register access) and export
     `armcpu_sgi_probe_g1` so the deadline report records whether native
     `ICC_SGI1R_EL1` SGIs arrive on SM6115.
2. **XNU SMP secondary patch (`patches/xnu/gta4l-s5z32-smp-secondary.patch`):**
   - Raise `MAX_CPUS` from `4` to `8` for `ARM64_BOARD_CONFIG_BCM2837`.
   - Mask `MPIDR_EL1` with `0xFFFF` in `osfmk/arm64/start.s` so both cluster 0
     (`0x0..0x3`) and cluster 1 (`0x100..0x103`) match their `cpu_data`
     entries on the same kernel.
3. **SMP diagnostics (`patches/xnu/gta4l-s5z32-smp-diagnostics.patch`):**
   - Extend `gta4l_s5z26_probe_line()` with
     `smp=<running>/<conduit>:<step0..7> f=<fail0..7> ib=<base>/<g1> gt=<GICD_TYPER> c1=<t1>/<t2>/<t3>`.
4. **Boot arguments (`board.toml`):**
   - Keep all S5z31 arguments (`armcpu-timer-intid=19`, the six S5z25 args,
     `-no_corpses`, `gta4l-deadline=2400`, `gta4l-sample=570`, etc.) and add
     `sheng-smp=1`, `cpus=4`, `armcpu-self-ipi=1`, `armcpu-spi-ipi=1`,
     `armcpu-spi-ipi-base=536`.
5. **Wiring gate & preflight:**
   - New `scripts/test-gta4l-s5z32-smp.py` (15 needles + 1 structural control).
   - New preflight rung `s5z32-owner-read` (41 gates: `s5z32-armcpu-timer` in
     full `both` mode plus `s5z32-smp-wiring`).

Unchanged: the eMMC core and block driver (all S5z30/S5z31 settles kept),
the 1 GiB seed `9f652bad…`, the 60 s display wait, the console-base mask, the
five text fixups, 16 KiB stacks, GopFramebuffer `f035c47`, the slot-345 guard
and every existing field.

## Host verification

| Check | Result |
| --- | --- |
| S5z32 SMP wiring | PASS: 15 needles + 1 structural control rejected (`cpus=4`, `MAX_CPUS=8`, `0xFFFF` MPIDR, locked/clamped SPI-IPI 536, Group-1 boot SGI probe) |
| ArmCpu timer wiring | PASS: 22 needles + 2 literals rejected (default 27, 16..31 selection, `armcpu-timer-intid=19` + `armcpu-self-ipi=1`) |
| Kernel | `f10c794b…`, 51,998,720 bytes; audit `storage-abi-f10c794b9cc0ea`; label `gta4l s5z26:` |
| Fixed point | PASS; bootstrap audit `storage-abi-d3ca43d5dba824` produced `f10c794b…`; rebuild under the new audit reproduced it; ABI controls pass |
| Legacy display gate | PASS in the preflight |
| Payload | `02faded6…`, 83,886,080 bytes; seed `9f652bad…`; S5z31 args with `gta4l-deadline=900` plus `sheng-smp=1 cpus=4 armcpu-self-ipi=1 armcpu-spi-ipi=1 armcpu-spi-ipi-base=536` (658 / 1,000 bytes) |
| BOOT | `7af3a12f…`, 85,688,320 bytes; first 4 KiB `4f6921be…` |
| Preflight | 41/41 at rung `s5z32-owner-read` (HEAD `0bbeadd`), including `s5z32-kernel-label`, `s5z32-armcpu-timer`, `s5z32-smp-wiring` and `s5z32-seed` |

## How S5z32 decides

- **Live Lock Screen with `smp=3/1:07770000 f=00000000`, `c1=` all nonzero,
  `sgi=` nonzero/matched, and `st=` well below 635 s:** 4-core SMP + SPI-IPI
  works cleanly; next rung S5z33 flips `cpus=4` to `cpus=8` (payload-only on
  this same kernel).
- **`ib=536/1`:** native SGIs also work on SM6115 (SPI-IPI is optional).
- **`ib=536/0`:** native SGIs are dropped on SM6115 just like TB128FU
  (SPI-IPI is required).
- **Secondary stalls (`smp=` < 3, `f=` nonzero):** `smp=` steps (1..7) and
  `f=` (1..5) name the exact bring-up stage.

## Device gate

Read-only S5z31 close-out first: full p69 `c3969d6d…`, image `dafb74ad…`,
first 4 KiB `4b8780fa…`, after-image `ad7facb2…`, last partition block
`575bebc5…`, RECOVERY `14e11370…`, EFS `51fa824c…`, sec_efs `3a265d58…`,
userdata manifest `3ddf4d4f…`, OS.vroot `5f14cb46…`, SystemOS.vroot
`e3cbe583…`. One BOOT-only write, then the owner starts the single boot; the
agent never reboots the tablet.

## Device write (2026-11-28)

Battery 98% (charging, above the 60% floor). TWRP 3.7.1, userdata unmounted.

- The read-only S5z31 close-out passed before the write: full p69
  `c3969d6d…`, image `dafb74ad…`, first 4 KiB `4b8780fa…`, after-image
  `ad7facb2…`, last partition block `575bebc5…`, RECOVERY `14e11370…`, EFS
  `51fa824c…`, sec_efs `3a265d58…`, userdata manifest `3ddf4d4f…`, OS.vroot
  `5f14cb46…` and SystemOS.vroot `e3cbe583…`.
- Preflight passed 41/41 at HEAD `0bbeadd`; the report's BOOT hash
  `7af3a12f…`, payload `02faded6…` and kernel `f10c794b…` matched the local
  files. The payload command line carries `gta4l-deadline=900`.
- The unbooted 2,400 s image was verified read-only first (full p69
  `3a5ca438…`, image `e3dbe394…`, first 4 KiB `a12165a7…`) and then replaced.
- Bridge and device staging hashed `7af3a12f…`; 20,920 blocks (85,688,320
  bytes) written to p69 and synced.
- Readback: image `7af3a12f…`, first 4 KiB `4f6921be…`, last image block
  `0c78f1b7…`, after-image block `ad7facb2…`, last partition block
  `575bebc5…`, full p69 `a82341db…` (the predicted image plus the read-only
  device tail), protected partitions, userdata manifest and both vroots
  unchanged.
- Staging removed. **The owner starts the single boot; the agent does not
  reboot the tablet.**

Watch how fast the Lock Screen appears compared to S5z31's 10.6 min, and on
the 900 s deadline panic check `smp=3/1:07770000 f=00000000 ib=536/<g1>
gt=<typer> c1=<t1>/<t2>/<t3>` and `st=`.

## Boot result (2026-11-28, 900 s deadline, owner photo)

S5z32 is consumed. The single boot reached the Lock Screen and fired the
900 s deadline at `up=932 ready=167`:

```
gta4l s5z26: dp=95/2508932s:27/0;1@385s:e0:fa02/4/0/680/fd3;sv=2:
  475:17@207s,475:17@207s;enospc=0;-;tf=5
gta4l s5z26: up=932 ready=167 pid1=launchd pb=1 ram=2462/23096/0
  emmc=403896 vrfy=1318057 np=257 bad=0 sr=1/3/0/0/54 union=1/14809021
  ex=3/712 xh=464 ns=1/2/8/9/o=0/1/0/0/247 s2=com.apple.mo/277/9
  j=0/0/0/-1/none mem=1979/190116/0 ml=35 pg=92989/92216/1207
  m0=602/2518/188576/0 a=11111 m1=2/1/S w=2/1/S,2/1/S l=none
  dsp=10/0/1/1/1/1/0 1200x2000 s0/1 sw=2469/0/1 p32/0 w16/16/0 f16
  v0/60/0/0/0/1/0 x0/9600000/16 c=13/0 n=8
  C55:backboar:0:84/31 F57/2c7 L6/2d5 ...
  oo=5 aks=3/0/0/190/1919/32 f31=162:profiled/18/e00002c7
  w=30/0/9/0 u=186/1909/32 pres=cd1/la1/cs1/loc0/ids0/kbd1
  data=262144/161137/161137 owner-root: trust=1 apple=80 decision=1
  accepted=1 ro=1 drv=online=1 win=2 errors=0 recov=0 offline=0 mount=1
  abn4=com.apple.mo/277/9/2/9;maild/177/9/17/0
  lc=-/- lw=-/- lo=- tramp=0 ln=g/-/- ls=g/g/7537
  bs=c375:177/0,c368:142/0,c75:129/0;r=0;o=0;e=45:34
  tl=684:-/767:-/849:- sbo=-/- brk=SB:none;LA:none;X:none
gta4l s5z26: fa=- xe=- cf=-
gta4l s5z26: ti=19 n=251551@932s sgi=618509/617041 spi=0/0
  cl=26%/93069 tv=3b9aca00/0ms g=800ff/8200000/0 st=174/427/429
  x=16/16/16 v=0 smp=3/1:07770000 f=00000000 ib=536/0 gt=7904f4
  c1=65614/57910/44641 @kern_exec.c:10392
```

- **All four cores ran:** `smp=3/1:07770000`, no `f=` failures, and the
  per-core timer counts `c1=65614/57910/44641` are nonzero (cpu0 held the
  remaining ~83,400 of `n=251551`).
- **SGI delivery:** `sgi=618509/617041` — inter-core signals work; the
  built-in SGI self-probe `ib=536/0` found none, so SM6115 behaves like
  TB128FU and needs the software-pended SPI IPIs.
- **GIC capacity:** `gt=7904f4` → `ITLinesNumber=0x14`, 672 INTIDs, so
  `536..543` are in range.
- **Boot time:** `st=174/427/429` versus S5z31's `173/633/635`. The first
  retired frame moved from 635 s to **429 s** (7.15 min, **1.48× faster**);
  the gain is between SpringBoard start and first frame (459 s → 255 s).
  `ready=167` and `sw=2469/0/1` are unchanged, so kernel and display phases
  did not speed up.
- **Storage, trust, space and daemons stay clean:** `emmc=403896`,
  `vrfy=1318057`, `bad=0 errors=0 recov=0 offline=0`, `enospc=0`, `fa=-`,
  `xe=-`, `brk=none`, `j=0`, `data~629 MiB free`.
- `cl=26%` is the deadline caller's core, not the whole system; it is not
  comparable with S5z31's 43%.
- `tv=3b9aca00` is exactly 1,000,000,000 and is not a plausible CNTV_CTL
  value; treat it as a diagnostic formatting/read bug, not a timer fault
  (the timer line and `n=` are healthy). It will be revisited in a later
  kernel rebuild.

S5z33 keeps this kernel and changes only `cpus=4` → `cpus=8`.
