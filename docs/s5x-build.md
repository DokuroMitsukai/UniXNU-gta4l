# S5x build record

Date: 2026-11-20. Scope: diagnostic-only follow-up to S5w. S5x does **not**
change the Data policy, display selector answers, trust, root, storage,
60 Hz policy or AKS refusals. It adds:

- separate jetsam exit accounting: namespace 1 is counted apart, with a
  bounded reason histogram (`JETSAM_REASON_*` 1-15 and 100) and the last
  victim's pid, eight-character name and subcode;
- deadline memory state: `memorystatus_level`, free, wired, compressed,
  active, inactive and speculative page counts, plus the existing
  time-separated sample at `gta4l-deadline/4` (225 s for the 900 s rung);
- a deadline-only wait-class sample of the first thread of SpringBoard and
  backboardd: `state & TH_WAIT` and `block_hint`, read under the thread lock
  in `osfmk/kern/thread.c`. No stack, wait event, turnstile, owner or user
  address is read. The launchd panic path keeps the invalid `255/9` markers
  and never takes another process's proc lock;
- a tighter 1024-byte summary: `sel=`, `err=`, the top-process field,
  `bbpid`, display registration/block detail and selector in-flight counts
  are removed; `abn4` keeps two entries; the new fields precede `brk`.

A host reconstruction with S5w-like values is 902 bytes, 121 bytes below the 1023-byte snprintf limit. This is a budget check,
not a device observation.

## Kernel

| Field | Value |
| --- | --- |
| SHA-256 | `2d82f2dacc1d69dadbcb22bcf506f799d1a443ad42bed7749ce90206b970ee41` |
| Bytes | 51,916,800 |
| Label | `gta4l s5x:` |
| Source | 21H461 `d8b80295118e` + tracked board patches |
| Display/key-store post-link check | PASS (`out/gta4l/s5x-display-check.json`) |
| Original display family | `2e044ee6...`, unchanged |
| Storage-ABI audit | `out/gta4l/storage-abi-2d82f2dacc1d`, 190 slots / 181 bindings / native 4K |
| Storage-ABI test | PASS, positive and negative checks |
| Wait helper | `gta4l_thread_wait_class` linked; `gta4l_proc_wait_class` uses proc_find + proc_lock + proc_thread |

The final kernel was audited after the last build. No kernel build followed
the audit. The changed patches are `gta4l-owner-root-panic.patch` (memory
fields in the deadline sample), `gta4l-owner-root-panic2.patch` (jetsam
accounting, wait helper and thread-lock reader) and the display/AKS summary
label/format.

## Data seed and payload

S5x reuses the S5v Data seed unchanged: raw `73e9f0cd…`, packed
`a19fe3f4…`, UUID `A3168F05-0F99-42FE-AA9F-F0276C1AFBB1`, three-label
root-owned policy `015edbb5…`.

Payload (80 MiB):

| Field | Value |
| --- | --- |
| SHA-256 | `6ae60809c538cc85bc55bc98dc884fa421a225262f14764164d690fea03149bf` |
| Kernel | `2d82f2da...` |
| Seed | `73e9f0cd...`, packed `a19fe3f4...` |
| Trust | original `7416ca4f...` |
| Arguments | `sheng-pmgr=2 gta4l-deadline=900 offline-key-events=1 sheng-aks=1` |
| Diagnostic | `emmc-block-3-root-data` (five root tokens) |

The ADT/payload contract PASSed, including the packed seed, trust placeholder,
root tokens and exactly one diagnostic argument.

## BOOT image

| Field | Value |
| --- | --- |
| SHA-256 | `d04dfc0dbe3263a41bc116bf9bb618ffe117c0c5dbb52a8f00bdbf734c80ae95` |
| Bytes / blocks | 85,688,320 / 20,920 |
| First 4 KiB | `3946119dc1590c9a8afe821b07b084bd7649ff65d7df7d3aaae369289acac52e` |
| Last image block | `0c78f1b7...` |

`scripts/check-gta4l-boot-image.py` PASSed 18/18 against the S5r baseline;
only the RAM disk differs, no trailing data, and the expected payload hash
matches. Result:
`out/gta4l/ram-root-emmc-s5x-diagnostics-evidence/boot-image-check.json`.

## Host suites

| Suite | Result |
| --- | --- |
| `test-gta4l-panic-bound.py` | PASS; S5x label, memory/jetsam/wait fields before brk, stale fields absent, deadline-only wait sampling |
| `test-gta4l-display-diagnostics.py` | PASS; trimmed histogram, selector-10/31 attribution, all-other trap count; negative controls rejected |
| `test-gta4l-panic-format.py` | PASS; 89 bytes spare in the panic cave |
| `test-gta4l-boot-image.py` | PASS |
| `test-gta4l-diagnostic-package.py` | PASS |
| `test-gta4l-diagnostic-payload.py` | PASS |
| `test-gta4l-storage-abi.py` | PASS |
| `AppleKeyStoreState/test_closed_boundary.py` | PASS (host shim only) |
| `test-gta4l-emmc.py` | PASS, 221 scenarios / 137 mutation controls |
| `test-gta4l-emmc-probe.py` | PASS, 196 scenarios / 100 mutation controls |
| `test-gta4l-emmc-block.py` | PASS, 528 adapter / 29 verified-read / 47 core + 35 mutation controls |

## Device state

A fresh read-only preflight on 2026-11-20 matched the S5w post state:
full p69 `ebcff35a…`, image `4b46b286…`, first 4 KiB `304e2427…`,
protected partitions, manifest and both vroots. The owner confirmed the S5x
BOOT hash. The image was pushed, rehashed on the device, written as exactly
20,920 x 4,096 bytes to `/dev/block/mmcblk0p69`, synced and read back:

| Region | Post-write value |
| --- | --- |
| Image region | `d04dfc0dbe3263a41bc116bf9bb618ffe117c0c5dbb52a8f00bdbf734c80ae95` |
| First 4 KiB | `3946119dc1590c9a8afe821b07b084bd7649ff65d7df7d3aaae369289acac52e` |
| Last image block | `0c78f1b7...` |
| After-image block | `ad7facb2...` |
| Last partition block | `575bebc5...` |
| Full p69 | `605f2daa09092f4001b9a33b1ebbd1580d989ab7d2fb30937d73e1ad28794f0c` |
| RECOVERY / EFS / sec_efs | `14e11370...` / `51fa824c...` / `3a265d58...` |

The device staging copy was removed. Exactly one owner boot is pending; do
not boot the image twice. After that boot, record the `gta4l s5x:` summary
and close out against full p69 `605f2daa…`.

## Limits

The jetsam fields attribute exits, not intent. The reason histogram is only
updated on the exit path and cannot prove that memory pressure caused the
stall. The wait sample is one first-thread observation per process, the
first thread is the main thread in practice but not proven by the kernel,
and `block_hint` can change immediately after the lock is dropped. The
sample does not identify the peer, port or lock owner. Free pages still
exclude reclaimable file cache. AKS selector 10 remains key wrapping and
selector 31 remains an unsupported configuration query; neither is answered.
The detailed audit is
`$HOME/.opencode/plan/gta4l-s5w-result-audit-s5x-plan.md`.
