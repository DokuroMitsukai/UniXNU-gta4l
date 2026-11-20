# S5z3 build record

Date: 2026-11-20. Scope: diagnostic-only follow-up to S5z2. S5z3 changes no
policy, selector answer, trust, root, storage, seed, deadline, 60 Hz or AKS
refusal. It names the process that owns the kqueue/workloop knote recorded
for the two SpringBoard special-reply samples.

## Source qualification (before coding)

S5z2 showed `m1=2/1/R/2:-` and `w=2/1/R/2:-,2/1/S`. Link state 2 is
`PORT_SYNC_LINK_WORKLOOP_KNOTE`; `ip_sync_inheritor_knote` holds the server's
knote. The following was checked in the 21H461 tree before writing code.

### Link and knote lifetime

- `ipc_port_adjust_special_reply_port_locked` writes
  `ip_sync_inheritor_knote` and the state under the special reply port
  `ip_mq_lock`. `ipc_right.c` sets it from the receiving thread's
  `ith_knote` when a send-once right is copied out of a special reply port.
- `filt_machport_turnstile_complete_port` (`ipc_pset.c`) takes the same port
  lock and, while the state is 2 and the pointer equals its `kn`, calls the
  same adjust helper with no linkage before releasing. All three detach
  paths reach it: `filt_wldetach` through `filt_wldetach_sync_ipc`,
  `filt_portdetach` through `filt_machport_turnstile_complete`, and
  `filt_psetdetach` also through `filt_machport_turnstile_complete`. A
  port-set knote can carry the link because `filt_machportprocess` sets
  `ith_knote` for both port and port-set receives.
- `knote_drop` calls the filter's `f_detach` before `knote_free`. While the
  port lock is held and the link is still present, the detaching knote is
  blocked before it can clear or free anything.
- A kqfile or workloop kqueue cannot be destroyed while one of its knotes
  exists: `kqueue_dealloc` drops every matching knote before
  `kqueue_destroy`, and `kqworkloops_dealloc` panics unless the workloop
  reference count is back to one after its knotes are gone. Workloop knotes
  hold a workloop reference. `kqworkq_dealloc` does not drop knotes itself;
  its callers run `knotes_dealloc` first during process teardown. Kqueue fds
  are `FP_CLOFORK|FG_CONFINED`, so `kq_p` is per-process.
- The owner process outlives the kqueue: `kqueue_dealloc` and
  `kqworkloop_dealloc` use `kq->kq_p`/`kqwl_p` and its `p_fd` during
  teardown, and process exit drops knotes before closing descriptors and
  before the process is freed. `kq_p`/`kqwl_p` is set once at creation and
  never rewritten.
- Therefore, while `gta4l_thread_wait_class` holds the special reply port
  lock and sees state 2 with a non-NULL `ip_sync_inheritor_knote`, the
  knote, its kqueue and the owner process are live. The link holds no knote
  or process reference; the guarantee is the detach-before-free protocol,
  not a reference count. Reading immutable fields (`kn_kq_packed`, `kq_p`,
  `p_pid`) takes no additional lock and is safe.

### Header and helper placement

`knote_get_kq` is a static inline in `bsd/sys/event_private.h` and needs
`struct kqueue` from `bsd/sys/eventvar.h`; `osfmk/kern/thread.c` includes
neither. The read therefore moves into a small BSD helper in
`bsd/kern/kern_event.c`, which already includes both headers, and is called
from `thread.c` with the port lock held. The helper reads only
`knote_get_kq`, `kq->kq_p` and `proc_getpid`, takes no lock and acquires no
reference. It does not use `zone_require`, so a corrupt port link would still
be dereferenced; the linkage is trusted exactly as the rest of the sync-IPC
code trusts it.

The process name is fetched only after the port lock is dropped, through the
existing `proc_name(pid, buf, size)` API, which does its own
`proc_find`/`proc_rele`. `proc_find` from this deadline thread call is
already used by `gta4l_proc_wait_class`. If the owner is in `exec`,
`proc_find` can sleep, so the lookup can delay the deadline panic by a small
amount; it cannot change the deadline value or turn the sample into a policy
decision. A PID reused between the locked read and the name lookup can only
mislabel the sample; it cannot cause a use-after-free.

### Output budget

The existing `m1`/`w` service field is 12 characters (`%.12s`) in a
16-byte buffer. The full S5z2 line is 998 characters with the fixed fields
ending at 887. State 2 is rendered as `<pid>:<name>` with the name bounded
to 6 characters. A five-digit PID plus `:` plus six name bytes is exactly
12 characters, so the field stays within its existing width and no summary
format, argument, buffer size or line budget changes. State 1 service labels
are unchanged. The queue-kind suffix (`W`/`K`) is deliberately omitted: the
state itself is `WORKLOOP_KNOTE`, and the shorter form keeps `brk` fully
printed.

