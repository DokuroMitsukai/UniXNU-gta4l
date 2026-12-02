# Building gta4l

This page takes a new machine from clean checkouts to a flashable diagnostic
boot image. The shared steps follow UniXNU [Building](https://unixnu.com/building);
only the gta4l additions are described here. Paths are relative to the
directory that holds the four checkouts listed in the README.

## 1. Host

Linux x86_64 with glibc is the build host for everything on this page: the
kernel, firmware, payload, boot image, QEMU audits, preflight and host tests.
A build from an already qualified Data seed never calls a macOS-only tool.

macOS is needed today only for the APFS seed tools in section 6. Creating,
repairing or growing the Data seed attaches it with `hdiutil` and, for growth,
resizes it with `diskutil apfs resizeContainer`; no Linux replacement is
qualified yet; [apfsprogs](https://github.com/linux-apfs/apfsprogs) and the
go-apfs-v2 writer library are untested candidates (section 6). Treat seed authoring as maintainer-only until
that changes.

| Task | Linux | macOS |
| --- | --- | --- |
| Kernel, firmware, payload, boot image | yes | yes (UniXNU supports it) |
| Storage-ABI audit, host tests, preflight | yes | not recorded |
| Diagnostic image from a qualified seed | yes | yes |
| Create, repair or grow the Data seed | not yet (apfsprogs, go-apfs-v2 untested) | yes |
| Release `package.sh --os 17` | not recorded | the tracked CI runner |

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
- `adb` (Android platform tools) to pull the touch firmware from TWRP, and
  `sha256sum` for the hash checks below.

### Shell variables used on this page

Set these once per shell. Every command below assumes them.

```sh
export UNIXNU_TOOLCHAIN=/opt/unixnu-linux        # the toolchain prefix
export QEMU_EFI=/usr/share/edk2/aarch64/QEMU_EFI-pflash.raw
export OUT="$PWD/UniXNU/out/gta4l/ipados-17.7.11-21H461/gta4l"
export UNIQUE_CHIP_ID=...                         # section 6; never commit it
export NEGATIVE_KERN_EXEC=...                     # section 6; outside the repos
```

Run them from the directory that holds the checkouts so that `$OUT` is
absolute. Per-machine values (the firmware checkout, the platform seed) can
also go in the ignored `UniXNU/unixnu.local.toml`, copied from
`unixnu.example.toml` (`uefi = "../Mu-Silicium"`, `unique_chip_id = "<hex>"`);
see UniXNU [configuration](https://unixnu.com/reference/configuration). Never
commit that file.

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
(`$OUT`). `fetch` checks out the submodule gitlinks recorded in
`gta4lunix/UniXNU`; `status` should report no local overrides. `ipsw fetch`
stores the members under `UniXNU/out/ipsw/21H461/` (the two disk images
`044-76034-038.dmg` and `044-76040-038.dmg` and the decompressed kernelcache),
not the whole IPSW.

Then build the userdata root image, which section 3 signs:

```sh
./unixnu build userdata -D ../UniXNU-gta4l
```

On Linux the disk images are read with UniXNU `scripts/unixnu/udif.py` and
`lzfse` instead of `hdiutil`; the output is `$OUT/userdata/userdata-root.img`
(the SHNGROOT layout described in [flashing.md](flashing.md)).

## 3. Board inputs

The kernel archive builders read these files from the ignored `out/gta4l/`
directory of this repository. None of them may be committed: they contain
vendor firmware, Apple code or signatures made with a private key.

| Input | Path | Produce it with |
| --- | --- | --- |
| Touch firmware | `out/gta4l/firmware-hx83102e/Himax_firmware_djn_jdi.bin` (131,072 bytes, SHA-256 `bb4ae597…`) | Copy `/vendor/firmware/Himax_firmware_djn_jdi.bin` from the tablet's stock vendor partition, read-only: with the tablet in TWRP and `/vendor` visible, `adb pull /vendor/firmware/Himax_firmware_djn_jdi.bin out/gta4l/firmware-hx83102e/`. The builder checks the hash. Other panels: see [touch-firmware-dump.md](touch-firmware-dump.md). |
| VerifiedRoot windows | `out/gta4l/s5-policies/` (`Gta4lEmmcBlockPolicies.h`, `objects/OS.vroot`, `objects/SystemOS.vroot`) | `python3 scripts/build-gta4l-window-policies.py --image $OUT/userdata/userdata-root.img --key-dir KEYDIR --output out/gta4l/s5-policies`; add `--generate-key` once to create the owner key in `KEYDIR`. Build the userdata image first with `./unixnu build userdata`. Keep `KEYDIR` private and outside every repository. |
| Storage-ABI audit | any directory, passed as `GTA4L_STORAGE_ABI_DIR` | `python3 scripts/audit-gta4l-storage-interface.py --kernel $OUT/kernel/kernel.macho --out out/gta4l/storage-abi-<sha12> --qemu qemu-system-aarch64 --firmware "$QEMU_EFI"`. It boots the kernel in QEMU TCG for several minutes and must end with `PASS: 190 ordinary iOS storage slots; 181 kernel bindings (167 inherited + 14 pure virtual)` and `candidate <sha256>`, where the hash is the audited `kernel.macho`. Section 4 shows when to run it. |
| Legacy display reference | `out/gta4l/legacy-class-reference/` (`native-owner-mobile-graphics-candidate.{macho,json}`, `gdb-stop.json`) | One reference serves every kernel of this OS build. It was recorded once from a board kernel with a QEMU TCG metaclass stop (commit `df8b594`) and `scripts/qemu-smoke.py` writes `gdb-stop.json` during that run, so the recording itself is a Linux/QEMU procedure. The recording is maintainer-local today, so a fresh checkout stages the recorded files rather than creating them. |

The signed windows are installation state: the tablet's userdata must carry
the same `OS.vroot` and `SystemOS.vroot` objects that the kernel embeds.
A kernel signed with a different key cannot read another installation's root.

Order on a new machine: touch firmware and the signed windows first (the
kernel archives read both), then the two-pass kernel build of section 4,
which produces the storage audits. The display reference is staged once.

Everything in the table except the Data seed is produced on Linux: the touch
firmware comes from the tablet over `adb`, the windows come from the userdata
image, the storage audit runs in QEMU, and the display reference is recorded
with QEMU TCG. A fresh checkout still has to stage the recorded display
reference and the pre-fix `kern_exec.c` used by the preflight's G1 negative
control; neither file is in this repository.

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

Each kernel build ends with a line `== kernel: …/kernel.macho sha256 <hash>`;
the final audit's `candidate` must print the same hash. Record it: the
preflight and the flash record bind the image to that kernel.

Later builds only need the second and third steps, with
`GTA4L_STORAGE_ABI_DIR` pointing at the audit of the kernel currently in
`$OUT/kernel/`. The block ABI (190 slots) is unchanged by board code, so an
older audit's addresses stay valid for the bindings, but the candidate hash
must match.

Post-link checks: `scripts/check-gta4l-hid-abi.py --kernel "$OUT/kernel/kernel.macho"`
(HID vtable, 207 slots) and `scripts/check-gta4l-legacy-display.py --kernel
"$OUT/kernel/kernel.macho"` (display family unchanged; it reads the reference
from `out/gta4l/legacy-class-reference/`). The preflight in section 6 runs
both again, so a manual run is only for early feedback. Both expect the
`UniXNU/` checkout next to this one.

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
for BOOT, so the baseline itself is never flashed.

The packager also checks the baseline's boot-kernel section, firmware and DTB
against pinned values; its defaults are the hardware-tested v5 baseline
(SHA-256 `ce4d76e8…`, 85,688,320 bytes). Recent images use the T5 baseline
(SHA-256 `b395e477…`, also 85,688,320 bytes) with the same firmware
`1e8a3132…` and DTB `dc4c719d…`, so only `--baseline-sha256` changes. A
baseline whose firmware or DTB differs needs `--expected-firmware-sha256` and
`--expected-dtb-sha256` as well, and is a new documented baseline, not a
routine rebuild. `scripts/check-gta4l-boot-image.py` must pass on every
packaged image.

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
| Unique chip ID | The platform seed of this installation: UniXNU asks for 8 hex digits. It becomes the ADT `unique-chip-id`, which seeds `IOPlatformUUID`, so reuse the value of the installed Data for every image and never commit or publish it. Pass it as `--unique-chip-id`, `UNIXNU_UNIQUE_CHIP_ID` or `unixnu.local.toml`. |
| Trust cache | See the commands below. Expected bundle SHA-256 `7416ca4f…` (static module `da88460e…`, System module `d121ba89…`). Passed with `--trust-cache FILE --owner-trust-cache`. |
| Data seed | Packed Data image whose volume UUID equals `CONFIG_XNU_OWNER_DATA_VOLUME_UUID` in `configs/gta4l_defconfig`. **Linux path:** use the packed seed, its `seed.json`, `seed-build.json` and Skip-Setup additions that the porting record pins, or copy them from a maintainer; the payload builder checks each hash and needs no macOS tool. **Regenerating it is maintainer-only and uses macOS today:** `scripts/seed-data-skip-setup.py`, `scripts/repair-gta4l-seed-metadata-macos.py`, `scripts/gen-gta4l-seed-metadata.py` and `scripts/edit-gta4l-s5z23-seed-macos.py`, with UniXNU `scripts/seed-data-grow.py`, attach the image with `hdiutil` and grow it with `diskutil`. A new seed needs a new UUID in the defconfig and a kernel rebuild. |

Trust cache, built once per OS build (only `BuildManifest.plist` and the two
trust-cache members are range-read from Apple's public IPSW; the full IPSW
is not downloaded):

```sh
cd UniXNU-gta4l
python3 -B scripts/fetch-gta4l-trust-inputs.py --output out/gta4l/trust-inputs
python3 -B scripts/build-gta4l-original-trust.py \
  --manifest out/gta4l/trust-inputs/BuildManifest.plist \
  --static "$(python3 -c 'import json;print(json.load(open("out/gta4l/trust-inputs/report.json"))["components"]["StaticTrustCache"]["path"])')" \
  --system "$(python3 -c 'import json;print(json.load(open("out/gta4l/trust-inputs/report.json"))["components"]["Cryptex1,SystemTrustCache"]["path"])')" \
  --output out/gta4l/original-static-system-trust/original-static-system.bundle
```

Both scripts refuse to overwrite existing files and stop on any digest
mismatch.

The current Data seed and its companion files must be staged; the builder and
the preflight check each hash. Without a Mac, a fork can run UniXNU's hosted
macOS workflow for seed growth and Skip Setup (UniXNU
[Building, macOS runner](https://unixnu.com/building)); that is still macOS,
just not a local one.

#### Untested Linux alternative: apfsprogs

[apfsprogs](https://github.com/linux-apfs/apfsprogs) provides `mkapfs` (an
experimental formatter) and `apfsck` (an integrity checker); the companion
kernel module [linux-apfs-rw](https://github.com/linux-apfs/linux-apfs-rw)
mounts APFS with experimental write support (`-o readwrite`). Together they
could build a Data seed on Linux without macOS. **This path has not been tried
for gta4l and no seed made this way has booted.** Known constraints:

- apfsprogs has no resize tool, so the seed must be formatted at its final
  size instead of grown from the current seed with `seed-data-grow.py`.
- linux-apfs-rw warns that writes can corrupt the container (especially with
  kernel pages other than 4 KiB) and does not support encryption; only work on
  a disposable sparse image file, never on a host disk or a tablet partition.
- The current seed scripts call `hdiutil` and `diskutil` directly; they would
  need a Linux variant that formats, mounts, populates and unmounts the image.

A Linux-made seed is a new seed: give it a new volume UUID in
`configs/gta4l_defconfig` and rebuild the kernel; do not reuse the pins of the
current seed. Before any image uses it, check it with `apfsck`, verify the
volume role, UUID, ownership, permissions and extended attributes the seed
checks expect, pack it as `.dbr` and pass the existing seed checks and the
preflight. Only an owner boot qualifies it.

#### Untested Linux alternative: go-apfs-v2 (rebuild instead of resize)

[go-apfs-v2](https://pkg.go.dev/github.com/deploymenttheory/go-apfs-v2)
(MIT, pure Go, no kernel module) has no resize either, but its library can
write a fresh container at a chosen size. The notes below come from reading
the v0.18.0 source; nothing was built or run.

- `pkg/apfswrite.CreateContainer(w, sizeBytes, opts)` writes a raw APFS
  container of any size. Its options set the volume and container UUIDs, the
  volume role and case sensitivity; each entry carries its mode, uid/gid,
  timestamps, extended attributes and BSD flags, and hard links and
  transparent compression are kept.
- The `apfs` command alone is not enough: `create` formats only an empty
  volume, and `pack <dir> --fs apfs` has no size or case-sensitivity option
  and writes only a `.dmg`. A small Go program calling the library is needed.
- `apfs extract IMAGE -C DIR --preserve-meta --xattrs --metadata-root META`
  copies the current seed out with its ownership and extended attributes, so
  the tree can be rebuilt into a larger container. Like apfsprogs, it reads
  images directly and needs no root or mount.

The idea is to grow by rebuilding: extract the current seed, rebuild it at the
target size with the same volume UUID, Data role and case sensitivity, then
pack it as `.dbr`. Keeping the UUID avoids the defconfig change and kernel
rebuild, but the result is still a new seed: its hash and `seed.json` /
`seed-build.json` change, and a persistent store bound to the old seed will
not resume on it.

Risks that must be cleared before an owner boot:

- The writer targets macOS 15, 26 and 27, not iPadOS. iPadOS Data volumes can
  carry per-file data-protection classes and iOS-specific feature flags that
  it may not write; the current seed has not been checked for them.
- A rebuild is not a resize: inode numbers and the on-disk layout change,
  where `diskutil apfs resizeContainer` keeps every object.
- The project's GitHub repository returned 404 when this was written (the
  source is still on the Go module proxy), and it is a v0.x release.

Before use, diff the rebuilt tree against the original (paths, sizes, hashes,
mode, uid/gid, extended attributes and flags), run `apfsck`, then the seed
checks and the preflight, as for any other new seed.

### Payload, image and preflight

The current daily image is the T3a configuration: root from the verified eMMC
windows, a RAM Data seed, touch with HID, all eight cores at the top
frequency rows, and no diagnostic deadline.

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

`ARGS` holds only the image-specific arguments; the builder adds the
`[payload] kernel_args` of `board.toml` and the diagnostic personality. It
copies the device checkout to a temporary directory, runs `unixnu build
payload` there and copies the result out, so it writes into
`$OUT/payload/` as an intermediate step: do not run two builds that share
one `UniXNU/out/` at the same time. `scripts/check-gta4l-boot-image.py`
validates the packaged image; `package-gta4l-diagnostic.py` writes a
`boot.img.manifest.json` next to it with every input hash.

The diagnostic personality adds `gta4l-emmc-block=3 gta4l-emmc-windows=1
gta4l-emmc-verify=1 gta4l-emmc-dma=1 gta4l-emmc-root=1`. Argument meanings are
in [boot-arguments.md](boot-arguments.md).

Before any write, run `scripts/check-gta4l-preflash.py` against the exact
kernel, payload, boot image and final storage audit. The seed arguments are
the same files passed to the payload builder.

`--negative-source` feeds the G1 negative control, which proves the format
gate is not vacuous: `scripts/check-gta4l-format.py --expect-fail` must report
at least one `-Werror=format` error for it. The recorded file is the S5z
`kern_exec.c` with the `m1=%s` summary bug. Without it, any copy of the
patched `$OUT/tree/.cache/xnu-work/bsd/kern/kern_exec.c` with one deliberate
format mismatch serves the same purpose; record which file you used, and keep
it outside every repository.

```sh
UNIXNU_TOOLCHAIN=/opt/unixnu-linux python3 -B scripts/check-gta4l-preflash.py \
  --kernel "$OUT/kernel/kernel.macho" \
  --boot out/gta4l/image/boot.img \
  --payload out/gta4l/image/payload.img \
  --audit out/gta4l/storage-abi-final \
  --negative-source "$NEGATIVE_KERN_EXEC" \
  --seed SEED.dbr --seed-manifest seed.json \
  --seed-report seed-build.json --seed-build-report seed-build.json \
  --rung t2-touch --out out/gta4l/image/preflight.json
```

It prints `PASS` or `FAIL` per gate and ends with
`report out/gta4l/image/preflight.json pass=True`; any `FAIL` blocks the
image. The report binds the BOOT and kernel hashes and has no override; the
T3a image passed 29/29 gates. Then follow [flashing.md](flashing.md): only
BOOT is written, with a full readback, and only the owner boots the tablet.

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
same script on a `macos-26` runner, as described in UniXNU
[packaging](https://unixnu.com/porting/packaging); that is a choice of runner,
not a requirement recorded here, and a Linux release run has not been
qualified. The diagnostic path above is the Linux-supported one.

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
