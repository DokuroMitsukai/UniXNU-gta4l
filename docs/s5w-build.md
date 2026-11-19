# S5w build record

Date: 2026-11-19. Scope: diagnostic-only follow-up to S5v. S5w does **not**
change the Data policy, display selector answers, trust, root, storage,
60 Hz policy or AKS refusals. It improves attribution for the next boot:

- the `X` trap bucket now counts every other-process user BRK, not only the
  first other process (the first name is retained; last pid/count update);
- AKS keeps bounded last-failure records for selectors 10 and 31, including
  pid, an eight-character process name, that caller's observed failure count
  and status. The four-entry table, untracked totals and selector histogram
  remain; no method arguments, key material or raw pointers are captured.

This is not a fix for the missing frame and does not add a thread/IPC stack
walker. The safe wait-observation seam is still unqualified.

## Kernel

| Field | Value |
| --- | --- |
| SHA-256 | `90a85da219cea24ed8c373981407a41a00ef8e6dd85e50c139fa230e084d712f` |
| Bytes | 51,916,800 |
| Label | `gta4l s5w:` |
| Source | 21H461 `d8b80295118e` + tracked board patches |
| Display/key-store post-link check | PASS (`out/gta4l/s5w-display-check.json`) |
| Original display family | `2e044ee6...`, unchanged |
| Display archive | `3bf103c8fe19ec4b467df2b0252acaf0954d407806671f108f97f11f421ee70d` |
| Key-store archive | `6b04de8038f2e1fdf9e6a95f059ebaf63f58a5e7555800c9cb8c249713e30397` |
| Storage-ABI audit | `out/gta4l/storage-abi-90a85da219ce`, 190 slots / 181 bindings / native 4K |
| Storage-ABI test | PASS, positive and negative checks |

The final kernel was audited after the last build. No kernel build followed
the audit. The two changed patches are `gta4l-owner-root-panic2.patch`
(other-trap count) and the display/AKS summary label; the AKS probe source is
`package/Gta4lKeyStoreProbe.cpp`.

## Data seed and payload

S5w reuses the S5v Data seed unchanged: raw `73e9f0cd…`, packed
`a19fe3f4…`, UUID `A3168F05-0F99-42FE-AA9F-F0276C1AFBB1`, three-label
root-owned policy `015edbb5…`.

Payload (80 MiB):

| Field | Value |
| --- | --- |
| SHA-256 | `cc2a24330ffed70993f04608d91f0770ec27306c80132603ec4a6a89547c7be6` |
| Kernel | `90a85da2...` |
| Seed | `73e9f0cd...`, packed `a19fe3f4...` |
| Trust | original `7416ca4f...` |
| Arguments | `sheng-pmgr=2 gta4l-deadline=900 offline-key-events=1 sheng-aks=1` |
| Diagnostic | `emmc-block-3-root-data` (five root tokens) |

The ADT/payload contract PASSed, including the packed seed, trust placeholder,
root tokens and exactly one diagnostic argument.

## BOOT image

| Field | Value |
| --- | --- |
| SHA-256 | `4b46b2865954c12cb50512266ed82b48f8fa69fc1da97f9258c1652c64974221` |
| Bytes / blocks | 85,688,320 / 20,920 |
| First 4 KiB | `304e2427a24a7245b2277ca6a58cc5cc1f57e9aff2e478e0c803ffa8eca57a20` |
| Last image block | `0c78f1b7...` |

`scripts/check-gta4l-boot-image.py` PASSed 18/18 against the S5r baseline;
only the RAM disk differs, no trailing data, and the expected payload hash
matches. Result:
`out/gta4l/ram-root-emmc-s5w-diagnostics-evidence/boot-image-check.json`.

## Host suites

| Suite | Result |
| --- | --- |
| `test-gta4l-panic-bound.py` | PASS; S5w label, bounded summary and field order |
| `test-gta4l-display-diagnostics.py` | PASS; selector-10/31 attribution, untracked totals, all-other trap count; negative controls rejected |
| `test-gta4l-panic-format.py` | PASS; 89 bytes spare |
| `test-gta4l-boot-image.py` | PASS |
| `test-gta4l-diagnostic-package.py` | PASS |
| `test-gta4l-diagnostic-payload.py` | PASS |
| `test-gta4l-storage-abi.py` | PASS |
| `AppleKeyStoreState/test_closed_boundary.py` | PASS (host `-Wno-misleading-indentation` shim only) |
| `test-gta4l-emmc.py` | PASS, 221 scenarios / 137 mutation controls |
| `test-gta4l-emmc-probe.py` | PASS, 196 scenarios / 100 mutation controls |
| `test-gta4l-emmc-block.py` | PASS, 528 adapter / 29 verified-read / 47 core + 35 mutation controls |

## Device state

A fresh read-only preflight matched the S5v post state: full p69
`eebb4f7c…`, image `f280242d…`, first 4 KiB `e16f2ac7…`, protected
partitions, manifest and both vroots. The owner confirmed the S5w BOOT hash.
The image was pushed, rehashed on the device, written as exactly 20,920 x
4,096 bytes to `/dev/block/mmcblk0p69`, synced and read back:

| Region | Post-write value |
| --- | --- |
| Image region | `4b46b2865954c12cb50512266ed82b48f8fa69fc1da97f9258c1652c64974221` |
| First 4 KiB | `304e2427a24a7245b2277ca6a58cc5cc1f57e9aff2e478e0c803ffa8eca57a20` |
| Last image block | `0c78f1b7...` |
| After-image block | `ad7facb2...` |
| Last partition block | `575bebc5...` |
| Full p69 | `ebcff35afde2976da3f48ce42d76ada1710ac86d7b4e8b75279f4edc733649cd` |
| RECOVERY / EFS / sec_efs | `14e11370...` / `51fa824c...` / `3a265d58...` |

The device staging copy was removed. Exactly one owner boot is pending; do
not boot the image twice. After that boot, record the `gta4l s5w:` summary
and close out against full p69 `ebcff35a…`.

## Limits

The new fields cannot prove a wait chain. The `X` record still keeps only the
first other process name, although its count now includes later others.
Selector 10 remains key wrapping and selector 31 remains an unsupported
configuration query; neither is answered. The low-memory snapshot from S5v is
not explained by this rung, and the summary's tail truncation is not fixed.
