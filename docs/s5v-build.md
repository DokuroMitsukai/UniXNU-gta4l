# S5v build record

Date: 2026-11-19. Scope: the owner-approved display-chain experiment after
S5u, plus the two diagnostic fixes that make its result readable.

S5v changes the ephemeral Data seed's launchd policy to disable exactly
`com.apple.locationd` and `com.apple.identityservicesd` in addition to the
existing `com.apple.watchdogd` entry. It also guarantees display selectors
4/5/6/72 in the panic histogram, lists display failures before successes and
records AKS untracked callers and the last failing caller. The deadline is
900 seconds for this rung only. It does not change any display selector
behaviour, the 60 Hz policy, trust, root, storage or AKS selector 10 (key
wrapping remains refused).

## Data seed

Built on the Mac from a host copy of the consumed S5t 64 MiB raw. Only the
existing root-owned policy file changed; the APFS container size, volume UUID,
ownership, modes and all other tree entries were preserved.

| Field | Value |
| --- | --- |
| Parent raw | `274e19f1c59c08998c20dd0dc9eb6179732fdd8f10f0a30ef72968e3ee3e6743` |
| S5v raw | `73e9f0cd49a912bffb7e954d1c37b8ee4270e19cd8b36f1e059a5a531ae34335` |
| Packed DBR | `a19fe3f49f765b47a697edebdf5f1f296b250d1ba68e55c4adb3db5f895b657b` |
| Packed size | 1,622,128 bytes |
| Volume UUID | `A3168F05-0F99-42FE-AA9F-F0276C1AFBB1` |
| Regular files / bytes | 40 / 611,842 |
| Policy | `watchdogd` + `locationd` + `identityservicesd`, uid 0, gid 0, 0644 |
| Policy bytes | 127 |
| Policy SHA-256 | `015edbb5239dddf5c99326c6c84691eb6d3a311e78501819504303ee3a6419f4` |

The policy was rewritten through an owners-off mount of the copy, then
re-read through an owners-on mount. The final on-disk owner is still 0:0.
The tree delta is exactly one changed file and no added or removed entries.
Artifacts are in `out/gta4l/owner-data-fixture-s5v/`; the seed manifest
records the parent DBR, raw and policy identities.

The original launchd loader/job-gate emulation was rerun with the exact
three-label dictionary. It accepted each approved label as disabled only when
the file uid was 0, kept each label enabled with uid 502, and left an unrelated
job enabled. The report is `out/gta4l/s5v-launchd-policy-check.json`
(`policy_labels` lists the three labels). This is API-substituted emulation,
not a hardware launchd test. The watchdogd-only case was rerun separately and
still passes.

## Policy gates

`scripts/build-gta4l-diagnostic-payload.py` now has an explicit
`s5v-location-ids` variant. The exact three-label dictionary, uid/gid 0,
mode 0644, 127 bytes and policy hash are required. The seed report must name
the S5t parent raw/DBR/policy, show only the existing policy file changed,
record 40 output regular files and the exact byte delta, and match the packed
DBR. The old watchdogd addition, S5n growth and S5t growth branches remain
unchanged. `--require-launchd-policy` accepts either approved variant;
`--require-launchd-watchdog-policy` remains as an alias. The shared checker
extension is UniXNU commit `3ed867a`; unrelated shared work stayed uncommitted.

Host tests cover the S5v success path and reject an extra label, an extra tree
change and a wrong parent. The actual S5v seed and report also pass the gate.

## Kernel

| Field | Value |
| --- | --- |
| SHA-256 | `b3cee7173654228088d6246c1aaea0a5d02d59f8c8ede9153eba8eb351446593` |
| Bytes | 51,916,800 |
| Source | 21H461 `d8b80295118e` + the tracked board patch series |
| Label | `gta4l s5v:` |
| Display/key-store post-link check | PASS (`out/gta4l/s5v-display-check.json`) |
| Original display family | `2e044ee6...`, unchanged |
| Display archive | `3bf103c8fe19ec4b467df2b0252acaf0954d407806671f108f97f11f421ee70d` |
| Key-store archive | `7c4cbc3db2b3e034a38cd6acedbb74450d564031f78b198d8dfeedfc5fe6677f` |
| Storage-ABI audit | `out/gta4l/storage-abi-b3cee7173654`, 190 slots / 181 bindings / native 4K |
| Storage-ABI test | PASS, positive and negative checks |

The build used the S5u final-kernel audit
`out/gta4l/storage-abi-1d834cf53a97` for the bootstrap archive gate. The
final kernel was audited after the last build; no kernel build followed the
audit. The Linux build needed the already-qualified local toolchain and the
`libclang.so.21.1` compatibility path under `/tmp/opencode/s5t-lib`; this is a
host tooling workaround, not a source or kernel change. The key-store archive
compiled its exact component and probe with the board's ARM64/iOS 17 flags.

## Payload and BOOT image

Payload (80 MiB) at
`out/gta4l/ram-root-emmc-s5v-display-chain-evidence/payload.img`:

