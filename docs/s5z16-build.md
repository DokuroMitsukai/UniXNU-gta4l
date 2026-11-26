# S5z16 host candidate: bounded BSD completion counters

Status: **host-built and gated for the counter step; not flashed; no device
operation.** S5z15 is consumed (see `docs/s5z15-build.md`). Do not flash
S5z16 without a fresh owner go and a read-only preflight against the full
S5z15 BOOT state (p69 `6b19cdc4…`).

## Why this rung

S5z15 showed SpringBoard waiting on an lsd state-2 reply while lsd used CPU
and made syscalls. One saved PC/LR pair cannot say whether lsd is looping or
doing bursts of work. S5z16 adds exact, bounded counts of BSD completions for
the lsd owner so the next boot can separate a repeated failing call from
productive work. The same boot also has to keep every existing diagnostic
field.

## Changes

1. **Counter hook (`bsd/dev/arm/systemcalls.c`).** `unix_syscall_return()` calls
   `gta4l_bsd_completion_hook(code, error)` after reading
   `uthread->syscall_code`. It is the single completion point for ARM BSD
   calls. Blocked calls finish through `uu_continuation`, which also calls
   `unix_syscall_return()`, so each call is counted once. The hook is NULL
   until the deadline arms it.
2. **Arming (`bsd/kern/kern_exec.c`).** The first deadline sample arms the
   counters only when the SpringBoard state-2 owner's process name is `lsd`.
   Arming zeroes the counters and records the pid and pidversion. Counting is
   filtered on the current proc's pid and pidversion, so a different process
   or a reused pid is not counted.
3. **Bounded tables.** 512 code slots for completions and failures, 64 errno
   buckets, and two unbucketed counters for out-of-range codes and errnos at
   or above 64. Updates use relaxed atomic increments; the dispatch path takes
   no lock and allocates nothing.
4. **Classification.** `ERESTART` counts as a completion and a restart, not a
   failure. `EJUSTRETURN` counts as a success. Any other nonzero error counts
   as a failure in its code slot and in its errno bucket.
5. **Summary field `bs=`.** Placed after `ls=` and before `brk=`:
   `c<code>:<done>/<fail>` for the top three codes by completions, then
   `;r=` (restarts), `;o=` (unbucketed), and `;e=<errno>:<count>` for the most
   frequent errno. `-` means never armed; `g` means the owner identity no
   longer matches the armed one. `none` means armed with no completions.
   Counts use the existing four-character compact formatter.
6. **Deadline buffer.** `gta4l_deadline_fire()` uses `char line[1280]`
   (was 1024). The old cap was the buffer itself: `snprintf` emitted at most
   1023 characters, which is what cut the S5x tail.
7. **Label `gta4l s5z16:`** in its own patch.

Patches: `patches/xnu/gta4l-s5z16-diagnostics.patch` and
`patches/xnu/gta4l-s5z16-label.patch`, both appended to `patches/xnu/series`
after `gta4l-s5z15-label.patch`. The diagnostics patch applies cleanly to the
S5z15 patched tree; the label patch applies after it.

## Host verification

| Check | Result |
| --- | --- |
| Patch dry run on the S5z15 state (both patches) | PASS |
| Kernel bootstrap build (`unixnu build kernel`) with the `30fc2642` audit | PASS, exit 0; kernel `6b6b5d76…` (51,941,376 bytes) |
| Label and symbols in the binary | `gta4l s5z16:` present, `gta4l s5z15:` absent; `_gta4l_bsd_completion`, `_gta4l_bsd_completion_hook`, counter symbols present |
| Storage-ABI audit of `6b6b5d76…` (`out/gta4l/storage-abi-6b6b5d76cbd51f`) | PASS: candidate matches, 190 slots, native 4K |
| Fixed-point rebuild with that audit | PASS, exit 0; kernel remains `6b6b5d76…` |
| `scripts/test-gta4l-bsd-counts.py` | PASS: 20 seam checks, 5 source assertions, 7 mutation controls caught. Sanitizers were unavailable on this host, so this run is a plain build. |
| `scripts/test-gta4l-panic-bound.py` | PASS: buffer 1280, `bs=` in the worst-case fixture, argument order includes `bs` |

The seam drives the extracted counter code through the hook: unarmed,
identity mismatch (pid and pidversion), `ERESTART`, `EJUSTRETURN`, errno 2,
errno 200, out-of-range code, `PROC_NULL`, ties, the none case, and the
saturated worst case (62 characters, under the 80-byte field).

## Not done (stated, not hidden)

- **Preflash, payload, BOOT.** Not built. The S5z15 gate
  (`build-and-gate-s5z15.py`) pins S5z15 names, rung and label, and must be
  adapted for S5z16 before a preflash can run.
- **PC timeline (plan step 3).** Not implemented. The plan's additional
  spaced PC samples between 570 s and 933 s need another thread call and a
  bounded ring.
- **Panel rendering.** The 1280-byte buffer is proven on the host only. Whether
  the panel shows the whole line is unknown until an owner photo shows it.
- **Device behaviour.** Nothing here has run on hardware.

## Symbols for the S5z15 screen addresses (host, read-only)

The S5z15 `ln=` addresses were decoded against the iPadOS 17.7.11 (21H461)
SystemOS cache (main cache UUID `590d839a…`). The local-symbol file for that
cache came from the restore image, not from the earlier Linux extraction,
which had no `.symbols` file. Its UUID matches the main cache header.

| Screen address | Symbol |
| --- | --- |
| PC `0x187e747a0` (+`0x1c`) | `___CFStringEqual` |
| LR `0x187e74690` (+`0xa8`) | `-[__NSCFString isEqual:]` |

The instruction before the LR is a `BL` to `__CFStringEqual`, which
tail-branches into `___CFStringEqual`. So the sampled lsd thread was in a
string equality check, not in `CFEqual`. One sample does not show whether the
comparisons repeat, and it does not identify the caller beyond the one saved
frame.
