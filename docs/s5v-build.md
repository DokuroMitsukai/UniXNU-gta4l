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

The device staging copy was removed. Exactly one owner boot followed; the
result and close-out are below. S5v is consumed; never boot or reflash it.

## Owner boot result

The single boot reached the expected deadline at `up=932` (`ready=298`).
The two disables took effect (`pres=…loc0/ids0…`), but the display made no
progress: selectors 4, 5 and 72 were zero, prepare/swaps/frames stayed zero,
and only selector 6 succeeded. The failure histogram exposed selectors 79
(twice) and 12/15/22/27/28/29/33 once each, with four other active selectors
omitted. SpringBoard stayed alive with no trap; backboardd (pid 55) again made
15 calls with 12 failures. Power requested/powered remained 1/1.

AKS recorded 114 opens, 523 calls and 27 errors: selector 10 nineteen times
and selector 31 eight times. Selectors 7/14/17/35 stayed error-free. All 27
errors were outside the four-process table (`u=110/512/27`); the recorded
`lf=119:security…:10/e00002c7` attributes only the last failed call, not all
selector-10 or any selector-31 caller. Selector 31 is the original
configuration/prederived query path and remains refused.

One non-SpringBoard/non-liveactivitiesd trap was recorded:
`financed/208-208/1/1/1` at shared-cache `0x1812e12f0`, which resolves to
`libswiftCore` offset `0x312f0`, instruction `brk #1`, on a Swift assertion
path. The exact faulting function/message and caller are unresolved; the
first-other trap bucket also ignores later other-process traps.

Memory was low at the deadline: 9,802 free pages (about 38.3 MiB) and
8,895/16,384 free Data blocks (about 34.75 MiB), down from S5u's earlier
snapshot. This snapshot does not prove a leak, OOM or a causal link. The
visible storage/root/trust fields stayed clean.

The tb128fu-inspired two-job experiment was therefore insufficient on this
tablet. No further disables or forced display/AKS responses are justified.
The detailed audit is
`$HOME/.opencode/plan/gta4l-s5v-result-audit-s5w-plan.md`.

## Read-only close-out

Re-measured after the owner boot, without writing:

| Region | Value |
| --- | --- |
| Full p69 | `eebb4f7c9f5150c71a8272e4a8824fd082addaf86da7d791e6cdf843c9ec7d9b` |
| Image region (20,920 x 4 KiB) | `f280242d9379584f656da1c3a154b40b45d1202b567861f39c34a6fc78bf70c1` |
| First 4 KiB | `e16f2ac7838e14be2734952cc57f87f07d450f13d79d2baf5a56a617526dae20` |
| Last image block (20,919) | `0c78f1b7f84cba6d89c4c490a2eaa3bcb49a9b1a697e5019309d65f5732b3730` |
| Block after image (20,920) | `ad7facb2586fc6e966c004d7d1d16b024f5805ff7cb47c7a85dabd8b48892ca7` |
| Last partition block (24,575) | `575bebc549d8bdf8b6e397da0fc13b7a98d4414b67c98be21eac3e4b4c19d71a` |
| RECOVERY | `14e11370c40fd5b70a3dba1d49283e938001141c9d5f8de6685653e6a793f5ae` |
| EFS | `51fa824c4bea060f6bf42ee9c1a8c95657a35e3f872a8799f5762963a12f37bd` |
| sec_efs | `3a265d587700b3e4899f7d13617c3cd3ae9aa3c9972d8d47f04f9b13b9c05970` |
| userdata manifest (first 4 KiB) | `3ddf4d4f494a8e6387da12b5cca9af627119abc1a345a84c867afbae93cf989f` |
| OS.vroot (47,481,120 bytes at 9,382,658,048) | `5f14cb46c74da9cfd64a456d589c845d81ffe3e7547fd035ca3a1961c9eefcb8` |
| SystemOS.vroot (25,804,800 bytes at 9,430,142,976) | `e3cbe58362060689f806cc81ecd5569debedcfa0b8df4da9875bbd79ba01afc8` |

Battery was 100%, TWRP 3.7.1_12-0_YFMARCO, userdata/Data unmounted. The full
p69 and all subregions, protected partitions, manifest and both vroots matched.
No write was issued. S5v is consumed; do not boot or reflash it again.
