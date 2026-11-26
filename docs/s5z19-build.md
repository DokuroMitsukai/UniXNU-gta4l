# S5z19: lsd fault capture on the 2400 s boot

Status: **consumed.** The single owner boot reached a validated swap and then
stopped in the slot-345 guard after the copy failed; the write is recorded under
[Device write](#device-write-2026-11-26). S5z18 is consumed (see
`docs/s5z18-build.md`). Do not reboot or reflash S5z19.

## Why this rung

S5z18's long boot confirmed one fatal `lsd` signal exit (PID 555, `SIGSEGV`,
namespace 2, code `0xb`) but recorded no fault address, PC, or time, and the
existing `brk=` field covers only user `BRK` traps. S5z19 captures unresolved
`lsd` EL0 aborts and `lsd` exits, and reports them on a separate deadline
line so the existing summary is untouched.

## Changes

1. **Fault capture (`osfmk/arm64/sleh.c`).** At the unresolved abort boundary
   before `exception_triage()`, capture only the current `lsd`: uptime, PID,
   saved PC/LR, ESR, Mach exception code, and FAR with an explicit validity
   flag (`ESR_EC_DABORT_EL0` and VM fault). Recovered, normal and emulated
   alignment faults return before this point and are not recorded. PC/LR use
   the established shared-cache/main-image offset convention; FAR is masked
   unless it is small, zero, or maps into those images. A fixed first/last
   record with a count avoids per-generation loss. No locks, allocation,
   waits, user-memory reads or suspension in this path.
2. **Exit correlation (`bsd/kern/kern_exit.c`, `bsd/kern/kern_exec.c`).** For
   `lsd`, record uptime-free bounded fields: PID, generation, status,
   namespace, code, and an exit count. The generation is read from the
   exiting proc; the fault record carries its own PID. A matching generation
   plus signal exit is a lead, not proof the fault delivered the signal.
   **Correction (S5z20 audit):** the patch defined the record in
   `kern_exec.c` but never added the `kern_exit.c` call, so `xe=` was dead
   code in S5z19 and S5z20. S5z21 wires it and adds a binary gate.
3. **Second deadline line.** `gta4l_deadline_fire()` prints
   `panic("%s\n%s", line, faults)` where the second line is
   `gta4l s5z19: fa=<count>:<first>><last>:<pc>/<lr>:<far>:e:<esr>:k:<code> xe=<count>:<pid>:<status>/<ns>/<code>`.
   The main line keeps every existing field and label `gta4l s5z19:`.

Patches: `gta4l-s5z19-diagnostics.patch`, `gta4l-s5z19-label.patch`, appended
after the S5z17 patches. The six-patch stack reproduces the built sources.

## Host verification

| Check | Result |
| --- | --- |
| Kernel | `3b78c065…`, 51,941,376 bytes; label `gta4l s5z19:`; `fa=`/`xe=` line present; fault/exit symbols present |
| Storage-ABI audit (`out/gta4l/storage-abi-3b78c0650c1e93`) | PASS: 190 slots, native 4K |
| Fixed-point rebuild | PASS; kernel remains `3b78c065…` |
| Patch stack | six patches reproduce the tree byte for byte |
| Panic bound, counter seam, display, legacy display, census | PASS |
| Payload | `c0dfbc3e…`; args unchanged from S5z18 (`deadline=2400`, `sample=570`) |
| BOOT | `6768b36c…` (85,688,320 bytes, 20,920 blocks, first 4 KiB `6a55afd7…`) |
| Preflash | 43/43 at rung `s5z19-owner-read` |

## Owner boot result (2026-11-26)

The owner photo shows the guard stop before the 2,400 s deadline:

`NativeLegacyDisplay: leaf=345 caller=fffffff00578c1cc stage=10 PM=4 swap=1/0 copy=e00002c2 bytes=0 retire=0 handoff=0/1 @Gta4lLegacyDisplayProbe.cpp:655`

- The frame stack matches the flashed kernel. The top frame is the return after
  `bl _panic` in `_native_legacy_backend_guard`; the caller is
  `swap_wait_gated+0xd7c`, the five-second timeout path. Slot 345 supplies the
  one-bit `TimingEnable` value for that timeout log and the backend guard
  deliberately stops there. The stop is downstream of the transfer failure,
  not its cause.
- `swap=1/0` is the last recorded validation: accepted, reason 0 (a real
  IOSurface swap; a blank swap uses reason 5). `copy=e00002c2 bytes=0` is the
  last recorded transfer: `kIOReturnBadArgument`, no bytes. `retire=0` and
  `handoff=0/1` are the retirement count and the last prepare result. These
  are separate last-value records; the screen does not tie them to the same
  swap or name the failing copy clause.
- This is the first S5 rung to reach an accepted swap; S5z18 recorded no swap
  validation (`w0/0/0`). S5z19 changed only diagnostics, so the swap is
  boot-to-boot variation, not an effect of the new code.
- The `fa=`/`xe=` deadline lines are not printed because the guard fired
  first. The `lsd` fault/exit outcome is unknown for this boot.
- No frame was presented. The guard is not evidence of a bad surface, a
  particular copy input, or a panel handoff failure.

The follow-up is S5z20 (`docs/s5z20-build.md`): capture the exact inputs at
the three BadArgument sites without changing the guard or the copy.

## Reading the next boot

- **Unresolved abort and a matching signal exit:** symbolize `fa=` PC/LR
  against the matching cache or executable and decode FAR validity and ESR.
  Repeated same-site failures across generations prioritize that path.
- **Signal exit without an abort record:** the fault did not reach this
  boundary, or the signal came from another path; audit translation and
  delivery coverage before changing anything else.
- **Abort without a fatal exit:** not a crash.
- **No recurrence:** record it; absence of a repeat does not refute S5z18.

## Read-only close-out (2026-11-26)

The S5z20 preflight re-read the S5z19 state before overwriting p69: full p69
`1d23635e…`, image `6768b36c…`, first 4 KiB `6a55afd7…`, after-image
`ad7facb2…`, last partition block `575bebc5…`, RECOVERY/EFS/sec_efs,
userdata manifest and both vroots all matched. No backup was taken; the owner
waived it. The S5z19 write record remains valid.

## Device write (2026-11-26)

Authorized by the owner, read-only hash verification. TWRP 3.7.1, battery 96%
charging, userdata unmounted.

- Preflight matched S5z18: full p69 `44ec4aad…`, image `7ac121dd…`, first
  4 KiB `0e41dd57…`, boundaries, RECOVERY/EFS/sec_efs, manifest.
- Bridge and device copies hashed `6768b36c…`; 20,920 blocks written and
  synced.
- Readback: image `6768b36c…`, first 4 KiB `6a55afd7…`, full p69
  `1d23635e…` (predicted image plus tail), protected partitions and manifest
  unchanged. Staging removed; not rebooted.

## Limits

- Capture is diagnostic only and changes no policy. `fa=` is an exception
  offered to delivery, not proof of a fatal signal.
- One boot; one second line adds bounded output, and the on-panel render of
  both lines is unproven until an owner photo.
