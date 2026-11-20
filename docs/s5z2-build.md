# S5z2 build record

Date: 2026-11-20. Scope: diagnostic-only repair of S5z. S5z2 changes no
policy, selector answer, trust, root, storage, 60 Hz or AKS refusal. It fixes
the S5z summary defect and adds the gates that would have stopped that image
before the owner boot.

## Defect and fix

S5z passed `m1` before the five `a=` integers. `m1=%s` therefore read
`alive_media` (1) as a pointer and panicked in `__doprnt` at the deadline
(`far=1`). S5z2 moves `m1` after `alive_media`; no other summary change.

The compiler reproduces the S5z call with two `-Wformat` errors at the exact
lines, and the new full-table test rejects the saved S5z argument order as a
negative control. The fix itself was independently reviewed conversion by
conversion (68/68 pair correctly after the move); the review found no other
format mismatch in the patched files.

## New gates

- `scripts/check-gta4l-format.py`: replays every patched kernel file's
  compile record with `-fsyntax-only -Werror=format`, and requires
  `format(printf, 4, 5)` on both probe helpers. `--expect-fail` requires an
  actual format diagnostic, not just a nonzero compiler exit.
- `scripts/test-gta4l-panic-bound.py`: pins the **full 68-argument order**
  of the final summary, renders one sentinel per argument expression (not
  per position), and pins the four inner `sbw`/`m1` calls and the owner-root
  summary order. Negative controls swap `m1`/`alive_media`,
  `mem_free`/`mem_wire` and `dsp`/`pres`; all are rejected.
- Adding the probe attribute exposed two real extra-argument bugs in the
  selector histogram (an `inflight` argument was passed to a 3-conversion
  format). The unused arguments were removed; output is unchanged.
- `scripts/check-gta4l-preflash.py` runs the gates and writes a report bound
  to the kernel, payload and BOOT hashes. The flash helper must require it.

Negative controls on the saved S5z sources:

| Gate | S5z result |
| --- | --- |
| Compiler format | fails with `%d`←`char *` and `%s`←`int` at 8669/8671 |
| Full argument table | fails with `m1` before the five `a=` flags |
| Probe attribute | S5z probes lack the attribute; fixed probes compile with `-Wall -Wextra -Werror` |

## Kernel

| Field | Value |
| --- | --- |
| SHA-256 | `9f405b6719c293807147cb014154c673f4b07b35147f02fa2b18c3e5e6ad191e` |
| Bytes | 51,916,800 |
| Label | `gta4l s5z2:` |
| Source | 21H461 `d8b80295118e` + tracked board patches |
| Display/key-store post-link check | PASS (`out/gta4l/s5z2-display-check.json`) |
| Original display family | unchanged |
| Storage-ABI audit | `out/gta4l/storage-abi-9f405b6719c2`, 190 slots / 181 bindings / live native 4K |
| Storage-ABI test | PASS, positive and negative checks |

The final kernel was audited after the last build; no build followed it.

## Payload and BOOT image

| Field | Value |
| --- | --- |
| Payload SHA-256 | `a75b4a42419b819ee35626f4d30a1417e38a3f6cd0e89fee54fdc583263b7343` |
| Payload size | 80 MiB |
| Seed / trust | unchanged S5v seed `73e9f0cd…`, original trust `7416ca4f…` |
| Arguments | `sheng-pmgr=2 gta4l-deadline=900 gta4l-sample=570 offline-key-events=1 sheng-aks=1` |
| Diagnostic | `emmc-block-3-root-data` |
| BOOT SHA-256 | `addca74f79696708f4089635b0f60ea93374d439b780b1843b408a0155585430` |
| BOOT bytes / blocks | 85,688,320 / 20,920 |
| First 4 KiB | `adb6ef0dcc6fdb6d55cfa82f42c6db4378f02a8ffb4bf0f794202eaa6609dfb3` |

The ADT/payload contract PASSed; the boot-image gate PASSed 18/18 against
S5r. Result:
`out/gta4l/ram-root-emmc-s5z2-diagnostics-evidence/boot-image-check.json`.

## Host suites

