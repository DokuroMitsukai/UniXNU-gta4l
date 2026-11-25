# S5z13 host candidate: remove per-read memory wiring from the verified read

Status: **superseded, never flashed.** Do not flash `boot-s5z13.img`
(`c37bc5b9…`): its kernel diagnostics are identical to S5z12, and S5z12 boot #2
already produced the deadline summary. It was host-qualified (preflash 41/41
at `583bd48`) but is not a useful next boot. Its eMMC driver stack-overflow
fix (`6afdfe7`, `e09ff84`) is kept in the tree and carried into
[docs/s5z14-build.md](s5z14-build.md). No device operation was performed for
this rung.

## Why this rung

The S5z12 owner boot panicked before the 900 s deadline with an invalid kernel
stack pointer: a 16 KiB kernel stack overflow in
`Gta4lEmmcBlock::verifiedWindowRead` ([S5z12 result](s5z12-build.md)). The fault
was in the eMMC driver, not in the S5z12 `kern_exec.c` diagnostics.

Two per-read memory wirings were found on the verified OS read path:

1. `verifiedWindowRead()` created a fresh `IOMemoryDescriptor` over
   `verifiedSpan` for each read group and called `prepare()`, although
   `verifiedSpan` is a permanent `IOMallocAligned` buffer held under
   `verifyLock`. That ran `wireVirtual` → `vm_map_create_upl` →
   `vm_object_iopl_request` → `kalloc` → `zalloc_item` on every read.
2. `dmaReadLocked()` called `prepare()`/`complete()` on two descriptors over
   already-wired DMA buffers on every read. This was a deeper peak than the one
   that faulted.

## Changes

1. **`Gta4lEmmcBlock::ownerReadInto(dest, destBytes, block, nblks, status,
   actual)`** (new, non-virtual): runs the owner's gate, online, bounds and
   request checks, then reads straight into a raw kernel destination. On error
   it latches offline as before. The qualification-capture state is preserved.
2. **`requestKernelBuffer` / `requestKernelBytes`** (new fields): set under the
   controller gate; `copyOutCallback` copies into them with a bounds-checked
   `memcpy` and rejects an out-of-range offset or length. No descriptor is
   created on the verified read path.
3. **`verifiedWindowRead()`** calls `ownerReadInto()` directly. Its lifetime-root
   retry, mismatch latch and status mapping are unchanged. The `spans[9]` array
   moved from the stack to the window object (`verifySpans`).
4. **`dmaAllocate()`** prepares the table and buffer descriptors once;
   **`dmaRelease()`** completes them once before release; **`dmaReadLocked()`**
   no longer prepares or completes per read. Cache `performOperation()` stays.
5. **`gta4l_test_owner_read_into_hook`** (new host seam) stands in for the
   internal owner transport with the same fail/shorten/skip controls.
6. **`KERNEL_STACK_SIZE` unchanged at 16 KiB.** S5z12 diagnostics and the 256 MiB
   Data seed (`ce13aaf5…`) are unchanged.
7. Label `gta4l s5z13:`, in its own patch; `gta4l-s5z12-label.patch` is retained
   as a file but deselected.

Not implemented: the optional stack high-water panic field (B3b in the plan).
The compiled stack-frame gate checks the fix directly instead.

## Commits

| Commit | Content |
| --- | --- |
| `6afdfe7` | Driver fix: `ownerReadInto`, bounded kernel copy-out, `verifySpans`, lifetime-wired DMA descriptors, host seam |
| `8767ba9` | S5z13 label, stack-frame gate, preflash rung and test updates |
| `e09ff84` | Host seam returns bool, not the hook IOReturn (verify harness fix) |

`d714d74` recorded the S5z12 result first.

## Host verification

