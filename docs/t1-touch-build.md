# T1: Himax HX83102E touch bring-up

Status: **T1, T1b, T1c, T1d, T1e, T1f, T1g and T1h are consumed. T2 booted
and touch works. T3a (the same HID plus `gta4l-cpufreq=1`) is written once
to p69 and its single boot is pending.** T1c passed the clock gate and GENI setup but stopped at
`st=4/-1` because the Himax transport was never installed; T1d installed it
and reached `st=4/-6`, a safe-mode timeout with no state captured. T1e sends
each write in one chip-select window, uses the vendor detection timing, wakes
the interface with a `CONTI` dummy read and reports the interface, safe-mode
and GENI state. T1 hung in the synchronous probe because it
ran before the deadline was armed; T1b moved it to a delayed kernel thread.
The probe maps the QUP SE0 clocks and pins, identifies the controller,
parses the zero-flash image, uploads it with the hardware CRC, reads the
firmware version back and starts the event path. HID publication is compiled
in but off. The owner starts every boot; the agent never reboots the tablet.

## What T1 answers

| Stage | Question |
| --- | --- |
| 1 | Do the QUP wrap0/SE0 branch votes clear the halt bits? |
| 2 | Do GPIO 0–3, 31 and 80 take the documented configuration? |
| 3 | Does the bootloader leave SE0 in a usable SPI state, and does GENI init in FIFO mode? |
| 4 | Is the chip ID readable without a reset? |
| 5 | Is it readable after the software reset? |
| 6 | Is it readable after the GPIO 31 pulse? (opt-in, last) |
| 7 | Does the descriptor/partition table match the host analysis, and does the main CRC read zero? |
| 8 | Does the main write return CRC 0 and the config write return `0xEABE6523`? |
| 9 | Does the firmware read back `0x8403`, CID `0x3307`, panel `0x34`, DJ-JDI? |
| 10 | Does the TLMM GPIO 80 interrupt fire, or does polling see contacts? |

## Inputs

- Bus: QUP SE0 `0x04A80000`, wrapper `0x04A00000`, GIC SPI 227, TLMM west
  tile `0x00500000`.
- Clocks: GCC `0x01400000`; votes `0x07900C` bits 6–10, GPLL0 `0x079000` bit 0,
  halts `0x1F004/8/C/14/144`, RCG CFG `0x1F14C`.
- Pins: GPIO 0–3 QUP0 pull-up, GPIO 31 reset output, GPIO 80 IRQ input.
- Firmware: `Himax_firmware_djn_jdi.bin`, 131,072 bytes, sha256
  `bb4ae5973d32dfffa26506aac0f415e457a4daa3a21eb49da7f6339e9975d286`,
  embedded by the build script; outside every repository.
- Blob: descriptor at 0, table at `0x10400`, main `0x10000` bytes at file
  `0x400` to SRAM `0x20000000` (CRC 0), config `0x410` bytes at
  `0x10007000` (CRC `0xEABE6523`).
- Boot arguments: `gta4l-touch=1`, `gta4l-touch-spimode=1`,
  `gta4l-touch-hid=0`, `gta4l-touch-poll=1`, `gta4l-touch-reset=1`.

## Host gates

| Gate | Result |
| --- | --- |
| `scripts/test-gta4l-himax-touch.py` | PASS: 8 scenarios, 4 mutations (real blob) |
| `scripts/test-gta4l-himax-t1.py` | PASS: 42 needles, 6 structural controls |
| `test-gta4l-emmc-block.py` | PASS: 47 scenarios, 35 mutation controls |
| Kernel build | PASS: `fdba668b…`, 52,170,752 bytes; `gta4l t1:` and the Himax archive linked |
| Payload | `87480f5b…`, 83,886,080 bytes; args include `gta4l-touch=1`, `gta4l-touch-spimode=1`, `gta4l-touch-hid=0`, `gta4l-touch-reset=1`, `gta4l-emmc-runcache=0`, deadline 480 |
| BOOT | `8c8c726c…`, 85,688,320 bytes |
| Preflight | 27/27 at rung `t1-touch`, including `t1-touch`, `t1-protocol`, `storage-abi-test`, `embedded-kernel` bindings and the source manifest |

## Kernel and archive

- Kernel `fdba668b6261d3dd32221a08797123b61053928b92289e77b0a82c0166143152`,
  52,170,752 bytes. The exact-kernel storage-ABI audit is
  `out/gta4l/storage-abi-fdba668b6261` (190 slots, 181 bindings, vtable
  `0xfffffff005cb44c0`); the ABI addresses are identical to the S5z37 audit,
  so the bootstrap block bindings remain valid.
- `XNU_EXTRA_LD_ARCHIVES` in `configs/gta4l_defconfig` force-loads
  `libGta4lHimaxTouch.a`; `board.toml` includes `QcomGeniSpi` and the archive
  build script.

## Image (2026-11-29)

- BOOT `8c8c726ce5239f2c71e643c8580a65cc1f521a635e76f65d49019b3efb9f5013`,
  85,688,320 bytes.
- Payload `87480f5bd41689de593f2d3daaf0b051b3453f8e3c78ed001e7803614c2ed17c`,
  83,886,080 bytes.
- Kernel `fdba668b6261d3dd32221a08797123b61053928b92289e77b0a82c0166143152`,
  52,170,752 bytes.
- Preflight 27/27; report
  `out/gta4l/t1-touch-owner-read-evidence/preflash-report.json`.

## Device write (2026-11-29)

Battery 100% (full). TWRP 3.7.1, userdata unmounted.

- The read-only S5z37 close-out passed before the write: full p69
  `f209253c…`, image `d909cb53…`, first 4 KiB `f7d82a80…`, boundaries,
  RECOVERY `14e11370…`, EFS `51fa824c…`, sec_efs `3a265d58…`, userdata
  manifest `3ddf4d4f…`, OS.vroot `5f14cb46…`, SystemOS.vroot `e3cbe583…`.
- Preflight 27/27; its BOOT `8c8c726c…`, first 4 KiB `73bcd94f…`, payload
  `87480f5b…` and kernel `fdba668b…` matched the local files.
- 20,920 blocks (85,688,320 bytes) written to p69 and synced; readback
  matched image `8c8c726c…`, first 4 KiB `73bcd94f…`, last image block
  `0c78f1b7…`, full p69 `5074f107…` (the predicted image plus the read-only
  tail), and every protected region stayed unchanged.
