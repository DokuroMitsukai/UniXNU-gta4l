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

## Device state and owner boot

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

The device staging copy was removed, the owner booted S5y exactly once, and
a read-only close-out matched full p69 `ae027279…`, the image region, the
first and last image blocks, the after-image block, the last partition
block, RECOVERY/EFS/sec_efs, the userdata manifest and both vroots. **S5y is
consumed; never boot or reflash it.**

### Deadline summary

```text
gta4l s5y: up=932 ready=296 pid1=launchd pb=1 ram=82/6723/0 emmc=2
03279 vrfy=1005055 np=169 bad=0 sr=1/3/0/0/54 union=1/14809021 ex=
3/381 xh=262 ns=1/2/8/9/o=0/1/0/0/118 s2=financed/241/5 j=0/0/0/-1
/none mem=1448/87098/0 ml=70 pg=114400/65674/217437 m0=602/6699/88
899/0 a=11111 w=2/1/R,2/1/S dsp=10/0/1/1/1/1/0 1200x2000 s0/1 p0/0
w0/0/0 f0 v0/60/0/0/0/1/0 c=4/0 n=4 C55:backboar:0:15/12 F57/2c7
L50/2c7 C90:MobileGe:0:2/1 F28/2f0 L28/2f0 +2 h=4:0/0,5:0/0,6:1/0,
72:0/0,79:2/2,12:1/1,15:1/1,22:1/1,27:1/1,28:1/1,29:1/1,33:1/1,8:2
/0,88:1/0+4 aks=3/0/0/108/504/30 f10=122:security/22/e00002c7 f31=
171:profiled/8/e00002c7 u=104/493/30 pres=cd1/la1/cs1/loc0/ids0/kb
d1 brk=SB:none;LA:none;X:financed/241-241/1/1/1/c:1812e12f0/c:1812
e12f0/c:1812e12f0/c:1812e12f0 sb=1/0/0/0/0 data=16384/10012 owner-
root: trust=1 apple=80 decision=1 accepted=1 ro=1 drv=online=1 win
=2 errors=0 recov=0 offline=0 mount=1 abn4=financed/241/5/2/5;IOMF
B_FDR_Lo/82/256/0/0 objc=none/0 tramp=0 @kern_exec.c:8637
frames fffffff007a7dc1c fffffff0072f50f8 fffffff0072f6848 fffffff0
0742b4a4
pages=0x0000000000079c4a
free=0x0000000000005a8
```

Line breaks above are the owner's transcription wraps. The `@kern_exec.c`
and following lines are the panic header, not part of the 893-character
summary.

(The owner transcription wraps the line; the summary above is reflowed, not
a second measurement.)

### Findings

- **The budget fix is confirmed on the device.** The whole line survived to
  `tramp=0`; the trailing `@kern_exec.c:8637`, frames, `pages=` and `free=`
  belong to the panic header, not the summary.
- **The display stall is unchanged for the sixth rung.** Selectors 4, 5 and
  72 are 0, there is no prepare, swap or frame, and backboardd again has 15
  calls with 12 failures. `+2` omits the two zero-call clients
  (`IOMFB_FDR_Loader`, `PerfPower`).
- **SpringBoard's main thread sampled on a special-reply receive
  (`w=2/1/R`); backboardd sampled on a port-set receive (`2/1/S`).** A
  special-reply receive is the shape of a synchronous user-space IPC reply
  wait; IOKit user-client calls are kernel MIG and handled inline. backboardd
  looks idle. This is one first-thread sample per process: it does not prove
  a persistent stall and does not identify the peer.
- **`s2=financed/241/5` is SIGTRAP**, and the `X` trap record shows the same
  shared-cache PC as S5v (`0x1812e12f0`), i.e. the Swift assertion path.
  S5w stalled without this trap, so it is not necessary for the stall.
- **`abn4` (newest first): `financed/241/5/2/5` then
  `IOMFB_FDR_Lo/82/256/0/0`.** The latter is `IOMFB_FDR_Loader` exiting with
  status 1 and no exit reason. It is a display-family factory-calibration
  helper that opened an IOMFB client and made no selector calls. Whether
  this is normal on non-Apple hardware is not established; no copy of the
  binary exists on the host.
- **Memory pressure is strongly disfavoured.** Wired memory is flat
  (88,899 pages at about 602 s, 87,098 at 932 s), there is no jetsam exit,
  the compressor holds 0 pages and `ml=70`. Reclaimable
  inactive+speculative is about 1.1 GiB.
- **AKS is unchanged.** 108 opens / 504 calls / 30 errors; selector 10 (key
  wrapping) x22 attributed to pid 122 `security…` and selector 31 x8 to pid
  171 `profiled`, all `e00002c7`. Attribution only; no refusal changed.
- **Storage, root and trust are clean.** `bad=0`, RAM failures 0, trust 1,
  apple 80, decision 1, accepted 1, ro 1, driver online with two windows,
  no errors, recoveries or offline events, mount 1.
- **Data has 10,012 of 16,384 blocks free** at the deadline.

## Limits

The summary fixture is a host reconstruction and the wait sample is one
first-thread observation per process. `P/S/R` classifies the receive but not
its peer, and `R` does not prove that the wait is the display dependency.
Jetsam reasons are recorded only on the exit path. AKS selector 10 remains
key wrapping and selector 31 remains an unsupported configuration query;
neither is answered. The detailed audit, the close-out table and the S5z decision tree are in
`$HOME/.opencode/plan/gta4l-s5y-result-audit-s5z-plan.md`.
