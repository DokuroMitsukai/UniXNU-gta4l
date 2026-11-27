# S5z24: wait long enough for the surface service and measure the wait

Status: **consumed (one owner boot, 2026-11-28).** The boot published the
display and reached the first accepted real `1200x2000` swap; only the odd
framebuffer base rejected the copy. The result is recorded under
[Owner boot result](#owner-boot-result-2026-11-28). The write is recorded
under [Device write](#device-write-2026-11-27). Do not reboot or reflash
S5z24. S5z25 continues from this result with an aligned console base.

## Why this rung

S5z23 fixed the observed space problem (`enospc=0`, a clean `dp=101/0`,
~773 MiB free) but the display never published. `dsp=8/0/1/0/0/0/1 0x0 s0/0`
means `com.apple.iokit.IOSurface` loaded while
`IOService::waitForMatchingService("IOCoreSurfaceRoot", 5 s)` returned null,
so `NativeLegacyDisplay` was released before it attached. SpringBoard then
trapped 19 times at `FrontBoardServices +0x1e2ec`, the known missing-main-
display lookup, and `cf=-`/`f0` left the plain-framebuffer preferences
untested.

The leading explanation is that the 1 GiB seed makes `NativeRamBlock::start`
hash the whole logical disk (including all zero pages) before the service
starts. It runs on the single boot CPU and shares the `IOResources`/`IOBSD`
resource that `IOCoreSurfaceRoot` matches, so it can outlast a five-second
wait. This is a hypothesis; S5z24 measures it instead of assuming it.

## Changes

1. **Bounded wait (`package/Gta4lLegacyDisplayProbe.cpp`).** Raise the
   `IOCoreSurfaceRoot` wait from 5 s to 60 s. If the service appears, the
   boot continues at once; the cap only bounds a real failure.
2. **Wait diagnostics.** Record the wait in milliseconds and
   `native_ram_block_ready` at wait entry and exit (weak import). Append
   `sw=<ms>/<ready-before>/<ready-after>` to the existing `dsp=` field.
3. **Label (`patches/xnu/gta4l-s5z24-label.patch`).** Move the diagnostic
   label from `gta4l s5z22:` to `gta4l s5z24:`. The display probe and the
   board checks move with it; no diagnostic field is removed.
4. **Host gates.** `check-gta4l-legacy-display.py` requires the 60-second
   source wait, the new symbols and the `sw=` format. The panic-bound test
   keeps its 1279-character fixed-field budget with the new field.
   `check-gta4l-preflash.py` gains the `s5z24-owner-read` rung, which reuses
   the S5z23 seed checker and the S5z22 diagnostics/hook gates.

Unchanged: the 1 GiB seed `9f652bad…`, the three CoreAnimation
plain-framebuffer preferences, `-no_corpses`, the five signed-text fixups,
`gta4l-deadline=2400`, `gta4l-sample=570`, the 16 KiB stacks, the
GopFramebuffer `f035c47` and the slot-345 guard. The default P3 gamut is
also unchanged; sRGB remains a separate option.

## Host verification

| Check | Result |
| --- | --- |
| Kernel | `9209b0d6…`, 51,978,240 bytes; label `gta4l s5z24:`; `sw=` and the S5z22 probes present |
| Storage-ABI audit | `out/gta4l/storage-abi-9209b0d6c6c9b6`: PASS |
| Fixed point | PASS; the rebuild under that audit returns `9209b0d6…` |
| Legacy display gate | PASS; the 60-second source wait, `sw=` field, original display family and key-store archive are unchanged |
| Payload | `fd1b880b…`, 83,886,080 bytes; seed `9f652bad…`; args unchanged |
| BOOT | `b1ce2279…`, 85,688,320 bytes; first 4 KiB `36cf7c9c…` |
| Preflight | 38/38 at rung `s5z24-owner-read`, including `s5z24-kernel-label`, `exit-hook-call`, `text-fixups`, `s5z24-seed` and the display gate |

## Reading the next boot

- `dsp=10/… s0/1` with a short `sw=` and a frame (`f>0`/`w>0`) is the
  target: the wait fix published the display and a frame was presented.
- `dsp=10/… s0/1` followed by `cf=` names a remaining swap/copy rejection;
  the seed preferences are then being exercised.
- `sw=` near 60000 with `s0/0` at 60 s means the service still did not
  appear; the wait is not the whole story and the next step is the actual
  match/publication path, not a longer timeout.
- `sw=` short with `s0/0` means the wait ended early for another reason
  (the match dictionary or the service state); the report names it.
- `ready-before/ready-after` distinguishes a RamBlock startup delay from a
  missing/never-published surface service.

No earlier guard stop or frame means the full deadline is still about 40
minutes plus early boot; photograph a frame or an earlier stop as soon as
it appears.

## Device gate

Read-only S5z23 close-out first: full p69 `a5b3399e…`, image `3a8eb1c9…`,
first 4 KiB `141bc4b2…`, after-image `ad7facb2…`, last partition block
`575bebc5…`, RECOVERY `14e11370…`, EFS `51fa824c…`, sec_efs `3a265d58…`,
userdata manifest `3ddf4d4f…`, OS.vroot `5f14cb46…`, SystemOS.vroot
`e3cbe583…`. The owner authorized the write and chose read-only hashes as
the backup policy.

## Device write (2026-11-27)

Authorized by the owner together with the read-only-hash backup policy.
TWRP 3.7.1, battery 100% charging, userdata unmounted.

- The read-only S5z23 close-out passed before the write: full p69
  `a5b3399e…`, image `3a8eb1c9…`, first 4 KiB `141bc4b2…`, after-image
  `ad7facb2…`, last partition block `575bebc5…`, RECOVERY `14e11370…`, EFS
  `51fa824c…`, sec_efs `3a265d58…`, userdata manifest `3ddf4d4f…`, OS.vroot
  `5f14cb46…` and SystemOS.vroot `e3cbe583…`.
- Preflight passed 38/38 at final HEAD `7fd5b26…`; the report's BOOT hash
  `b1ce2279…` and kernel `9209b0d6…` matched the local files.
- Bridge and device staging hashed `b1ce2279…`; 20,920 blocks (85,688,320
  bytes) written to p69 and synced.
- Readback: image `b1ce2279…`, first 4 KiB `36cf7c9c…`, last image block
  `0c78f1b7…`, after-image block `ad7facb2…`, last partition block
  `575bebc5…`, full p69 `8f2cfe34…` (the predicted image plus the read-only
  device tail), protected partitions, userdata manifest and both vroots
  unchanged.
- Staging removed from the device and bridge. The single boot was started;
  do not reboot or reflash S5z24 again.

The boot touchstones are `dsp=` (`s0/1` expected), `sw=` (the wait time and
RamBlock readiness), `cf=` (any copy rejection), then `f>0`/`w>0` for a
presented frame.

## Owner boot result (2026-11-28)

One owner boot; S5z24 is consumed. The photo shows the slot-345 guard, the
S5z20 copy capture and the lsd/space line:

```
NativeLegacyDisplay: leaf=345 caller=fffffff00578c1cc stage=10 PM=4 swap=1/0 copy=e00002c2 bytes=0 retire=0 handoff=0/1
gta4l s5z20: cf=2/1807559s/1/1 r=4 d=fffffff334263001/9600000/4800 s=fffffffbf96d6000/9728000/4864 1200x2000
gta4l s5z24: dp=98/243@1812s:84/0;l@1580s:e0:fa02/4/0/660/fd3;sv=2:475:17@374s,475:17@376s;enospc=0:-;tf=3 @Gta4lLegacyDisplayProbe.cpp:730
```

The `cf=` line keeps the component's own `gta4l s5z20:` label by
construction; the board summary line is `gta4l s5z24:`.

- `stage=10 PM=4`: the display probe reached the published display and joined
  platform power. The 60 s wait worked, and SpringBoard had a display.
- `swap=1/0`: the last swap validation accepted a real `IOSurface`
  (reason 0, not a blank swap).
- `cf=2/1807559s/1/1 r=4`: the S5z20 capture ran at copy site 2 (the layout
  check) at 1,807.559 s (the probe prints milliseconds with an `s` suffix),
  first rejection, `surf=1`. `r=4` is `kNativeLegacyCopyDstAlign`
  (`1 << 2`). The destination is `fffffff334263001`, 9,600,000 bytes at
  stride 4,800 for 1200x2000 (the plain 32-bit BGRA GOP scanout). The source
  is `fffffffbf96d6000`, 9,728,000 bytes at stride 4,864 (the padded
  IOSurface). Every other clause passed; the destination is odd by one byte.
- `handoff=0/1`: the last prepare succeeded, so the failure is after
  preparation. `bytes=0 retire=0`: the copy returned `e00002c2`
  (`kIOReturnBadArgument`) without writing, and no swap retired.
- Five seconds later the slot-345 swap-wait timeout fires (1,812 s against
  1,807.559 s), so the guard prints this line instead of the deadline line.
  `sw=` is therefore not shown, but `stage=10` already proves
  `IOCoreSurfaceRoot` matched inside the 60 s window.
- **The space and fixup results hold.** `enospc=0:-`, `dp=98/243@1812s:84/0`
  (all 84 protected `O_CREAT` opens succeeded), the last protected open at
  1,580 s returned `e0` (errno 0) with `fd=3`,
  `sv=2:475:17@374s,475:17@376s` is only two `mkdirat` `EEXIST` returns, and
  `tf=3` shows the signed-text fixup applied. `lsd` is PID 98/243 on this
  boot and survived.
- The 1 GiB seed's plain-framebuffer preferences are exercised for the first
  time: the accepted surface is a plain `1200x2000` 32-bit surface (stride
  4,864, 9,728,000 bytes), not `b3a8` and not compressed.

This is the same stop as S5z19 (`docs/s5z19-build.md`), now with the exact
cause:

1. `../UniXNU/drivers/DarwinBoot/DarwinBootPkg/Driver/DarwinBoot.c:681`
   (`3f2f304`) sets `Args->Video[0] |= 1` so `initialize_screen()` maps the
   GOP base as physical.
2. `pexpert/arm/pe_init.c:428` copies that value into
   `PE_state.video.v_baseAddr` unchanged.
3. `osfmk/console/video_console.c:2848` clears the bit only in its local
   `new_vinfo` copy; `PE_state.video` keeps `0x5c000001`.
4. `PE_current_console()` (`pe_init.c:547`) returns it unchanged; the probe
   calls `IODeviceMemory::withRange(video.v_baseAddr, ...)`
   (`Gta4lLegacyDisplayProbe.cpp:783`), so the mapping's physical address is
   `0x5c000001` and its virtual address is `0xfffffff334263001`.
5. `NativeLegacyDisplay.cpp:321-329` and `NativeLegacyRequest.h:73` accept
   every geometry check and reject `(dst & 3) != 0`.

S5z25 masks the bit in `PE_current_console()` so every
`PE_current_console()` consumer gets the aligned base while
`PE_create_console()` keeps the tagged value for the console mapping. The
expected result is a 4 KiB-aligned destination (`& 7 == 0`) with a stride
that is also `& 7 == 0`, which selects the 64-bit aligned copy loop in
`NativeLegacyRequest.h:167` and lets `finishTransfer()` retire the swap.
