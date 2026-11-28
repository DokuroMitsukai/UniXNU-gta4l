# S5z33: all eight cores on the same kernel

Status: **flashed once (BOOT-only, p69); the single boot is pending and is
started by the owner.** S5z33 keeps the S5z32 kernel `f10c794b…` and changes
only the payload argument `cpus=4` → `cpus=8`, so the four A73 cores
(`0x100..0x103`) join the four A53 cores. S5z32 is consumed: all four A53
cores ran (`smp=3/1:07770000 f=00000000`), native SGIs are dropped
(`ib=536/0`), and the first retired frame moved from 635 s to 429 s
(7.15 min). See `docs/s5z32-build.md`. Do not reboot or reflash
S5z28–S5z32.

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
