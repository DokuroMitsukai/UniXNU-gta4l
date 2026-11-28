# S5z36: measure the post-write clocks, the read phase and the thermal state

Status: **consumed (one BOOT-only write, one owner boot).** S5z36 is spent:
it proved the clocks hold and the 4-bit eMMC bus is the wall. Do not boot or
reflash it. S5z36 changed no policy; it made the single S5z35 boot explain
itself. Every core re-sampled its clock after the frequency write, the raw
`qcom,cpufreq-hw` words replaced the guessed vote decode, the verified-read
path split its time into lock wait, transport, hashing and copy, the
code-signing hasher reported its own times, and three TSENS sensors gave the
die temperature. The diagnostic deadline was 480 s and the early sample 450 s.
S5z35 is consumed; do not boot or reflash it. See `docs/s5z35-build.md`.

## Why this rung

S5z35 proved the clock lever (first frame 453 → 348 s) but left three
questions open, and the owner allows two more speed boots before touch:

1. **The A73 cluster's post-write clock is unmeasured.** `mhz=1305…/300…` is
   sampled in `initCPU`, before `gta4l_cpufreq_init()` runs. `now=1764` only
   covers the boot CPU (an A53).
2. **`cf=7/2995,8/2995` is a wrong decode.** Both domains report the same
   impossible 2995 MHz, so the low ten bits of `0x704` are not a 19.2 MHz
   multiplier here. The s5z36 line prints the control word, the chosen LUT
   row, the perf-state readback and the current vote as raw hex.
3. **`ready` fell only 12 % for a 35 % clock rise**, so the kernel phase is
   eMMC transfer plus verified-read hashing, not CPU. The new counters say
   which part dominates before S5z37 picks a lever.

## Changes

1. **ArmCpu (component, local):** `armcpu_clock_rearm`, a per-core mask and
   `armcpu_core_mhz2[8]`. `measureCoreClockInto()` takes the destination, so
   the initCPU baseline in `armcpu_core_mhz` stays intact. The timer branch of
   the interrupt handler takes one ~1 ms PMU sample per core the first time it
   runs after the rearm, gated by `armcpu-clock-probe=1`.
2. **`patches/xnu/gta4l-s5z36-timing.patch`:**
   - `gta4l_cpufreq_init()` records `ctl` (`0x0`), the chosen LUT row, the
     perf-state readback (`0x920`) and the raw vote (`0x704`) per domain, and
     sets the rearm as its last act, after both writes.
   - `gta4l_tsens_decic()` reads the TSENS v2 monitor TM block at
     `0x04411000`; `Sn_STATUS` at `0xA0 + 4*n` carries a 12-bit deci-Celsius
     value and the VALID bit (21). The line prints the A53 cluster (sensor
     12), the A73 pair (10) and the display (14); an invalid sensor prints
     `-1`.
   - New line after the S5z34 line:
     `gta4l s5z36: mhz2=<8 clocks> cfw=<4 words> per domain vr=<calls>/<lock>/<io>/<hash>/<copy> ms cs=<read>/<hash> ms t=<s12>/<s10>/<s14>`.
     The S5z34 line now advances the offset so both lines survive.
   - The timer buffer grows from 640 to 1024 bytes.
3. **`package/Gta4lEmmcBlock.cpp`:** four CNTVCT tick counters around the
   verify lock, the transport read, `vr_verify_block()` and the copy into the
   caller's buffer, plus a call counter, exported through
   `native_gta4l_emmc_verify_times()`. Host builds return 0 ticks.
4. **Payload:** `gta4l-deadline=480`, `gta4l-sample=450`. Every other
   argument, the seed `9f652bad…`, the trust cache and the display path are
   unchanged.

## Device write (2026-11-28)

Battery 100% (full). TWRP 3.7.1, userdata unmounted.

- The read-only S5z35 close-out passed before the write: full p69
  `66372833…`, image `a0857ac4…`, first 4 KiB `0085388d…`, after-image
  block `ad7facb2…`, last partition block `575bebc5…`, RECOVERY `14e11370…`,
  EFS `51fa824c…`, sec_efs `3a265d58…`, userdata manifest `3ddf4d4f…`,
  OS.vroot `5f14cb46…` and SystemOS.vroot `e3cbe583…`.
- Preflight passed 44/44; its BOOT `9e17bcfa…`, payload `803c4978…`, kernel
  `8875308c…` and first 4 KiB `8a206c2d…` matched the local files.
- Bridge and device staging hashed `9e17bcfa…`; 20,920 blocks (85,688,320
  bytes) written to p69 and synced.
- Readback: image `9e17bcfa…`, first 4 KiB `8a206c2d…`, last image block
  `0c78f1b7…`, after-image block `ad7facb2…`, last partition block
  `575bebc5…`, full p69 `8750aab2…` (the predicted image plus the read-only
  device tail), protected partitions, userdata manifest and both vroots
  unchanged.
- Staging removed. **The owner starts the single boot; the agent does not
  reboot the tablet.**

## Boot result (2026-11-28, 480 s deadline, owner photo)

S5z36 is consumed. The measurement is complete and the answer is the bus:

