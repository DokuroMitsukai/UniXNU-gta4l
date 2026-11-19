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

The device staging copy was removed. The single owner boot followed; the
result and close-out are below. S5w is consumed; never boot or reflash it.

## Owner boot result

The one boot reached the expected deadline at `up=932` (`ready=299`). The
display stall is unchanged: selectors 4, 5 and 72 stayed zero, prepare,
swaps and frames stayed zero, and only selector 6 succeeded. SpringBoard
stayed alive and backboardd (pid 55) again made 15 calls with 12 failures.
Selectors 79 (2 calls / 2 errors), 12, 15, 22, 27, 28, 29 and 33 (1/1 each)
failed once each, with eight active selectors omitted from the histogram.

AKS recorded 108 opens, 503 calls and 26 errors. The bounded records now
attribute selector 10 (`aks_wrap_key`) to pid 121, an eight-character
`security` name, with 18 failures, and selector 31
(`aks_get_configuration` / `aks_prederived_is_enabled`) to pid 172,
`profiled`, with 8 failures. Each record's count equals the selector total,
so each selector's failures came from one caller in this boot; the record
resets if the caller changes. `security` is truncated and probably
securityd, but that is not proven. These are caller attributions, not proof
that SpringBoard waits on either refusal. Preferred selectors 7/14/17/35
were error-free. `u=104/492/26` still counts every error outside the
four-entry process table.

No user BRK was recorded at all (`brk=SB;none;LA;none;X;none`,
`sb=1/0/0/0/0`). The S5v `financed` Swift-assertion trap was therefore not
necessary for the stall, and the all-other-process counter did not need to
distinguish later traps.

The exit counters were `ns=2/8/9/o=0/0/0/128`: 128 real exits remained in
the unclassified other bucket. Jetsam (namespace 1) is not printed
separately, so it may be inside that 128; this rung did not resolve it.

Memory was low at the deadline: 1,947 free pages (about 7.6 MiB) and 79,775
wired pages (about 311.6 MiB); Data had 10,494/16,384 blocks free (about
41 MiB), more than S5v. Free pages exclude reclaimable inactive/speculative
file cache, and the boot verified about 1 GiB from eMMC, so this snapshot
does not prove pressure, a leak or jetsam. RAM writes were 7,801 again while
the writer is unknown.

Storage, root and trust were clean: `bad=0`, `ram=84/7801/0`,
`trust=1 apple=80 decision=1 accepted=1 ro=1`, driver online with zero
errors/recoveries/offline and `mount=1`. The deadline summary still
truncated its tail during transcription (`pages=0x79c4b`, partial `free=`),
so the summary budget remains a defect.

## Read-only close-out

Re-measured after the owner boot, without writing:

| Region | Value |
| --- | --- |
| Full p69 | `ebcff35afde2976da3f48ce42d76ada1710ac86d7b4e8b75279f4edc733649cd` |
| Image region (20,920 x 4 KiB) | `4b46b2865954c12cb50512266ed82b48f8fa69fc1da97f9258c1652c64974221` |
| First 4 KiB | `304e2427a24a7245b2277ca6a58cc5cc1f57e9aff2e478e0c803ffa8eca57a20` |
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
p69 and all subregions, protected partitions, manifest and both vroots
matched. No write was issued. S5w is consumed; do not boot or reflash it
again.

## Limits

The new fields attribute callers but cannot prove a wait chain or that the
display depends on either AKS refusal. The `X` record still keeps only the
first other process name, although its count now includes later others.
Selector 10 remains key wrapping and selector 31 remains an unsupported
configuration query; neither is answered. Jetsam kills are not separated
from the 128 other exits, and the deadline summary still truncates its tail.
A free-page snapshot alone does not prove memory pressure. The detailed
audit and proposed next rung are in
`$HOME/.opencode/plan/gta4l-s5w-result-audit-s5x-plan.md`.
