# S5z12 host candidate: owner logical writes, user-lock holder, Data headroom

Status: **consumed; read-only close-out passed.** Flashed once (BOOT-only, p69) on
2026-11-25 and booted once; the boot panicked from a kernel stack overflow. See
[S5z12 result](#s5z12-result) and [Device write](#device-write-2026-11-25).
S5z11 is consumed and is not rebooted or reflashed. **Booted twice**:
boot #1 hit the kernel stack overflow below; boot #2 bypassed it and reached
the full 933 s deadline summary. See [S5z12 second boot](#s5z12-second-boot-2026-11-25).
Do not boot or reflash S5z12 again. Superseded for new work by
`docs/s5z14-build.md`.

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

One owner boot has run; the result is below. Protected-partition and tail checks
were on the readback, not on a boot result. Do not reboot or reflash twice.

## S5z12 result

Owner photo of the panic screen. **Not the deadline summary**: the boot panicked
before 900 s, so there is no hardware reading for `lo=`, `lw=` or `data=`. The
256 MiB Data headroom hypothesis remains untested.

`Invalid kernel stack pointer (probable overflow)` at `pc 0xfffffff0074250c4`,
`lr 0xfffffff00730cf24`, `esr 0x96000047`, `far 0xfffffffb06887c88`,
`sp 0xfffffffb06887c80`, `fp 0xfffffffb06888350`, `pages=0x79bd2` (1,948 MiB),
`free=0x4c4` (1,220 pages, about 4.8 MiB).

### Symbolized stack (kernel `493112cf…`)

| Frame | Symbol | Own frame |
| --- | --- | --- |
| pc | `el1_sp0_synchronous_vector_long+0xc4` (store after `sub sp,#0x350`) | 848 B save frame |
| #03/#04 | `zalloc_item+0x154` (calls `zone_meta_find_and_clear_bit`, 64 B) | 144 B |
| #05 | `kalloc_type_impl_internal+0x5c` | 48 B |
| #06 | `vm_object_iopl_request+0x2d4` | 480 B |
| #07 | `vm_map_create_upl+0x1210` | 416 B |
| #08 | `IOGeneralMemoryDescriptor::wireVirtual+0xad8` | 416 B |
| #09 | `IOGeneralMemoryDescriptor::prepare+0xe8` | 64 B |
| #10 | `IOGeneralMemoryDescriptor::initWithOptions+0x834` | 288 B |
| #11 | `IOMemoryDescriptor::withAddress+0x78` | 48 B |
| #12 | `Gta4lEmmcBlock::verifiedWindowRead+0x348` | 416 B |
| #13 | `Gta4lEmmcBlock::doAsyncReadWrite+0x388` | 176 B |
| #14–16 | `com.apple.iokit.IOStorageFamily` +0x4de4/+0x7998/+0xde44 | 32/160/176 B |
| #17–18 | `spec_strategy` / `VNOP_STRATEGY` | 144/48 B |
| #19–23 | `com.apple.filesystems.apfs` +0x106f0 … +0x1046f0 | 160/192/208/192/128 B |

### Cause

Kernel stacks here are 16 KiB. `fp 0x…8350` is `zone_meta_find_and_clear_bit`'s
frame, so its stack pointer was `0x…8320`. Subtracting the 848-byte (`0x350`)
exception save frame gives `0x…7fd0`, and a second save frame gives the reported
`sp 0x…7c80` — only 800 B above the stack base, so the save landed in the guard
page. The first exception's kind (IRQ or sync) is not on the screen.

`Gta4lEmmcBlock::verifiedWindowRead()` (`package/Gta4lEmmcBlock.cpp:12165`) builds
and wires a fresh `IOMemoryDescriptor` over `verifiedSpan` for each read group,
although `verifiedSpan` is already a permanent wired `IOMallocAligned` buffer
held under `verifyLock`. The resulting `withAddress` → `prepare` →
`wireVirtual` → `vm_map_create_upl` → `vm_object_iopl_request` → `kalloc` →
`zalloc_item` chain is about 2 KiB of stack. A second per-read wiring in
`dmaReadLocked()` (lines 10778–10810, two descriptor `prepare`/`complete`
pairs on already-wired DMA buffers) is about 2.3 KiB deep and is the real peak.

The S5z12 `kern_exec.c` diagnostics are not on the stack. The printed 24 frames
sum to about 4 KiB; about 11.2 KiB of deeper APFS/VFS frames are not on the
screen, so the stack margin after the fix is not proven.

Conclusion: S5z12 is consumed. The next candidate removes both per-read wirings.
See the S5z13 plan in the agent plan directory. Never reboot or reflash S5z12.

## Read-only close-out (passed, 2026-11-25)

Device in TWRP 3.7.1 with userdata unmounted, battery 100%. Read-only `dd`
reads and `sha256sum` only. All measured values matched the S5z12 post-write
readback: full p69 `565f33b5…`, image region `e48c5f6e…`, first 4 KiB
`7af594a6…`, last image block `0c78f1b7…`, after-image block `ad7facb2…`, last
partition block `575bebc5…`, recovery / efs / sec_efs, userdata manifest and
both vroots.

Close-out verdict: PASS. S5z12 is closed out; never reboot or reflash it. The
device is in the pre-write state for S5z14 (p69 = S5z12 post-write `565f33b5…`).

### Second read-only close-out (passed, 2026-11-25)

Because S5z12 was booted a second time after the first close-out, the same
read-only check was run again before the S5z14 device gate. TWRP 3.7.1,
battery 100%, userdata unmounted. Full p69 `565f33b5…`, image region
`e48c5f6e…`, first 4 KiB `7af594a6…`, boundary blocks, recovery / efs /
sec_efs, userdata manifest and both vroots all matched. Verdict: PASS.

## S5z12 second boot (2026-11-25)

Owner photo of the `gta4l s5z12:` deadline line from a second boot of the same
image. This boot did **not** hit the stack overflow above.

```
gta4l s5z12: up=933 ready=297 pid1=launchd pb=1 ram=86/5327/0 emmc=220633
vrfy=1029919 np=162 bad=0 sr=1/3/0/0/54 union=1/14809021 ex=3/388 xh=261
ns=1/2/8/9/o=0/0/0/0/127 s2=none j=0/0/0/-1/none mem=1234/110710/0 ml=67
pg=127707/70074/181238 m0=603/944/102696/0 a=11111 m1=2/1/R/2:97:lsd
w=2/1/R/2:97:lsd,2/1/S l=8:0f4,0a2,101,n1 dsp=10/0/1/1/1/1/0 1200x2000 s0/1
p0/0 w0/0/0 f0 v0/60/0/0/0/1/0 c=5/0 n=5 C55:backboar:0:15/12 F57/2c7 L50/2c7
C90:MobileGe:0:2/1 F28/2f0 L28/2f0 +3 h=4:0/0,5:0/0,6:1/0,72:0/0,79:2/2,
12:1/1,15:1/1,22:1/1,27:1/1,28:1/1,29:1/1,33:1/1,8:2/0,88:1/0+4
aks=3/0/0/108/505/8 f31=167:profiled/8/e00002c7 w=11/0/3/0 u=104/494/8
pres=cd1/la1/cs1/loc0/ids0/kbd1 data=65536/24088/24088 owner-root: trust=1
apple=80 decision=1 accepted=1 ro=1 drv=online=1 win=2 errors=0 recov=0
offline=0 mount=1 abn4=IOMFB_FDR_Lo/82/256/0/0;prng_seedctl/21/3328/0/
lc=15/51 lw=2/2 lo=0a>n tramp=0 brk=SB:none;LA:none;X:none @kern_exec.c:9283
```

Footer: `pages=0x79bcf`, `free=0x4d2` (about 4.8 MiB).

| Field | S5z11 (64 MiB) | This boot (256 MiB) | Reading |
| --- | --- | --- | --- |
| `data=` | `16384/1195` | `65536/24088/24088` | 161.9 MiB written to Data, 94.1 MiB free (`bfree == bavail`) |
| `brk=` | 1 `mmaintenance` trap | `SB:none;LA:none;X:none` | Zero traps system-wide; `s2=none` (no signal exits) |
| `ml` / `j` | 71% / 0 jetsam | 67% / 0 jetsam | 256 MiB sparse Data seed is RAM-safe |
| `m1` / `w` | `2/1/R/2:100:lsd` | `2/1/R/2:97:lsd` | SpringBoard still waits on lsd's state-2 reply for 363 s |
| `l` | `8:0f4,0a2,101,n1` | same | Same 8-thread shape; one non-waiting `n1` thread |
| `lc` | `16/58` (+42 s / 330 s) | `15/51` (+36 s / 363 s) | lsd burns ~10% of one core continuously |
| `lw` | — | `2/2` (0 MiB delta) | lsd is **not** the 161.9 MiB Data writer |
| `lo` | `10>s0aw` | `0a>n` | First 0x0a waiter has no turnstile inheritor |
| `emmc` / `vrfy` | — | `220633` / `1029919` | ~4.1 GiB verified reads, zero errors |

Conclusion: the 256 MiB Data seed eliminated the `mmaintenanced` trap and the
space exhaustion, but SpringBoard is still blocked on lsd and lsd is not
writing Data. The `lo=0a>n` wait is `UL_COMPARE_AND_WAIT*` in
`bsd/kern/sys_ulock.c:534-553`: `set_owner == false`, so the turnstile has no
inheritor (`TURNSTILE_INHERITOR_NULL`); this is a non-owner-tracked wait such as
a `dispatch_once` or rwlock gate, not an `os_unfair_lock`. Only the first of
lsd's two 0x0a waiters (`0a2`) was inspected.

S5z12 is consumed after two boots. Never reboot or reflash it. The next
candidate is S5z14, which adds a probe of lsd's non-waiting thread while
keeping this Data seed and the S5z13 driver stack-overflow fix.
