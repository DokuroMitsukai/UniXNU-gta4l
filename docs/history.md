# Bring-up history

The port was brought up between 2026-10-21 and 2026-11-29 through a long
series of single-purpose diagnostic images ("rungs"). Each rung changed one
thing, was preflighted on the host, written once to BOOT and booted once; its
result decided the next rung. The detailed records (every image hash, panic
transcription and decision) are preserved at the git tag
`archive/bringup-history-20261129` in a maintainer's local checkout, which is not published, mainly
in `docs/emmc-driver.md`,
`docs/evidence-baseline.md`, `docs/s5*-build.md` and `docs/t1-touch-build.md`.
Source comments and reference audits that cite a document not present in
`docs/` refer to that tag; the kernel sources were deliberately left unedited
so they stay byte-identical to the sources of the current kernel.

| Period | Rungs | Result |
| --- | --- | --- |
| Oct 21–31 | Format 2 migration, PMGR bridge, RAM-root fixture | Kernel builds and prelinks on Linux; a RAM-root fs/timer fixture boots on the tablet; QEMU reaches `_bsd_init` |
| Nov 1–5 | eMMC stages 1–3, B, H | SDHCI host init, card identification (the CMD2 CRC / CMD3 / CMD7 timing issues), first CMD17 reads of the MBR and GPT; multi-block and 4-bit SDR reads measured |
| Nov 6–13 | eMMC D, N | Read-only block publication, partition comparison against TWRP readbacks, multi-block, width, DMA and sustained-read qualification |
| Nov 14–17 | S4, S5a–S5f | SHNGROOT userdata windows, VerifiedRoot policies, verified reads, verified OS window as root |
| Nov 17–25 | S5g–S5z11 | Userland start: launchd, Data seed, trust cache, Skip-Setup, owner identity census, display-dependency diagnosis |
| Nov 19–28 | S5s–S5z25 | Original Legacy display on the GOP framebuffer; first live SpringBoard (S5z25) after the console-base mask fix |
| Nov 28 | S5z26–S5z37 | Timer on PPI 3, 4- then 8-core SMP, per-core clock measurement, `qcom,cpufreq-hw` top rows (first frame 453 → 348 s), eMMC read-cost analysis |
| Nov 29 | T1–T1h, T2, T3a | Himax touch: clocks, pins, GENI SPI, identification, firmware upload, edge-latched polling, then the HID digitizer. Touch works end to end |

## Handoff regression test: T3b

T3b rebuilt the kernel in a relocated checkout using local component mirrors
and staged inputs. The exact-kernel QEMU storage ABI audit passed, and the
80 MiB diagnostic payload and BOOT image passed all 29 host preflight gates.
This was not a public-only clone test or a rebuild of the baseline firmware.

| Artifact | SHA-256 |
| --- | --- |
| Kernel | `3b02ce3794ddd15b26771272b39b3e4795d431915387a01cff12608939cb7fbc` |
| BOOT (85,688,320 bytes) | `ead7a8a9d5984e61adb3da06d2e2270847b3acd677f94794f57e07c7f1c70ae8` |
| Full BOOT partition after write | `f8a941ed7224f89409b705786fd78e1ee038484df4d6f48844b4a7c186b078e0` |

One approved BOOT-only write passed full readback; protected partitions and
the userdata manifest and verification tables were unchanged. The owner
started one boot and reported no regression. T3b is consumed: do not boot
or flash it again. The native eMMC driver remains read-only.

## Lessons that still apply

- **One image, one boot.** Tying each boot to one hash-bound image made every
  result attributable. Keep the rule in [flashing.md](flashing.md).
- **Measure before changing policy.** The speed rungs showed the A73 cluster
  stuck at 300 MHz and per-request eMMC cost, not CPU, as the boot-time
  limits; the run cache that looked right on the host was slower on hardware.
- **Read the hardware's actual state.** Timer PPI 3 instead of the default 27,
  the console base `0x5c000001`, and the touch IRQ level on the TLMM pad input
  bit were all found by printing raw values, not by assuming defaults.
- **JEDEC first.** EXT_CSD `BUS_WIDTH` is write-only, value 4 is reserved and
  CMD19 carries no CRC status token. Several early eMMC conclusions were
  withdrawn because of these; the archived `docs/emmc-driver.md` records the
  corrections.

## Upstream sync and firmware rebuild: T4

T4 rebuilds from the upstream-synced UniXNU and the published Mu-Silicium
import. The merge kept the qualified component pins; the kernel is
byte-identical to `336d6ae7…`, so this image tests the new firmware volume.

| Artifact | SHA-256 |
| --- | --- |
| Firmware outer FV | `bf7ae4032d9b57bd451cbc4a74d9ddb83785d0f797547b33c1cfae01fcbf8cbc` |
| BOOT (85,688,320 bytes) | `d2244c2c06c5d80ac9d3c062af1f809556284283be18eeac40a9eb6b150ee6ad` |

All 29 host preflight gates passed. The firmware volume was not booted when
this entry was written.

## T4 handoff failure and T5 recovery

T4 (BOOT `d2244c2c…`) crashed at handoff with a synchronous exception and a
recursive CPU dump. The firmware volume inside T4 and T3b is byte-identical
(`42f900a3…`), so the firmware was not the cause. The difference was the
merged upstream `scripts/patch-xnu-entry-probe.py`: its stage-2 paint square
reuses the cave the board panic screen needs, and the payload kernel jumped
into corrupted code.

T5 restores the device-neutral patch script. Its patched payload kernel
(`13fd3502…`) is byte-identical to the one that booted successfully before the
upstream sync.

| Artifact | SHA-256 |
| --- | --- |
| Kernel | `336d6ae7…` |
| Patched payload kernel | `13fd3502…` |
| BOOT (85,688,320 bytes) | `b395e477fb354c9d33fcd97656582c9c3b9f471d680c4f42c464fd6948712d85` |
| Full BOOT partition after write | `c904159ce607080f8e9a4c2b4c7702a15da4a253d850cf4bcb11d327a6fe31b2` |

One approved BOOT-only write passed full readback; protected partitions and
the iPadOS userdata objects were unchanged. The owner booted it once and
reported it boots perfectly. T5 is consumed.

