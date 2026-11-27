# S5z23: give the Data seed room to finish and request a plain framebuffer

Status: **flashed once (BOOT-only, p69); owner boot pending.** Kernel
`47746112…` is reused unchanged from S5z22. The write is recorded under
[Device write](#device-write-2026-11-27). S5z22 is consumed (see
`docs/s5z22-build.md`); do not reboot or reflash S5z23 without a new owner
decision.

## Why this rung

S5z22 proved the CoreServices use-after-free fix works: `tf=3`, `fa=-`,
`xe=-`, and `lsd` PID 95/228 stayed alive for the full 40 minutes. The save
still failed with `ENOSPC`: 43 of 124 protected `O_CREAT` opens failed from
about 1149 s, `sv=` recorded `write_nocancel`/`mkdir` failures from 1148 s, and
`enospc=25508` counted the system-wide disk-full returns. The 256 MiB Data
seed is full. SpringBoard still waited on `lsd` and never reached swap
validation (`cf=-`).

This rung changes only the inputs around that result:

1. grow the Data seed from 256 MiB to 1 GiB in RAM (still below
   `NativeRamBlock`'s 2 GiB volatile sparse limit, so no eMMC writes);
2. add the three CoreAnimation plain-framebuffer preferences for root and
   mobile, matching UniXNU's `--plain-framebuffer` seeds;
3. add `-no_corpses` to the boot arguments.

The kernel, the S5z22 probes, the 4-byte signed-text UAF bypass, the five
text fixups, `gta4l-deadline=2400`, `gta4l-sample=570`, the 16 KiB stacks, the
GopFramebuffer `f035c47` and the slot-345 guard are unchanged.

## Seed change (macOS)

Base: the approved S5z12 raw seed `335cee21…` (256 MiB, UUID
`A3168F05-0F99-42FE-AA9F-F0276C1AFBB1`).

The container was grown to 1 GiB with
`scripts/grow-gta4l-seed-scratch.py` (unmounted `diskutil apfs
resizeContainer`; no writable mount). The macOS 27 attach layout lists the
whole disk before the APFS partition, so the tool now selects the APFS entity
and matches the container by its physical store; the grow report records
`source_bytes`/`target_bytes` and the 256 MiB → 1 GiB capacity change.

The four preference files were then merged on a writable owners-on mount with
`scripts/edit-gta4l-s5z23-seed-macos.py`:

| Entry | Owner | Mode | Bytes |
| --- | --- | --- | --- |
| `root/Library/Preferences/backboardd.plist` | `0:0` | `0644` | 143 |
| `root/Library/Preferences/.GlobalPreferences.plist` | `0:0` | `0644` | 143 |
| `mobile/Library/Preferences/backboardd.plist` | `501:501` | `0600` | 143 |
| `mobile/Library/Preferences/.GlobalPreferences.plist` | `501:501` | `0600` | 190 |

All four set `CAEnableDeepFramebuffer`, `CAEnableFramebufferCompression` and
`CAEnableIOSurfaceCompression` to false. The mobile global file already
carried `AppleLocale=en_US` and `AppleLanguages=[en]`; those keys are
preserved. The three new files contain only the three keys.

The tool snapshots the volume, requires every other entry to keep its
metadata and content, and remounts read-only to verify. Only `.` and the two
preference directories changed mtime; the mobile global file changed content
and mode. A macOS writable mount starts `fseventsd`; the tool marks the
volume `no_log`, removes `.fseventsd` on a second writable mount and forces
the unmount, then verifies it is absent. The launchd policy and the S5z5
skip-setup additions are unchanged.

| Field | Value |
| --- | --- |
| Output raw APFS | `6533d83e…`, 1,073,741,824 bytes |
| Output packed DBR | `9f652bad…`, 2,556,144 bytes |
| Volume UUID | `A3168F05-0F99-42FE-AA9F-F0276C1AFBB1` (preserved) |
| Tree entries / inventory | 224 / `fdb1e512…` |
| Regular files / bytes | 48 / 613,250 |
| Grow report | `out/gta4l/owner-data-fixture-s5z23/grow.json` |
| Edit report | `out/gta4l/owner-data-fixture-s5z23/prefs.json` |
| Seed manifest / report | `seed.json` `0a0657ff…`, `seed-build.json` `5c5690a8…` |

Host check `scripts/check-gta4l-s5z23-seed.py` passed: the DBR decodes to the
1 GiB raw image, the three new files are present with the pinned owners,
modes, sizes and hashes, the mobile global file carries the merged keys, every
other S5z12 entry is byte-identical, and the launchd policy hash is
unchanged. `scripts/test-gta4l-s5z23-seed.py` passes the positive chain, 20
identity mutations and a byte-for-byte generator reproduction.

## Payload change

- New seed variant `s5z23-grow-1024-plainfb` in
  `scripts/build-gta4l-diagnostic-payload.py`; the S5z12/S5z5 ancestry, the
  four preference files, the 1 GiB container and the packed DBR are pinned.
- `scripts/check-gta4l-preflash.py` has a new `s5z23-owner-read` rung. It
  reuses the S5z22 kernel label, requires `exit`, `dp`, `mutation` and
  `probe`, runs the text-fixup gate and the new `s5z23-seed` check.
- `[payload] kernel_args` gains `-no_corpses`.

The payload builder now passes `--kernel-arg=<value>` so a dash-leading
argument is not parsed as a UniXNU option.

## Host verification

| Check | Result |
| --- | --- |
| Kernel | `47746112…`, 51,978,240 bytes, reused unchanged; storage-ABI audit `out/gta4l/storage-abi-4774611252cefd` |
| Payload | `03b26469…`, 83,886,080 bytes; args include `-no_corpses`; seed `9f652bad…` |
| BOOT | `3a8eb1c9…`, 85,688,320 bytes; first 4 KiB `141bc4b2…` |
| Preflight | 38/38 at rung `s5z23-owner-read`, including `s5z23-kernel-label`, `exit-hook-call`, `text-fixups`, `s5z23-seed` and `seed-growth-self-test` |
| Seed | PASS: `9f652bad…`, 1 GiB raw `6533d83e…`, 224 entries, four prefs, policy unchanged |
| Seed chain | PASS: 20 identity mutations refused, generator reproduces both JSON files |

## Reading the next boot

- `enospc=` near 0 and no `dp=` failure: the space problem is fixed; the next
  stall is visible in `m1=`/`w=`, `lo=`/`ln=`/`tl=`.
- Guard stop with `cf=`: SpringBoard reached swap validation; `cf=` names any
  remaining copy rejection.
- Frames presented (`f>0`, `w>0`) and no guard stop: first visible frame
  path; record the deadline line.
- `enospc` still large: 1 GiB is not enough or a writer is unbounded; the
  `enospc` name and `ram=` writes point at it.
- Watch `mem=`, `ml=` and `j=` for jetsam: the Data pages are RAM-resident.

## Open items

- The seed still mounts with ownership on; UniXNU's `-owners off` convention
  is unchanged. The Data volume is volatile and every boot starts from the
  packed seed.
- The boot still uses one CPU with the default timer INTID 27. SMP and INTID
  19 remain the next bring-up change.
- `zzyb-native-cryptex-os-view.patch` still needs `gpu-addon=1` and stays out
  of this rung.

## Device gate

Read-only S5z22 close-out first: full p69 `c55b3602…`, image `14ed6012…`,
first 4 KiB `ff4fbaa0…`, after-image `ad7facb2…`, last partition block
`575bebc5…`, RECOVERY `14e11370…`, EFS `51fa824c…`, sec_efs `3a265d58…`,
userdata manifest `3ddf4d4f…`, OS.vroot `5f14cb46…`, SystemOS.vroot
`e3cbe583…`. Then a fresh owner go and backup decision, one BOOT-only write,
and one owner boot.

## Device write (2026-11-27)

Authorized by the owner as a BOOT-only write with backups waived in favor of
the read-only hashes. TWRP 3.7.1, battery 94% charging, userdata unmounted.

- The read-only S5z22 close-out passed before the write: full p69
  `c55b3602…`, image `14ed6012…`, first 4 KiB `ff4fbaa0…`, after-image
  `ad7facb2…`, last partition block `575bebc5…`, RECOVERY `14e11370…`, EFS
  `51fa824c…`, sec_efs `3a265d58…`, userdata manifest `3ddf4d4f…`, OS.vroot
  `5f14cb46…` and SystemOS.vroot `e3cbe583…`.
- Preflight passed 38/38 at final HEAD `156d252…`; the report's BOOT hash
  `3a8eb1c9…` and kernel `47746112…` matched the local files.
- Bridge and device staging hashed `3a8eb1c9…`; 20,920 blocks (85,688,320
  bytes) written to p69 and synced.
- Readback: image `3a8eb1c9…`, first 4 KiB `141bc4b2…`, last image block
  `0c78f1b7…`, after-image block `ad7facb2…`, last partition block
  `575bebc5…`, full p69 `a5b3399e…` (the predicted image plus the read-only
  device tail), protected partitions, userdata manifest and both vroots
  unchanged.
- Staging removed from the device and bridge. Not rebooted; one owner boot
  pending. Do not reboot or reflash S5z23 without a new owner decision.

The owner boot is the single boot for this image. The touchstones are
`enospc=` (near zero expected), `dp=` (a clean save) and `cf=` (any remaining
copy rejection), then `f>0`/`w>0` for a presented frame.