| Check | Result |
| --- | --- |
| Patch series reproduces the S5z13 source; format gate (12 files, `-Werror=format`) | PASS |
| `test-gta4l-census-owner-lock.py`, `test-gta4l-owner-cpu.py`, `test-gta4l-owner-writes.py`, `test-gta4l-census-owner.py`, `test-gta4l-census-walk.py`, `test-gta4l-s5z6-census-variant.py` on the applied source | PASS |
| `test-gta4l-census-hints.py` (cc and clang) | PASS |
| `test-gta4l-display-diagnostics.py`, `test-gta4l-panic-bound.py`, `test-gta4l-panic-format.py` | PASS |
| `test-gta4l-diagnostic-payload.py`, `test-gta4l-seed-growth.py`, `test-gta4l-skip-setup.py` | PASS |
| `test-gta4l-emmc-block.py` (source assertions, adapter mutations, host verify harness) | PASS |
| `check-gta4l-stack-frames.py` on the S5z12 kernel | FAIL as expected: 416 B frame and `withAddress` call |
| `check-gta4l-stack-frames.py` on the S5z13 kernel | PASS: 208 B frame, zero per-read wiring calls |

## Qualification

Run by `out/gta4l/s5z13-host-qualification-20261125/` (gitignored drivers and logs).

| Item | Result |
| --- | --- |
| Preserved S5z12 kernel | `493112cf…`, `preserved-s5z12/` |
| Bootstrap audit | `storage-abi-493112cfed79ab` (the S5z12 kernel on disk) |
| Storage-ABI fixed point | bootstrap build -> audit -> build; rebuilt kernel equals its audited kernel; pass |
| Kernel | `3f5f32890bbd6a10ce23db624c56e517725876c6c90b0dd16fd2c44f713be457`, 51,941,376 bytes; label `gta4l s5z13:` present |
| Storage-ABI audit | `out/gta4l/storage-abi-3f5f32890bbd6a`; controls pass |
| Patch series | `series` SHA-256 `6cb4cd91…` |
| Source manifest | 13 patched files, SHA-256 `6d21fc5f…` (`s5z13-source-manifest.json`) |
| Compiled stack | `verifiedWindowRead` 416 -> **208 B**; zero `withAddress`/`prepare`/`wireVirtual` calls reachable from it; `dmaReadLocked` has zero `prepare` calls |
| Payload | `63c1e72d…`, 83,886,080 bytes; packed kernel `81132485…`; ramdisk = grown Data seed `ce13aaf5…`; same arguments, trust and additions as S5z12 |
| BOOT | `c37bc5b9…` (85,688,320 bytes), first 4 KiB `5fbbad1f…`; packaged against the pinned v5 baseline; **18/18** checks; only the ramdisk differs |
| Preflash | **41/41** gates pass at `git_head` `6978206`; report `out/gta4l/ram-root-emmc-s5z13-owner-read-evidence/preflash-report.json`, SHA-256 prefix `59dc6590`. Earlier reports are kept as `preflash-report-8767ba9.json` and `preflash-report-e09ff84.json`. Any later commit moves `HEAD`; rerun preflash at the final commit before a device write. |

## Limits (stated, not hidden)

- **Headroom is still not proven.** The fix removes about 2 KiB of per-read
  stack. The S5z12 panic showed about 11.2 KiB of deeper frames that the 24-frame
  trace did not print. The remaining margin is estimated at 1.5–2 KiB, not
  measured.
- **Why S5z12 went deeper than S5z9/S5z11 is unexplained.** The larger Data
  seed changing APFS reads, memory pressure forcing zone slow paths, and chance
  are all possible. None is proven.
- **The 256 MiB Data headroom hypothesis remains untested.** S5z12 never reached
  the deadline summary.
- **Internal reads bypass the external client observers.**
  `breakupObserve`/`sweepObserve`/`consumeObserve`/`widthholdObserve`/
  `bulkObserve` are not called for `ownerReadInto`; the root rung does not enable
  those modes. Qualification capture is preserved.
- Host results and device results are reported separately. This record has host
  results only.

## Device gate (not started)

1. Read-only S5z12 close-out: **passed 2026-11-25** (full p69 `565f33b5…`,
   image region `e48c5f6e…`, protected partitions and userdata manifest all
   matched; recorded in `docs/s5z12-build.md`).
2. Verified backups of efs, sec_efs and the current BOOT.
3. Rerun preflash at the final `HEAD` if any commit moved it after step 1.
4. The owner's explicit go, then one BOOT-only write with readback. Do not reboot.

No device write has been made. Do not reboot or reflash S5z8, S5z9, S5z10,
S5z11 or S5z12.