```
gta4l s5z26: up=512 ready=153 ...
  emmc=429236 vrfy=1366134 np=256 bad=0 errors=0
  abn4=Kaleidoscope/335/11/2/b;mount_hfs/314/256/0/0
  st=158/348/349 ... tl=489/497/504
gta4l s5z34: ... mhz=1305/1305/1305/1305/300/299/300/300
  cf=7/2995,8/2995 now=1766
gta4l s5z36: mhz2=1804/1804/1804/1804/2015/2015/2015/2016
  cfw=0/<cut>/4007075e/00000007/0474009c,1/<cut>/40070869/00000008/047…(cut)
  vr=425648/1040119/206682/11051/4379 cs=108576/11594 t=376/…(cut)
```

| Field | Value | Meaning |
| --- | --- | --- |
| `st=` | 158/348/**349** | First frame unchanged from S5z35, as expected for a measurement rung. |
| `mhz2=` | **1804 ×4 / 2015–2016 ×4** | Every core runs the row it was given; the A73 cluster really is at 2016 MHz. The clock is no longer a lever. |
| `cfw=` LUT rows | `4007075e`, `40070869` | Multipliers 0x5e = 94 → 1804.8 MHz and 0x69 = 105 → 2016 MHz: the rows the code selected. |
| `cfw=` vote | `0474009c` | The low ten bits (0x9c) still decode to the bogus 2995; the register stays undecoded, which no longer matters because `mhz2` measures the real clock. |
| `vr=` | 425,648 calls / lock **1040 s** / io **207 s** / hash 11 s / copy 4 s | Verification and copying cost 15 s in total. The transfer costs 207 s. |
| `cs=` | read 108.6 s / hash 11.6 s | The code-signing hasher is also read-bound. |
| `t=` | 37.6 °C | Cool; no thermal capping. |

- **The bus is saturated.** About 1.37 M verified 4 KiB spans (≈5.6 GB) in
  207 s is ≈27 MB/s, at the 4-bit SDR 50 MHz ceiling (≈25 MB/s raw; the small
  excess is measurement slack). Bigger requests and less locking cannot beat
  it.
- **The 1040 s lock total is a symptom, not a lever.** It sums the waiters
  (about two threads always queued) behind serialized I/O. Releasing
  `verifyLock` would overlap only the 15 s of hash and copy.
- A few right-edge values are cut off by the photo (domain 0 control word,
  domain 1 vote, sensors 10 and 14). They do not change the conclusion.
- Storage and trust stay clean: `errors=0 recov=0 offline=0`, `enospc=0`,
  and `abn4` is still the Kaleidoscope SIGSEGV and `mount_hfs`.

**Decision:** S5z37 is the last speed boot and tries the 8-bit bus with an
automatic fallback to 4-bit; touch follows regardless of the outcome.

## How S5z36 decides

- **`mhz2≈1804/…/2016`:** both clusters really run their top rows and the
  remaining time is I/O; S5z37 goes to the verified-read path.
- **`mhz2` still low on the A73s:** the write is accepted but not applied
  (power/clock controller), and S5z37 fixes the cluster-1 path.
- **`vr=` hash time dominates:** the per-span SHA-384 check is the lever.
- **`vr=` lock wait dominates:** cores queue on the single `verifyLock`;
  S5z37 releases it across reads/hashes.
- **`vr=` io time dominates:** the transport is the lever (bigger requests,
  not HS200).
- **`cs=` large:** code-signature hashing of the shared cache is a separate
  path S5z37 can treat on its own.
- **`t=` near 1000 (100 °C) or an invalid sensor:** the top rows may be
  thermally capped; S5z37 then drops a row instead of chasing the clock.

## Host verification

| Check | Result |
| --- | --- |
| S5z36 gate | PASS: 36 needles + 3 structural controls (`test-gta4l-s5z36.py`) |
| S5z35 / S5z34 gates | PASS; the S5z34 clock-call needle now includes the `gClockProbe` flag |
| Block host test | PASS: 47 scenarios, 35 mutation controls (`test-gta4l-emmc-block.py`) |
| Kernel | `8875308c…`, 51,998,720 bytes; audit `out/gta4l/storage-abi-8875308c60f935`; fixed point PASS against the block-final sources; `gta4l s5z36:` string present |
| Payload | `803c4978…`, 83,886,080 bytes; line carries `gta4l-deadline=480` and `gta4l-sample=450`; seed `9f652bad…`, trust `7416ca4f…` |
| BOOT | `9e17bcfa…`, 85,688,320 bytes; first 4 KiB `8a206c2d…` |
| Preflight | 44/44 at rung `s5z36-owner-read` (HEAD `f87ab7b`), including `s5z34-instructions`, `s5z35-cpufreq`, `s5z36-timing`, `s5z36-kernel-label`, `s5z36-armcpu-timer`, `s5z36-smp-wiring` and `s5z36-seed` |

An earlier build (`cb8f380e…`) carried the first shape of the block
instrumentation; the hash/copy timers were reshaped to keep the existing
source-mutation controls intact and the final kernel is `8875308c…`.

## Device gate

Read-only S5z35 close-out first (full p69 `66372833…`, image `a0857ac4…`,
first 4 KiB `0085388d…`, boundaries, RECOVERY/EFS/sec_efs, manifest and both
vroots). One BOOT-only write, then the owner starts the single boot; the agent
never reboots the tablet.
