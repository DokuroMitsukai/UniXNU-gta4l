# S5t build record

Date: 2026-11-19. Scope: Linux/VPS build, host tests and image assembly.
**No device access, flash or boot was performed.** The owner's PC was
offline; the GTA4L remains at its pre-S5t state.

## Configuration

`configs/gta4l_defconfig` now carries the S5s/S5t owner Data, union,
boot-manifest and Legacy display switches, the approved Data seed UUID and
the key-store archive force-load:

```text
CONFIG_XNU_NATIVE_RAM_BLOCK=y
CONFIG_XNU_OWNER_DATA_VOLUME_UUID="A3168F05-0F99-42FE-AA9F-F0276C1AFBB1"
CONFIG_XNU_OWNER_CACHE_MOUNT=y
CONFIG_XNU_OWNER_CACHE_STARTUP=y
CONFIG_XNU_OWNER_UNION_SYSTEMOS=y
CONFIG_XNU_OWNER_CACHE_CARRIER=n
CONFIG_XNU_OWNER_BOOT_MANIFEST=y
CONFIG_XNU_OWNER_DATA_MOUNT=y
CONFIG_XNU_NATIVE_LEGACY_DISPLAY=y
CONFIG_XNU_EXTRA_LD_ARCHIVES="... -Wl,-force_load,{tree}/build/gta4l-key-store/libGta4lKeyStore.a"
```

The two-stage storage bootstrap used the previously qualified
`out/gta4l/storage-abi-4e888e04` audit while building the first new kernel.

## Exact-target AppleKeyStore check

Inputs were the unmodified 21H461 MobileKeyBag and AppleKeyStore images
extracted from the original system cryptex. `scripts/check-gta4l-key-store-abi.py`
PASSed both recorded hashes and the selector/DER bytes. See
[`docs/s5t-key-store-abi.md`](s5t-key-store-abi.md).

## Data seed

The approved S5n 32 MiB seed was grown on a host copy to 64 MiB; the file
tree was unchanged and the volume UUID was preserved.

| Field | Value |
| --- | --- |
| Logical size | 67,108,864 bytes |
| Raw SHA-256 | `274e19f1c59c08998c20dd0dc9eb6179732fdd8f10f0a30ef72968e3ee3e6743` |
| Packed DBR | `774456060df2b793723029909591b182c6893f03caf4e24979a027daf98f88fa` |
| Packed size | 1,396,880 bytes |
| Volume UUID | `A3168F05-0F99-42FE-AA9F-F0276C1AFBB1` |
| Launchd policy | `com.apple.watchdogd` only, root:wheel 0644 |

Artifacts: `out/gta4l/owner-data-fixture-s5t/`.
`scripts/test-gta4l-diagnostic-payload.py` PASSed the S5n-growth branch and
its changed-tree, missing-pre-policy-delta and lost-UUID negative controls.

## Kernel

| Field | Value |
| --- | --- |
| SHA-256 | `8635881cb7831d5fb11a47ffef87ddad36d6158776ada1ad08db13098f35a3a2` |
| Bytes | 51,916,800 |
| Source | 21H461 `d8b80295118e` + the tracked board patch series |
| Display/key-store post-link check | PASS |
| Original display family | `2e044ee6...`, unchanged |
| Storage-ABI audit | `out/gta4l/storage-abi-8635881c7831`, 190 slots / 181 bindings / native 4K |
| Storage-ABI test | PASS |

`scripts/check-gta4l-legacy-display.py --require-key-store` confirmed the
qualified 358-slot display archive, the key-store symbols and the `aks=`
panic field. `scripts/test-gta4l-panic-bound.py` confirmed the 1024-byte
`snprintf` bound and the `dsp`/`wait`/`aks`-before-`brk` order.

## Payload and BOOT image

Payload (80 MiB):

```text
SHA-256 a01671d89a4de9a7a37eaf60ef5dec3a87d56ae6827ff7ad482efc0f3aa82087
```

The ADT/payload contract PASSed with the 64 MiB packed seed. Additional
kernel arguments: `sheng-pmgr=2 gta4l-deadline=480 offline-key-events=1
sheng-aks=1` plus the five-token root personality.

BOOT image:

```text
SHA-256 0d6a0ebfc3c775faf907d6f8151a611d3c0f2e6d33f50aedc95c55d73a525d1e
Bytes   85,688,320 (20,920 blocks)
```

`scripts/check-gta4l-boot-image.py` PASSed 18/18 with
`only_ramdisk_differs=true` against the S5r baseline. The check result is
preserved at
`out/gta4l/ram-root-emmc-s5t-key-store-evidence/boot-image-check.json`.

## Host suites

