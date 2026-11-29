# Himax HX83102E SPI protocol: transcription for the gta4l port

Status: host-only source and blob analysis `[S]`. Nothing was built, flashed or
executed. The only device access behind this note was read-only: TWRP's live
device tree, `/proc/android_touch/vendor`, and `exec-out cat` of one firmware
file. No byte of GPL code is copied into this BSD-2-Clause-Patent tree; this is
a behavioural description with register values, and the implementation in
`package/` is written from it, not from the reference source.

## 1. Sources and licensing

| Source | Identity | Use |
| --- | --- | --- |
| TWRP live device tree and procfs | read 2026-11-29, no file captured | The only configuration proven on this unit |
| Arch port kernel | `limonabisi/linux-gta4l`, branch `gta4l-7.2-clean`, commit `1c3f618e810ad893e6e5527e0cb8f1349d9be09c`, `drivers/input/touchscreen/himax-hx83102e-spi.c`, 1,442 lines, sha256 `6feee77a724be5b4783f449a74feeecf3e8a70ca5ee2d2f7f956beee939c67b0`, `GPL-2.0-only` | Behavioural reference only; its README says only the Novatek panel was tested |
| Mainline HID series for HX83102J | `HIMAX_HID_TABLE 0x30000100`, `HIMAX_FW_BIN_DESC 0x10000000`, zero-flash partition code, 2024 patch series | Cross-check of the blob's 16-byte descriptor table; not our chip |
| Firmware blob | `/vendor/firmware/Himax_firmware_djn_jdi.bin`, 131,072 bytes, sha256 `bb4ae5973d32dfffa26506aac0f415e457a4daa3a21eb49da7f6339e9975d286` | Kept outside every repository; only its hash and size are recorded here |

The Arch driver and the HID series are GPL-2.0-only. They are cited, not
imported. If a future implementation is derived from them it must not land in
this tree.

## 2. SPI framing

Every access starts with a one-byte function code:

- **Write:** `0xF2`, one bus-register byte, then the payload.
- **Read:** `0xF3`, one bus-register byte, one `0x00` byte, then N received
  bytes. The reference caps one read at 256 bytes.

Bus registers:

| Register | Address | Meaning |
| --- | --- | --- |
| AHB address | `0x00` | 32-bit little-endian target address |
| AHB read data | `0x08` | read FIFO |
| AHB direction | `0x0C` | `0x00` = read |
| INCR4 | `0x0D` | `0x10` enables four-byte auto-increment, `0x01` adds auto-increment |
| AHB burst | `0x11` | burst enable, `0x00` off / `0x01` on |
| CONTI | `0x13` | `0x31` enables continuous mode |
| Event | `0x30` | touch report FIFO |
| Password low/high | `0x31` / `0x32` | safe-mode password `0x27` / `0x95` |

An AHB read is: enable burst (`CONTI=0x31`, `INCR4=0x10|auto`), write the
4-byte address to register `0x00`, write direction `0x0C=0x00`, then read
`0x08`. A read longer than four bytes enables auto-increment and disables
burst afterwards. An AHB write sends `0xF2`, `0x00`, the 4-byte address and the
data in one transfer; one transfer carries at most 64 KiB and the reference
sleeps 100–200 µs between chunks.

Before the first AHB access the interface is woken with a dummy four-byte read
of `0x08`, then `CONTI=0x31` and `INCR4=0x10` are written and read back, up to
ten times with 1 ms between tries. A chip that does not retain them still
proceeds.

Implementation note (T1e): the board transport now builds
`F2, register, [address], payload` in one buffer and issues one GENI command
per write, including the 64 KiB main-image write. T1d sent the two-byte header
and the payload as separate commands joined by GENI fragmentation; if chip
select deasserted between them, every transfer still completed but the
password and address bytes never reached the controller. Reads keep the
two-phase `F3, register, 0x00` then receive shape.

T1f uses mode 3. The vendor driver forces `SPI_MODE_3` in probe
(`himax_platform.c:1226`), overriding the DT's `spi-cpha`, and the Arch
driver also sets mode 3; the earlier mode 1 choice came from the ignored DT
property. T1e read a constant `0xFF` on every byte, which is what a slave
that never recognises `F3` leaves on a pulled-up MISO line.

## 3. Controller identification

With a reset line available, pulse it low 20 ms then high 50 ms. Read one dummy
byte from `CONTI`, enter safe mode with the detection timings (section 4), then
read four bytes from AHB `0x900000D0`:

| Byte | HX83102E | Meaning |
| --- | --- | --- |
| `[3]` | `0x83` | family |
| `[2]` | `0x10` | family |
| `[1]` | `0x2E` | model (`0x2D` = HX83102D) |
| `[0]` | not checked | revision |

A mismatch is retried up to five times; an unknown model is refused. The T1
driver refuses everything but `83 10 2E` **before any write to SRAM**.

## 4. Safe mode (sense off)

The sequence stops the touch firmware and unlocks SRAM:

