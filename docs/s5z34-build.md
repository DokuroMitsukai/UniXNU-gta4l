# S5z34: repair the dropped instructions, measure the clock, unlock by swipe

Status: **consumed (one owner boot, 900 s deadline).** The
repaired instructions produced real values: the timer control register reads
`tv=1/0ms` instead of the uninitialized `3b9aca00`, and the SGI probe now
reports `ib=536/1`, so SM6115 native SGIs do arrive. The new clock line reads
`mhz=1305/1305/1305/1305/300/300/300/300`: the four A73 cores sat at their
lowest table step. Everything else stayed stable (`st=180/452/453`,
`emmc=431797 vrfy=1374178 errors=0`, no jetsam). S5z34 fixes the inline-assembly
templates that the Mach-O ARM64 assembler silently truncated, measures the
effective per-core clock, and moves the Lock Screen from "Press Home to
Open" to the swipe-up gesture. S5z33 is consumed (all eight cores ran but
the Lock Screen was not faster; see `docs/s5z33-build.md`). Do not reboot or
reflash S5z28–S5z33.

## Why this rung

The S5z33 post-boot audit found that `;` starts a comment in the Mach-O
ARM64 integrated assembler, so `__asm__ volatile ("a; b; c")` emits only
`a`. The linked `kernel.macho` confirms the damage:

- `probeBootSgi1()` and `signalCPU()` emitted `dsb ishst` but never
  `msr icc_sgi1r_el1`, so **`ib=536/0` says nothing about SM6115 native
  SGIs**; every IPI went through distributor MMIO instead.
- `gta4l_s5z26_probe_line()` emitted `isb` but never
  `mrs %0, cntv_ctl_el0`; `ctl` was uninitialized, which is exactly the
  implausible `tv=3b9aca00` seen in S5z32 and S5z33.
- `counter()` emitted `isb` but never `mrs cntvct_el0`, so `waitClear()`
  compared an uninitialized register.
- `probeBootSgi1()` emitted `mrs daif` but never `msr daifset`/`msr daif`,
  so the probe never masked or restored interrupts.
- Several `isb`, `dsb sy` and `ICC_EOIR1_EL1` barriers were dropped.

S5z33 also showed that more cores do not shorten the boot: 8 cores produced
the first retired frame at 450 s against 429 s on 4 cores and 635 s on 1
core. `ready=` (the single-threaded shared-cache mapping) did not move at
all. The next questions are therefore the effective clock, the real SGI
result and the userland unlock, not another core count.

## Changes

1. **`../UniXNU/drivers/ArmCpu/ArmCpu.cpp` (local component edit):**
   every `__asm__` template uses `\n\t` instead of `;`. The listed
   instructions are now emitted and verified in `ArmCpu.o`.
2. **Per-core clock probe.** New `measureCoreClock()` reads
   `PMCR_EL0`/`PMCCNTR_EL0` against `CNTVCT_EL0` for about 1 ms at
   `initCPU` on each core and stores the effective MHz in
   `armcpu_core_mhz[8]`. It is opt-in (`armcpu-clock-probe=1`) and records
   0 when the cycle counter cannot be enabled, so the change is one boot
   argument away without a kernel rebuild.
3. **Atomic counters.** `armcpu_timer_interrupts`, `armcpu_ipi_interrupts`,
   `armcpu_ipi_sent`, `armcpu_spi_unhandled` and `armcpu_smp_running` use
   `__atomic_fetch_add`, so the eight cores cannot lose increments.
4. **`patches/xnu/gta4l-s5z26-diagnostics.patch`:** the timer-control read
   becomes two instructions (`isb`, then `mrs`).
5. **`patches/xnu/gta4l-s5z34-clock-probe.patch`:** the probe function
   prints a second line, `gta4l s5z34: c=<timer1..7> mhz=<cpu0..7>`, and
   the timer buffer grows to 640 bytes.
6. **`board.toml`:**
   - `armcpu-clock-probe=1`.
   - `[adt.buttons]`: `compatible`/`device_type` `buttons`,
     `button-names = ["hold", "voldown", "volup"]` (no `menu`),
     `home-button-type = 2`. SpringBoard's `BSPlatform homeButtonType`
     then reports a device without a Home button and the Lock Screen uses
     the swipe-up gesture. The ephemeral Data seed has no MobileGestalt
     cache, so the new value is read on the first boot.
