# Bring-up history

The port was brought up between 2026-10-21 and 2026-11-29 through a long
series of single-purpose diagnostic images ("rungs"). Each rung changed one
thing, was preflighted on the host, written once to BOOT and booted once; its
result decided the next rung. The detailed records (every image hash, panic
transcription and decision) are preserved at the git tag
`archive/bringup-history-20261129`, mainly in `docs/emmc-driver.md`,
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
