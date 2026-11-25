# S5z12 host candidate: owner logical writes, user-lock holder, Data headroom

Status: **flashed once (BOOT-only, p69) on 2026-11-25; owner boot pending.** The
write is recorded under [Device write](#device-write-2026-11-25). S5z11 is consumed
and is not rebooted or reflashed. Do not reboot or reflash S5z12 twice.

## Why this rung

The S5z11 owner panic transcription recorded (owner transcription, not a serial
capture):

- `lsd` busy: `m1=2/1/R/2:100:lsd`, `lc=16/58` (42 CPU seconds in the interval).
- `lo=10>s0aw`: the census named a workloop (0x10) waiter, so the 0x0a user-lock
  holder was masked.
- `data=16384/1195`: 1195 free blocks of 16384, about 4.7 MiB of the 64 MiB Data
  seed, so Data was nearly full rather than empty.
- One `brk` trap, `mmaintenance/299 @ m:3ef8`. The 21H461 `mmaintenanced` binary
  (sha `bb35a6de…`) `mkdir`s `/private/var/mobile/Library/MemoryMaintenance` and
  traps when the call fails with errno other than EEXIST.

Hypothesis: the Data volume is too full for that `mkdir`. **Unproven.** The errno
is not on the panic line, and the kernel cannot see the userland call. S5z12
tests the headroom hypothesis by growing the Data seed, and it fixes the
diagnostic gap that hid the holder.

## Changes

1. **Kernel: `lo=` prefers a 0x0a user-lock waiter over a 0x10 workloop waiter.**
   A separate pass runs before the first-found fallback. Verified by the hint
   suite's preference and fallback cases.
2. **Kernel: `lw=` reports the owner's logical writes in MiB.** Helper
   `gta4l_owner_logical_mib()` reads the process's task ledger before the process
   reference is released. Saturates at 99999. A changed owner prints `g`.
3. **Kernel: `data=` adds the available-block count (`data_bavail`).**
4. **Kernel: `l0=` (first-sample census) is retired.** It equalled `l=` on every
   boot, so it carried no information.
5. **Kernel: `tramp=` is kept and saturated at 99**, so the display checker
   anchors do not move.
6. **Data seed: 64 -> 256 MiB** (`owner-data-256-s5z12.dbr`, the S5z5 seed grown
   on macOS with no writable mount). Same tree (215 entries), same volume UUID
   (`A3168F05-0F99-42FE-AA9F-F0276C1AFBB1`), same root (0:0 0755), same S5v launchd
   policy. The grow adds no entries and changes no entry.
7. Label `gta4l s5z12:`, in its own patch file (`gta4l-s5z12-label.patch`).

RAM: the RAM disk is sparse. DarwinBoot copies only the ~2 MiB packed DBR, and
`NativeRamBlock` allocates per written page. About 1.15 GiB is reclaimable on S5z11.

## Commits

| Commit | Content |
| --- | --- |
| `48c4f31` | Kernel patches: `gta4l-s5z12-diagnostics.patch`, `gta4l-s5z12-label.patch`, `patches/xnu/series` |
| `643d191` | Tests and preflash: hint, display, panic-bound and owner-writes tests; legacy display checker; `check-gta4l-preflash.py` `s5z12` rung |
| `b2c5fae` | Seed chain: grow, measure, generator, seed-growth test; payload builder `s5z12-grow-256` variant; skip-setup checker |

This record is committed after the preflash run. It changes no image byte, so the
preflash `git_head` is the code commit `b2c5fae`.

## Host verification

Each suite compiles the real code from the applied source and runs with `cc`
and `clang` where noted.

| Suite | Result |
| --- | --- |
| `check-gta4l-format.py` (12 patched kernel files, `-Werror=format`) | PASS |
| `test-gta4l-census-owner-lock.py` | PASS |
| `test-gta4l-owner-cpu.py` | PASS |
| `test-gta4l-census-owner.py`, `test-gta4l-census-walk.py` | PASS |
| `test-gta4l-census-hints.py` (new preference case; 976/1000 fixed prefix) | PASS, cc and clang |
| `test-gta4l-panic-bound.py` | PASS, fixed prefix 976/1000 |
| `test-gta4l-owner-writes.py` (new: six rejecting controls) | PASS, cc and clang |
| `test-gta4l-display-diagnostics.py`, `check-gta4l-legacy-display.py` (accepts `s5z12:`, rejects `s5z120:`) | PASS |
| `test-gta4l-panic-format.py` (ARM64 panic screen fits with 89 bytes spare) | PASS |
| `test-gta4l-s5z6-census-variant.py --require` (six rejecting controls) | PASS |
| `test-gta4l-seed-growth.py` (19 identity mutations refused; generator reproduces `seed.json` and `seed-build.json`) | PASS |
| `check-gta4l-skip-setup-seed.py` on the grown seed (220 entries, base byte-identical, 14/14 report checks) | PASS |
| `check-gta4l-skip-setup-seed.py` on the S5z5 seed (root-applied path unchanged) | PASS |
| `test-gta4l-skip-setup.py`, `test-gta4l-s5z5-seed-variant.py --require` | PASS |
| `test-gta4l-diagnostic-payload.py` (68 checks) | PASS |

The S5z12 `run_as_uid` relaxation applies only to the `s5z12-grow-256` variant,
and only when the report sets `readonly_verification`. The S5z5 path still
requires root.

## Qualification

Run by `out/gta4l/s5z12-host-qualification-20261125/` (gitignored drivers and logs).

| Item | Result |
| --- | --- |
| Preserved S5z11 kernel | `8cdda5c2…`, `preserved-s5z11/` |
| Bootstrap audit | `storage-abi-8cdda5c2fb7515` (the S5z11 kernel on disk) |
| Storage-ABI fixed point | bootstrap build -> audit -> build; rebuilt kernel equals its audited kernel; pass |
| Kernel | `493112cfed79abeb070d8298d056a6fa987ac89aa3f85625e24f4e58ea75b47e`, 51,937,280 bytes; label `gta4l s5z12:` present |
| Storage-ABI audit | `out/gta4l/storage-abi-493112cfed79ab`, 190 slots, 181 bindings, live native 4K; controls pass |
| Patch series | `series` SHA-256 `c199eac4…` (unchanged from the working tree at the fixed point) |
| Source manifest | 13 patched files, SHA-256 `2e40d0d9…` (`s5z12-source-manifest.json`) |
| Payload | `7be0bd9c…`, 83,886,080 bytes; kernel `1b0f4f5f…`; ramdisk = grown DBR `ce13aaf5…`; same unique chip ID, kernel arguments, trust cache and skip-setup additions as S5z11 |
| Embedded packed kernel | `1b0f4f5f…`; 2,254 bytes differ from the input kernel, all in the four hook words and the cave block; 0 outside |
| BOOT | `e48c5f6e…` (85,688,320 bytes, same size as S5z11); packaged against the pinned v5 baseline; **18/18** checks; only the ramdisk differs; first 4 KiB `7af594a6…` (the header ID covers the new payload) |
| Preflash | **40/40** gates pass at `git_head` `b2c5fae` (23 host gates and 17 binding checks; 28 recorded binding values); report `out/gta4l/ram-root-emmc-s5z12-owner-writes-evidence/preflash-report.json`, SHA-256 prefix `5cb99fdb` |

## Limits (stated, not hidden)

- **The 256 MiB headroom hypothesis is untested on hardware.** If the `mkdir`
  trap goes away, that supports it. If the trap still happens, the record shows
  it still happens, not why.
- **`lw=` and `lo=` observe; they do not explain.** `lw=` is task-wide logical
  writes in MiB. `lo=` names a relationship and does not print the foreign
  owner's PID or name.
- **The 999/1000-style budget is a fixture bound**, not proof for every formatter
  input. It holds while the field widths in `test-gta4l-panic-bound.py` hold.
- **The `readonly_verification` flag is written by the seed generator.** The byte
  checks (entries, hashes, launchd policy, root, UUID) do not depend on it.
- **The authoritative Mac seed is not grown.** The grown DBR was produced from a
  scratch copy of the approved S5z5 seed. The device write carries the DBR bytes
  inside the payload, so the flash does not need the Mac file grown. The Mac
  authoritative grow is a separate step before any later seed-chain rung.
- Host results and device results are reported separately. This record has host
  results only.

## Device write (2026-11-25)

Authorized by the owner's explicit go. One BOOT-only write to `/dev/block/mmcblk0p69`
in TWRP 3.7.1_12-0_YFMARCO (battery 100%, charging, userdata unmounted).

- Preflash re-run at `git_head` `1bf8563` (the S5z11 close-out commit, which moved
  HEAD after the first run at `b2c5fae`): 40/40 gates. The earlier report is kept as
  `preflash-report-b2c5fae.json`.
- Pre-write state matched the S5z11 post-write readback: full p69 `46f236e5…`,
  image region `52964a84…`, first 4 KiB `976410d3…`, after-image block `ad7facb2…`,
  last partition block `575bebc5…`, recovery, efs, sec_efs and the userdata manifest
  unchanged.
- Verified backups taken first: efs and sec_efs match their recorded hashes, and the
  pre-write p69 (`boot-before-s5z12.img`) matches `46f236e5…`. They are kept outside
  the repository, under `/tmp/opencode/gta4l-s5z12-backup-*`.
- Staged the image to the device and checked its hash (`e48c5f6e…`). Wrote exactly
  20,920 blocks (85,688,320 bytes) to p69 with `dd`, then synced.
- Post-write readback verified: image region `e48c5f6e…`, first 4 KiB `7af594a6…`,
  last image block `0c78f1b7…`, after-image block `ad7facb2…`, last partition block
  `575bebc5…`, full p69 `565f33b5…` (the expected value: the S5z12 image followed by the
  verified pre-write tail), and recovery, efs, sec_efs and the userdata manifest
  unchanged.
- Staging files removed from the device and the bridge. The device was **not rebooted**.
- Record: `out/gta4l/ram-root-emmc-s5z12-owner-writes-evidence/flash-record.json`
  (gitignored).

One owner boot is now pending. Do not reboot or reflash twice. Protected-partition
and tail checks are on the readback, not on a boot result. No boot has been observed
for S5z12.