The fallback when `proc_name` finds no process is `pid:`; when the helper
cannot read an owner it leaves the field empty, and the summary keeps
printing `-`.

Optional servicing-thread presence (`kqwl_owner`, thread request state) is
not included. It is a racy instantaneous read that does not answer which
process owns the request, and the plan makes it optional.

### What S5z3 can and cannot show

At each sample it can show the owner PID and the first six characters of its
command name. It still cannot prove that the 602 s and 932 s samples are the
same request, that the owner was executing at sampling time, or that the
request is the display dependency. The name is a label resolved after the
port lock is dropped, not a held reference.

## Implementation

`bsd/kern/kern_event.c` gains two board helpers:

- `gta4l_knote_owner_locked(struct knote *, int *)` decodes
  `kn->kn_kq_packed` with `knote_get_kq`, checks `kq->kq_p`, and copies
  `proc_getpid(kq->kq_p)` into the output. It returns 0 for a NULL input or
  a non-positive PID and takes no lock.
- `gta4l_knote_owner_string(int, char *, size_t)` calls
  `proc_name(pid, name, sizeof(name))` after the port unlock and renders
  `"%d:%.6s"` into the caller's service buffer.

`osfmk/kern/thread.c` calls the locked helper only inside the existing
`state == PORT_SYNC_LINK_WORKLOOP_KNOTE &&
port->ip_sync_inheritor_knote != NULL` branch, between `ip_mq_lock(port)` and
`ip_mq_unlock(port)`. After both port references are released, and only when
`owner_valid` is set, it calls the string helper with the caller's
`service_size`. State 1's `ip_sync_inheritor_port` and bound service-label
path is untouched, and `ip_pid` is not used.

The summary label is `gta4l s5z3:`.

## Gates

- `scripts/check-gta4l-format.py` now treats `kern_event` as critical and
  replays its compile record with `-Werror=format`; 10 patched files pass.
- `scripts/test-gta4l-panic-bound.py` pins the full 68-argument summary
  table, the four inner `sbw`/`m1` calls and the owner-root summary. S5z3
  adds:
  - the locked owner read must be inside the state-2/non-NULL guard and
    between the port lock and unlock;
  - the string call must be after the unlock, guarded by `owner_valid`, and
    must pass `service_size`;
  - the locked helper may not take a lock or a reference and must read
    `knote_get_kq`, `kq->kq_p` and `proc_getpid`;
  - the string helper must use `proc_name` and bound the name to six
    characters;
  - all three detach paths must complete the sync-IPC linkage, the
    completion path must take the port lock and clear state 2 before
    detach, and `knote_drop`/`kqueue_dealloc` must detach/drop before free.
- Negative controls move the owner read before the port lock, remove the
  state-2 guard, remove the `owner_valid` guard, pass a wrong service size,
  substitute `ip_pid`, add `proc_lock` to the locked helper, widen the name
  to `%.12s`, remove a detach completion, remove the port lock from the
  completion path, and free a knote before detach. Each is rejected.
- Positive controls: the 1023-character S5x line, the 961-character S5y
  line, and the S5z3 fixture with a five-digit PID and six-character name.
  The fixture's fixed fields stay under 1000 characters.

## Kernel

| Field | Value |
| --- | --- |
| SHA-256 | `b6e90cc3dc727711be4f4d48c5e4eedf1b227f4a94303b09b9116915281448a8` |
| Bytes | 51,916,800 |
| Label | `gta4l s5z3:` |
| Source | 21H461 `d8b80295118e` + tracked board patches |
| Display/key-store post-link check | PASS (`out/gta4l/s5z3-display-check.json`) |
| Original display family | unchanged |
| Storage-ABI audit | `out/gta4l/storage-abi-b6e90cc3dc72`, 190 slots / 181 bindings / live native 4K |
| Storage-ABI test | PASS, positive and negative checks |

The final kernel was audited after the last build; no build followed it. The
archive was built against `out/gta4l/storage-abi-8153cf71ae34`; its
qualification report records that candidate, while the final linked kernel
was separately audited as `b6e90cc3…`. The two audits have identical
interface addresses (190 slots, 181 bindings, live native 4K); only the
candidate snapshot hashes differ, as in the S5z2 build. A further build
with the older `d95b7b9e` audit was refused because that audit names a
different input kernel; the final kernel is the `8153cf71`-audit build and
`b6e90cc3` is its post-link audit.

## Payload and BOOT image