- Staging removed. **The owner starts the single boot; the agent does not
  reboot the tablet.**

## Boot result

Pending the owner boot. Read the `gta4l t1:` line from the deadline panic.

## How to read the line

```
gta4l t1: st=<stage>/<error> id=<4 bytes> r=<reset path>/<panel default>
  m=<spi mode>/<kHz> se=<proto>/<fw rev> rcg=<cfg>/<cmd> h=<halt mask>
  blob=<parts> mc=<main crc> cc=<sw>/<hw> tr=<tries> fw=<version>/<cid>/<panel>
  irq=<attached>/<count> poll=<count> ev=<events> dn=<downs> up=<ups>
  ck=<checksum fails> raw=<raw events> last=<count>/<x>/<y> max=<max count>
  hid=<requested>/<reports>
```

- `st=1/-10x` is a clock progress marker, not a final error: 101 after the
  maps, 102 at the pre-vote snapshot, 103 at the vote write, 104 in the halt
  loop. The marker is replaced on success; `st=1/-6` with a nonzero `h` is a
  real halt/readback timeout.
- `h` bits: 1 core 2x, 2 core, 4 M-AHB, 8 S-AHB, 16 SE0, 32 vote readback
  missing. A completed poll that still sees a bit means the branch stayed
  off; inspect that branch before writing any RCG.
- `st=3/-105` means the probe reached the post-gate SE snapshot; `se=` stays
  0/0 if that read never returned.
- `st` below 4: clock, pinmux or SPI setup. Fix from the snapshot.
- `st=4` with an ID other than `00 2e 10 83`: framing or mode; the GPIO path
  may not have been allowed.
- `mc` not zero: the blob/layout is wrong; nothing was written.
- `cc` mismatch: config addressing or chunking.
- `fw` not `8403/3307/34`: the reload did not take.
- `irq=1/0` with `poll` rising and `ev` rising: the TLMM route is wrong; use
  polling.
- `ev`, `dn`, `up` and `last` with plausible x/y: touch works; T2 follows.

## Build environment

- The toolchain is `$HOME/slopcode/toolchain`; export
  `UNIXNU_TOOLCHAIN` because the default `/opt/unixnu-linux` is absent.
- `unixnu` invokes `python3` for component scripts; this host's `python3` is
  3.9, so a `$HOME/bin/python3` shim to `python3.11` is used for `tomllib`.
- The eMMC block archive checks the storage-ABI audit against the existing
  `kernel.macho`. The T1 bootstrap uses the S5z37 audit
  (`out/gta4l/storage-abi-a8319bb3b3ca96`); the block ABI is unchanged (one
  bool field and gates). The final kernel gets a fresh audit before the
  preflight.
- The Himax archive is built by `scripts/build-gta4l-himax-touch.py`; the
  firmware array is generated under `build/` only.

## T1 boot result (2026-11-29): hung in the synchronous probe

The owner booted T1 once. XNU/Darwin started and then hung: no SpringBoard
and no 480 s panic after 20 minutes. The display kept the loader's last frame.

Cause: `gta4l_himax_run()` ran synchronously in `bsd_init`, while the 480 s
deadline is armed later in `load_init_program`. A hung probe therefore blocks
`bsd_init`, launchd and the deadline. The QEMU storage-ABI audit of the same
kernel reached `_bsd_init`, so the kernel image/layout is not the cause. T1 is
consumed without a result.

T1b moves the probe to a kernel thread that sleeps 60 s (the deadline is armed
by then) and caps the GENI poll limit at 100,000 (~100 ms). `bsd_init` only
parses the arguments. A hung probe can no longer hold the boot or the panic.

## T1b boot result (2026-11-29): boot unblocked, probe stopped in stage 1

The owner booted T1b once. The Lock Screen appeared (SpringBoard marker
`st=159/342/344`, first retired frame 344 s), `pid1=launchd`, storage
`online=1 errors=0`, and the 480 s deadline panic fired. T1b is consumed and
must not be booted again.

```
gta4l t1: st=0/0 id=00000000 r=0/1 m=1/0 se=1/2 rcg=00000000/00000000
h=0 blob=0 mc=00000000 cc=00000000/00000000 tr=0/0 fw=0000/0000/00
irq=0/0 poll=0 ev=0 dn=0 up=0 ck=0 raw=0 last=0/0/0 max=0 hid=0/0
@kern_exec.c:10676
```

`se=1/2` is the SE0 firmware protocol/revision, so that read completed. In
T1b the stage only advanced after the halt check passed, `h` was written only
when the halt loop finished and `rcg` was only set by the pre-vote read, so
`st=0/0 h=0 rcg=0/0` means the probe never returned from the clock gate. The
deadline panic still fired, so the generic counter was advancing at panic
time. The likely cause is a bus access that never completed, not the delay.

## T1c source corrections (2026-11-29)

T1b mapped the QUP branch page at `0x0015F000`. That is not GCC: GCC is
`0x01400000` and the QUPv3 wrap0 CBCR/RCG page is GCC + `0x1F000`, i.e.
`0x0141F000`. The four halt offsets were also shifted (they pointed at
`0x1F004/8/C/10` for core 2x/core/M-AHB/S-AHB, while the pinned
`gcc-sm6115.c` puts M-AHB at `0x1F004`, S-AHB at `0x1F008`, core at `0x1F00C`
and core 2x at `0x1F014`), and the halt test used bit 0 instead of CBCR bit
31. The QUP wrapper read `0x04A00000`, which is the GPI DMA page; the wrapper
is `0x04AC0000`. The seam also used one TLMM mapping for every GPIO, while
reset GPIO 31 is in the east tile (`0x00D00000`). T1c fixes all four and adds
a progress marker in the error field, so the next photo shows the last clock
step reached.

T1c changes, all board glue except the added payload argument:

- correct GCC page/offsets and CBCR bit 31, with the Linux NoC-FSM and
  hardware-gated exceptions; the vote readback is checked and reported as
  halt-mask bit 5;
- the QUP block is mapped and read only after the clock gate passes;
- GPIO 31 moved to the east tile and its deasserted level is latched before
  the output is enabled, so the reset is not glitched low;
- polling is explicit (`gta4l-touch-poll=1`): the GPIO 80 interrupt and the
  GIC route stay masked, GENI stays in poll-only mode and the board thread
  reads the level; the summary INTID is 259 (DT SPI 227), not 227;
