# S5z33: all eight cores on the same kernel

Status: **host-building; not flashed.** S5z33 keeps the S5z32 kernel
`f10c794b…` and changes only the payload argument `cpus=4` → `cpus=8`, so the
four A73 cores (`0x100..0x103`) join the four A53 cores. S5z32 is consumed:
all four A53 cores ran (`smp=3/1:07770000 f=00000000`), native SGIs are
dropped (`ib=536/0`), and the first retired frame moved from 635 s to 429 s
(7.15 min). See `docs/s5z32-build.md`. Do not reboot or reflash S5z28–S5z32.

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
| SMP wiring (`--cpus 8`) | TBD |
| ArmCpu timer wiring | TBD |
| Kernel | `f10c794b…` reused unchanged; audit `storage-abi-f10c794b9cc0ea` |
| Legacy display gate | TBD |
| Payload | TBD |
| BOOT | TBD |
| Preflight | TBD |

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
