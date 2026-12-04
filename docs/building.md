# Building gta4l

This page takes a new machine from clean checkouts to a flashable diagnostic
boot image. The shared steps follow UniXNU [Building](https://unixnu.com/building);
only the gta4l additions are described here. Paths are relative to the
directory that holds the four checkouts listed in the README.

## 1. Host

- Linux x86_64 with glibc is the tested host (AlmaLinux 9). UniXNU also
  supports macOS; the Data-seed tools in section 6 require macOS and root.
- `python3` must be Python 3.11 or later (`tomllib`). If the distribution
  `python3` is older, put a `python3` shim for 3.11 first in `PATH`.
- UniXNU Linux toolchain: run `scripts/linux/setup-toolchain.py --print-packages`,
  then `sudo scripts/linux/setup-toolchain.py [PREFIX]` from `UniXNU/`. The
  default prefix is `/opt/unixnu-linux`; export `UNIXNU_TOOLCHAIN=PREFIX` for
  any other prefix. The toolchain's `iig` links the host libclang, so rerun the
  installer after the host LLVM major version changes.
- `qemu-system-aarch64`, a 64 MiB AArch64 UEFI pflash image and `llvm-dwarfdump`
  for the storage-ABI audit (section 4). Set `QEMU_EFI` to the image, for
  example `/usr/share/edk2/aarch64/QEMU_EFI-pflash.raw` from the
  `edk2-aarch64` package (the audits so far used SHA-256 `437410e5…`).
- `dtc`/`fdtget`/`fdtput`, `mtools` and `lzfse` for payload and boot images
  (installed by the toolchain script on Linux).
- PyYAML for `python3` (or Ruby) to run `scripts/test-gta4l-workflow.py`.

## 2. Sources and the IPSW

```sh
cd UniXNU
./unixnu defconfig gta4l_defconfig -D ../UniXNU-gta4l
./unixnu fetch -D ../UniXNU-gta4l          # submodules, feeds, unixnu.lock
./unixnu ipsw fetch -D ../UniXNU-gta4l     # the IPSW members board.toml lists
./unixnu status --json -D ../UniXNU-gta4l  # check revisions, overrides, patch order
./unixnu tree -D ../UniXNU-gta4l
```

The output directory is `UniXNU/out/gta4l/ipados-17.7.11-21H461/gta4l/`
(`$OUT` below). `fetch` checks out the submodule gitlinks recorded in
`gta4lunix/UniXNU`; `status` should report no local overrides.

## 3. Board inputs

The kernel archive builders read these files from the ignored `out/gta4l/`
directory of this repository. None of them may be committed: they contain
vendor firmware, Apple code or signatures made with a private key.

| Input | Path | Produce it with |
| --- | --- | --- |
| Touch firmware | `out/gta4l/firmware-hx83102e/Himax_firmware_djn_jdi.bin` (131,072 bytes, SHA-256 `bb4ae597…`) | Copy `/vendor/firmware/Himax_firmware_djn_jdi.bin` from the tablet's stock vendor partition (read-only, for example `adb pull` in TWRP). The builder checks the hash. |
| VerifiedRoot windows | `out/gta4l/s5-policies/` (`Gta4lEmmcBlockPolicies.h`, `objects/OS.vroot`, `objects/SystemOS.vroot`) | `python3 scripts/build-gta4l-window-policies.py --image $OUT/userdata/userdata-root.img --key-dir KEYDIR --output out/gta4l/s5-policies`; add `--generate-key` once to create the owner key in `KEYDIR`. Build the userdata image first with `./unixnu build userdata`. Keep `KEYDIR` private and outside every repository. |
| Storage-ABI audit | any directory, passed as `GTA4L_STORAGE_ABI_DIR` | `python3 scripts/audit-gta4l-storage-interface.py --kernel $OUT/kernel/kernel.macho --out out/gta4l/storage-abi-<sha12> --qemu qemu-system-aarch64 --firmware "$QEMU_EFI"` |
| Legacy display reference | `out/gta4l/legacy-class-reference/` (`native-owner-mobile-graphics-candidate.{macho,json}`, `gdb-stop.json`) | One reference serves every kernel of this OS build. Copy it from a maintainer. It was recorded once from a board kernel with a QEMU TCG metaclass stop (commit `df8b594`). |

The signed windows are installation state: the tablet's userdata must carry
the same `OS.vroot` and `SystemOS.vroot` objects that the kernel embeds.
A kernel signed with a different key cannot read another installation's root.

## 4. Kernel

The eMMC block archive binds its vtable against a storage-ABI audit of the
*previous* kernel at `$OUT/kernel/kernel.macho`, and the audit candidate must
match that file. A new machine therefore builds twice:

```sh
cd UniXNU
# Pass 1: no compile records yet, so the block builder links a bootstrap stub.
./unixnu build kernel -D ../UniXNU-gta4l -j"$(nproc)"
# Audit the pass-1 kernel in QEMU.
python3 ../UniXNU-gta4l/scripts/audit-gta4l-storage-interface.py \
  --kernel "$OUT/kernel/kernel.macho" \
  --out ../UniXNU-gta4l/out/gta4l/storage-abi-pass1 \
  --qemu qemu-system-aarch64 --firmware "$QEMU_EFI"
# Pass 2: link the real block adapter against that audit.
GTA4L_STORAGE_ABI_DIR=../UniXNU-gta4l/out/gta4l/storage-abi-pass1 \
  ./unixnu build kernel -D ../UniXNU-gta4l -j"$(nproc)"
# Audit the final kernel; the preflight requires an audit of the exact kernel.
python3 ../UniXNU-gta4l/scripts/audit-gta4l-storage-interface.py \
  --kernel "$OUT/kernel/kernel.macho" \
  --out ../UniXNU-gta4l/out/gta4l/storage-abi-final \
  --qemu qemu-system-aarch64 --firmware "$QEMU_EFI"
```

Later builds only need the second and third steps, with
`GTA4L_STORAGE_ABI_DIR` pointing at the audit of the kernel currently in
`$OUT/kernel/`. The block ABI (190 slots) is unchanged by board code, so an
older audit's addresses stay valid for the bindings, but the candidate hash
must match.

Post-link checks: `scripts/check-gta4l-hid-abi.py` (HID vtable, 207 slots)
and `scripts/check-gta4l-legacy-display.py` (display family unchanged).

## 5. Firmware and the baseline boot image

```sh
./unixnu build firmware --uefi ../Mu-Silicium -D ../UniXNU-gta4l
```

This builds `Platforms/Samsung/gta4lPkg` from `gta4lunix/Mu-Silicium` with the
board's `[firmware]` values; `scripts/prepare-gta4l-boot-dtb.py` stages the
boot DTB. The diagnostic packager in section 6 keeps the header, firmware,
BootShim and DTB of a *baseline* boot image byte for byte and replaces only
the ramdisk. Make a baseline once with `./unixnu build payload` and
`./unixnu bootimg`; pass its hash and size to the packager with
`--baseline-sha256` and `--baseline-bytes`. The release payload is too large
for BOOT, so the baseline itself is never flashed. The current baseline
carries firmware `1e8a3132…` and DTB `dc4c719d…`.

## 5a. Firmware artifacts and build paths

The firmware links each module's PDB path into its PE debug data, so an FD
built in a personal checkout carries that checkout's absolute path and is
printed by the panic screen. Build the firmware somewhere neutral before
sharing the volume: a container whose workspace is `/src` (or any path with
no user or host component) produces an FD with no personal path. A build in
`/src` with the published sources produced 86 modules, byte-identical
`SdccDxe` (4084bbc7), `PmicDxe` (db541f63) and `SPMI` (50be2e1a) modules, and
no home, `/run/media` or user name anywhere in the file. Only debug data
differs from a build at another path.

## 5b. The board probe patcher

`[payload] entry_probe_script` names the board's own
`scripts/patch-gta4l-entry-probe.py`, which applies the stage bars and the
panic screen. It is board-owned because its stage-2 paint must stay small
enough for the panic screen in the same cave; upstream's larger paint
produced a kernel that crashed at handoff. `scripts/test-gta4l-probe-output.py`
fails if the patcher is not deterministic, edits outside a cave-sized window,
or changes the pinned output of a kernel that booted.

## 6. Diagnostic image

### Per-installation inputs

| Input | Source |
| --- | --- |
| Unique chip ID | 8 hex digits from the tablet. It is baked into the image, so never commit or publish it. |
| Trust cache | `scripts/fetch-gta4l-trust-inputs.py --output DIR` (HTTP range reads of the public IPSW), then `scripts/build-gta4l-original-trust.py --manifest … --static … --system … --output original-static-system.bundle`. Expected SHA-256 `7416ca4f…`. Passed as `--owner-trust-cache`. |
| Data seed | Packed 1 GiB Data image whose volume UUID equals `CONFIG_XNU_OWNER_DATA_VOLUME_UUID` in `configs/gta4l_defconfig`. Get the current seed (encoded SHA-256 `9f652bad…`), its `seed.json`, `seed-build.json` and Skip-Setup additions from a maintainer. To regenerate it, use the macOS tools `scripts/seed-data-skip-setup.py`, `scripts/repair-gta4l-seed-metadata-macos.py`, `scripts/gen-gta4l-seed-metadata.py` and `scripts/edit-gta4l-s5z23-seed-macos.py`, together with UniXNU `scripts/seed-data-grow.py`. A new seed needs a new UUID in the defconfig and a kernel rebuild. |

### Payload, image and preflight

The T3a configuration is the volatile-Data daily image: root from the verified
eMMC windows, a RAM Data seed, touch with HID, all eight cores at the top
frequency rows, and no diagnostic deadline. The finalized persistent-store
image is in section 6a.

```sh
cd UniXNU-gta4l
ARGS="sheng-pmgr=2 gta4l-sample=450 offline-key-events=1 aks=1 -no_corpses
armcpu-timer-intid=19 sheng-smp=1 cpus=8 armcpu-self-ipi=1 armcpu-spi-ipi=1
armcpu-spi-ipi-base=536 armcpu-clock-probe=1 gta4l-touch=1
gta4l-touch-spimode=3 gta4l-touch-hid=1 gta4l-touch-poll=1 gta4l-touch-reset=1
gta4l-emmc-runcache=0 gta4l-cpufreq=1 sheng-touch-hid=1 dk=0"
python3 -B scripts/build-gta4l-diagnostic-payload.py \
  --unixnu ../UniXNU --uefi ../Mu-Silicium --kernel "$OUT/kernel/kernel.macho" \
  --unique-chip-id "$UNIQUE_CHIP_ID" --diagnostic emmc-block-3-root-data \
  --payload-size-mib 80 --data-ramdisk SEED.dbr --data-seed-manifest seed.json \
  --data-seed-report seed-build.json --skip-setup-additions ADDITIONS_DIR \
  --require-launchd-policy --trust-cache original-static-system.bundle \
  --owner-trust-cache $(printf -- '--kernel-arg=%s ' $ARGS) \
  --output out/gta4l/image/payload.img
python3 -B scripts/package-gta4l-diagnostic.py \
  --baseline BASELINE.img --baseline-sha256 BASELINE_SHA --baseline-bytes BASELINE_BYTES \
  --payload out/gta4l/image/payload.img \
  --payload-sha256 "$(sha256sum out/gta4l/image/payload.img | cut -d' ' -f1)" \
  --expect-diagnostic emmc-block-3-root-data --output out/gta4l/image/boot.img
```

The diagnostic personality adds `gta4l-emmc-block=3 gta4l-emmc-windows=1
gta4l-emmc-verify=1 gta4l-emmc-dma=1 gta4l-emmc-root=1`. Argument meanings are
in [boot-arguments.md](boot-arguments.md).

Before any write, run `scripts/check-gta4l-preflash.py` against the exact
kernel, payload, boot image and final storage audit, with the seed inputs and
the other files its `--help` names (`--rung t2-touch` for this
configuration). It writes a report that binds the BOOT and kernel hashes and
has no override; the T3a image passed 29/29 gates. Then follow
[flashing.md](flashing.md).

### 6a. Finalized persistent-store image (p8)

The persistent Data image qualified for hardware is built from these public
revisions: UniXNU `aecb31c1` (branch `persistence/userdata-store`), RamBlock
`c9e0d21e` (branch `persist/v2-double-buffer`) and the VerifiedRoot kit
`def0266`. It uses the fair gate, DDR52 with ADMA, write-through persistence,
verify off and no timing ring.

```sh
cd UniXNU-gta4l
ARGS="sheng-pmgr=2 offline-key-events=1 aks=1 -no_corpses armcpu-timer-intid=19
sheng-smp=1 cpus=8 armcpu-self-ipi=1 armcpu-spi-ipi=1 armcpu-spi-ipi-base=536
armcpu-clock-probe=1 gta4l-touch=1 gta4l-touch-spimode=3 gta4l-touch-hid=1
gta4l-touch-poll=1 gta4l-touch-reset=1 gta4l-emmc-runcache=0 gta4l-cpufreq=1
sheng-touch-hid=1 dk=0 gta4l-data-persist=3 serial=3 debug=0x14e keepsym=1 -v
fb-base=0x5c000000 fb-width=1200 fb-height=2000 fb-stride=4800 panel-rot=270
offline-mobile-graphics-load=1 offline-legacy-register=1 offline-legacy-phase=4
offline-legacy-gop=1 offline-legacy-unit-scale=1 offline-legacy-pm=1
offline-legacy-validate=1 offline-legacy-transfer=1 offline-legacy-cpu-present=1
sheng-vsync=60 sheng-vsync-fixed=1 gta4l-data-canary=2 gta4l-store-verify=0
gta4l-emmc-ddr52=2"
python3 -B scripts/build-gta4l-diagnostic-payload.py \
  --unixnu ../UniXNU --uefi ../Mu-Silicium \
  --diagnostic emmc-block-3-root-data \
  --data-ramdisk SEED.dbr --data-seed-manifest seed.json \
  --data-seed-report seed-build.json --skip-setup-additions ADDITIONS_DIR \
  --require-launchd-policy --trust-cache original-static-system.bundle \
  --owner-trust-cache --unique-chip-id "$UNIQUE_CHIP_ID" \
  --kernel "$OUT/kernel/kernel.macho" --owned-memory-size 0x7c000000 \
  $(printf -- '--kernel-arg=%s ' $ARGS) \
  --output out/gta4l/image/payload.img
python3 -B scripts/package-gta4l-diagnostic.py \
  --baseline BASELINE.img --baseline-sha256 BASELINE_SHA --baseline-bytes BASELINE_BYTES \
  --payload out/gta4l/image/payload.img \
  --payload-sha256 "$(sha256sum out/gta4l/image/payload.img | cut -d' ' -f1)" \
  --expect-diagnostic emmc-block-3-root-data --output out/gta4l/image/boot.img
```

The build used here produced payload `a932be7d` and BOOT `c35fad96` with
kernel `e08e9c17`, and passed 29/29 preflight against the exact-kernel audit
`storage-abi-q6-final` (190/181). The same kernel with the 10x30 s timing ring
booted as q6 and audited exactly (370,821 pages, 934,536 advances); the p8
image itself has not been booted.

Only the kernel hash is reproducible from the pinned revisions. The payload
and BOOT hashes also cover per-installation inputs (chip ID, trust cache and
Data seed), so they differ on a rebuild with different inputs.

## 7. Release packaging

`scripts/package.sh` is the verbatim UniXNU `templates/package.sh` and reads
`[package]` and `[bootimg] dtb` from `board.toml`:

```sh
scripts/package.sh --check --os 17                    # deps, preflight, patches
scripts/package.sh --os 17 --uefi ../Mu-Silicium      # full release flow
```

The board's 192 MiB packed payload makes `boot.img` larger than the
100,663,296-byte BOOT partition, so `verify` refuses it by design. Use the
diagnostic image above on hardware. `.github/workflows/package.yml` runs the
same script on a macOS runner, as described in UniXNU
[packaging](https://unixnu.com/porting/packaging).

## 8. Host tests

Every `scripts/test-*.py` is a standalone host test; none touches a device.
The historical firmware-volume tests use the optional local fixture in
`proprietary-files.txt`. Set `GTA4L_FIRMWARE_FIXTURE` to override its location.
The fixture contains build paths: keep it private and never publish it.

```sh
for t in scripts/test-*.py; do python3 -B "$t" || echo "FAIL $t"; done
python3 ../UniXNU/scripts/porting-record.py check --device . --base origin/main
```

`test-gta4l-emmc-block.py` runs the full block-driver simulator and mutation
set and is by far the slowest. Tests that check wiring in the patched XNU
source or the linked kernel read the assembled tree under `../UniXNU/out/`,
so run them after a kernel build.