- long protocol delays sleep; the short GENI poll delay is capped and marks a
  fault that fails the transfer;
- stages and the report format are unchanged.

Host gates: `test-gta4l-himax-t1.py` now pins the GCC page, the four halt
offsets, bit 31, the wrapper page, the east reset with the latch order, the
poll-only path and the bounded delays (58 needles + 14 structural controls),
and the protocol simulator still passes 8 scenarios and 4 mutations.

## T1c host build (2026-11-29)

| Item | Value |
| --- | --- |
| Kernel | `c9af273a6e6c4b82831624bab03da21f344f92842512c743b44fb84e56c2c57c` |
| Storage-ABI audit | `out/gta4l/storage-abi-c9af273a` PASS (190 slots, 181 bindings, same ABI addresses) |
| Payload | `aaea1a0542d5bfcc95a0890e4f9190186a382d17bafdb7ab0f564f92d6293699` |
| BOOT | `b4651c00733addc396a6e4e31b230bf11790728678a31f377edf922286c194bf`, 85,688,320 bytes |
| First 4 KiB | `d68106920e414bbfbbf2d2ed9abc905868078019679d544451e70a6a7bfd4479` |
| Preflight | 27/27 at rung `t1-touch`; `t1-touch` gate PASS with 58 needles and 14 controls |
| Payload arguments | T1b list plus `gta4l-touch-poll=1`; HID off, deadline 480, reset opt-in |
| Device state | not written; the owner has not approved a T1c write yet |

Host-only: the storage-ABI audit is a QEMU check of the kernel's IOKit
interface, not a touch or hardware result. The one-boot budget begins only
when the image is written.

Command chain (from `UniXNU-gta4l`):

```sh
PATH="$HOME/bin:$PATH" UNIXNU_TOOLCHAIN=... GTA4L_STORAGE_ABI_DIR=out/gta4l/storage-abi-de074e78 \
  python3.11 ./unixnu build kernel          # in ../UniXNU
python3.11 scripts/audit-gta4l-storage-interface.py --kernel .../kernel.macho \
  --out out/gta4l/storage-abi-c9af273a
python3.11 -B out/gta4l/t1c-touch-qualification/build-and-gate-t1c.py
```

## T1c device write (2026-11-29)

Owner-approved BOOT-only write. Battery 100% (full), TWRP 3.7.1, userdata
unmounted.

- Read-only T1b close-out matched full p69 `0a43e630…`, image `cca6895b…`,
  first 4 KiB `7bde8b73…`, boundaries, RECOVERY/EFS/sec_efs, userdata
  manifest and both vroots.
- Preflight 27/27; BOOT `b4651c00…`, first 4 KiB `d6810692…`, payload
  `aaea1a05…`, kernel `c9af273a…`.
- 20,920 blocks written and read back: image `b4651c00…`, first 4 KiB
  `d6810692…`, last image block `0c78f1b7…`, full p69 `50600e30…` (the
  predicted image plus the unchanged tail), protected partitions, manifest
  and both vroots unchanged.
- Staging removed. **Not booted. The owner starts the single T1c boot; the
  agent never reboots the tablet. Do not flash or boot T1 or T1b again.**

Report: `out/gta4l/t1c-touch-owner-read-evidence/flash-record.json`.

## Owner test routine for the single T1c boot

The 480 s panic is a timer armed by `load_init_program`; it fires on its own.
Do not touch "until the panic". After the Lock Screen appears, run this fixed
routine once, then leave the tablet alone and wait for the panic.

| Step | Action | Expected transition |
| --- | --- | --- |
| 1 | 5 single taps, each held ~0.2 s, ~1 s apart: centre, top-left, top-right, bottom-left, bottom-right | 5 down, 5 up |
| 2 | 3 one-finger drags of ~2–3 cm, then release: left→right, top→bottom, diagonal | 3 down, 3 up |
| 3 | 2 two-finger taps: both fingers down together for ~1 s, then release | 2 down, 2 up, peak 2 contacts |

Expected report if decode works:

- `dn=10 up=10` (5 + 3 + 2), `max=2` from the two-finger taps.
- `ev` well above 10 (drag motion frames), `ck=0`, `raw=0`, `poll` rising
  from the 8 ms thread.
- `last=0/<x>/<y>` after the final release (`last_count` clears; x/y keep the
  last contact).
- HID is off, so iOS sees nothing; taps on the Lock Screen are safe and
  produce no onscreen response.

If `poll=0` and `ev=0`, the probe never reached the event path; the `st`,
`h` and `-10x` marker show where it stopped, and the routine is not the
cause. The probe thread starts at 60 s and the first frame is around 344 s,
so a visible Lock Screen means the event path has had several minutes.

The panic is the report; photograph the full `gta4l t1:` line.

## T1c boot result (2026-11-29): clock gate passed, transport not installed

The owner booted T1c once. The Lock Screen appeared (SpringBoard marker
`st=159/349/350`, first retired frame 350 s), storage `online=1 errors=0`, and
the 480 s deadline panic fired. T1c is consumed.

```
gta4l t1: st=4/-1 id=00000000 r=0/1 m=1/10000 se=1/2
rcg=00100000/80000000 h=0 blob=0 mc=00000000 cc=00000000/00000000 tr=0/0
fw=0000/0000/00 irq=0/0 poll=0 ev=0 dn=0 up=0 ck=0 raw=0 last=0/0/0 max=0
hid=0/0 @kern_exec.c:10676
```

- The T1c fixes worked: `se=1/2` means the SE0 snapshot completed, `h=0`
  means the halt check passed, `m=1/10000` is written only after a successful
  GENI setup and clock program, and stage 4 is entered only after that.
- The failure is `HIMAX_ERR_PARAM` (`-1`): the board glue never called
  `himax_bus_init()`, so the zeroed `gta4l_bus` had no `write_read` callback.
  The first `himax_interface_on()` read returned `-1` before any SPI byte.
  `id=00000000 r=0/1` is therefore not a chip answer, and no reset, sense-on
  or upload was attempted.
- `poll=0 ev=0` only reflects that the event path was never reached; the touch
  routine had no effect on the result.

## T1d: install the transport (2026-11-29)

