# Boot arguments

Read UniXNU [boot arguments](https://unixnu.com/xnu/boot-arguments#apply-arguments)
first. The release payload takes `[payload] kernel_args` from `board.toml`;
diagnostic payloads take the `--kernel-arg` list given to
`scripts/build-gta4l-diagnostic-payload.py` plus the personality string of
`--diagnostic`. Rebuild the payload and boot image after any change; the
kernel does not need a rebuild.

## Daily image (p8)

`board.toml` carries this list for the release payload. The
`emmc-block-3-root-data` diagnostic appends the same set through its
personality; the diagnostic builder strips the board copies first, so a build
with another `--diagnostic` never inherits the store.

| Argument | Owner | Effect |
| --- | --- | --- |
| `armcpu-timer-intid=19` | ArmCpu | EL1 virtual timer on PPI 3. The default INTID 27 produced an interrupt storm on this SoC |
| `sheng-smp=1`, `cpus=8` | XNU patches | Start all eight cores |
| `armcpu-self-ipi=1` | ArmCpu | Each core sends itself SGI 0 in `initCPU` |
| `armcpu-spi-ipi=1`, `armcpu-spi-ipi-base=536` | ArmCpu | IPIs are software-pended SPIs 536–543, above the board's highest real SPI and clamped to `GICD_TYPER` |
| `armcpu-clock-probe=1` | ArmCpu | Measure each core's clock (`mhz`, `mhz2` in panic lines) |
| `gta4l-cpufreq=1` | board | Request the top non-turbo row of both `qcom,cpufreq-hw` domains (1804/2016 MHz). Keep it in every image: dropping it to save command-line bytes stretched the boot from 3:15 to 5:30+ on both units, because the A73 cluster and the CPU rows never come up |
| `sheng-pmgr=2` | board (`ShengPlatformPower`) | Original-PMGR bridge mode used by every boot |
| `offline-key-events=1`, `aks=1` | AppleKeyStoreState | Offline key-store events and the software key store |
| `-no_corpses` | XNU | Do not create crash corpses |
| `gta4l-emmc-runcache=0` | eMMC block | Keep the verified-read run cache off (it measured slower) |
| `gta4l-emmc-block=3` | eMMC block | Start the native eMMC block driver |
| `gta4l-emmc-windows=1` | eMMC block | Publish the OS and SystemOS windows of the userdata manifest |
| `gta4l-emmc-verify=1` | eMMC block | Verify every window block against the embedded VerifiedRoot policy |
| `gta4l-emmc-dma=1` | eMMC block | Use 32-bit ADMA2 for bulk reads and 4 KiB page-slot writes |
| `gta4l-emmc-root=1` | eMMC block | Mount the verified OS window as root |
| `gta4l-emmc-ddr52=2` | eMMC block | Switch to DDR52 at 100 MHz and keep it; `1` is the bounded test with revert |
| `gta4l-data-persist=3` | RamBlock | Resume the existing persistent Data store (the board profiles pass `3` for both 17 and 18); the driver default when omitted is `0` (volatile) |
| `gta4l-data-canary=2` | board | Read and check the 4 KiB APFS canary after the Data mount |
| `gta4l-store-verify=0` | board | Skip the per-slot readback; `1` compares every page slot before its record commit |
| `gta4l-touch=1` | Himax touch | Start the touch probe in a kernel thread |
| `gta4l-touch-spimode=3` | Himax touch | SPI mode 3, as the vendor and Arch drivers use |
| `gta4l-touch-poll=1` | Himax touch | Poll the controller from the board thread; the GPIO 80 interrupt stays masked |
| `gta4l-touch-reset=1` | Himax touch | Allow the GPIO 31 reset as the last identification path |
| `gta4l-touch-hid=1` | Himax touch | Publish the contacts through the HID digitizer (`0` keeps HID off) |
| `sheng-touch-hid=1` | NativeHidInput | Enable the HID consumer's digitizer |
| `dk=0` | XNU | Disable DriverKit HID matching so the native digitizer is used |

The volatile T3a image in `docs/building.md` section 6 adds `gta4l-sample=450`
and omits the eMMC/store block above.

## iPadOS 18.7.12 (`22H390`) command line

The 18 payload takes its short command line from
`[os_overrides."ipados-18.7.12-22H390".payload]` in `board.toml`:

`serial=0 gta4l-boot-logo=1 cpus=8 gta4l-data-persist=3 debug=0x14e keepsym=1 -no_corpses`
(88 bytes). `gta4l-boot-logo=1` must stay on this explicit line: the UniXNU
boot menu and DarwinBoot scan only the entry command line for it, so a copy
in the compiled defaults does not draw the firmware splash.

Board-stable arguments live in `configs/gta4l_18_bootargs` (40 arguments,
824 bytes) and are compiled into `libGta4lBootArgs.a` by
`scripts/build-gta4l-boot-args.py`; `patches/xnu/gta4l-builtin-bootargs.patch`
makes `PE_boot_args()` return the command line with every default whose key
is not already present appended once (`gta4l_boot_args_effective`) into the
1,024-byte `GTA4L_BOOT_LINE_LENGTH` buffer (the XNU CommandLine hard limit).
Both `PE_parse_boot_argn`/`PE_parse_boot_arg_str` and raw-token consumers (the
eMMC block argument counts and touch panel scan) therefore see the same
effective string. The board command line plus defaults is 913 bytes; a
diagnostic payload's extra U4 switches (`gta4l-log=1 gta4l-usb=31 gta4l-r1=1
gta4l-usb-return=600 gta4l-usb-stack=1 gta4l-usb-delay=150`) make the full
effective line 1,008 bytes (1,009 with NUL), so trailing defaults such as
`gta4l-buttons-hid=1` and `gta4l-chg-persist=1` are never truncated. The
defaults omit `gta4l-touch-spimode=3` (Himax code default is 3) and
`offline-legacy-register=1` (the probe runs through `gta4l-legacy-display=1`
plus `offline-mobile-graphics-load=1`). The command line always wins, and
`key=0` turns a default off. Dash flags such as `-no_corpses` stay on the
command line because they cannot be disabled from the defaults. The kernel
logs the effective defaults once as `GTA4L-BOOTARGS <args>` after the handoff
audit runs.

The 17 list now carries the U4/EnterRecovery switches plus
`gta4l-chg-persist=1` (972 bytes; 984 with the diagnostic `gta4l-log=1`,
below the 1,024-byte effective limit), `aks-sls=3`, the fairplayd.A2
`disable-jobs`, and no dead framebuffer/diagnostic arguments;
`gta4l-cpufreq=1` stays in both lists. The 18 profile defaults to
`gta4l-data-persist=3` (the exact-max 5.34 GiB store on SM-T505N); the
opt-in `gta4l-emmc-trace=SECONDS` diagnostic is not in the list and is
passed only for a trace boot.

## Persistence modes

| Argument | Effect |
| --- | --- |
| `gta4l-data-persist=0` | Volatile Data from the packed seed; no store access (driver default when omitted; the board profiles pass `3`) |
| `gta4l-data-persist=1` | Open the fixed Data store read-only for a survey |
| `gta4l-data-persist=2` | Explicitly initialize a fully zero 4 KiB store header, then open for writes; hardware-qualified for the 1 GiB extent |
| `gta4l-data-persist=3` | Resume an existing store with a matching header; hardware-qualified for the 1 GiB extent |

## Diagnostic-only arguments

| Argument | Effect |
| --- | --- |
| `gta4l-deadline=SECONDS` | Panic with the compact diagnostic screen after SECONDS. Omit it for normal use |
| `gta4l-battery=0` | 17.7.11 and 18.7.12: disable the PMI632 QGauge `IOPMPowerSource` service (enabled by default in `Gta4lBattery.c`; `=0` opts out) |
| `gta4l-chg-persist=1` | 17.7.11 and 18.7.12: Rung B3a PMI632 charging keeper. Pets the armed watchdog (`0x1643` = 1 every 15 s) and recovers a watchdog-disabled charge (`0x1042` 0 to 1) only at stage 7 with USBIN present and JEITA/BAT_OV/OTG faults clear; rate-limited to one recovery per 60 s, max 4 per plug. Default 0 in code, `=1` in `configs/gta4l_18_bootargs` (18) and the 17 board command line; `=0` restores read-only; `=2` (B3b ICL) is rejected/unapproved |
| `gta4l-touch-panel=N` | Override the touch panel default |
| `gta4l-emmc-probe=N`, `gta4l-emmc-partobs`, `-partcmp`, `-partread`, `-deblock`, `-breakup`, `-sweep`, `-consume`, `-width`, `-widthhold`, `-widthpub`, `-speed`, `-bulk`, `-live`, `-vread`, `-slow`, `-mb` | Historical eMMC measurement rungs, kept for regression diagnosis; see [storage.md](storage.md) |
| `gta4l-sdhci-snapshot`, `gta4l-sdhci-audit`, `gta4l-sdhci-host-init` | SDHCI register snapshot, handoff audit and host-init diagnostics |
| `gta4l-emmc-runcache=1` | Four-slot verified-read run cache (slower on hardware) |
| `gta4l-emmc-ddr52=1\|2` | DDR52 test with revert, or keep DDR52 active |
| `gta4l-data-canary=1\|2\|3` | Diagnostic canary write, full 4 KiB check, or continuous stress loop |
| `gta4l-emmc-stats=SECONDS` | Sample store, CMD24, controller-gate and RamBlock-lock counters every interval, then panic with a 16-line ring after SECONDS |
| `gta4l-emmc-stats-interval=SECONDS` | Sampling interval for the above, default 30 |
| `gta4l-store-cut=1\|2\|3` | Diagnostic stop after a page-slot write (1), after the first record-sector write (2), or before the second record copy of a first-ever page (3) |
| `gta4l-store-verify=1` | Read every 4 KiB CMD23+CMD25 page slot back and compare it before its record commit; a mismatch latches all writes closed |
| `gta4l-emmc-scratch=1` | Retired. The legacy scratch LBA lies inside the 6 GiB store; the argument is logged and ignored |
| `gta4l-log=1` | Keep the full `msgbuf` (`dmesg`) in a raw 16 MiB window at the end of `userdata` and flush it every second. Off by default; see [storage.md](storage.md) |
| `gta4l-emmc-trace=SECONDS` | With `gta4l-log=1`, log one cumulative `GTA4L-EMMC TRACE:` line (root-window reads, Data store reads/writes, CMD24, gate and lock waits) every `SECONDS` (1–60) for the first 300 s. Temporary boot-time diagnostic |
| `gta4l-emmc-gpt=1` | With `gta4l-emmc-windows=1`: stop after reading the verified GPT and panic with `GTA4L-EMMC GPT: userdata=<first>+<blocks> valid=<0|1> st=<step>`. Needs the disk, not an installed `userdata` image |[storage.md](storage.md#log-window) |
| `gta4l-emmc-gpt-line=1` | With `gta4l-emmc-block=3 gta4l-emmc-windows=1`: discover `userdata` from the verified GPT, then leave the windows path without a panic. The Novatek panic line carries `gpt=<first>+<blocks> v=<0|1>`, so one boot reports both diagnostics |
| `gta4l-touch-nt=1` | Bring up the Novatek NT36523, identify it and panic with `gta4l nt: st=... id=... match=... parts=... fw=... frame=...`; then downloads, boots the selected panel image and reads one frame. Diagnostic only; see [touch.md](touch.md#novatek-nt36523-first-stage) |
| `gta4l-touch-nt-hid=1` | Run the Novatek driver instead: download, boot, poll the event buffer and publish contacts through the HID ring. Takes the panel image from the firmware container the installer wrote, or from `out/gta4l/firmware-novatek/` in an embedded build; also needs `gta4l-touch-hid=1` |

`board.toml` carries the p8 daily list, so HID and the persistent store are
enabled in the release payload as well as in the `emmc-block-3-root-data`
diagnostic. Pass the same key with `--kernel-arg` to override one value for a
single payload build.
