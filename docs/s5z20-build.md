# S5z20: exact scanout-rejection capture

Status: **flashed once (BOOT-only, p69) and booted once; consumed.** The write
is recorded under [Device write](#device-write-2026-11-26) and the boot under
[Owner boot result](#owner-boot-result-2026-11-27). S5z19 is consumed (see
`docs/s5z19-build.md`); do not reboot or reflash S5z20.

## Why this rung

S5z19 reached the first accepted swap on the S5 rungs, then the copy returned
`kIOReturnBadArgument` with zero bytes and no retirement. The display guard
stopped five seconds later in the slot-345 timeout path. The photo's
`swap=`, `copy=`, `retire=` and `handoff=` fields are separate last-value
records, so they do not name the failing copy clause or prove the fields
belong to the same swap.

S5z20 captures the exact inputs of the first rejection at the three
`kIOReturnBadArgument` sites: the blank fill, the surface layout check, and
the pixel copy. The guard, the copy helpers, the queue and the retirement
path are unchanged.

## Changes

1. **Reason helpers (`drivers/GopFramebuffer/NativeLegacyRequest.h`).** One
   bit per clause of `native_legacy_copy_layout()` and
   `native_legacy_fill_pixels()`. The helpers remain the authority; the
   reason functions are evaluated only after a helper refused the request.
   A host test compiles the real header and checks every reason bit against
   the real helper over a geometry grid and targeted cases for each clause.
2. **Rejection hook (`drivers/GopFramebuffer/NativeLegacyDisplay.cpp`).**
   The three BadArgument sites call `native_legacy_transfer_failed()` with
   the exact destination and source values before the source mapping is
   released. No copy behavior changes.
3. **One-shot record (`package/Gta4lLegacyDisplayProbe.cpp`).** The first
   rejection records uptime, site, total-failure count, the request's surface
   slot (`request+2624`), the clause mask, destination bytes/stride, source
   bytes/stride, and the display geometry. Later failures only increment the
   count. The guard panic appends a second line; the deadline second line
   appends a compact `cf=` through a weak import, so the existing `dsp=`
   fields are untouched.
4. **Kernel line (`patches/xnu/gta4l-s5z20-diagnostics.patch`).** Changes the
   rung label to `gta4l s5z20:`, adds `cf=` to the `fa=`/`xe=` deadline line,
   and enlarges that line's local buffer. It does not add or remove a copy,
   queue, power or policy decision.

The component change is commit `f035c47…` in the GopFramebuffer checkout.
The device-repository commit is recorded with the write record.

## Host verification

| Check | Result |
| --- | --- |
| Kernel | `b34905e4…`, 51,961,856 bytes; label `gta4l s5z20:`; `cf=` and the failure symbols present |
| Storage-ABI audit (`out/gta4l/storage-abi-b34905e4bd3121`) | PASS: 190 slots, 181 bindings, native 4K |
| Fixed point | PASS; the rebuild returns `b34905e4…` |
| Display archive | `479927e5…`; original display family unchanged; probe symbols present |
| Patch stack | 29 patches; `gta4l-s5z20-diagnostics.patch` adds the label and `cf=` |
| Format / display diagnostics / reason / panic bound / stack | PASS; reason test 1,131 checks |
| Payload | `dc682837…`; kernel args unchanged (`deadline=2400`, `sample=570`); seed `ce13aaf5…` |
| BOOT | `734b86ed…` (85,688,320 bytes, 20,920 blocks, first 4 KiB `91bf0eec…`) |
| Preflash | 44/44 at rung `s5z20-owner-read`, including `transfer-reason-runtime` |

## Owner boot result (2026-11-27)

One owner boot, consumed. The intentional 2,400 s deadline fired at
`up=2433 ready=269 pid1=launchd pb=1` (`@kern_exec.c:9873`); storage and trust
stayed clean (`bad=0`, `errors=0 recov=0 offline=0`, `vrfy=1092726`), with no
jetsam (`ml=60`, `j=0/0/0/-1/none`).

- `fa=2:99>445:c:1800e9068/c:1800edcd4:x:e:92000005:k:1`, `xe=-`, `cf=-`.
  `fa` is `count:first_pid>last_pid`; with two records and different PIDs,
  there was **one unresolved abort in PID 99 and one in PID 445**. Only the
  last record's PC/LR/ESR is stored. `xe=-` because the S5z19 exit hook was
  never wired (S5z21 fixes it); `cf=-` because no swap rejection occurred.
- The last fault is in `/usr/lib/libobjc.A.dylib` at `0x1800e9068`
  (`+0x1068`), LR `0x1800edcd4` (`+0x5cd4`). The code reads an object's isa,
  masks it with `0xffffffff8`, and faults on `ldr [isa+32]`; the caller
  retains the **new value** it is about to store. ESR `0x92000005` is an EL0
  read translation fault at level 1; `k:1` is `KERN_INVALID_ADDRESS`.
  `MACH_VM_MAX_ADDRESS_RAW` is `0xFC0000000`, so the mask did not truncate a
  valid user address. The fault fits a freed/overwritten object, a corrupted
  isa, or a pointer that was never an object; the fault alone does not choose.
  The libobjc names are inferred from instruction patterns, not a symbol
  lookup.
- The first sampled reply owner was lsd PID 99 at 603 s; the deadline owner
  was lsd PID 571. The timeline sampled the armed identity at
  `libsystem_kernel workq_kernreturn` at 1060 s and then lost it (state `g`).
  Three lsd PIDs are in evidence (99, 445, 571); the faults are leads, not
  proven fatal exits, and lsd is not in `abn4=`/`s2=`.
- No swap validation or prepare happened: `dsp=10/0/1/1/1/1/0 1200x2000
  s0/1 p0/0 w0/0/0 f0`, `cf=-`. The S5z19 `copy=e00002c2` did not recur and
  no frame was presented. The display stall and the lsd wait are correlated,
  not causally linked by this boot.
- `data=65536/5633/5633`: ~22.0 MiB available at 2433 s. Data is the payload
  RAM seed, so each boot starts from the same image; the cross-rung numbers
  are per-boot consumption.
- The last two abnormal exits are privacyaccountingd (659, signal 5) and pkd
  (591, signal 6); the lsd exits are older and fell out of the bounded lists.
- Corrections to the first read: the libobjc names were stated as fact but are
  pattern-inferred; the faulting object is the new stored value; the fault is
  not proven fatal; the display link is correlation only; and `xe=` was dead
  code. The S5z20 capture remains unexercised.

## Read-only close-out (2026-11-27)

The S5z21 preflight re-read the S5z20 state before overwriting p69: full p69
`5eb3bef8…`, image `734b86ed…`, first 4 KiB `91bf0eec…`, after-image
`ad7facb2…`, last partition block `575bebc5…`, RECOVERY/EFS/sec_efs,
userdata manifest, OS.vroot `5f14cb46…` and SystemOS.vroot `e3cbe583…` all
matched. The S5z20 write record remains valid.

## Reading the next boot

If the boot stops at the slot-345 guard, the guard prints a second line:

`gta4l s5z20: cf=<site>/<up>s/<calls>/<surf> r=<mask> d=<dst>/<bytes>/<stride> s=<src>/<bytes>/<stride> <width>x<height>`

- `site=1`: blank fill; `site=2`: layout check before the content scans;
  `site=3`: pixel copy.
- `up` is seconds since boot; `calls` is the number of rejections seen;
  `surf=1` means `request+2624` held a non-null surface.
- `r` is the clause mask. Bits: 0 destination null, 1 source null,
  2 destination alignment, 3 destination-stride alignment, 4 destination
  bounds, 5 source bounds, 6 destination byte count, 7 source byte count,
  8 destination end wrap, 9 source end wrap. The lowest set bit is the first
  clause the helper rejects.
- `d` and `s` are the exact values passed to the helper, before the source
  mapping was released. The expected destination is the GOP mapping;
  the expected geometry is 1200x2000 with destination stride 4800.
- `cf=none` in the guard means the hook did not run. If the guard fires
  without `cf=`, audit the call path before changing anything. If the boot
  reaches the deadline, the `fa=`/`xe=` line carries the compact
  `cf=<site>/<up>/<calls>/<surf>/<reason>/<stride>/<width>x<height>` form
  (`cf=-` means no record). A deadline `cf=` means the transfer failed but no
  client waited in the guard path; the guard's full `d=`/`s=` values are not
  printed there.

The guard still does not implement slot 345. The capture is diagnostic only;
it does not claim a frame, a panel handoff or a fixed copy.

## Limits

- One boot; the record is one-shot and later failures only increment the
  count. It takes no lock, allocates nothing and reads only the request's
  surface slot.
- The request's surface slot distinguishes blank from surface; it does not
  add the IOSurface width/format fields. The exact source pointer, length and
  stride are enough to evaluate the copy clauses.
- The `lsd` question from S5z19 remains separate. The display guard fires
  before the deadline, so a guard stop still does not print `fa=`/`xe=`.
- The write record below is the only device authorization for this image; the
  capture itself is diagnostic and claims no frame or fix.

## Device write (2026-11-26)

Authorized by the owner as a BOOT-only write with no backups; the owner
explicitly waived EFS/sec_efs/BOOT backups and asked for a flash if the tablet
was connected. TWRP 3.7.1, battery 100% charging, userdata unmounted.

- Preflight passed 44/44 at device commit `fbbc151…`, then matched the S5z19
  state read-only: full p69 `1d23635e…`, image `6768b36c…`, first 4 KiB
  `6a55afd7…`, after-image `ad7facb2…`, last partition block `575bebc5…`,
  RECOVERY `14e11370…`, EFS `51fa824c…`, sec_efs `3a265d58…`, userdata
  manifest `3ddf4d4f…`, OS.vroot `5f14cb46…` and SystemOS.vroot `e3cbe583…`.
- Bridge and device staging hashed `734b86ed…`; 20,920 blocks (85,688,320
  bytes) written and synced.
- Readback: image `734b86ed…`, first 4 KiB `91bf0eec…`, last image block
  `0c78f1b7…`, after-image block `ad7facb2…`, last partition block
  `575bebc5…`, full p69 `5eb3bef8…` (predicted image plus read-only tail),
  protected partitions, userdata manifest and both vroots unchanged.
- Staging removed from the device and bridge. Not rebooted at write time; the
  one owner boot followed (see Owner boot result). Do not reboot or reflash
  S5z20 without a new owner decision.

The owner boot is the single boot for this image. The first failure record, if
any, is the guard's second line (`cf=`); if no guard fires, the deadline's
`fa=`/`xe=` line carries the compact `cf=`.