- `gta4l_himax_run()` now calls `himax_bus_init(&gta4l_bus, &gta4l_io)` after
  `gta4l_himax_spi_init()` succeeds and before `gta4l_himax_identify()`.
- The boot gate adds a `bus-init` needle and checks the call order against
  both neighbours (59 needles + 16 controls), with remove and late-placement
  mutations rejected. The protocol simulator is unchanged and still passes.

## T1d host build and device write (2026-11-29)

| Item | Value |
| --- | --- |
| Kernel | `1eacfbc768117072f8a9534054d637461bc84b16777847ec91bcbd7ab2400f81` |
| Storage-ABI audit | `out/gta4l/storage-abi-1eacfbc7` PASS (190 slots, 181 bindings, same ABI addresses) |
| Payload | `out/gta4l/t1d-touch-owner-read-evidence/payload.img` |
| BOOT | `e6d1feaeb1009d3c9ed5f3debd72adf8d11ec5561fbea07aed47a78ea4f8be39`, 85,688,320 bytes |
| First 4 KiB | `6fbbc731ec20991ef93e0d99125bfd0c0711518d7c368f2207af7bd37643b9c9` |
| Preflight | 27/27 at rung `t1-touch`; gate 59 needles + 16 controls |
| Payload arguments | unchanged from T1c (poll-only, HID off, deadline 480, reset opt-in) |

Owner-approved BOOT-only write. Battery 100% (full), TWRP 3.7.1, userdata
unmounted.

- Read-only T1c close-out matched full p69 `50600e30…`, image `b4651c00…`,
  first 4 KiB `d6810692…`, boundaries, RECOVERY/EFS/sec_efs, userdata
  manifest and both vroots.
- 20,920 blocks written and read back: image `e6d1feae…`, first 4 KiB
  `6fbbc731…`, last image block `0c78f1b7…`, full p69 `f74c8f18…` (the
  predicted image plus the unchanged tail), protected partitions, manifest
  and both vroots unchanged.
- Staging removed. **Not booted. The owner starts the single T1d boot; the
  agent never reboots the tablet. Do not boot T1, T1b or T1c again.**

Report: `out/gta4l/t1d-touch-owner-read-evidence/flash-record.json`.

## T1d boot result (2026-11-29): transport installed, safe mode timed out

The owner booted T1d once. The Lock Screen appeared (SpringBoard marker
`st=160/350/352`, first retired frame 352 s), storage reported
`online=1 errors=0 recov=0 offline=0`, and the 480 s deadline panic fired.
T1d is consumed; do not boot it again.

```
gta4l t1: st=4/-6 id=00000000 r=0/1 m=1/10000 se=1/2
rcg=00100000/80000000 h=0 blob=0 mc=00000000 cc=00000000/00000000 tr=0/0
fw=0000/0000/00 irq=0/0 poll=0 ev=0 dn=0 up=0 ck=0 raw=0 last=0/0/0 max=0
hid=0/0 @kern_exec.c:10676
```

- The `himax_bus_init()` call worked: the error changed from `-1` (no
  callbacks) to `-6` (`HIMAX_ERR_TIMEOUT`).
- On the no-reset path the only `-6` before the ID read is
  `himax_safe_mode()` exhausting its tries. A failed GENI transfer becomes
  `-2`, so every SPI command in that loop reported success.
- The driver discarded the state byte and the `CONTI`/`INCR4` readbacks, so
  the line cannot distinguish an all-zero bus, an all-`0xFF` bus and a
  controller that answers but refuses safe mode. `id=00000000` is still not a
  chip answer because the ID read comes after safe mode.
- Not reached: software reset, the opt-in GPIO 31 pulse, blob, upload,
  events. The touch routine had no effect on the result.

## T1e: single-window writes and captured state (2026-11-29)

T1e keeps the payload, deadline, mode 1, poll-only path, HID-off default,
reset order and clock gate unchanged. It changes only the write framing and
the diagnostic capture:

- Every `write_reg`/`write_addr` call builds `F2, register, [address], data`
  in one buffer and issues one GENI command, matching the Arch port's
  `spi_write()` shape. T1d sent the header and the payload as two commands
  joined by `GENI_M_PARAM_FRAGMENTATION`; if chip select dropped between them,
  the password and AHB-address writes never landed, which produces exactly
  "every transfer succeeds, state never changes".
- Detection uses 16 tries 10 ms apart, 20 ms after the stop, with TCON
  release and ADC reset. The 6-try/5-ms timing stays on the upload path.
- The interface is woken with the Arch 1-byte `CONTI` read before safe mode;
  the last `CONTI`/`INCR4` readbacks are recorded instead of discarded.
- Up to five ID reads follow a successful safe mode; the last value is kept.
- The `gta4l t1:` line gains `ci=<conti>/<incr4>`,
  `sm=<first state>/<last state>/<tries>` and
  `gs=<irq>/<status>/<snapshot valid>`. All existing fields, the slot-345
  guard and the S5z20 `cf=` capture are unchanged. The line is rendered into
  its own 768-byte buffer in the deadline panic; its worst-case format width
  is 597 characters, so it cannot truncate the S5z26 line or be truncated by
  it.
- Host gate: 68 needles and 20 structural controls (single-window writes,
  detect timing, CONTI wake order, state capture, report budget and buffer).
  The protocol simulator adds 12 scenarios, including a bus model that drops
  chip select between the header and payload, 16 x 10 ms detect timing, the
  interface readbacks and the ID retry.

Reading the T1e line:

| Observation | Meaning / next |
| --- | --- |
| `st` 4 with `id=..2e1083`, then 7+ | framing fixed; descriptor and upload next |
| `st=4/-6`, `sm=` a plausible non-`0C` state | controller answers but refuses safe mode; try the software reset or the opt-in GPIO pulse before detect |
| `st=4/-6`, `sm=00000000/00000000`, `ci=00/00` | MISO idle low: no response; check CS/pinmux/mode and the GPIO 0-3 function |
| `st=4/-6`, `sm=ffffffff/ffffffff`, `ci=ff/ff` | MISO idle high: the chip is not driving; same checks, plus whether the touch block needs the reset pulse first |
| `st=4/-2` with `gs=` valid | GENI transfer failure; decode the snapshot before looking at the SE0 clock |
| `st=4/-3` | wrong ID read back; framing or mode |

## T1e host build and preflight (2026-11-29)

