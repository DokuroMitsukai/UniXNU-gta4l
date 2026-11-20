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
- a tighter 1024-byte summary: the top-process field, `bbpid`, display
  registration/block detail and selector in-flight counts are removed;
  `abn4` keeps two entries; the new fields precede `brk`.

The host reconstruction claimed 902 bytes, but it used a display string
without `pw=`, `pm=`, `sel=`, `err=` or `aks=`. The real S5x line is exactly
1023 characters, so the `snprintf` cap truncated it. The claim that `sel=`,
`err=` and `p=` were dropped was also wrong: they arrive inside the display
probe's `dsp=%s` string. The budget work did not succeed.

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

The device staging copy was removed. The single owner boot followed; the
result and close-out are below. S5x is consumed; never boot or reflash it.

## Owner boot result

The one boot reached the expected deadline at `up=931` (`ready=298`). The
display stall is unchanged: selectors 4, 5 and 72 stayed zero, selector 6
made one successful call, prepare, swaps and frames stayed zero, and
backboardd again made 15 calls with 12 failures. SpringBoard stayed alive
(`sb=1/0/0/0/0`) and no user BRK was recorded.

Memory pressure became unlikely. There were no jetsam exits
(`ns=1/2/8/9/o=0/1/0/0/125`, `j=0/0/0/-1/none`), `memorystatus_level` was
69, and the compressor held zero pages. Free was 5,146 pages (about
20.1 MiB), wired 87,172 (about 340.5 MiB), active 114,070 (about 445.6 MiB),
inactive 63,681 (about 248.8 MiB) and speculative 211,506 (about 826.2 MiB).
The earlier free-page concern therefore reflected file cache, not proven
pressure. The comparison sample `m0=256/450471/60510/0` ran at uptime 256 s,
before `ready=298`; it is a pre-userland baseline, not a growth comparison.

The wait sample was `w=2/1,2/1`. Hint 2 is `kThreadWaitPortReceive`, which
`ipc_mqueue.c` sets for every Mach receive, including idle run-loop receives
and synchronous reply waits. Both first threads were therefore in some Mach
receive; the sample does not establish that they were idle or identify a
peer or dependency.

AKS had 111 opens, 557 calls and 28 errors. Selector 10 (20 failures) was
attributed to pid 118 `security` and selector 31 (8) to pid 176 `profiled`,
both `e00002c7`; preferred selectors 7/14/17/35 stayed error-free and all 28
errors remained outside the four-entry process table. Vsync was
`v0/60/0/0/0/1/0`: one start, zero arms, sends and refresh-property reports,
which follows selector 72 never registering a client.

Storage, root and trust stayed clean: `bad=0`, driver online with zero
errors/recoveries/offline, `mount=1`, and `trust=1 apple=80 decision=1
accepted=1 ro=1`. Data had 7,348/16,384 blocks free and RAM writes were
8,716.

Two defects remain. The 1023-character cap truncated the tail after
`abn4=sysstatusch`, so the one signal-namespace exit (`ns` 2 = 1) is
unidentified and `objc/sig/tramp` were lost. The abnormal-exit ring also
prints its two oldest entries, not the newest.

## Read-only close-out

Re-measured after the owner boot, without writing:

| Region | Value |
| --- | --- |
| Full p69 | `605f2daa09092f4001b9a33b1ebbd1580d989ab7d2fb30937d73e1ad28794f0c` |
| Image region (20,920 x 4 KiB) | `d04dfc0dbe3263a41bc116bf9bb618ffe117c0c5dbb52a8f00bdbf734c80ae95` |
| First 4 KiB | `3946119dc1590c9a8afe821b07b084bd7649ff65d7df7d3aaae369289acac52e` |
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
matched. No write was issued. S5x is consumed; do not boot or reflash it
again.

## Limits

The jetsam fields attribute exits, not intent. The reason histogram is only
updated on the exit path and cannot prove that memory pressure caused the
stall. The wait sample is one first-thread observation per process; the
first thread is the main thread in practice (`p_uthlist` is tail-inserted)
but `block_hint` 2 covers every Mach receive, so it cannot distinguish an
idle run loop from a synchronous reply wait and identifies no peer, port or
lock owner. `block_hint` can also change immediately after the lock is
dropped. Free pages still exclude reclaimable file cache, and this rung
proved jetsam absence rather than explaining the stall. The 1023-character
summary cap hid the signal-exit identity, and the abnormal ring prints the
oldest entries. AKS selector 10 remains key wrapping and selector 31 remains
an unsupported configuration query; neither is answered. The detailed
result audit and the proposed diagnostics-only follow-up are in
`$HOME/.opencode/plan/gta4l-s5x-result-audit-s5y-plan.md`.