1. Write AHB `0x9000005C` = `0xA5` (firmware stop), wait.
2. Read AHB `0x900000A8`; its low byte is the state. `0x05` = firmware running,
   `0x0C` = safe mode.
3. Loop: write `PSW_LB=0x27`, `PSW_UB=0x95`, read the state; when it reads
   `0x0C`, reset the TCON (`0x80020020` = 0, 1 ms, optionally 1) and on some
   chips the ADC (`0x80020094` = 0, 1 ms, 1).
4. Between tries sleep, and if a reset line exists pulse it low 20 ms / high
   50 ms.

Timings differ per phase: identification uses 16 tries, 10 ms apart, with both
TCON release and ADC reset; HX83102E firmware load uses 6 tries, 5 ms apart,
1 ms after the stop and 10 ms if the state still says running.

## 5. The firmware blob on this unit

The file is 131,072 bytes. Its real layout is the vendor "bin description"
format, and the host-side CRC confirms it exactly:

- **Descriptor page at offset 0.** Sixteen-byte entries, each checksummed so
  the sum of its bytes is zero; the first eight bytes are zero and byte `0x0E`
  is `0x87`. The first 1 KiB is scanned. The entries that matter are
  `0xA00` (touch config table), `0x10000000` (CID version) and `0x10000100`
  (FW version). They override the driver's defaults: the partition table moves
  from `0x10000` to `0x10400`, the CID version to `0x11402` and the FW version
  to `0x11405`.
- **Partition table at `0x10400`.** The count byte is at `0x1040C` and reads
  six. Each entry is `[SRAM u32][length u32][file offset u32]`:

| # | SRAM | Length | File offset | Content |
| --- | --- | --- | --- | --- |
| 0 | `0x20000000` | `0x10000` | `0x400` | main code, 64 KiB |
| 1 | `0x10007000` | `0x78` | `0x11400` | config block 1 |
| 2 | `0x10007084` | `0x210` | `0x114FE` | config block 2 |
| 3 | `0x10007300` | `0xB4` | `0x11E00` | config block 3 |
| 4 | `0x100072F0` | `0x10` | `0x11DD0` | config block 4 |
| 5 | `0x100073F0` | `0x20` | `0x11DE0` | config block 5 |

- **Main CRC.** The host CRC-32C of `0x10000` bytes at file offset `0x400` is
  **zero**, which is exactly the value the vendor's hardware check requires.
  This proves the layout: the main image is not at offset 0 and not `0xC000`
  long.
- **Config block.** The five config sections are assembled into one buffer at
  `0x10007000`, length `0x410` with zero-filled gaps; its software CRC-32C is
  `0xEABE6523`.
- **Metadata at `0x11400`:** `a5 5a | cid 33 07 | panel 34 | fw 84 03 |
  "DJ-JDI" | "N19"`, matching TWRP's live report.

The Arch driver's partition parser reads the count at `0x1000C`, which is zero
here, and its fixed layout starts the main image at offset 0 with length
`0xC000`; both are wrong for this blob. The vendor descriptor parse above is
the authority.

## 6. Zero-flash upload

Once in safe mode, the vendor path is:

1. Write the main code: `0x10000` bytes from file offset `0x400` to SRAM
   `0x20000000`. Ask the chip for the hardware CRC of that range; it must read
   zero. Retry the write up to three times.
2. Assemble the config block from the five table entries into a zero-filled
   buffer at `0x10007000`, length `0x410`. Compute the software CRC-32C and
   write the buffer; ask the chip for the hardware CRC of the same range and
   compare. Retry up to three times.
3. Reset the frame count to 1: AHB `0x10007294` = 1.
4. Tell the firmware there is no flash: AHB `0x10007F00` = `0x9AA9`.
5. Clear the reload-done word: AHB `0x100072C0` = 0.
6. Sense on: wake the interface, write `CTRL_FW` = 0, wait 10 ms, reset the IC
   (pin 5 ms / 5 ms when available, otherwise the software reset below).
7. Reload to active: write AHB `0x90000048` = `0xEC`, wait 1 ms, read it back;
   the low 16 bits must be `0x01EC`, up to five tries.
8. Wait up to 300 ms for AHB `0x100072C0` to read `0x72C0`, then reload to
   active once more. The whole attempt is retried up to three times.

The software reset, used when no reset GPIO exists: wake the interface, write
`CTRL_FW` = 0, then up to six times write the safe-mode password pair, write
`PSW_LB` = 0, wait 10 ms and read AHB `0x900000E4`; the low 16 bits must read
`0x0200`.

The TCON reset used on the way into safe mode is AHB `0x80020020` = 0 followed
by 1 ms; HX83102E does not reset the ADC.

## 7. Hardware CRC

- Write the start address to AHB `0x80050020` and the command to
  `0x80050028`: `0x00990000 | ((length / 4) & 0xFFFF)`.
- Poll AHB `0x80050000` bit 0 until it clears, then read the result from
  `0x80050018`. Timeout in the reference is 100 tries, 1 ms apart.