| Suite | Result |
| --- | --- |
| `check-gta4l-format.py` | PASS, 9 patched files; S5z negative control fails with a format error |
| `test-gta4l-panic-bound.py` | PASS, full 68-argument table, sentinels, inner/owner calls; S5z order rejected |
| `test-gta4l-display-diagnostics.py` | PASS, S5z2 label and negative controls |
| `test-gta4l-panic-format.py` | PASS |
| `test-gta4l-storage-abi.py` | PASS |
| payload / packager / boot-image self-tests | PASS |
| `AppleKeyStoreState/test_closed_boundary.py` | PASS (host shim only) |
| `test-gta4l-emmc.py` | PASS, 221 scenarios / 137 mutation controls |
| `test-gta4l-emmc-probe.py` | PASS, 196 / 100 |
| `test-gta4l-emmc-block.py` | PASS, 528 adapter / 29 verified-read / 47 core + 35 mutation controls, 0 FAIL |

## Device state

A fresh preflight on 2026-11-20 matched the S5z post state (full p69
`6dbff903…`, image `d1532b33…`, first 4 KiB `a7fd4e0f…`, protected
partitions, manifest and both vroots). The image was pushed, rehashed on the
device, written as exactly 20,920 x 4,096 bytes to `/dev/block/mmcblk0p69`,
synced and read back:

| Region | Post-write value |
| --- | --- |
| Image region | `addca74f79696708f4089635b0f60ea93374d439b780b1843b408a0155585430` |
| First 4 KiB | `adb6ef0dcc6fdb6d55cfa82f42c6db4378f02a8ffb4bf0f794202eaa6609dfb3` |
| Last image block | `0c78f1b7...` |
| After-image block | `ad7facb2...` |
| Last partition block | `575bebc5...` |
| Full p69 | `620ef17bfd5692b1ea5ec1443545d1710ed0326530e2cf3d84a1404a57e304fa` |
| RECOVERY / EFS / sec_efs | `14e11370...` / `51fa824c...` / `3a265d58...` |

The device staging copy was removed and the owner booted S5z2 exactly once.
The boot result and close-out follow. **S5z2 is consumed; never boot or
reflash it.**

## Owner boot result: PASSED

The fixed formatter printed the complete line through the final `brk=`
record. The line, with the owner's display wraps preserved:

```text
gta4l s5z2: up=932 ready=297 pid1=launchd pb=1 ram=76/8175/0 emmc=
203849 vrfy=1005626 np=167 bad=0 sr=1/3/0/0/54 union=1/14809021 ex
=3/404 xh=271 ns=1/2/8/9/o=0/1/0/0/132 s2=financed/220/5 j=0/0/0/-
1/none mem=1077/88184/0 ml=70 pg=113151/66594/218454 m0=602/753/88
531/0 a=11111 m1=2/1/R/2:- w=2/1/R/2:-,2/1/S dsp=10/0/1/1/1/1/0 12
00x2000 s0/1 p0/0 w0/0/0 f0 v0/60/0/0/0/1/0 c=4/0 n=4 C55:backboar
:0:15/12 F57/2c7 L50/2c7 C90:MobileGe:0:2/1 F28/2f0 L28/2f0 +2 h=4
:0/0,5:0/0,6:1/0,72:0/0,79:2/2,12:1/1,15:1/1,22:1/1,27:1/1,28:1/1,
29:1/1,33:1/1,8:2/0,88:1/0+4 aks=3/0/0/111/482/23 f10=116:security
/19/e00002c7 f31=165:profiled/4/e00002c7 u=107/471/23 pres=cd1/la1
/cs1/loc0/ids0/kbd1 sb=1/0/0/0/0 data=16384/9032 owner-root: trust
=1 apple=80 decision=1 accepted=1 ro=1 drv=online=1 win=2 errors=0
 recov=0 offline=0 mount=1 abn4=accessoryupd/266/256/0/0;financed/
220/5/2/5 objc=none/0 tramp=0 brk=SB:none;LA:none;X:financed/220-20
/1/1/1/c:1812e12f0/c:1812e12f0/c:1812e12f0/c:1812e12f0 @kern_exe
c.c:8699
```

`financed/220-20/1/1/1` in the `X:` trap record is almost certainly the
owner's transcription of `220-220`, split at a line wrap: the format prints
first-last pid and the trap count is 1.

### What the line establishes

