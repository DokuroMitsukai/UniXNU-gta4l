# S5z26: measure the boot and test the SM6115 timer PPI

Status: **consumed (three boots, 2026-11-28).** Every boot stopped
instantly at the same eMMC init timeout; none reached the S5z26 line. See
[Boot result](#boot-result-2026-11-28). Do not reboot or reflash S5z26.
S5z25 is consumed (live SpringBoard; see `docs/s5z25-build.md`).

## Why this rung

S5z25 produced a live, updating SpringBoard, but the boot took about
**35 minutes** on one Cortex-A53. Every later subsystem costs that per
attempt, so boot time is now the main limit. The evidence does not yet show
whether the CPU is saturated or where the time goes:

- eMMC already runs the qualified 8-bit fast mode with DMA
  (`package/Gta4lEmmcBlock.cpp:3018,3119`; S2 measured ~25.8 MB/s).
- The initial ~269 s (`~4.5 min`) before `ready` is the 3.1 GiB dyld
  shared-cache pre-read plus software SHA-256 verification
  (`docs/emmc-driver.md:10795,11045`), not later I/O.
- `lc=12–16%` in earlier rungs measured `lsd` only, not total CPU.
- `sm6115.dtsi` lists the timer PPIs as `<1 1>, <1 2>, <1 3>, <1 0>`, so the
  EL1 virtual timer is PPI 3 = **INTID 19**. ArmCpu's shared default is 27.
  On the sister SM6225, INTID 27 was another asserted source that caused an
  interrupt storm until TB128FU switched to 19
  (`docs/tb128fu-comparison.md:88-105`).

## Changes

1. **ArmCpu timer selection (`../UniXNU/drivers/ArmCpu/ArmCpu.cpp`).**
   New `armcpu-timer-intid=<16..31>` boot argument, default **27**. The
   GICv2 priority/config/enable, the GICv3 redistributor `ISENABLER0` mask and
   the dispatch use the selected PPI. A live `armcpu_gic_sample()` exports
   the boot CPU's `ISENABLER0`/`ISPENDR0`/`ISACTIVER0` for the panic line.
2. **Boot arguments (`board.toml`).** Add `armcpu-timer-intid=19` and
   `armcpu-self-ipi=1`. Self-IPI sends one non-blocking SGI 0 from
   `initCPU()` on the boot CPU; it does not run the `ICC_HPPIR` probe. SMP
   stays off (`sheng-smp` is not set).
3. **S5z26 panic line (`patches/xnu/gta4l-s5z26-diagnostics.patch`).**
   A fourth deadline line and a third guard line:
   `gta4l s5z26: ti=<ppi> n=<irq>@<up>s sgi=<sent>/<taken> spi=<n>/<id>
   cl=<busy%>/<ticks> tv=<cntv_ctl>/<overdue-ms> g=<enable>/<pending>/<active>
   st=<sb>/<swap>/<retire> x=<accepted>/<calls>/<retires> v=<vsync>`.
   - `ti`/`n`: selected timer INTID and delivered timer interrupts.
   - `sgi`: SGIs sent by the kernel and taken (SGI 0).
   - `spi`: unhandled SPIs and the last INTID (SPI-IPI evidence).
   - `cl`: cumulative busy percent and total ticks
     (`processor_cpu_load_info`).
   - `tv`: `CNTV_CTL_EL0` and the overdue time when the timer is asserted.
   - `g`: live boot-CPU GIC enable/pending/active masks.
   - `st`: first SpringBoard activation, first accepted swap, first retired
     frame (seconds; `-1` when absent).
   - `x`/`v`: accepted swaps, transfer calls, retirements and vsync frames.
4. **Probe timestamps (`package/Gta4lLegacyDisplayProbe.cpp`).** Record
   `native_legacy_first_swap_us` on the first accepted swap and
   `native_legacy_first_retire_us` on the first successful copy. The guard
   prints the new line through the weak kernel helper.
5. **Label (`patches/xnu/gta4l-s5z26-label.patch`).** `gta4l s5z26:`; every
   existing field is unchanged.
6. **Gates.** New `scripts/test-gta4l-s5z26.py` pins the default 27, the
   16..31 range, the GICv2/v3 use, the dispatch, the probe timestamps, the
   kernel line and the board arguments, and rejects 22 needle removals plus
   two literal controls. Preflight gains the `s5z26-owner-read` rung,
   `s5z26-kernel-label`, `s5z26-armcpu-timer` and `s5z26-seed`.

Unchanged: the S5z25 console-base mask, the 1 GiB seed `9f652bad…`, the 60 s
`IOCoreSurfaceRoot` wait, `-no_corpses`, the five signed-text fixups,
`gta4l-deadline=2400`, `gta4l-sample=570`, 16 KiB stacks, GopFramebuffer
`f035c47`, the slot-345 guard and every existing field. SMP is not enabled.

## Host verification

| Check | Result |
| --- | --- |
| ArmCpu | `armcpu-timer-intid` (default 27, 16..31), GICv2/v3 and dispatch use it, `armcpu_gic_sample()`; the component change is uncommitted locally because the ArmCpu repository has no author identity (none was set); `ArmCpu.cpp` sha256 `808beca7…` |
| Kernel | `96457aee…`, 51,982,336 bytes; label `gta4l s5z26:`; the new line and timer strings are present |
| Storage-ABI audit | `out/gta4l/storage-abi-96457aeedc0617`: PASS |
| Fixed point | PASS; the rebuild under that audit returns `96457aee…` |
| Legacy display gate | PASS; the labeled display family, `cf=` capture, 60 s wait and key-store archive are unchanged |
| Payload | `6159d828…`, 83,886,080 bytes; seed `9f652bad…`; the two new args are present |
| BOOT | `8c7c4ca3…`, 85,688,320 bytes; first 4 KiB `d4a92cb5…` |
| Preflight | 40/40 at rung `s5z26-owner-read`, including `s5z26-kernel-label`, `s5z26-armcpu-timer`, `s5z25-console-base` and `s5z26-seed` |

## Reading the next boot

- `ti=19` and `n=` rising at a rate near the programmed wakeups: the SM6115
  timer is on PPI 3 and the default 27 was wrong. If `g` shows bit 19 pending
  but `n` stays low, the GIC selection still is not taking.
- `ti=19` with an early hang means 19 is not the timer on this route; the
  next payload returns to 27 without a kernel rebuild.
- `cl=` near 100%: the single core is saturated, so SMP is the right next
  lever. `cl=` low with `n=` healthy: the 35 minutes are waits, not compute.
- `sgi=1/1`: SGI 0 is delivered on the boot CPU, so SMP can rely on SGIs.
  `sgi=1/0` points at the TB128FU-style SPI-IPI path for S5z27.
- `st=`: the first SpringBoard activation, first accepted swap and first
  retired frame give the real display timeline for the first time.
- The boot should run to the 2,400 s deadline (~40.5 minutes). Photograph
  SpringBoard when it appears and the deadline panic.

## Device gate

Read-only S5z25 close-out first: full p69
`05e92d324affe30d7d810318f7835f1a4ab69b39106258b85ecc8fbebf80e634`, image
`c42b94b8d775a26e54609646247e6ca73bca35fd5e66bb4ab7578ebec95ebd02`, first
4 KiB `fe70a0ea483db802409712a1737f9378d44c4f60f533d3468cc4d80c03bd5d68`,
after-image `ad7facb2…`, last partition block `575bebc5…`, RECOVERY
`14e11370…`, EFS `51fa824c…`, sec_efs `3a265d58…`, userdata manifest
`3ddf4d4f…`, OS.vroot `5f14cb46…`, SystemOS.vroot `e3cbe583…`. Charge the
tablet to at least 60% before the write.


## Device write (2026-11-28)

Authorized by the owner with broad permission; the 60% battery floor was
overridden at the measured 56% (charging). TWRP 3.7.1, userdata unmounted.

- The read-only S5z25 close-out passed before the write: full p69
  `05e92d324affe30d7d810318f7835f1a4ab69b39106258b85ecc8fbebf80e634`, image
  `c42b94b8…`, first 4 KiB `fe70a0ea…`, after-image `ad7facb2…`, last
  partition block `575bebc5…`, RECOVERY `14e11370…`, EFS `51fa824c…`,
  sec_efs `3a265d58…`, userdata manifest `3ddf4d4f…`, OS.vroot `5f14cb46…`
  and SystemOS.vroot `e3cbe583…`.
- Preflight passed 40/40 at HEAD `0780169…`; the report's BOOT hash
  `8c7c4ca3…` and kernel `96457aee…` matched the local files.
- Bridge and device staging hashed `8c7c4ca3…`; 20,920 blocks (85,688,320
  bytes) written to p69 and synced.
- Readback: image `8c7c4ca3…`, first 4 KiB `d4a92cb5…`, last image block
  `0c78f1b7…`, after-image block `ad7facb2…`, last partition block
  `575bebc5…`, full p69 `226c8808…` (the predicted image plus the read-only
  device tail), protected partitions, userdata manifest and both vroots
  unchanged.
- Staging removed from the device and bridge. The single boot was started;
  do not reflash S5z26 afterwards.

The boot touchstones are `ti=19` with `n=` rising, `sgi=1/1`, `cl=` and the
`st=` times, then the 2,400 s deadline panic (~40.5 minutes). Photograph
SpringBoard when it appears and the deadline screen.


## Boot result (2026-11-28)

Three boots of BOOT `8c7c4ca3…`, all stopping instantly at the same place:

```
GTA4L-EMMC P5 REPORT: rc=4294967289 stop=11 mode=3 ... clk=400000
GTA4L-EMMC P5 DRV: online=0 wp=1 reads=0 blocks=0 fails=0 max=0
GTA4L-EMMC P5 FAIL: valid=1 stage=12 code=-7 block=0 error=0
@Gta4lEmmcBlock.cpp:13958
```

- `rc`/`code` `4294967289`/`-7` is `GTA4L_EMMC_ERR_CMD_TIMEOUT`, `stop=11`
  is the early `initializeHardware()` failure, `stage=12` is
  `GTA4L_EMMC_STEP_CMD7`, and `online=0`/`reads=0` confirm no block device or
  root mount. The timeout is in `gta4l_emmc_wait_tran()` (CMD13 after CMD7),
  not CMD7 itself.
- The panic console renders cleanly after the S5z25 `PE_current_console()`
  mask, so that regression check is closed.
- The eMMC packaging and boot arguments (`gta4l-emmc-block=3
  gta4l-emmc-windows=1 gta4l-emmc-verify=1 gta4l-emmc-dma=1
  gta4l-emmc-root=1`) are unchanged from S5z25, which passed.
- **3/3 identical instant results rule out a random flake.** The only new
  inputs are the `ArmCpu` timer selection and the two boot arguments
  `armcpu-timer-intid=19` and `armcpu-self-ipi=1`.
- None of the S5z26 fields (`ti=`, `n=`, `sgi=`, `cl=`, `st=`) printed,
  because `Gta4lEmmcBlock::finishReport()` panics with its own report only.

S5z26 is consumed; do not boot or reflash it. S5z27 reuses the same kernel
`96457aee…` with the exact S5z25 boot arguments to separate the timer change
from everything else.