| Item | Value |
| --- | --- |
| Kernel | `42cdf6b615062e033c7c2dc6694a203588c14e4d339e581da1c32682b4f21358`, 52,174,848 bytes |
| Storage-ABI audit | `out/gta4l/storage-abi-42cdf6b6` PASS (190 slots, 181 bindings, same ABI addresses) |
| Payload | `8c1474fc3c02945c27864cfa829087da6ba5c6e8d967d23ac114a94b7a73d630` |
| BOOT | `e6af0d10b8a423a9f46022aa99a21daed0fe3809397f709ae7e7474587aec3ea`, 85,688,320 bytes |
| First 4 KiB | `b2c147d6e577073115d567338fca3bab0e87d56976b157058a216c3d0f0dca39` |
| Preflight | 27/27 at rung `t1-touch`; gate 68 needles + 20 controls; simulator 12 scenarios + 4 mutations |
| Payload arguments | unchanged from T1d: `gta4l-deadline=480`, `gta4l-touch=1`, mode 1, HID off, poll-only, reset opt-in, run-cache off |

The kernel contains the new `ci=`, `sm=` and `gs=` format, the 64 KiB write
frame and one `geni_spi_transfer` call in each of `gta4l_himax_write_reg` and
`gta4l_himax_write_addr`. No device write has been made. The worst-case t1
format width is 597 characters in its own 768-byte buffer.

Result: `out/gta4l/t1e-touch-owner-read-evidence/t1e-image-result.json`;
qualification logs: `out/gta4l/t1e-touch-host-qualification-20261129/`.

## T1e device write (2026-11-29)

Owner-approved BOOT-only write. Battery 100% (full), TWRP 3.7.1, userdata
unmounted, no backup files.

- Read-only T1d close-out matched full p69 `f74c8f18…`, image `e6d1feae…`,
  first 4 KiB `6fbbc731…`, boundaries, RECOVERY/EFS/sec_efs, userdata
  manifest and both vroots.
- 20,920 blocks written and read back: image `e6af0d10…`, first 4 KiB
  `b2c147d6…`, last image block `0c78f1b7…`, full p69 `39b7a019…` (the
  predicted image plus the unchanged tail), protected partitions, manifest
  and both vroots unchanged.
- Staging removed. **Not booted. The owner starts the single T1e boot; the
  agent never reboots the tablet. Do not boot T1, T1b, T1c or T1d again, and
  do not boot T1e twice.**

Report: `out/gta4l/t1e-touch-owner-read-evidence/flash-record.json`.

## T1e boot result (2026-11-29): MISO never driven

The owner booted T1e once. The Lock Screen appeared (first retired frame
349 s), storage stayed clean, and the 480 s deadline panic fired. T1e is
consumed; do not boot it again.

```
gta4l t1: st=4/-6 id=00000000 r=0/1 m=1/10000 se=1/2
rcg=00100000/80000000 h=0 blob=0 mc=00000000 cc=00000000/00000000 tr=0/0
fw=0000/0000/00 irq=0/0 poll=0 ev=0 dn=0 up=0 ck=0 raw=0 last=0/0/0 max=0
hid=0/0 ci=ff/ff sm=ffffffff/ffffffff/16 gs=00000000/00000000/0
```

- `gs=…/0` means no GENI transfer failed; every command completed.
- `ci=ff/ff` and `sm=ffffffff/ffffffff/16` mean every read byte, through all
  16 detect tries, was `0xFF`. MISO floats and our GPIO 0-3 pull-up holds it
  high: the controller never answers. A mode error normally garbles bits; a
  constant `0xFF` means the command is not recognised, or the chip is held
  in reset, or chip select never reaches it.
- The single-window write change is therefore untested; there is no readback
  to judge it by.
- `id=00000000` is still not a chip answer because the ID read comes after
  safe mode.
- The T1e identify path returned on the safe-mode timeout, so the software
  reset and the GPIO 31 pulse never ran even with `gta4l-touch-reset=1`.
  This was a code-order bug, not a hardware result.

## T1f: mode 3, pin snapshot and a real reset fallback (2026-11-29)

Cross-reference (behaviour only, no code copied): the vendor `hxchipset`
driver TWRP runs forces `SPI_MODE_3` at probe (`himax_platform.c:1226`) and
ignores the DT `spi-cpha`, so TWRP has always used mode 3. The Arch driver
also sets mode 3, and its panel driver resets the TDDI before touch starts.
The "TWRP uses mode 1" decision was based on the DT property, which the live
driver overrides. A wrong clock polarity makes the slave mis-frame `F3` and
never drive MISO, which matches T1e's constant `0xFF`.

T1f changes:

- Payload mode 3 (`gta4l-touch-spimode=3`); the driver default is also 3.
  Mode 1 remains accepted only as a diagnostic fallback.
- Read-only TLMM snapshot of GPIO 0-3, 31 and 80 **before** the first pin
  write (`pin=<ctl0>…/<io0>…`). GPIO 31 low means the controller is held in
  reset by the bootloader.
- GENI internal loopback after SPI setup (`lb=<pass>/<rx>`), separating the
  SoC receive path from the chip.
- Detection attempts are recorded separately:
  - `p0=`: mode 3, no reset.
  - `p2=`: after the vendor-style GPIO 31 pulse (20 ms low / 50 ms high),
    now reached on a safe-mode timeout, not only after an ID mismatch.
  - software reset stays between them only when the bus is alive and the ID
    is wrong.
- The t1 line is rendered into its own 1024-byte panic buffer; the
  worst-case format width is 874 characters.
- Unchanged: single-window writes, poll-only, HID off, deadline 480, clock
  gate, GCC/TLMM corrections, firmware binding, no RCG writes.

Host gate: 73 needles and 25 structural controls, including mode 3, the
pre-init snapshot, loopback order, the p0 fall-through and the reset-before-p2
order. The protocol simulator is unchanged (the protocol layer did not
change).

## T1f host build and preflight (2026-11-29)