| Field | Reading |
| --- | --- |
| `dsp=10/0/1/1/1/1/0`, `h=4:0/0,5:0/0,72:0/0` | Selectors 4, 5 and 72 unused; no prepare, swap or frame. The display stall is unchanged for the eighth rung. |
| `m1=2/1/R/2:-` | At 602 s SpringBoard's sampled first thread was in a special-reply receive with linkage state 2. |
| `w=2/1/R/2:-,2/1/S` | At 932 s the same state for SpringBoard; backboardd on a port-set receive. |
| `mem=1077/88184/0 ml=70`, `m0=602/753/88531/0` | Wired flat (88,531 to 88,184 pages), compressor 0, no jetsam, level 70. Memory pressure strongly disfavoured. |
| `bad=0`, `sr=`, owner-root, `drv=` | Storage, root and trust clean. |
| `aks=` / `f10=` / `f31=` | Same refusal pattern as the earlier rungs; no justification to change the refusals. |
| `s2=financed/220/5`, `brk=X:financed/...` | Known Swift-assertion SIGTRAP, fourth sighting. S5w stalled without it, so it is not necessary for the stall. |
| `abn4=accessoryupd/266/256/0/0;financed/...` | `accessoryupd` exit status 1 is new in the visible ring; significance unknown. |
| `brk=` last | Budget fix holds; the 360-byte trap record could truncate only itself. |

### Link state 2 (source-verified)

`ipc_right.c` sets the linkage from the receiver's `ith_knote` when a
receiver copies out a send-once right to a special reply port, and
`filt_machport_stash_port` records `PORT_SYNC_LINK_WORKLOOP_KNOTE` for the
workloop knote. At both samples, therefore, a server process had dequeued
SpringBoard's request through its own kqueue/workloop knote, held the reply
right, and had not replied.

This does not prove that the 602 s and 932 s samples are the same request or
the same server, and it does not prove the server was executing at sampling
time. The `-` service label is expected: S5z2 reads a launchd label only in
state 1, where the destination port is known. `ip_pid` is set only on the
PORT to NO_LINKAGE transition, so it is not valid for state 2 and was not
used.

### Read-only close-out: PASSED

| Region | Value |
| --- | --- |
| Full p69 | `620ef17bfd5692b1ea5ec1443545d1710ed0326530e2cf3d84a1404a57e304fa` |
| Image region | `addca74f79696708f4089635b0f60ea93374d439b780b1843b408a0155585430` |
| First 4 KiB | `adb6ef0dcc6fdb6d55cfa82f42c6db4378f02a8ffb4bf0f794202eaa6609dfb3` |
| Blocks 20,919 / 20,920 / 24,575 | `0c78f1b7...` / `ad7facb2...` / `575bebc5...` |
| RECOVERY / EFS / sec_efs | `14e11370...` / `51fa824c...` / `3a265d58...` |
| userdata manifest | `3ddf4d4f494a8e6387da12b5cca9af627119abc1a345a84c867afbae93cf989f` |
| OS.vroot / SystemOS.vroot | `5f14cb46...` / `e3cbe583...` |

No write, mount or reboot. A second hash-only re-check matched the same
values. **S5z2 is consumed; never boot or reflash it.**

## Independent review

The read-only review confirmed the 68-conversion pairing, the inner and
owner-root calls, the attribute positions, and the lock/reference paths. It
also found gate weaknesses: the compiler negative control could pass for the
wrong reason, the sentinel render was positional, same-type swaps outside the
edited window were untested, and the inner calls were unpinned. Those were
fixed before this record was written. Remaining low-severity notes: a
theoretical PID-reuse race in the name-to-PID lookup, the cached
`gta4l_owner_data_mount` lifetime, and a tiny deadline/launchd-panic
concurrency window. None is reachable as a memory-safety issue in this
diagnostic boot.

## Limits

S5z2 produced no frame. The wait sample remains one first-thread
observation per process at two times; it names the destination only while
the request is still queued at a launchd service port, cannot name the
server for linkage state 2, truncates names to 12 characters, and does not
prove the request is the display dependency. The summary fixture is a host
reconstruction. Jetsam reasons are recorded only on the exit path. AKS
selector 10/31 remain refused and the key-store stand-in supplies no key
material. See `gta4l-s5z-result-audit-fix-plan.md` for the full gate plan.