- The code region carries its own checksum, so its hardware CRC must read 0.
  The configuration block has no embedded checksum, so the driver computes one
  in software and compares.
- Software CRC: 32-bit CRC-32C, initial value `0xFFFFFFFF`, reflected polynomial
  `0x82F63B78`, no final inversion, over little-endian 32-bit words. The last
  partial word is not covered.
- A code write is retried three times; a configuration write four times.

## 8. Touch report

One report is 56 bytes read from bus register `0x30`:

| Offset | Bytes | Content |
| --- | --- | --- |
| 0–39 | 40 | ten slots of big-endian x, y (4 bytes each) |
| 40–51 | 12 | one area byte per slot |
| 52 | 1 | contact count and raw selector |
| 53–55 | 3 | trailer |

Decoding rules:

- The sum of all 56 bytes must be zero. An all-zero report is not a touch.
- Byte 52 `0xFF` means no contacts; otherwise the low nibble is the count and
  the high nibble selects raw data. Normal values are high nibble `0x0F` or
  `0x00`; other values mean diagnostic data is queued and must be drained and
  discarded.
- A slot whose x or y is `0xFFFF` (or at least the resolution) is unused.
- On HX83102D the reference disables AHB burst (`0x11` = 0) around the report
  read; HX83102E does not.

Exception packets are 56 identical bytes: `0xEB`, `0xEC` or `0xEE` mean reload
the firmware; `0xED` means the MCU reset itself and needs a reload to active,
and more than five of those in a row mean reload the firmware. Any other bad
checksum clears the exception counter.

## 9. Panel and firmware selection

The bootloader names the fitted panel on the kernel command line as
`msm_drm.dsi_display0=qcom,mdss_dsi_<panel>_video`. The Arch driver searches
that string for `hx83102`, then maps the panel name to a file name:

| Panel token | Firmware |
| --- | --- |
| `inx_fhd` | `Himax_firmware_inx_fhd.bin` |
| `txd_inx` | `Himax_firmware_txd_inx.bin` |
| `hlt_auo` | `Himax_firmware_hlt_auo.bin` |
| `txd_auo_al` | `Himax_firmware_txd_auo_al.bin` |
| `txd_auo` | `Himax_firmware_txd_auo.bin` |
| `lide_hsd` | `Himax_firmware_lide_hsd.bin` |
| `tianma_tianma` | `Himax_firmware_tianma_tianma.bin` |
| `djn_jdi` | `Himax_firmware_djn_jdi.bin` |

The search order matters when one name is a prefix of another. An unknown
panel falls back to `Himax_firmware.bin`, which does not exist on this unit, so
the gta4l table must not rely on that fallback. The eight files TWRP ships
match this list exactly.

## 10. TWRP versus the Arch driver

| Item | Arch driver | TWRP on this unit | Port decision |
| --- | --- | --- | --- |
| SPI mode | 3 | 3 (forced in probe; the DT `spi-cpha` is ignored) | mode 3; mode 1 has no live evidence |
| Reset | none in the Himax driver; panel reset precedes touch | GPIO 31, always pulsed before detection | no reset first, GPIO 31 fallback on a timeout |
| IRQ | falling edge, threaded (the driver overrides the DT level flag) | GPIO 80; the vendor driver forces `IRQF_TRIGGER_FALLING` (`himax_platform.c:795`) | poll-only mode latches falling edges in the TLMM raw status; the optional IRQ path uses a falling edge |
| Bus | 10 MHz | 10 MHz | same |
| Coordinates | 1200×2000 | 1200×2000 | same, then the `panel-rot=270` map |
| Firmware | file name from panel | same file name | same |
| Power | panel follower | not applicable | T1 starts after the display is up |

## 11. Open questions T1 must answer

1. Mode: answered by the vendor source. `himax_platform.c:1226` forces
   `SPI_MODE_3` at probe, overriding the DT's `spi-cpha`; TWRP has always run
   the chip in mode 3. T1f switches the port to mode 3 and keeps the mode 1
   argument only as a diagnostic fallback.
2. Does the GPIO 31 pulse blank the display? Order: read the ID with no reset
   first; if safe mode times out, pulse GPIO 31 (the vendor pulses before
   detection, 20 ms low / 50 ms high) and retry. Software reset stays between
   the two only when the bus is alive and the ID is wrong. Each attempt is
   recorded as p0= and p2=.
3. Is the descriptor table readable and self-consistent before any write, and
   does the host CRC-32C of the main range read zero on the chip?
4. Does the config hardware CRC equal `0xEABE6523`?
5. Does the firmware report version `0x8403` after the reload?
6. Interrupt route: the line pulses once per report (TWRP measured one
   falling edge per report, ~9-15 ms apart, none while idle), so a level
   poll misses most reports. T1g latches falling edges in the TLMM raw status
   without enabling the GIC and services the latch from the poll thread; the
   optional IRQ path now uses the same falling edge.

Each is a T1 stage with a recorded result, so one boot answers all of them.
