# Host-tested, unselected second-hop census

Date: 2026-11-22. Baseline device commit
`f867c29929ba563a480973b7fc8b6986b2e13da2`, prepared XNU 10063.141.1.
**This patch is not in `patches/xnu/series`, not kernel-built, not included
in S5z7 and not hardware-tested.** Activation belongs to a separately
qualified future candidate, not an incremental edit to the S5z7 image.

## Why this is a useful diagnostic

S5z6 identified an `lsd` special-reply dependency on PID 61 with the ambiguous
label `contai`. S5z7 fixes name/generation reporting but cannot show that
container manager's own waits. The follow-up samples exactly that process,
only when its name/generation was independently resolved through a state-2
special-reply linkage. It does not infer a vnode lock or AKS operation from
a wait hint, process name or stack.

## Implementation and output

`patches/xnu/gta4l-census-second-hop.patch`:

- Leaves the first sample's `l0=` census unchanged.
- At the final sample, performs a bounded discovery pass over at most 32
  referenced threads of the SpringBoard reply owner.
- Selects the first generation-qualified state-2 owner whose exact compact
  name is `mcm-u` or `mcm-s`. Excludes PID 0/1 and immediate self-cycles.
- Releases **all** discovery references before a single independent census
  of the selected process. No recursion; at most 64 final-sample thread
  references acquired in two batches, at most 32 outstanding at once.
- If no eligible container manager is found, takes the original one-hop
  census as fallback, still within two bounded batches.
- Retains PID/generation matching at both process lookups. Reuse, exit or
  a missing task returns failure, not a guessed replacement.
- Prints `l=<pid>:mcm-[us]><census>` when the final census subject changes.
  For example, `l=61:mcm-s>8:1/0/0/7 r=2:120:lsd` means that the *second*
  process had eight threads and a sampled reply owner labelled `120:lsd`.
  Without `>`, `l=` retains the old one-hop meaning. This replaces final
  first-hop counts; it does not add another fixed panic field.
- Caps the final field at 40 characters, including fallback. On overflow
  it clears the output and fails; it never publishes a partial identity.
  An empty field is unavailable diagnostic evidence, not an empty task.

The two passes are independent snapshots. They cannot establish that either
request is continuous, that a dependency is causal, or that a process is
deadlocked. Process-name labels are not executable attestation.

## Lifetime audit

For this ordinary-process, non-initproc scope:

1. `kern_proc.c:proc_find()` takes a process reference, retries shadow procs
   and coordinates with an in-flight exec.
2. `kern_exec.c:proc_exec_switch_task()` calls
   `proc_refdrain_will_exec()` before the switch. Its explicit initproc
   exception is outside the new helper (`pid <= 1` is rejected).
3. `kern_exit.c:proc_exit()` calls `proc_refdrain()` before
   `proc_set_task(p, TASK_NULL)` and `set_bsdtask_info(task, NULL)`.
4. The last BSD thread cannot finish that exit sequence while our process
   reference is outstanding. Threads hold task references
   (`thread.c:task_reference_grp(parent_task, TASK_GRP_INTERNAL)`, with
   `task_deallocate(task)` during thread teardown).
5. The process reference is held across `proc_task()` and the task-locked
   acquisition of thread references. Those thread references are then held
   through sampling, so dropping the process reference before classification
   does not invalidate the referenced threads.
6. `task_deallocate_internal()` only tears down on the final task reference;
   it expects no threads and no BSD process before destroying the task lock.

This closes the specific source-ordering concern about using only joint
proc/task allocation lifetime as justification. It is not a proof of arbitrary
raw task access, a scheduler stress test or a hardware qualification. Like
the existing sampler, process lookup and kernel locks may block; bounded
enumeration does **not** establish a hard wall-clock deadline.

The original `gta4l_proc_wait_class()` already takes `proc_lock()` around
`proc_thread()` and `thread_reference()`; no unlocked-call fix is needed.

## Host verification

```sh
TMPDIR=/tmp/opencode python3.11 -B scripts/test-gta4l-census-second-hop.py
TMPDIR=/tmp/opencode CC=clang \
  python3.11 -B scripts/test-gta4l-census-second-hop.py
```

The suite copies prepared source into a temporary directory and checks/applies
the patch there. It compiles the actual new helper together with the existing
owner helpers, using their guarded mock API seam. The generated source tree,
kernel, payload, seed and BOOT image are not modified.

Both compilers pass:

- Both exact aliases, prefix impostors, self-cycle fallback and missing origin.
- Generation mismatch before discovery and PID reuse before the second lookup.
- Disappearing second process/task and reentrant unrelated process sampling.
- Empty and full 32-reference batches, exact two-pass bound, reference/lock
  cleanup, zero/null/undersized buffers and explicit output overflow.
- Service-port label handling with a 15-character launchd service label,
  not just the shorter state-2 owner aliases.
- Ten compiled runtime rejecting controls: origin reuse, missing release,
  lost generation, self-cycle, impostor name, extra recursive hop,
  undersized-buffer acceptance, initproc acceptance, removed encoding cap
  and early-break reference leak. Compiler errors do not count as rejection.

The budget test enumerates all category-count partitions of at most 32
samples, permits a full unsigned total, a three-bit link state and a
15-character service label. The old first census can need 42 characters;
the new final field is capped at 40. Substituting those bounds into the
retained worst-width panic fixture gives **999/1000 characters before
`brk=`**. This is a fixture-based bound, not a claim that arbitrary 64-bit
counter growth can never truncate the panic string.

The original panic-bound, walk, owner and six-variant suites also passed
on isolated applied source. Local evidence:
`out/gta4l/phase-ab-audit-20261122/second-hop-result.json` and
`second-hop-gates.json`. The result binds the patch/test digests.

The target compiler also accepted the isolated patched `kern_exec.c` using
its recorded XNU compile command through `scripts/check-gta4l-format.py`
(`--source kern_exec.c=$PATCH_WORK/bsd/kern/kern_exec.c`). All 11 covered
kernel files passed syntax/format checks; logs are
`second-hop-target-syntax.log` and `second-hop-target-syntax.json` in the
same evidence directory. This is stronger than a host-mock compile, but
still not a kernel link/prelink or hardware result.

## Before activation

Add the patch in order only for a new candidate, give that candidate a new
label, make this runtime suite mandatory in preflash **against its prepared
source**, and retain the original gates. Rebuild/qualify the kernel, storage
ABI fixed point, payload and BOOT. No old preflash report qualifies new code.
No second-hop-only boot is promised to solve the display stall.
