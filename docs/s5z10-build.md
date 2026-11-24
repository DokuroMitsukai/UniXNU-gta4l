> **Superseded by [docs/s5z11-build.md](s5z11-build.md).** S5z10 was never
> flashed. Its owner read was not rechecked under the waitq lock (`lo=` could
> describe a wait that had changed), `lc=` did not require one owner generation,
> and the 982/1000 budget used a fixture shorter than the real census
> strings. S5z11 revises the same patch in place. The S5z10 source is
> preserved in commit `f2225c2`.

# S5z10 host candidate: lsd CPU time and the turnstile owner

Status: kernel, storage-ABI fixed point, payload, BOOT and 35/35 host preflash
pass. **Not flashed or hardware-booted.** S5z9 is consumed (flashed once,
booted once); its read-only close-out is pending the tablet. Never reboot or
reflash S5z9.

## Question

S5z9 showed lsd's request threads blocked inside lsd: two on user locks
(`0a`), one in a workloop sync wait (`10`), three parked workers, one running.
S5z10 answers two questions in one boot:

- **Busy or stuck?** `lc=<first>/<final>`: CPU seconds of the state-2 owner
  process at both samples, from the kernel's recount totals.
- **Who holds it?** `lo=`: for the first user-lock or workloop waiter, the
  inheritor of its turnstile.

## Changes (patch series order after S5z9)

1. `gta4l-census-owner-lock.patch`
   - `osfmk/kern/thread.c: gta4l_thread_turnstile_owner()` pins the waiter's
     turnstile under the thread lock, releases the thread lock, then reads
     `ts_inheritor` and `ts_inheritor_flags` under the turnstile waitq lock
     alone. A thread owner is returned with a reference; the turnstile is
     dropped with `turnstile_deallocate_safe`. No waitq lock is taken while a
     thread lock is held.
   - `gta4l_task_census_hints()` takes `lo`/`lo_size`. On the first
     `0x0a`/`0x10` waiter it asks for the owner. `lo=` is
     `<waiter hint>><kind>` with kind `w` (workqueue inheritor), `t`
     (turnstile chain), `n` (none), or for a thread owner `s` (same task) or
     `f` (other task) followed by the owner's hint and `w`/`n` (waiting).
     Default `-`. Maximum length 7 characters.
   - The first-sample `l0=` is now the hint histogram too, so both samples are
     comparable.
   - `gta4l_owner_cpu_seconds()` reads `recount_task_times()` under a
     generation-checked process reference. Saturates at 9999 s.
   - Summary: `sb=` and `objc=` removed (constant since S5y, and needed for
     the budget); `lc=%s/%s lo=%s` added before `tramp=`. `tramp=` and `brk=`
     unchanged, so the display checker's tail anchor still applies.
2. `gta4l-s5z10-label.patch`: `gta4l s5z10:`.

Deselected in S5z9 and S5z10: the second hop and S5z8 label (files retained).

## Budget

S5z10 worst-case fixed prefix: 982/1000 before `brk=` (computed from the
panic-bound fixture with `lc=9999/9999 lo=10>s0fw`). The hint census and the
owner lookup are bounded and deadline-only.

## Host verification (cc and clang where noted)

- `scripts/test-gta4l-census-owner-lock.py` (both compilers): the real helper
  body from `thread.c` against a guarded lock seam. Checks thread, workqueue
  and turnstile inheritors; not-waiting, waking and null inputs; lock order
  (no waitq lock under a thread lock); balanced turnstile and owner references.
  Five compiled variants must fail at run time: lock-order-held,
  missing-turnstile-release, missing-owner-reference, kind-ignores-flags,
  waiting-check-dropped.
- `scripts/test-gta4l-census-hints.py` (both compilers): the hints helper with
  the owner stub. Ordering, buckets, markers, 40-character cap, generation and
  cleanup, plus `lo=` for thread owner (`0a>f0an`), workqueue (`10>w`) and no
  owner (`-`). Ten runtime controls rejected.
- Existing census suites, S5z6 variant, panic-bound (new worst-case field
  order and `STRING_EXPRS`) and the target `-Werror=format` check: pass on the
  isolated S5z10 source.
- Note: `scripts/test-gta4l-display-diagnostics.py` still reads the older
  `gta4l-legacy-display-panic.patch` for its `objc=` pins. Those checks are
  stale for S5z10; the applied-source panic-bound test is the authority.

## Qualification

| Item | Result |
| --- | --- |
| Preserved S5z9 kernel | `8ff3c989…`, `preserved-s5z9/` |
| Kernel | `79cd3a3b9a4b4f531dc11955e26d3b4f0e6e4ef4e97b049efdfdb091dddbee51`, 51,937,280 bytes |
| Storage ABI | `out/gta4l/storage-abi-79cd3a3b9a4b4f`, fixed point reached, ABI controls pass |
| Payload | 80 MiB, same seed `575026c2…`, trust bundle and args as S5z9 |
| BOOT | `9273e489c576c1ac…` (85,688,320 bytes), pinned v5 baseline |
| Preflash | 35/35 including `s5z10-kernel-label`, `census-owner-lock-runtime`, `census-hints-runtime`; `git_head` `f2225c2`; report `out/gta4l/ram-root-emmc-s5z10-owner-lock-evidence/preflash-report.json` |

The report binds `f2225c2`. Any later commit moves HEAD, so preflash must be
regenerated at the final commit before a flash decision. The S5z9 pre-write
state will be S5z9's post-write `e3764697…`, which still needs the read-only
close-out on the tablet. Preflash rung `s5z10` requires the
`gta4l s5z10:` kernel label, the owner-lock and hints runtime suites against
the prepared tree, and the S5z8/S5z9 gates it inherits.

No flash helper, device access or owner boot is authorised by this record.
