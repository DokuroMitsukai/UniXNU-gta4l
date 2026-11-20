# S5z build record

Date: 2026-11-20. Scope: diagnostic-only follow-up to S5y. S5z does **not**
change the Data policy, display selector answers, trust, root, storage, 60 Hz
policy or AKS refusals. It adds one qualified observation and fixes the
summary tail budget:

- on a special-reply receive (`w=.../R`) the summary now reports the sync-IPC
  link state and, when the request is still queued at its destination, the
  bounded launchd service name: `w=<hint>/<wait>/R/<link>:<name>,...`.
- the same wait sample is taken at `gta4l-sample=570` and printed as `m1=`,
  next to the post-ready memory sample `m0=`.
- the trapping `brk` record is the last format field, so its 360-byte maximum
  can truncate only itself, never `abn4`/`objc`/`tramp`.
- the label is `gta4l s5z:`.

A host reconstruction is a budget check, not a device observation.

## Peer-read qualification

The source was checked before writing any code:

- A thread blocked in `mach_msg_trap_receive` holds `ith_object`, a reference
  on the receive port (`osfmk/ipc/mach_msg.c`), until
  `mach_msg_receive_results`. A waiting thread is still enqueued on its
  waitq, so the containing port cannot be freed. The helper takes one more
  reference under the thread lock than it releases.
- `ip_sync_link_state`, `ip_sync_inheritor_port` and the destination
  reference are established under the special reply port's `ip_mq_lock`
  (`osfmk/ipc/ipc_port.c`). The helper reads them under the same lock and
  takes its own destination reference before unlocking.
- Only one port lock is held at a time: the thread lock is dropped first,
  the special reply lock is dropped before the destination lock, and no
  other lock is held during either.
- A launchd service label is `ip_service_port`, not kolabeled, and its
  `ispl_service_name` is allocated with `strlen + 1` and `strlcpy`
  (`osfmk/ipc/ipc_service_port.c`). The board copy is bounded by both the
  caller's 16-byte buffer and
  `MACH_SERVICE_PORT_INFO_STRING_NAME_MAX_BUF_LEN`.
- The destination identity is only available while the state is
  `PORT_SYNC_LINK_PORT`. For `WORKLOOP_KNOTE`/`WORKLOOP_STASH`/`ANY` the
  summary prints the state only.
- The launchd panic suffix does not take this path: the wait sampling stays
  behind `gta4l_deadline_context`, set only by the deadline thread call.

`ip_release` runs in thread-call context without other locks, which is the
normal Mach port release path. No stack, wait event, turnstile, owner, user
address or thread suspension is used.

## Kernel

| Field | Value |
| --- | --- |
| SHA-256 | `2c61675c2a1a73a0808417fb66c18d556123658d805c6357b249102034d85678` |
| Bytes | 51,916,800 |
| Label | `gta4l s5z:` |
| Source | 21H461 `d8b80295118e` + tracked board patches |
| Display/key-store post-link check | PASS (`out/gta4l/s5z-display-check.json`) |
| Original display family | `2e044ee6...`, unchanged |
| Storage-ABI audit | `out/gta4l/storage-abi-2c61675c2a1a`, 190 slots / 181 bindings / live native 4K |
| Storage-ABI test | PASS, positive and negative checks |

The final kernel was audited after the last build. No kernel build followed
the audit.

## Payload and BOOT image

S5z reuses the S5v Data seed unchanged: raw `73e9f0cd…`, packed `a19fe3f4…`,
UUID `A3168F05-0F99-42FE-AA9F-F0276C1AFBB1`, three-label root-owned policy
`015edbb5…`.