7. **Gates.** New `scripts/test-gta4l-s5z34.py` rejects any `__asm__`
   template containing a semicolon, pins the SGI send/counter/timer-ctl
   instructions, the PMU probe and the clock line, and requires the ADT
   buttons node with `home-button-type = 2` and no `menu`. Preflight rung
   `s5z34-owner-read` adds the `s5z34-instructions` gate.

Unchanged: the eMMC core and block driver (all S5z30/S5z31 settles kept),
the 1 GiB seed `9f652bad…`, the 60 s display wait, the console-base mask,
the five text fixups, `gta4l-sample=570`, 16 KiB stacks, GopFramebuffer
`f035c47`, the slot-345 guard, the `gta4l s5z26:` line and every existing
field.

## Host verification

| Check | Result |
| --- | --- |
| Inline templates | PASS: no `__asm__` template in `ArmCpu.cpp` contains a semicolon; `ArmCpu.o` emits `msr ICC_SGI1R_EL1`, `mrs CNTVCT_EL0`, `msr ICC_EOIR1_EL1`, `mrs PMCR_EL0`, `msr PMCNTENSET/CLR_EL0` and `mrs PMCCNTR_EL0` |
| S5z34 gate | PASS: 22 needles + 3 structural controls (`test-gta4l-s5z34.py`) |
| SMP wiring (`--cpus 8`) | PASS: 15 needles + 1 structural control |
| ArmCpu timer wiring | PASS: 22 needles + 2 literals |
| Kernel | `62faa67d…`, 51,998,720 bytes; labels `gta4l s5z26:` and `gta4l s5z34:`; audit `out/gta4l/storage-abi-62faa67d025614` |
| Fixed point | PASS; the S5z33 audit `storage-abi-f10c794b9cc0ea` built `62faa67d…`; the rebuild under the new audit reproduced it; ABI controls pass |
| ADT | `/buttons` node with `compatible`/`device_type` `buttons`, `button-names` hold/voldown/volup and `home-button-type` 2, read back from `kernel.macho.adt` in the payload FAT |
| Payload | `d9529d20…`, 83,886,080 bytes; seed `9f652bad…`; `armcpu-clock-probe=1` added |
| BOOT | `dbf5b5b0…`, 85,688,320 bytes; first 4 KiB `1a7083be…` |
| Preflight | 42/42 at rung `s5z34-owner-read` (HEAD `4b51b85`), including `s5z34-instructions`, `s5z34-kernel-label`, `s5z34-armcpu-timer`, `s5z34-smp-wiring` and `s5z34-seed` |

## Device write (2026-11-28)

Battery 100% (full). TWRP 3.7.1, userdata unmounted.

- The read-only S5z33 close-out passed before the write: full p69
  `f82f70e0…`, image `7f7699cd…`, first 4 KiB `9a6078a6…`, after-image
  `ad7facb2…`, last partition block `575bebc5…`, RECOVERY `14e11370…`, EFS
  `51fa824c…`, sec_efs `3a265d58…`, userdata manifest `3ddf4d4f…`, OS.vroot
  `5f14cb46…` and SystemOS.vroot `e3cbe583…`.
- Preflight passed 42/42 at HEAD `4b51b85`; the report's BOOT hash
  `dbf5b5b0…`, payload `d9529d20…` and kernel `62faa67d…` matched the local
  files.
- Bridge and device staging hashed `dbf5b5b0…`; 20,920 blocks (85,688,320
  bytes) written to p69 and synced.
- Readback: image `dbf5b5b0…`, first 4 KiB `1a7083be…`, last image block
  `0c78f1b7…`, after-image block `ad7facb2…`, last partition block
  `575bebc5…`, full p69 `5f4b2e75…` (the predicted image plus the read-only
  device tail), protected partitions, userdata manifest and both vroots
  unchanged.
- Staging removed. **The owner starts the single boot; the agent does not
  reboot the tablet.**

## Boot result (2026-11-28, owner photo)

S5z34 is consumed. The repaired instructions changed three readings:

