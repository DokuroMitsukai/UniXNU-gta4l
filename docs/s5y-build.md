# S5y build record

Date: 2026-11-20. Scope: diagnostic-only follow-up to S5x. S5y does **not**
change the Data policy, display selector answers, trust, root, storage,
60 Hz policy or AKS refusals. It fixes the S5x reporting defects and adds one
qualified wait observation:

- the deadline summary now uses a fixture-tested budget. The real S5x line
  was exactly 1023 characters and is kept as a negative control; the S5y
  fixture is 893 characters, leaving 130 characters below the cap.
- `sel=`, `err=`, `p=` (key-store suffix), `pw=`, `pm=`, `mdev=`, `sdev=`,
  zero-call client entries and client in-flight counts are removed from the
  assembled string. The transfer triple is printed only after a real
  transfer attempt, and the cache/data stage pair only when bootstrap did not
  reach its success tuple.
- `abn4` prints the two newest abnormal exits, and `s2=<name>/<pid>/<signal>`
  records the last `OS_REASON_SIGNAL` exit from its `osr_code`.
- the first-thread wait class now includes the waitq kind:
  `w=<hint>/<wait>/<P|S|R|->`, where `S` is a port-set receive, `R` a
  special-reply-port receive and `P` any other port receive.
- the comparison memory sample moves after readiness with the existing
  boot argument `gta4l-sample=570` (about 600 s uptime, roughly 300 s after
  the previous readiness point). No code change.

A host reconstruction is a budget check, not a device observation.

## Kernel

| Field | Value |
| --- | --- |
| SHA-256 | `5a811cf33347d1c9bc2d92e99cbdac910e27237720198cb366f4e8d0ac8bbadb` |
| Bytes | 51,916,800 |
| Label | `gta4l s5y:` |
| Source | 21H461 `d8b80295118e` + tracked board patches |
| Display/key-store post-link check | PASS (`out/gta4l/s5y-display-check.json`) |
| Original display family | `2e044ee6...`, unchanged |
| Storage-ABI audit | `out/gta4l/storage-abi-5a811cf33347`, 190 slots / 181 bindings / native 4K |
| Storage-ABI test | PASS, positive and negative checks |

The final kernel was audited after the last build. No kernel build followed
the audit.

## Waitq qualification

`gta4l_thread_wait_class` reads `thread->state`, `thread->block_hint` and
`thread->waitq` under `thread_lock`. While a thread is waiting, it is still
enqueued on that waitq, so the containing port or port set cannot be freed;
the waitq type and `ip_specialreply` are immutable for the live object. The
helper takes no waitq or port lock, and reads no stack, wait event, turnstile,
owner or user address. The BSD caller obtains the thread with `proc_find`,
`proc_lock` and `proc_thread`, takes a thread reference and drops the proc
lock before the read; the launchd panic path keeps the invalid `255/9/-`
markers and never calls it.

`R` means the thread is receiving on a special reply port. That is the
port used by synchronous IPC replies, but the sample does not identify the
peer or prove a dependency; it only separates that class from an idle
port-set receive (`S`) and from a plain port receive (`P`).

## Data seed and payload

S5y reuses the S5v Data seed unchanged: raw `73e9f0cd…`, packed
`a19fe3f4…`, UUID `A3168F05-0F99-42FE-AA9F-F0276C1AFBB1`, three-label
root-owned policy `015edbb5…`.

Payload (80 MiB):

| Field | Value |
| --- | --- |
| SHA-256 | `670d4f05d41ba6a1dfe93a73dd03fcd2d37340050febeff9c08d19780c94fe42` |
| Kernel | `5a811cf3...` |
| Seed | `73e9f0cd...`, packed `a19fe3f4...` |
| Trust | original `7416ca4f...` |
| Arguments | `sheng-pmgr=2 gta4l-deadline=900 gta4l-sample=570 offline-key-events=1 sheng-aks=1` |
| Diagnostic | `emmc-block-3-root-data` (five root tokens) |

The ADT/payload contract PASSed, including the packed seed, trust placeholder,
root tokens, exactly one diagnostic argument and the new sample argument.

## BOOT image

| Field | Value |
| --- | --- |
| SHA-256 | `cee13848c78c18bf12522390de40df915c642a46b3fc6d14708686466d5ee9df` |
| Bytes / blocks | 85,688,320 / 20,920 |
| First 4 KiB | `4664cd22c5459ddb0d164c130d50ce72eef2b9c4035ceee6a9a2439ceecad607` |
| Last image block | `0c78f1b7...` |

`scripts/check-gta4l-boot-image.py` PASSed 18/18 against the S5r baseline;
only the RAM disk differs, no trailing data, and the expected payload hash
matches. Result:
`out/gta4l/ram-root-emmc-s5y-diagnostics-evidence/boot-image-check.json`.

## Host suites

| Suite | Result |
| --- | --- |
| `test-gta4l-panic-bound.py` | PASS; S5y fixture 893 chars, S5x 1023-char control rejected, full abnormal tail retained, removed fields absent from the assembled sources |
| `test-gta4l-display-diagnostics.py` | PASS; S5y label, guaranteed selectors, trimmed histogram, AKS attribution, negative controls |
| `test-gta4l-panic-format.py` | PASS |
| `test-gta4l-boot-image.py` | PASS |
| `test-gta4l-diagnostic-package.py` | PASS |
| `test-gta4l-diagnostic-payload.py` | PASS |
| `test-gta4l-storage-abi.py` | PASS |
| `AppleKeyStoreState/test_closed_boundary.py` | PASS (host shim only) |
| `test-gta4l-emmc.py` | PASS, 221 scenarios / 137 mutation controls |
| `test-gta4l-emmc-probe.py` | PASS, 196 scenarios / 100 mutation controls |
| `test-gta4l-emmc-block.py` | PASS, 528 adapter / 29 verified-read / 47 core + 35 mutation controls |

## Device state

A fresh read-only preflight on 2026-11-20 matched the S5x post state:
full p69 `605f2daa…`, image `d04dfc0d…`, first 4 KiB `3946119d…`,
protected partitions, manifest and both vroots. The image was pushed,
rehashed on the device, written as exactly 20,920 x 4,096 bytes to
`/dev/block/mmcblk0p69`, synced and read back:

| Region | Post-write value |
| --- | --- |
| Image region | `cee13848c78c18bf12522390de40df915c642a46b3fc6d14708686466d5ee9df` |
| First 4 KiB | `4664cd22c5459ddb0d164c130d50ce72eef2b9c4035ceee6a9a2439ceecad607` |
| Last image block | `0c78f1b7...` |
| After-image block | `ad7facb2...` |
| Last partition block | `575bebc5...` |
| Full p69 | `ae02727932c4818d9a02eee50597007cb49fbd956ac4c34672384558b1107532` |
| RECOVERY / EFS / sec_efs | `14e11370...` / `51fa824c...` / `3a265d58...` |

The device staging copy was removed. Exactly one owner boot is pending; do
not boot the image twice. After that boot, record the `gta4l s5y:` summary
and close out against full p69 `ae027279…`.

## Limits

The summary fixture is a host reconstruction and the wait sample is one
first-thread observation per process. `P/S/R` classifies the receive but not
its peer, and `R` does not prove that the wait is the display dependency.
Jetsam reasons are recorded only on the exit path. AKS selector 10 remains
key wrapping and selector 31 remains an unsupported configuration query;
neither is answered. The detailed audit and decision tree are in
`$HOME/.opencode/plan/gta4l-s5x-result-audit-s5y-plan.md`.