| Field | Value |
| --- | --- |
| Payload SHA-256 | `2861eae655421d97ce6105bdd44199ca14671b554a43c3094b5bf059121f0efd` |
| Payload size | 80 MiB |
| Trust cache | original `7416ca4f...` |
| Arguments | `sheng-pmgr=2 gta4l-deadline=900 gta4l-sample=570 offline-key-events=1 sheng-aks=1` |
| Diagnostic | `emmc-block-3-root-data` (five root tokens) |
| BOOT SHA-256 | `d1532b33684c468d9db15f30b16d54da0b8b2a11a09479e92fb5aeb01d6320d9` |
| BOOT bytes / blocks | 85,688,320 / 20,920 |
| First 4 KiB | `a7fd4e0fa9b0f3ed27bd6ceb77c9571a6dbf86aaea7ab29184644617e4f212fe` |

The ADT/payload contract PASSed. `scripts/check-gta4l-boot-image.py` PASSed
18/18 against the S5r baseline; only the RAM disk differs, there is no
trailing data, and the expected payload hash matches. Result:
`out/gta4l/ram-root-emmc-s5z-diagnostics-evidence/boot-image-check.json`.

## Host suites

| Suite | Result |
| --- | --- |
| `test-gta4l-panic-bound.py` | PASS; worst-case fixed fields 911 characters, S5x 1023 and S5y 961 controls, trap record last, peer read bounded and reference-counted |
| `test-gta4l-display-diagnostics.py` | PASS; S5z label, post-ready sample, special-reply field, AKS attribution, negative controls |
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

A fresh read-only preflight on 2026-11-20 matched the S5y post state:
full p69 `ae027279…`, image `cee13848…`, first 4 KiB `4664cd22…`, the
partition boundaries, RECOVERY/EFS/sec_efs, the userdata manifest and both
vroots. The image was pushed, rehashed on the device, written as exactly
20,920 x 4,096 bytes to `/dev/block/mmcblk0p69`, synced and read back:

| Region | Post-write value |
| --- | --- |
| Image region | `d1532b33684c468d9db15f30b16d54da0b8b2a11a09479e92fb5aeb01d6320d9` |
| First 4 KiB | `a7fd4e0fa9b0f3ed27bd6ceb77c9571a6dbf86aaea7ab29184644617e4f212fe` |
| Last image block | `0c78f1b7...` |
| After-image block | `ad7facb2...` |
| Last partition block | `575bebc5...` |
| Full p69 | `6dbff9034b83a862593e9e84d1a68aef318166a2e7f18ea8037fd7462fa4fc2c` |
| RECOVERY / EFS / sec_efs | `14e11370...` / `51fa824c...` / `3a265d58...` |

The device staging copy was removed and the owner booted S5z exactly once.
The boot panicked in the summary formatter at the deadline; see "Owner boot
result" below. A read-only close-out then matched full p69 `6dbff903…`, the
image region, the boundary blocks, RECOVERY/EFS/sec_efs, the manifest and
both vroots. **S5z is consumed; never boot or reflash it.**

## Owner boot result: formatter defect

The owner booted S5z once. It panicked with a kernel data abort before the
`gta4l s5z:` line was printed:

```text
pc 0xfffffff0072b6120 lr 0xfffffff0072b55ec esr 0x96000005 far 0x1
x19 0x1 x24 0x0
__doprnt+0xc10  <- snprintf+0x3c <- gta4l_build_summary+0x120c
                <- gta4l_deadline_fire+0x38 <- thread_call_invoke
```

`__doprnt` was executing `ldrsb w0, [x19, x24]`, the `%s` copy loop, with
`x19 = 1`. In `gta4l_build_summary` the argument list passed `m1` before the
five `a=` integers, so `m1=%s` consumed `alive_media` (1) as a pointer. The
compiler confirms the same line with two `-Wformat` errors:

```text
kern_exec.c:8669:41: format specifies type 'int' but the argument has type 'char *'
kern_exec.c:8671:6:  format specifies type 'char *' but the argument has type 'int'
```

This is an S5z diagnostic-build defect, not a userland or display result.
The deadline thread call panics by design after building the line, so the
boot reached the same point as earlier rungs; the only loss is the summary,
and therefore all display data for this rung. The same builder also serves
the launchd failure suffix, so it would have hidden such a failure too.

### Read-only close-out: PASSED