```
gta4l s5z26: up=938 ready=173 pid1=launchd pb=1 ram=3264/26311/0
  emmc=431797 vrfy=1374178 np=256 bad=0 sr=1/3/0/0/54 union=1/14809021
  ex=3/630 xh=416 ns=1/2/8/9/o=0/14/0/0/200 s2=Kaleidoscope/385/11
  j=0/0/0/-1/none mem=1840/217737/0 ml=28 pg=75632/71714/4147
  m0=608/1556/216740/0 a=11111 ... data=262144/137512/137512
  owner-root: trust=1 apple=80 decision=1 accepted=1 ro=1 drv=online=1
  win=2 errors=0 recov=0 offline=0 mount=1
  abn4=Kaleidoscope/385/11/2/b;com.apple.mo/295/9/2/9
gta4l s5z26: fa=- xe=- cf=-
gta4l s5z26: ti=19 n=318387@938s sgi=814211/812787 spi=0/0 cl=25%/93562
  tv=1/0ms g=800ff/8200000/0 st=180/452/453 x=14/14/14 v=0
  smp=7/1:07777777 f=00000000 ib=536/1 gt=7904f4
  c1=72582/54418/36574 gta4l s5z34:
  c=72582/54418/36574/25234/23366/22155/22243
  mhz=1305/1305/1305/1305/300/300/300/300
```

| Field | S5z33 | S5z34 | Meaning |
| --- | --- | --- | --- |
| `tv=` | `3b9aca00` | **`1/0ms`** | The timer control register is now actually read; the timer is enabled and not masked. |
| `ib=` | `536/0` | **`536/1`** | The SGI self-probe really signals the boot CPU: native `ICC_SGI1R_EL1` works on SM6115. |
| `mhz=` | — | **1305 ×4 / 300 ×4** | The A53 cluster was at 1305 MHz of 1804.8; the A73 cluster sat at the lowest step, 300 MHz of 2016. |
| `st=` | 177/449/450 | 180/452/453 | Stable; the boot did not get faster or slower. |
| `emmc=`/`vrfy=` | 422370/1358562 | 431797/1374178 | Storage and verification stay clean. |

- The first-frame timeline is unchanged, consistent with the clock diagnosis:
  a boot phase that runs on the A73s cannot use them while they idle at
  300 MHz.
- `abn4` repeats the Kaleidoscope SIGSEGV and adds `com.apple.mo…`; neither
  stopped the Lock Screen.
- Cosmetic: the second line starts immediately after `c1=…` with no
  separator; S5z35 fixes the spacing.
- The deadline text covers the Lock Screen bottom, so this photo cannot
  confirm the swipe-up hint. The ADT node itself is verified in the image.

## How S5z34 decides

- **`mhz=` near 1805 (A53) and 2016 (A73):** the boot environment already
  runs both clusters at the Linux maximum, so frequency is not the boot
  bottleneck and the next lever is the eMMC/verification path.
- **`mhz=` well below those numbers:** firmware left the clusters low;
  programming `qcom,cpufreq-hw` becomes the next rung.
- **`mhz=0` on some core:** that core's PMU counter was locked; the other
  values still stand.
- **`ib=536/1`:** native `ICC_SGI1R_EL1` works on SM6115; the SPI-IPI
  workaround can be dropped on the next payload.
- **`ib=536/0` with the fixed instruction:** the SM6115 really does drop
  native SGIs, matching TB128FU, and SPI-IPI stays.
- **Lock Screen shows "Swipe up to open":** the ADT buttons node works;
  the next rung is touch, then unlock.
- **A panic before the deadline:** photograph the whole screen; the fix is
  either `armcpu-clock-probe=0` (payload-only) or a patch revert.

## Device gate

Read-only S5z33 close-out first: full p69 `f82f70e0…`, image `7f7699cd…`,
first 4 KiB `9a6078a6…`, after-image `ad7facb2…`, last partition block
`575bebc5…`, RECOVERY `14e11370…`, EFS `51fa824c…`, sec_efs `3a265d58…`,
userdata manifest `3ddf4d4f…`, OS.vroot `5f14cb46…`, SystemOS.vroot
`e3cbe583…`. One BOOT-only write, then the owner starts the single boot;
the agent never reboots the tablet.