| Item | Value |
| --- | --- |
| Kernel | `423ebce4a75271a20c0cdf4975137471727f0346a358cc8118826d347c90f9cb`, 52,174,848 bytes |
| Storage-ABI audit | `out/gta4l/storage-abi-423ebce4` PASS (190 slots, 181 bindings, same ABI addresses) |
| Payload | `e084ef26f1aef33b9fb6a5db5050ab9a1c89ee59670df37b3f7cd06165aa31b0` |
| BOOT | `035bd613407f31a42a023d886e2c18fab9b4698a90013b7a0a773c368082d293`, 85,688,320 bytes |
| First 4 KiB | `ed5af65549c913e983ecf248e1d0450ab19083b7c1042058f51fc4430b73ba79` |
| Last image block | `0c78f1b7f84cba6d89c4c490a2eaa3bcb49a9b1a697e5019309d65f5732b3730` |
| Preflight | 27/27 at rung `t1-touch`; gate 73 needles + 25 controls |
| Payload arguments | `gta4l-deadline=480`, `gta4l-touch=1`, `gta4l-touch-spimode=3`, HID off, poll-only, reset opt-in, run-cache off |

The kernel contains the mode-3 argument, the `pin=`, `lb=`, `p0=` and `p2=`
format, and the vendor-style reset fall-through. No device write has been
made. The worst-case t1 format width is 874 characters in its own 1024-byte
buffer.

Result: `out/gta4l/t1f-touch-owner-read-evidence/t1f-image-result.json`;
qualification logs: `out/gta4l/t1f-touch-host-qualification-20261129/`.

## T1f device write (2026-11-29)

Owner-approved BOOT-only write. Battery 100% (full), TWRP 3.7.1, userdata
unmounted, no backup files.

- Read-only T1e close-out matched full p69 `39b7a019…`, image `e6af0d10…`,
  first 4 KiB `b2c147d6…`, boundaries, RECOVERY/EFS/sec_efs, userdata
  manifest and both vroots.
- 20,920 blocks written and read back: image `035bd613…`, first 4 KiB
  `ed5af655…`, last image block `0c78f1b7…`, full p69 `48260df2…` (the
  predicted image plus the unchanged tail), protected partitions, manifest
  and both vroots unchanged.
- Staging removed. **Not booted. The owner starts the single T1f boot; the
  agent never reboots the tablet. Do not boot T1, T1b, T1c, T1d or T1e
  again, and do not boot T1f twice.**

Report: `out/gta4l/t1f-touch-owner-read-evidence/flash-record.json`.

## T1f boot result (2026-11-29): controller up, event line missed

The owner booted T1f once and performed the routine. The Lock Screen appeared
(first retired frame 354 s), storage stayed clean, and the 480 s deadline
panic fired. T1f is consumed; do not boot it again.

```
gta4l t1: st=11/0 id=002e1083 r=0/1 m=3/10000 se=1/2 rcg=00100000/80000000
h=0 blob=6 mc=00000000 cc=eabe6523/eabe6523 tr=1/1 fw=8403/3307/34
irq=0/0 poll=47055 ev=1 dn=1 up=0 ck=0 raw=0 last=1/588/1023 max=1
hid=0/0 ci=31/11 sm=00000005/0000000c/1 gs=00000000/00000000/0
pin=00000003/00000003/00000003/00000203/000003c3/00000000
00000001/00000001/00000001/00000003/00000003/00000000 lb=1/a55a3cc3
p0=31/11/00000004/0000000c/1 p2=00/00/00000000/00000000/0
```

- Mode 3 was the fix: the real HX83102E ID read at p0 with no reset. Safe
  mode succeeded on the first try; p2 never ran.
- Upload passed first try: main CRC 0, config hardware CRC `eabe6523` equals
  software, version `8403/3307/34` matches TWRP and the blob. Stage 11.
- `lb=1/a55a3cc3` and `pin=` show the SoC side is fine. The bootloader leaves
  GPIO 0-2 as plain GPIO inputs and GPIO 3 (CS) as a GPIO output high, so the
  `qup0` remux is required. GPIO 31 is a driven-high output (reset released).
  GPIO 80 is a plain input and read low at handoff.
- Only one valid contact report for the whole routine (`ev=1 dn=1 up=0`),
  near the screen centre. HID was off by design.

### Read-only TWRP measurement (owner-approved, no writes)

| Check | Result |
| --- | --- |
| `/proc/interrupts` | `msmgpio 80 Edge himax_tp` |
| Live DT | `himax,irq-gpio` TLMM 80 (flags `0x2008`), `himax,rst-gpio` TLMM 31, 10 MHz, `report_type` 1 |
| Input device | `himax-touchscreen`, X 0..1199, Y 0..1999, 10 slots |
| Idle 10 s | 0 interrupts |
| 25 s capture (3 taps, 1 slow drag, 1 two-finger tap) | 219 interrupts, 216 `SYN_REPORT`, 10 contact starts and 10 ends, ~9-15 ms apart |

The line pulses once per report and is not held low until read. The T1f
poller sampled the level every 8 ms, so it caught one report by chance. It
also tested bit 0 of the TLMM IO register (the output latch), not bit 1 (the
pad input). Both are fixed in T1g.

## T1g: latch the edge, count every outcome, compact success line (2026-11-29)

- Poll-only programs GPIO 80 `INTR_CFG` for falling-edge detection with raw
  status on and the CPU enable bit clear, then clears `INTR_STATUS`. The
  poll thread reads and acks the latch, so a pulse shorter than the poll
  period is not lost. No GIC route is added.
- The service path uses pad input bit 1 for the active-low level, drains up
  to four reports per pass, and counts `eg=` latched edges, `lo=` low samples,
  `rd=` reads, `re=` read errors, `de=` decode errors, `z=` all-zero reports,
  `x=` vendor exception patterns (`EB`/`EC`/`ED`/`EE`), `hd=` the last
  point-count/checksum bytes and `fb=` fallback reads.
- After ~96 ms with no latch and no low line, the poll thread reads once and
  counts a valid non-empty report as `fb=`.
- On success (`st >= 7`) the panic line is compact:
  `st/id/fw/cc` plus the event counters, so it fits the remaining screen row.
  The full identification form returns automatically when a boot fails before
  stage 7. The S5 lines, slot-345 guard and S5z20 `cf=` are untouched.
- The optional IRQ path now uses the same falling edge instead of level-low.

The protocol simulator is unchanged (the protocol layer did not change).
Host gate: 80 needles and 28 structural controls; compact line 431 characters,
verbose 874, both inside the 1024-byte buffer.

## T1g host build and device write (2026-11-29)

