# S5z20: exact scanout-rejection capture

Status: **flashed once (BOOT-only, p69); owner boot pending.** The write is
recorded under [Device write](#device-write-2026-11-26). S5z19 is consumed (see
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
- Staging removed from the device and bridge. Not rebooted; one owner boot
  pending. Do not reboot or reflash S5z20 without a new owner decision.

The owner boot is the single boot for this image. The first failure record, if
any, is the guard's second line (`cf=`); if no guard fires, the deadline's
`fa=`/`xe=` line carries the compact `cf=`.