| Field | Value |
| --- | --- |
| SHA-256 | `4c6a0851de690f32f9684d154abe3bbfb12498051f5bed3e086054d6390927d1` |
| Kernel | `b3cee717...` |
| Seed | `73e9f0cd...`, packed `a19fe3f4...` |
| Trust bundle | original `7416ca4f...` |
| Kernel arguments | `sheng-pmgr=2 gta4l-deadline=900 offline-key-events=1 sheng-aks=1` |
| Diagnostic | `emmc-block-3-root-data` (five root tokens) |

The ADT/payload contract PASSed, including exactly one diagnostic argument,
the packed seed layout, the root-image tokens and the trust-cache placeholder.

BOOT image at
`out/gta4l/ram-root-emmc-s5v-display-chain-evidence/boot-s5v.img`:

| Field | Value |
| --- | --- |
| SHA-256 | `f280242d9379584f656da1c3a154b40b45d1202b567861f39c34a6fc78bf70c1` |
| Bytes / blocks | 85,688,320 / 20,920 |
| First 4 KiB | `e16f2ac7838e14be2734952cc57f87f07d450f13d79d2baf5a56a617526dae20` |
| Last image block | `0c78f1b7...` |

`scripts/check-gta4l-boot-image.py` PASSed 18/18 against the S5r baseline with
`ramdisk_matches_expected_payload=true` and no trailing data. The result is
`out/gta4l/ram-root-emmc-s5v-display-chain-evidence/boot-image-check.json`.

## Host suites

| Suite | Result |
| --- | --- |
| `test-gta4l-panic-bound.py` | PASS; `dsp`/`pres`/`aks` before `brk`, S5v label |
| `test-gta4l-display-diagnostics.py` | PASS; guaranteed 4/5/6/72, failure-first ordering, AKS untracked/last caller; negative controls rejected |
| `test-gta4l-panic-format.py` | PASS; 89 bytes spare |
| `test-gta4l-boot-image.py` | PASS |
| `test-gta4l-diagnostic-package.py` | PASS |
| `test-gta4l-diagnostic-payload.py` | PASS, including the S5v policy branch |
| `test-gta4l-storage-abi.py` | PASS |
| `AppleKeyStoreState/test_closed_boundary.py` | PASS (host `-Wno-misleading-indentation` shim only) |
| `test-gta4l-emmc.py` | PASS, 221 scenarios / 137 mutation controls |
| `test-gta4l-emmc-probe.py` | PASS, 196 scenarios / 100 mutation controls |
| `test-gta4l-emmc-block.py` | PASS, 528 adapter / 29 verified-read / 47 core + 35 mutation controls |

## Safety boundary

The only functional change is the two extra launchd disables in the ephemeral
RAM Data volume. There is no sealed-volume, LaunchDaemons, AMFI, code-signing,
trust, daemon-binary or persistent-Data change. Selector 10 remains key
wrapping and is refused; no forced-success selector, power-state write, PM
completion, vsync force, `-no_corpses` or other tb128fu disable is included.
Location services and IDS are expected to be unavailable on this offline
fixture; service lookups failing instead of waiting is the intended effect.

## Device preflight

The read-only TWRP preflight (2026-11-19) matched the S5u post state exactly:
full p69 `e4aba713…`, image region `217e9477…`, first 4 KiB `7a264fb5…`,
last image block `0c78f1b7…`, after-image `ad7facb2…`, last partition block
`575bebc5…`, RECOVERY/EFS/sec_efs `14e11370/51fa824c/3a265d58`, userdata
manifest `3ddf4d4f…`, OS.vroot `5f14cb46…` and SystemOS.vroot `e3cbe583…`.
The tablet reported TWRP 3.7.1_12-0_YFMARCO, battery 100%, and userdata/Data
unmounted. No write was issued. The first local script attempt stopped after
the p69 checks because its helper did not return the userdata header; the
manifest/vroot pass was then rerun read-only and matched. This was a harness
bug, not a device mismatch.

## Device step

The owner confirmed the final BOOT SHA-256
`f280242d9379584f656da1c3a154b40b45d1202b567861f39c34a6fc78bf70c1`.
The immediate preflight still matched the S5u post state; the image was
pushed to `/tmp/boot-s5v.img`, rehashed on the device, written as exactly
20,920 x 4,096 bytes to `/dev/block/mmcblk0p69`, synced and read back:

| Region | Post-write value |
| --- | --- |
| Image region | `f280242d9379584f656da1c3a154b40b45d1202b567861f39c34a6fc78bf70c1` |
| First 4 KiB | `e16f2ac7838e14be2734952cc57f87f07d450f13d79d2baf5a56a617526dae20` |
| Last image block | `0c78f1b7...` |
| After-image block | `ad7facb2...` |
| Last partition block | `575bebc5...` |
| Full p69 | `eebb4f7c9f5150c71a8272e4a8824fd082addaf86da7d791e6cdf843c9ec7d9b` |
| RECOVERY / EFS / sec_efs | `14e11370...` / `51fa824c...` / `3a265d58...` |

The device staging copy was removed. Exactly one owner boot is pending;
do not boot the image twice. After that boot, record the `gta4l s5v:`
summary and perform a read-only close-out against the post-write state.