| Item | Value |
| --- | --- |
| Kernel | `fa834868c8858b74fee690ef4f51e13ffabf2fb466174aca15d86991e156b8e6`, 52,174,848 bytes |
| Storage-ABI audit | `out/gta4l/storage-abi-fa834868` PASS (190 slots, 181 bindings, same ABI addresses) |
| Payload | `35dad1f571f8866fe69bdd8bea999a7496f81cb8bd68525ad62b027e3e58c3f7` |
| BOOT | `549ab64a2d16571c4384aa28de4e440479b4b1d36dc371ac4dbc9b625438f2ac`, 85,688,320 bytes |
| First 4 KiB | `ed1b75eae3fae3ef4cc36a9cf9e8842de6c525a82d834d5fba5196cd02c38392` |
| Last image block | `0c78f1b7f84cba6d89c4c490a2eaa3bcb49a9b1a697e5019309d65f5732b3730` |
| Preflight | 27/27 at rung `t1-touch`; gate 80 needles + 28 controls |

Owner-approved BOOT-only write. Battery 100% (full), TWRP 3.7.1, userdata
unmounted, no backup files.

- Read-only T1f close-out matched full p69 `48260df2…`, image `035bd613…`,
  first 4 KiB `ed5af655…`, boundaries, RECOVERY/EFS/sec_efs, userdata
  manifest and both vroots.
- 20,920 blocks written and read back: image `549ab64a…`, first 4 KiB
  `ed1b75ea…`, last image block `0c78f1b7…`, full p69 `b2639bf6…` (the
  predicted image plus the unchanged tail), protected partitions, manifest
  and both vroots unchanged.
- Staging removed. **Not booted. The owner starts the single T1g boot; the
  agent never reboots the tablet. Do not boot T1, T1b, T1c, T1d, T1e or T1f
  again, and do not boot T1g twice.**

Report: `out/gta4l/t1g-touch-owner-read-evidence/flash-record.json`.

## T1g boot result (2026-11-29): events decoded; one IO bit still wrong

The owner booted T1g once and performed the routine. The Lock Screen
appeared (first retired frame 349 s), storage stayed clean, and the 480 s
deadline panic fired. T1g is consumed; do not boot it again.

```
gta4l t1: st=11/0 id=002e1083 fw=8403/3307/34 cc=eabe6523/eabe6523
poll=44955 ev=236 dn=13 up=13 max=3 last=0/386/912 ck=8 raw=0 hid=0/0
eg=240 lo=224752 rd=179820 re=0 de=0 z=179576 x=0 hd=0000 fb=0
```

- The edge latch and the event path work: 236 valid events, 13 down and 13
  up transitions, `max=3`, `eg=240` close to `ev`, and no read, decode or
  exception errors. `fb=0`, so the fallback was never needed.
- 13 downs/ups for 10 touch sequences is three extra transitions, and
  `max=3` is one finger more than the two-finger taps. Eight checksum
  failures (`ck=8`) also appeared.
- `lo=224752` (~5 per poll) and `rd=179820` (~4 per poll) show the level test
  was wrong: SM6115 `pinctrl-sm6115.c` has `in_bit = 0` and `out_bit = 1`
  (the opposite of the T1g comment). The service therefore saw "low" on
  every pass and read four reports each time; almost every read was zero
  (`z=179576`). The extra reads can tear a report while the controller is
  updating it, which explains the checksum failures and probably the extra
  transitions.

## T1h: use the pad input bit (2026-11-29)

One change: the level test uses IO bit 0 (`in_bit`) instead of bit 1
(`out_bit`). Idle passes then do no read, each latched edge reads one report,
and `lo=` becomes meaningful. Everything else is unchanged: edge latch, the
counters, the fallback, the compact success line, mode 3, HID off, deadline
480 and the fixed routine.

Expected T1h: `rd` close to `ev`, `z` small, `ck` at or near zero, `dn` and
`up` close to the number of contact sequences, `max=2`. If the checksum
failures persist with one read per edge, the next step is a single retry of a
bad report before counting it.

## T1h host build and preflight (2026-11-29)

| Item | Value |
| --- | --- |
| Kernel | `f45f37185330472ea66753bafe1a119a67dc93b1e8a65ea06ed4f751c4742ad2`, 52,174,848 bytes |
| Storage-ABI audit | `out/gta4l/storage-abi-f45f3718` PASS (190 slots, 181 bindings, same ABI addresses) |
| Payload | `c6e33f689a8dddb67f6c3a6313b1b7b319ff15e55e82eaacdb4742da54340981` |
| BOOT | `8219f7fd53d8eff95313f40ec3fca6af2d6ba4e276479fe745d9d4e9f44672b7`, 85,688,320 bytes |
| First 4 KiB | `f876f391a498b1bb8d7b878f01ad83451f0892c3e035890f78f39f3b544203ac` |
| Preflight | 27/27 at rung `t1-touch`; gate 80 needles + 28 controls |

Only the level-test bit changed from T1g; all other code, arguments and
diagnostics are identical. No device write has been made.

## T1h device write (2026-11-29)

Owner-approved BOOT-only write. Battery 93%, TWRP 3.7.1, userdata unmounted,
no backup files.

- Read-only T1g close-out matched full p69 `b2639bf6…`, image `549ab64a…`,
  first 4 KiB `ed1b75ea…`, boundaries, RECOVERY/EFS/sec_efs, userdata
  manifest and both vroots.
- 20,920 blocks written and read back: image `8219f7fd…`, first 4 KiB
  `f876f391…`, last image block `0c78f1b7…`, full p69 `64ecbd2f…` (the
  predicted image plus the unchanged tail), protected partitions, manifest
  and both vroots unchanged.
- Staging removed. **Not booted. The owner starts the single T1h boot; the
  agent never reboots the tablet. Do not boot T1, T1b, T1c, T1d, T1e, T1f or
  T1g again, and do not boot T1h twice.**

Report: `out/gta4l/t1h-touch-owner-read-evidence/flash-record.json`.

## T1h boot result (2026-11-29): the event path is clean

The owner booted T1h once and ran the routine. The compact line reported
`dn=10 up=10 max=2`, `eg=252`, `ev=252`, `ck=0`, `rd=4138`, `z=3886`,
`re=de=x=fb=0`. All ten contact sequences and both two-finger taps were
captured, with no stuck transition and no errors. HID was off, so this is a
driver-level result. T1h is consumed; do not boot it again.

## T2: touch to HID (2026-11-29)