| Suite | Result |
| --- | --- |
| `scripts/test-gta4l-panic-format.py` | PASS; 89 bytes spare in the D12.5 cave |
| `scripts/test-gta4l-boot-image.py` | PASS |
| `scripts/test-gta4l-diagnostic-package.py` | PASS |
| `scripts/test-gta4l-diagnostic-payload.py` | PASS, including the S5n-growth branch |
| `scripts/test-gta4l-emmc.py` | PASS, 221 scenarios / 137 mutation controls |
| `scripts/test-gta4l-emmc-probe.py` | PASS, 196 scenarios / 100 mutation controls |
| `scripts/test-gta4l-emmc-block.py` | PASS, 528 adapter / 29 verified-read / 47 core + 35 mutation controls |
| `AppleKeyStoreState/test_closed_boundary.py` | PASS (host fixture warning suppressed) |

## Device step

The read-only TWRP preflight matched the S5s post state exactly (p69
`fa5edb4c...`, first 4 KiB `d5b962b6...`, last image block `0c78f1b7...`,
after-image block `ad7facb2...`, protected partitions unchanged, battery
100%). The owner then approved the flash.

Exactly 20,920 x 4,096 bytes were written to `/dev/block/mmcblk0p69`, synced
and read back:

| Region | Value |
| --- | --- |
| Complete image region | `0d6a0ebf...` |
| First 4 KiB | `b3d3b17f9b33a5eeb365aac31ab556640671249fbb0cb3e1c73d98a5152720d9` |
| Last image block | `0c78f1b7...` |
| Block after image | `ad7facb2...` |
| Full p69 after write | `1e63f2ec0e40e7c90c5a8ce164d6a19d5d8d9add602f8181a37b1dbd11719a81` |

RECOVERY `14e11370...`, EFS `51fa824c...` and sec_efs `3a265d58...` are
unchanged. The device `/tmp` copy was removed.

## Owner boot result

The owner boot reached the expected `gta4l-deadline=480` panic at `up=511`
(`ready=297`). The owner reports text only, with no visible UI frame. The
summary shows SpringBoard and backboardd alive with no recorded SpringBoard
trap, guarded AppleKeyStore started (26 opens, 96 calls, preferred state
selectors 7/14/17/35 error-free), and 52.48 MiB free in the RAM Data volume.

The display lifecycle reached its success stage and mapped 1200x2000, but no
prepare, swap-validation, copy or retire call was recorded. The recorded
`cli=4/0` client opens and `ff=56:57:e00002c7` are original method returns,
not proof that the display validator rejected a frame. All six `wait=` flags
are invalid evidence in S5t because a 0/1 process lookup is compared with
`>= 0`; the corrected S5u field is `pres=`. Selectors 57/79/12 are
GetColorRemapMode, GetBlock and RequestPowerChange; AKS selector 10 is key
wrapping and must remain refused. These observations select a diagnostic-only
S5u rung, not a forced-success selector change.

## Read-only close-out

Re-measured after the owner boot without writing:

| Region | Value |
| --- | --- |
| Full p69 | `1e63f2ec0e40e7c90c5a8ce164d6a19d5d8d9add602f8181a37b1dbd11719a81` |
| Image region (20,920 x 4 KiB) | `0d6a0ebfc3c775faf907d6f8151a611d3c0f2e6d33f50aedc95c55d73a525d1e` |
| First 4 KiB | `b3d3b17f9b33a5eeb365aac31ab556640671249fbb0cb3e1c73d98a5152720d9` |
| Last image block (20,919) | `0c78f1b7f84cba6d89c4c490a2eaa3bcb49a9b1a697e5019309d65f5732b3730` |
| Block after image (20,920) | `ad7facb2586fc6e966c004d7d1d16b024f5805ff7cb47c7a85dabd8b48892ca7` |
| Last partition block (24,575) | `575bebc549d8bdf8b6e397da0fc13b7a98d4414b67c98be21eac3e4b4c19d71a` |
| RECOVERY | `14e11370c40fd5b70a3dba1d49283e938001141c9d5f8de6685653e6a793f5ae` |
| EFS | `51fa824c4bea060f6bf42ee9c1a8c95657a35e3f872a8799f5762963a12f37bd` |
| sec_efs | `3a265d587700b3e4899f7d13617c3cd3ae9aa3c9972d8d47f04f9b13b9c05970` |
| userdata manifest (first 4 KiB) | `3ddf4d4f494a8e6387da12b5cca9af627119abc1a345a84c867afbae93cf989f` |
| OS.vroot (47,481,120 bytes at 9,382,658,048) | `5f14cb46c74da9cfd64a456d589c845d81ffe3e7547fd035ca3a1961c9eefcb8` |
| SystemOS.vroot (25,804,800 bytes at 9,430,142,976) | `e3cbe58362060689f806cc81ecd5569debedcfa0b8df4da9875bbd79ba01afc8` |

The userdata partition is 23,484,415,488 bytes; the v2 image starts at its
first byte. Battery was 100% and userdata was unmounted. No write was issued.
S5t is consumed; do not boot or reflash it again.

## Not done

- No additional launchd job disables and no `-no_corpses`.
- S5t is not a display success: no frame reached the validator and the owner
  saw no UI. The next rung is diagnostic-only S5u.