| Region | Value |
| --- | --- |
| Full p69 | `6dbff9034b83a862593e9e84d1a68aef318166a2e7f18ea8037fd7462fa4fc2c` |
| Image region | `d1532b33…` |
| First 4 KiB | `a7fd4e0f…` |
| Blocks 20,919 / 20,920 / 24,575 | `0c78f1b7…` / `ad7facb2…` / `575bebc5…` |
| RECOVERY / EFS / sec_efs | `14e11370…` / `51fa824c…` / `3a265d58…` |
| userdata manifest | `3ddf4d4f…` |
| OS.vroot / SystemOS.vroot | `5f14cb46…` / `e3cbe583…` |

No write, mount or reboot. The tablet is in TWRP with battery 100% and
Data/userdata unmounted.

## How to read the line (for the fixed follow-up)

- `w=2/1/R/1:<name>,2/1/S`: SpringBoard's main thread waits on a special
  reply port whose request is still queued at the named service port;
  `1:<name>` is the state plus the service label, `2/1/S` is backboardd on a
  port set. Without a name the service port label was absent or the state was
  not `PORT` (2 = workloop knote, 3 = workloop stash, 0 = dequeued/any).
- `m1=...`: the same sample at about 570 s. The same class and service at
  `m1` and `w` mean a persistent wait; a different service means transient
  sync calls.
- `brk=` is last. If it is cut at 1023 characters, the fixed fields before it
  are intact.

Matching values steer the next rung:

- `1:<svc>` at both samples: that service never dequeues SpringBoard's
  request. Investigate that service (absence, wedged state, AKS/FDR or a
  disabled daemon).
- `2:`/`3:` at both: the server accepted the request and is stuck
  processing; sample that server's threads next.
- `R` only at the deadline, or different services: transient sync calls;
  return to why SpringBoard never requests swaps (scene and display arrival).

## IOMFB_FDR_Loader (read-only host check)

The 21H461 OS restore was listed read-only; no system volume was mounted or
modified. The job and binary were extracted to an untracked temporary
directory:

| Item | Value |
| --- | --- |
| Binary | `usr/bin/IOMFB_FDR_Loader`, 210,928 bytes, SHA-256 `3ee8ec0db0f11254c3651870abe03cfcf7e427160d3a8bc960f6c6c568b78850` |
| Plist | `System/Library/LaunchDaemons/com.apple.iomfb_fdr_loader.plist`, SHA-256 `36e6f3f356663622549cb885561ab806b57bcd87ab060ea266207147da976412` |

The plist runs the helper once at load (`RunAtLoad`, no `KeepAlive`) with
`--launchd_boot`, and registers LaunchEvents for IOMFB service properties
`IOMFBLaunchFDR` and `IOMFBLaunchFDRUserCal`. The binary links
`libFDR`/`libFDRDecode` and `IOMobileFramebuffer`, and its strings cover FDR
bundle fetch, AMFDR decoding, MD5 checks, vendor/global calibration and the
`/System/Library/Display` fallback. Failure strings include "FDR bundle is
empty" and "FDR bundle is not trusted".

The S5y exit status 1 (raw 256, no exit reason) is therefore consistent with
a one-shot calibration push finding no usable Apple FDR store, which is
expected on this board. The job does not signal SpringBoard and is not
respawned; this is evidence against it being a launch gate, not proof that
uncalibrated display output is unaffected.

## Limits

This rung produced no display data because the summary formatter
panicked. The wait sample is one first-thread observation per process, now
at two times. It names the destination only in `PORT_SYNC_LINK_PORT`; it does not
prove the request is the display dependency. The service name is truncated
to 12 characters. The summary fixture is a host reconstruction. Jetsam
reasons are recorded only on the exit path. AKS selector 10 remains key
wrapping and selector 31 remains an unsupported configuration query; neither
is answered, and the key-store stand-in supplies no key, keybag, passcode or
secure storage. The detailed audit and decision tree are in
`$HOME/.opencode/plan/gta4l-s5y-result-audit-s5z-plan.md`.