The T2 image links the pinned ShengHidInput consumer and starts it only when
`gta4l-touch-hid=1`:

- `package/NativeHidInput.cpp` is an unchanged copy of ShengHidInput
  `71a40e76` (BSD-2-Clause-Patent), vendored because the catalog component
  depends on ShengNovatekTouch and the shared builder expects a sheng
  reference candidate.
- `package/Gta4lHidProbe.cpp` is adapted from OddlyLabs/unixnu-fuxi
  `FuxiHidProbe.cpp` (BSD-2-Clause-Patent). It loads IOHIDFamily and
  IOHIDEventDriver, waits for IOHIDResource, registers NativeHidInput's
  metaclass, starts the device and publishes Built-In, DisplayIntegrated and
  Digitizer/Touch Screen on the matched event service.
- `scripts/build-gta4l-hid-input.py` binds the original IOHIDDevice methods
  with `scripts/gta4l_hid_abi.py` (IOHIDFamily-2031.120.4, 207 slots, 56
  original methods, three pinned instruction sequences). The final-kernel
  check is `scripts/check-gta4l-hid-abi.py`.
- The board producer publishes a dense list of valid physical slots, keeps
  the slot as the contact ID, scales X to 0..30479 and Y to 0..20319, and
  notifies the consumer after the hardware lock is released.
- T2 payload arguments: `gta4l-touch-hid=1`, `sheng-touch-hid=1` (the
  consumer's digitizer gate), `dk=0` (disable DriverKit HID matching), and
  no `gta4l-deadline`. Mode 3, poll-only, reset opt-in and the run-cache
  default are unchanged.
- `gta4l-touch-hid=0` remains the board default and the T1 gate expectation.

## T2 host build and preflight (2026-11-29)

| Item | Value |
| --- | --- |
| Kernel | `336d6ae717f82b5022b78b78b635b7d1baec95a61f0ab607c0fe8b8fad4e5160` |
| Storage-ABI audit | `out/gta4l/storage-abi-336d6ae7` PASS (190 slots, 181 bindings, same ABI addresses) |
| HID ABI | `scripts/check-gta4l-hid-abi.py` PASS (207 slots, 56 original methods, 3 code points) |
| Payload | `1d77acf2a702e8558471b904846afe0b77d9135a015694fe67e316a43e0f4c90` |
| BOOT | `67a7d6d50c1eacdee03f7cf13f8e4393baf186462eacfbe41e0c0090c0c08626`, 85,688,320 bytes |
| First 4 KiB | `a867dce351a0a419e0d1bd8e50ccdbc1a871ced167dd7155760b31c9ff5bfff7` |
| Last image block | `0c78f1b7f84cba6d89c4c490a2eaa3bcb49a9b1a697e5019309d65f5732b3730` |
| Preflight | 29/29: the 27 shared gates plus `t2-touch` and `t2-hid-abi` |
| Arguments | `gta4l-touch=1`, `gta4l-touch-spimode=3`, `gta4l-touch-hid=1`, `gta4l-touch-poll=1`, `gta4l-touch-reset=1`, `sheng-touch-hid=1`, `dk=0`, no `gta4l-deadline` |

No device write has been made. The HID archive builds with 10 own
NativeHidInput slots and 52 original imports bound; the board probe and the
dense-slot producer are linked.

## T2 device write (2026-11-29)

Owner-approved BOOT-only write. Battery 96%, TWRP 3.7.1, userdata unmounted,
no backup files.

- Read-only T1h close-out matched full p69 `64ecbd2f…`, image `8219f7fd…`,
  first 4 KiB `f876f391…`, boundaries, RECOVERY/EFS/sec_efs, userdata
  manifest and both vroots.
- 20,920 blocks written and read back: image `67a7d6d5…`, first 4 KiB
  `a867dce3…`, last image block `0c78f1b7…`, full p69 `1886bfd2…` (the
  predicted image plus the unchanged tail), protected partitions, manifest
  and both vroots unchanged.
- Staging removed. **Not booted. The owner starts the single T2 boot. This
  image has no deadline panic; judge it by the screen. Do not boot T1, T1b,
  T1c, T1d, T1e, T1f, T1g or T1h again, and do not boot T2 twice.**

Report: `out/gta4l/t2-touch-owner-read-evidence/flash-record.json`.

## T2 result and T3a frequency test (2026-11-29)

T2 booted once. Touch, taps, drags and gestures work; taps land at the
touched position. Multi-touch looked plausible but the whole UI is very slow
(no GPU), so it was not judged properly. T2 is consumed.

The T2 payload did not include `gta4l-cpufreq=1`, so the A73 pair stayed at
its 300 MHz floor. T3a is payload-only and adds the S5z36 frequency lever:

| Item | Value |
| --- | --- |
| Kernel | `336d6ae7…` unchanged; storage audit and HID ABI reused |
| Payload | `fda8aa7502ade8ed0076a21066d587f43e9a152673e69b6e59b3f205547486ef` |
| BOOT | `12983f9f6462eac66ab788ca8179d56d3234e8a3c849f91d797ff452127edee7`, 85,688,320 bytes |
| First 4 KiB | `76299cd891ef2c7e660851dcdc33e88dd6966acbe49a341033334282549797a2` |
| Preflight | 29/29 |
| Arguments | T2 args plus `gta4l-cpufreq=1`; still no `gta4l-deadline` |

No device write has been made.

## T3a device write (2026-11-29)

Owner-approved BOOT-only write. Battery 90%, TWRP 3.7.1, userdata unmounted,
no backup files.

- Read-only T2 close-out matched full p69 `1886bfd2…`, image `67a7d6d5…`,
  first 4 KiB `a867dce3…`, boundaries, RECOVERY/EFS/sec_efs, userdata
  manifest and both vroots.
- 20,920 blocks written and read back: image `12983f9f…`, first 4 KiB
  `76299cd8…`, last image block `0c78f1b7…`, full p69 `ca78c6f5…` (the
  predicted image plus the unchanged tail), protected partitions, manifest
  and both vroots unchanged.
- Staging removed. **Not booted. The owner starts the single T3a boot. This
  image has no deadline panic; compare responsiveness with T2 and retry
  multi-touch. Do not boot T1 through T1h again, and do not boot T2 or T3a
  twice.**

Report: `out/gta4l/t3-touch-owner-read-evidence/flash-record.json`.
