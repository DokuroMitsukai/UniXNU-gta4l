# S5z33: all eight cores on the same kernel

Status: **consumed (one owner boot, 900 s deadline).** All eight cores ran
(`smp=7/1:07777777 f=00000000`) but the Lock Screen was **not** faster: the
first retired frame came at 450 s (7.5 min) against S5z32's 429 s (7.15 min)
on four cores, and `ready=171` moved only from 167. The extra four A73 cores
added nothing measurable, so the boot is not core-starved. S5z33 keeps the
S5z32 kernel `f10c794b…` and changes only the payload argument `cpus=4` →
`cpus=8`, so the four A73 cores (`0x100..0x103`) join the four A53 cores.
S5z32 is consumed: all four A53 cores ran (`smp=3/1:07770000 f=00000000`)
with `ib=536/0`, and the first retired frame moved from 635 s to 429 s
(7.15 min). See `docs/s5z32-build.md`. Do not reboot or reflash
S5z28–S5z33.

**Post-boot audit correction (2026-11-28):** `ib=536/0` is not evidence that
SM6115 drops native SGIs. The probe's `__asm__ volatile ("dsb ishst; msr
icc_sgi1r_el1, %0; isb")` emitted only `dsb ishst`, because the Mach-O ARM64
assembler treats `;` as a comment. The disassembly of `kernel.macho` confirms
it, and the same bug dropped `mrs cntv_ctl_el0` (`tv=3b9aca00`), `mrs
cntvct_el0` (`waitClear` timing), the `msr daifset/daif` in the probe, and
several `isb`/`dsb sy` barriers. `ArmCpu.cpp` also had `isb; mrs
cntvct_el0` in `counter()`. S5z34 fixes every site and re-measures.

## Why this rung

- The S5z32 kernel already has `MAX_CPUS=8`, the 16-bit MPIDR match for both
  clusters, 8 redistributor frames (`stride=0x20000`, 8 × 0x20000 =
  0x100000), and SPI-IPI lines 536..543 (`gt=7904f4`, 672 INTIDs).
- The 4-core boot proved the PSCI/self-IPI/SPI-IPI path, the per-core timer
  and the storage/display stack under SMP.
- The remaining speedup is between SpringBoard start and first frame
  (255 s on 4 cores), which is the parallel part; all eight cores is the
  next conservative step.

## Changes

1. **`board.toml`:** `cpus=4` → `cpus=8`; every other argument is unchanged
   (`sheng-smp=1`, `armcpu-self-ipi=1`, `armcpu-spi-ipi=1`,
   `armcpu-spi-ipi-base=536`, `gta4l-deadline=900`, `armcpu-timer-intid=19`).
2. **Kernel:** unchanged `f10c794b…` / audit `storage-abi-f10c794b9cc0ea`;
   no kernel rebuild and no fixed-point run.
3. **Preflight:** rung `s5z33-owner-read`; the SMP gate runs
   `test-gta4l-s5z32-smp.py --cpus 8` and still checks `MAX_CPUS=8`,
   `0xFFFF`, the lock/clamp and the Group-1 probe.
4. **Payload/BOOT:** payload-only rebuild; same seed, trust cache, display
   and eMMC components.

Unchanged: the eMMC core and block driver, the 1 GiB seed `9f652bad…`, the
60 s display wait, the console-base mask, the five text fixups,
`gta4l-sample=570`, 16 KiB stacks, GopFramebuffer `f035c47`, the slot-345
guard, the `gta4l s5z29:` and `gta4l s5z26:` lines, and every other field.

## Host verification

| Check | Result |
| --- | --- |
| SMP wiring (`--cpus 8`) | PASS: 15 needles + 1 structural control (`cpus=8`, `MAX_CPUS=8`, `0xFFFF` MPIDR, locked/clamped SPI-IPI 536, Group-1 probe) |
| ArmCpu timer wiring | PASS: 22 needles + 2 literals |
| Kernel | `f10c794b…` reused unchanged; audit `storage-abi-f10c794b9cc0ea` |
| Legacy display gate | PASS in the preflight |
| Payload | `15cd260b…`, 83,886,080 bytes; seed `9f652bad…`; `gta4l-deadline=900` plus `cpus=8` (658 / 1,000 bytes) |
| BOOT | `7f7699cd…`, 85,688,320 bytes; first 4 KiB `9a6078a6…` |
| Preflight | 41/41 at rung `s5z33-owner-read` (HEAD `95615df`), including `s5z33-kernel-label`, `s5z33-armcpu-timer`, `s5z33-smp-wiring` and `s5z33-seed` |