| Field | Value |
| --- | --- |
| Payload SHA-256 | `1dc45926e1605a4b3b1c5a26e8aed8c806d44ee9d0408ea95d7413f0c8483d48` |
| Payload size | 80 MiB |
| Seed / trust | unchanged S5v seed `73e9f0cd…`, original trust `7416ca4f…` |
| Arguments | `sheng-pmgr=2 gta4l-deadline=900 gta4l-sample=570 offline-key-events=1 sheng-aks=1` |
| Diagnostic | `emmc-block-3-root-data` |
| BOOT SHA-256 | `075aa30c6a9e1caff3348407910bcf7cb48fae19f4a2e8a2c691041b892125cd` |
| BOOT bytes / blocks | 85,688,320 / 20,920 |
| First 4 KiB | `9a67c06f4cbe51a2ef6e0028607c58718ca6a6a4ac5afd073b14e3752e98292a` |

The ADT/payload contract PASSed; the boot-image gate PASSed 18/18 against
S5r. Result:
`out/gta4l/ram-root-emmc-s5z3-diagnostics-evidence/boot-image-check.json`.

## Host suites

| Suite | Result |
| --- | --- |
| `check-gta4l-format.py` | PASS, 10 patched files |
| `test-gta4l-panic-bound.py` | PASS, full table, inner/owner calls, new lifetime and guard checks, all negative controls |
| `test-gta4l-display-diagnostics.py` | PASS |
| `test-gta4l-panic-format.py` | PASS |
| `test-gta4l-storage-abi.py` | PASS on `storage-abi-b6e90cc3dc72` |
| `check-gta4l-legacy-display.py` | PASS on the final kernel |
| payload / packager / boot-image self-tests | PASS |
| `AppleKeyStoreState/test_closed_boundary.py` | PASS (host shim only) |
| `test-gta4l-emmc.py` | PASS, 221 scenarios / 137 mutation controls |
| `test-gta4l-emmc-probe.py` | PASS, 196 / 100 |
| `test-gta4l-emmc-block.py` | PASS against the final audit; 528 adapter / 29 verified-read / 47 core + 35 mutation controls, 0 FAIL |

## Device state

A fresh preflight on 2026-11-20 matched the S5z2 post state (full p69
`620ef17b…`, image `addca74f…`, first 4 KiB `adb6ef0d…`, protected
partitions, manifest and both vroots). The image was pushed, rehashed on the
device, written as exactly 20,920 x 4,096 bytes to `/dev/block/mmcblk0p69`,
synced and read back:

| Region | Post-write value |
| --- | --- |
| Image region | `075aa30c6a9e1caff3348407910bcf7cb48fae19f4a2e8a2c691041b892125cd` |
| First 4 KiB | `9a67c06f4cbe51a2ef6e0028607c58718ca6a6a4ac5afd073b14e3752e98292a` |
| Last image block | `0c78f1b7...` |
| After-image block | `ad7facb2...` |
| Last partition block | `575bebc5...` |
| Full p69 | `83c1048232a0982050dee48c06aa2833281226e0bb46a0747cc70d0734537d36` |
| RECOVERY / EFS / sec_efs | `14e11370...` / `51fa824c...` / `3a265d58...` |

The device staging copy was removed. The flash helper required the all-pass
pre-flash report at commit `b7f1c80…`, which binds kernel `b6e90cc3…`,
payload `1dc45926…` and BOOT `075aa30c…`. Exactly one owner boot is
pending; **do not boot S5z3 twice**. After the boot, record the
`gta4l s5z3:` summary and close out against full p69 `83c10482…`.

## Independent review

The read-only review found no current use-after-free in the owner chain. It
confirmed the detach-before-free ordering, the no-lock/no-reference read,
the `proc_name` path, the 12-character budget and the unchanged policy. It
also found:
- `filt_psetdetach` was missing from the documentation of the detach paths;
  added, and the gate now pins all three.
- The gate did not tie the read to the state-2/non-NULL guard or the
  `owner_valid` guard, did not check `service_size`, and did not exercise a
  five-digit PID; all four were added with negative controls.
- The new helpers had no prior prototypes and would warn under
  `-Wmissing-prototypes`; file-local prototypes were added.
- `proc_find` can sleep on an owner in `exec`; recorded as a panic-path
  latency caveat, not a correctness change.
- `kqworkq_dealloc` relies on process-teardown ordering rather than dropping
  knotes itself; the record now states that instead of overgeneralizing.

## Limits

S5z3 is still a two-instant sample of one first thread per process. It names
the owner only when the link is state 2 at that instant; a request already
answered or served by a different path prints `-`. The name is six
characters and is resolved without a held process reference, so PID reuse
can mislabel it. It does not prove the request is the display dependency or
that the owner was executing. AKS selector 10/31 remain refused, the
key-store stand-in supplies no key material, and no display behavior is
changed.

## Diagnostic-only statement

S5z3 changes only panic-summary text plus one locked PID read and one
post-unlock name lookup on the deadline/sample path. It does not answer a
MIG selector, disable or enable a daemon, alter trust/root/storage, answer
AKS, change the seed, deadline or 60 Hz policy, walk stacks, take a
stackshot, suspend a task, or force display success. It is not a behavioral
fix and does not promise a frame.
