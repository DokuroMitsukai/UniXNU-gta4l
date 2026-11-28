# S5z25: align the console framebuffer base

Status: **consumed (one owner boot, 2026-11-28).** SpringBoard appeared live
with the status-bar clock and battery icon, and the clock advanced. The
owner boot result is recorded under
[Owner boot result](#owner-boot-result-2026-11-28). S5z24 booted once and is
consumed (see `docs/s5z24-build.md`). Do not reboot or reflash S5z25.

## Why this rung

S5z24 published the display and reached the first accepted real `1200x2000`
`IOSurface` swap. The only rejection was `r=4`
(`kNativeLegacyCopyDstAlign`) on `d=fffffff334263001`.

DarwinBoot sets bit 0 of `Args->Video[0]` so `initialize_screen()` maps the
GOP base as physical (`../UniXNU/drivers/DarwinBoot/.../DarwinBoot.c:681`,
`3f2f304`). `PE_init_platform` stores `0x5c000001` in
`PE_state.video.v_baseAddr` unchanged (`pexpert/arm/pe_init.c:428`), and
`initialize_screen()` masks the marker only in its local copy
(`osfmk/console/video_console.c:2848`). `PE_current_console()` returned the
tagged value, so the display probe passed `0x5c000001` to
`IODeviceMemory::withRange`, the mapping had virtual address
`0xfffffff334263001`, every `GopFramebuffer` physical-address comparison
passed, and the alignment clause rejected the copy. See
`docs/s5z24-build.md` for the full trace.

## Changes

1. **Console base (`patches/xnu/gta4l-s5z25-console-base.patch`).**
   `PE_current_console()` clears the low two bits of `v_baseAddr` after
   copying `PE_state.video`, matching `initialize_screen()`'s `& ~3UL`.
   `PE_create_console()` still passes `&PE_state.video` directly to
   `PE_initialize_console()`, so the console mapping and panic text keep the
   tagged physical marker. Every `PE_current_console()` consumer (the board
   probe, `NativeLegacyDisplay.cpp`, `NativeGOPPresenter.cpp`,
   `NativeMobileDisplay.cpp` and `IOPlatformExpert::getConsoleInfo()`) now
   sees `0x5c000000` and virtual `0xfffffff334263000`.
2. **Label (`patches/xnu/gta4l-s5z25-label.patch`).** Moves the diagnostic
   label from `gta4l s5z24:` to `gta4l s5z25:`. No diagnostic field is
   removed.
3. **Host test (`scripts/test-gta4l-console-base.py`).** Checks that the mask
   runs after the copy, is exactly `info->v_baseAddr &= ~3UL;`, modifies the
   returned copy rather than `PE_state.video`, and that `PE_create_console()`
   does not clear the tagged base. Seven mutation controls are rejected.
4. **Host gates.** `check-gta4l-preflight.py` gains the `s5z25-owner-read`
   rung, the `s5z25-kernel-label` and `s5z25-console-base` gates, and the
   S5z23 seed gate accepts S5z25. The legacy display, display diagnostics and
   S5z22 probe seam accept the new label.

Unchanged: the S5z23 1 GiB seed `9f652bad…`, the 60 s `IOCoreSurfaceRoot`
wait, `-no_corpses`, the five signed-text fixups, `gta4l-deadline=2400`,
`gta4l-sample=570`, the 16 KiB stacks, GopFramebuffer `f035c47`, the slot-345
guard and every diagnostic field. The default P3 gamut is also unchanged.

## Console-base audit

`PE_current_console()` consumers in the selected sources are
`bsd/dev/arm/km.c` (window size only), `IOPlatformExpert::getConsoleInfo()`
(no caller), the board display probe and the GopFramebuffer files. No board
component or selected source calls `setConsoleInfo`, `kPEEnableScreen` or
`PE_initialize_console` with a console value; `PE_create_console()` is the
only ARM caller and uses `&PE_state.video`. The `initialize_screen(NULL, …)`
re-entries (`startup.c:720`, `video_console.c:3095`) reuse the mapped vinfo
and do not read `PE_state.video`.

Residual risk: a future binary driver that round-trips `getConsoleInfo()`
into `setConsoleInfo()` would hand an untagged physical base back to
`initialize_screen()`, which would treat it as virtual. No such caller exists
in the selected tree. The one boot must confirm the panic/console text still
draws and the first swap retires; if the console regresses, the mask must be
revisited rather than extended.

## Host verification

| Check | Result |
| --- | --- |
| Kernel | `e4a2e767…`, 51,978,240 bytes; label `gta4l s5z25:`; the mask is in the applied source |
| Console-base test | PASS; mask after the copy, `~3UL`, `PE_create_console()` unchanged; 7 controls rejected |
| Kernel label | `gta4l s5z25:` |
| Storage-ABI audit | `out/gta4l/storage-abi-e4a2e76739a741`: PASS |
| Fixed point | PASS; the rebuild under that audit returns `e4a2e767…` |
| Legacy display gate | PASS; the labeled display family, `cf=` capture, 60 s wait and key-store archive are unchanged |
| Payload | `d439e108…`, 83,886,080 bytes; seed `9f652bad…`; args unchanged |
| BOOT | `c42b94b8…`, 85,688,320 bytes; first 4 KiB `fe70a0ea…` |
| Preflight | 39/39 at rung `s5z25-owner-read`, including `s5z25-kernel-label` and `s5z25-console-base` |

## Reading the next boot

- A retired swap (`cf=-`, `retire>0`, `f>0`/`w>0`) is the target: the first
  real iPadOS frame reaches the panel.
- `cf=` still naming site 2 with another clause means the address was not the
  only input problem; the line names the exact clause and values.
- The same slot-345 stop with no console text would indicate the console
  mapping regressed; the tagged `PE_state.video` path must then be rechecked.
- The first swap arrives at about 30 minutes (`1807.559 s` in S5z24); the
  2,400 s deadline is the fallback.

## Device gate

Read-only S5z24 close-out first: full p69
`8f2cfe34d0d55004a0c7eb9bc9e3ff5a5a095114fba0d0f632cf482a41640edb`, image
`b1ce22790d2a1916a88814870cedbc0cec1153c47a10cacb99cecffaf8939f34`, first
4 KiB `36cf7c9cb44eaf3149a8d54abad4e21de64851ae98aa4d5047187873b780852c`,
after-image `ad7facb2…`, last partition block `575bebc5…`, RECOVERY
`14e11370…`, EFS `51fa824c…`, sec_efs `3a265d58…`, userdata manifest
`3ddf4d4f…`, OS.vroot `5f14cb46…`, SystemOS.vroot `e3cbe583…`. The owner
authorized the write and chose read-only hashes as the backup policy.

## Device write (2026-11-28)

Authorized by the owner together with the read-only-hash backup policy. The
owner also chose to write at the measured 37% (charging) instead of waiting
for the 60% floor; the one boot is at that risk. TWRP 3.7.1, userdata
unmounted.

- The read-only S5z24 close-out passed before the write: full p69
  `8f2cfe34…`, image `b1ce2279…`, first 4 KiB `36cf7c9c…`, after-image
  `ad7facb2…`, last partition block `575bebc5…`, RECOVERY `14e11370…`, EFS
  `51fa824c…`, sec_efs `3a265d58…`, userdata manifest `3ddf4d4f…`, OS.vroot
  `5f14cb46…` and SystemOS.vroot `e3cbe583…`.
- Preflight passed 39/39 at final HEAD `70571ee…`; the report's BOOT hash
  `c42b94b8…` and kernel `e4a2e767…` matched the local files.
- Bridge and device staging hashed `c42b94b8…`; 20,920 blocks (85,688,320
  bytes) written to p69 and synced.
- Readback: image `c42b94b8…`, first 4 KiB `fe70a0ea…`, last image block
  `0c78f1b7…`, after-image block `ad7facb2…`, last partition block
  `575bebc5…`, full p69 `05e92d32…` (the predicted image plus the read-only
  device tail), protected partitions, userdata manifest and both vroots
  unchanged.
- Staging removed from the device and bridge. Not rebooted; one owner boot
  pending. Do not reboot or reflash S5z25 again afterwards.

The boot touchstones are `cf=` (expected `-` or a later clause), `retire>0`
and `f>0`/`w>0` for a presented real frame, and `sw=` for the 60 s wait.

## Owner boot result (2026-11-28)

One boot; S5z25 is consumed. The owner reports a **live SpringBoard** on the
panel: the status-bar clock and battery icon were visible, and the clock
updated. SpringBoard appeared about **35 minutes** after power-on. The owner
rebooted before the 2,400 s deadline, so there is no panic line for this
boot (`sw=`, `f=`/`w=`, `data=`, memory and the post-mask console text were
not captured).

What this proves:

- **The console-base fix worked.** `PE_current_console()` returns
  `0x5c000000`, the probe's `IODeviceMemory` maps
  `0xfffffff334263000`, and the S5z24 `r=4` alignment rejection is gone.
  Every `GopFramebuffer` physical-address comparison now agrees.
- **Swaps retire and the UI is live.** A static first frame would only prove
  one copy; the advancing clock proves the SpringBoard -> backboardd ->
  IOSurface -> `NativeLegacyDisplay` swap loop keeps running and the fixed
  60 Hz work tick drives it.
- **The whole stack works on hardware:** DarwinBoot handoff, XNU 4K, the
  verified `OS`/`SystemOS` root, the 1 GiB plain-framebuffer Data seed, the
  `lsd` text fixup, the 60 s `IOCoreSurfaceRoot` wait, and CPU presentation.

What is still unmeasured: the exact first-frame time, the retires/frames at
the stop, `data=` free space and memory pressure at steady state, and
whether the console still draws panic text after the mask. S5z26 adds a
bounded `tm=`/`cl=`/`st=` line and its boot is expected to run to the
deadline so those values are captured.

The read-only close-out before the next write is full p69
`05e92d324affe30d7d810318f7835f1a4ab69b39106258b85ecc8fbebf80e634`,
image `c42b94b8d775a26e54609646247e6ca73bca35fd5e66bb4ab7578ebec95ebd02`
and first 4 KiB `fe70a0ea483db802409712a1737f9378d44c4f60f533d3468cc4d80c03bd5d68`.
The tablet was at 37% when written; charge it to at least 60% before the
next write.