## How S5z33 decides

- **`smp=7/1:07777777 f=00000000`, `c1=` nonzero, `n=` higher than 4-core,
  `st=` below 429 s:** all eight cores work; the next lever is the
  single-threaded kernel/SpringBoard phase, not more cores.
- **Big cores stuck at step 4 with `f=` set:** PSCI `CPU_ON` for
  `0x100..0x103` failed or the core never entered `initCPU`; fall back to
  `cpus=4` and inspect the ADT/PSCI/firmware path.
- **`smp=` shows fewer than 7:** the step/fail fields name the exact stage.
- **A panic before the deadline line:** photograph the whole screen.

## Device gate

Read-only S5z32 close-out first: full p69 `a82341db…`, image `7af3a12f…`,
first 4 KiB `4f6921be…`, after-image `ad7facb2…`, last partition block
`575bebc5…`, RECOVERY `14e11370…`, EFS `51fa824c…`, sec_efs `3a265d58…`,
userdata manifest `3ddf4d4f…`, OS.vroot `5f14cb46…`, SystemOS.vroot
`e3cbe583…`. One BOOT-only write, then the owner starts the single boot; the
agent never reboots the tablet.

## Device write (2026-11-28)

Battery 96% (charging, above the 60% floor). TWRP 3.7.1, userdata unmounted.

- The read-only S5z32 close-out passed before the write: full p69
  `a82341db…`, image `7af3a12f…`, first 4 KiB `4f6921be…`, after-image
  `ad7facb2…`, last partition block `575bebc5…`, RECOVERY `14e11370…`, EFS
  `51fa824c…`, sec_efs `3a265d58…`, userdata manifest `3ddf4d4f…`, OS.vroot
  `5f14cb46…` and SystemOS.vroot `e3cbe583…`.
- Preflight passed 41/41 at HEAD `95615df`; the report's BOOT hash
  `7f7699cd…`, payload `15cd260b…` and kernel `f10c794b…` matched the local
  files.
- Bridge and device staging hashed `7f7699cd…`; 20,920 blocks (85,688,320
  bytes) written to p69 and synced.
- Readback: image `7f7699cd…`, first 4 KiB `9a6078a6…`, last image block
  `0c78f1b7…`, after-image block `ad7facb2…`, last partition block
  `575bebc5…`, full p69 `f82f70e0…` (the predicted image plus the read-only
  device tail), protected partitions, userdata manifest and both vroots
  unchanged.
- Staging removed. **The owner starts the single boot; the agent does not
  reboot the tablet.**

At the 900 s deadline check `smp=7/1:07777777 f=00000000`, `c1=` and `st=`.

## Boot result (2026-11-28, 900 s deadline, owner photo)

S5z33 is consumed. The single boot reached the Lock Screen and fired the
900 s deadline at `up=935 ready=171`:

```
gta4l s5z26: dp=95/2590935s:28/0;1@10398s:e0:fa02/4/0/660/fd3;sv=2:
  475:17@211s,475:17@211s;enospc=0;-;tf=5
gta4l s5z26: up=935 ready=171 pid1=launchd pb=1 ram=2714/25279/0
  emmc=422370 vrfy=1358562 np=256 bad=0 sr=1/3/0/0/54 union=1/14809021
  ex=3/624 xh=413 ns=1/2/8/9/o=0/13/0/0/198 s2=Kaleidoscope/359/11
  j=0/0/0/-1/none mem=2689/198673/0 ml=32 pg=82298/84604/2198
  m0=602/2518/78838/0 a=11111 m1=2/1/S w=2/1/S,2/1/S l=none
  dsp=10/0/1/1/1/1/0 1200x2000 s0/1 sw=2476/0/1 p26/0 w13/13/0 f13
  v0/60/0/0/0/1/0 x0/9600000/13 c=12/0 n=8 ...
  oo=4 aks=3/0/0/192/2089/81 f31=172:profiled/18/e00002c7
  w=30/0/9/0 u=188/2088/31 pres=cd1/la1/cs1/loc0/ids0/kbd1
  data=262144/156940/156940 owner-root: trust=1 apple=80 decision=1
  accepted=1 ro=1 drv=online=1 win=2 errors=0 recov=0 offline=0 mount=1
  abn4=ProactiveSha/383/9/15/0;Kaleidoscope/359/11/2/b
  lc=-/- lw=-/- lo=- tramp=0 ln=g/-/- ls=g/g/1709
  bs=c368:3/0,c375:2/0,c75:1/0;r=0;o=0;e=-
  tl=687:-/770:-/852:- sbo=-/- brk=SB:none;LA:none;X:none
gta4l s5z26: fa=- xe=- cf=-
gta4l s5z26: ti=19 n=308649@935s sgi=810860/808515 spi=0/0
  cl=38%/93303 tv=3b9aca00/0ms g=800ff/8200000/0 st=177/449/450
  x=13/13/13 v=0 smp=7/1:07777777 f=00000000 ib=536/0 gt=7904f4
  c1=55680/43995/38400 @kern_exec.c:10392
```

| Metric | S5z31 (1 CPU) | S5z32 (4 CPU) | S5z33 (8 CPU) |
| --- | ---: | ---: | ---: |
| `ready=` | 166 | 167 | 171 |
| First frame (`st[2]`) | 635 s | 429 s | **450 s** |
| SpringBoard → frame | 459 s | 255 s | 279 s |
| `n=` at deadline | 443,723 | 251,551 | 308,649 |
| `sgi=` | 0/0 | 618,509/617,041 | 810,860/808,515 |
| `emmc=` / `vrfy=` | 405,935 / 1,336,437 | 403,896 / 1,318,057 | 422,370 / 1,358,562 |
| Data free | ~646 MiB | ~629 MiB | ~613 MiB |

- **All eight cores ran:** `smp=7/1:07777777`, no `f=` failures. The four
  A73 cores entered `initCPU` and their GIC redistributors initialized.
- **No speedup:** 8 cores is 21 s slower than 4 cores on one sample. The
  kernel phase (`ready`) and the SpringBoard-to-frame phase both stalled,
  so more cores are not the lever. The remaining time is I/O and
  single-threaded work, not parallelism.
- **The `ib=536/0` reading is invalid.** The SGI self-probe never executed
  `msr icc_sgi1r_el1`; see the audit correction above. Native-SGI support
  on SM6115 is therefore still unmeasured, and all `sgi=` traffic went
  through the distributor-MMIO SPI path.
- **Storage, trust and space stay clean:** `emmc=422370`,
  `vrfy=1358562`, `bad=0 errors=0 recov=0 offline=0 enospc=0`, `fa=-`,
  `xe=-`, `brk=none`, `j=0`. Cumulative verified traffic by `up=935 s` was
  1,358,562 × 4 KiB ≈ 5.56 GB.
- **New abnormal exit:** `abn4`/`s2` name `Kaleidoscope/359/11`
  (SIGSEGV, wallpaper/poster process). S5z32 named `com.apple.mo…/277/9`.
  The Lock Screen was unaffected; watch it in later rungs.
- `tv=3b9aca00` is the uninitialized `ctl` value from the dropped
  `mrs cntv_ctl_el0`, now explained and scheduled for the S5z34 fix.
- The Clock shows November 25 8:26; the RTC is not synced. Cosmetic.

## Conclusion

SMP is functionally complete at 8/8 cores and no further core count is
worth an image. S5z34 therefore fixes the dropped-instruction bug, measures
the real per-core clock and the real native-SGI result, and switches the
Lock Screen to swipe-up so the port stops needing a Home button.
