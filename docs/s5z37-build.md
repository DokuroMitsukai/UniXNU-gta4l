# S5z37: one sequential run in the verified read; print the bus width

Status: **CONSUMED.** Flashed once (BOOT-only, p69) and booted once by the
owner; do not boot or reflash it. S5z37 was the last speed rung before touch,
and the run cache made the verified read slower, not faster. S5z36 proved the
clocks hold and that the verified window read moves about 5.6 GB in 207 s
(≈27 MB/s) through 425,648 requests, one CMD18 per ~13 KiB. S5z37 kept one
nine-span run in the adapter and served sequential requests from RAM, and
added the eMMC width state to the diagnostic line. Everything else was
unchanged.

## Why this rung

S5z36's numbers rule out every other explanation:

- **Two of eight cores idle** — no: `mhz2` is 1804 ×4 and 2015–2016 ×4.
- **Thermal capping** — no: 37.6 °C.
- **The card at 4-bit** — no: 5.6 GB in 206.7 s is 27.1 MB/s, faster than the
  4-bit SDR 50 MHz ceiling (25 MB/s). The bus is at 8-bit-class width.
- **Hashing** — no: `vr` hash 11 s + copy 4 s.

What is left is **per-request cost**. The window path reads at most nine
4 KiB spans per call (`GTA4L_EMMC_BLOCK_VERIFY_MAX_SPANS`), and the caller
averages 3.2 spans, so the controller issues 425,648 CMD18 sequences for
5.6 GB. At the measured 0.49 ms per call, about 100 s is command and DMA
setup, not wire time.

## Changes

1. **`package/Gta4lEmmcBlock.cpp`:** a four-slot direct-mapped run cache and
   a 16-entry run-history ring per window:
   - a run is the nine-span verify buffer (36 KiB);
   - a request inside a cached run is served from RAM with no I/O;
   - a miss reads only the request itself, **except** when that run has been
     seen before (hot), where the whole run is read so the requests that
     follow it hit;
   - random access never repeats a run, so it never pays for readahead, and
     four slots cover the concurrent readers that queue on `verifyLock`;
   - a run is clamped to the image end and to the core's `MAX_BLOCKS`;
   - every copied span is still verified against its digest before the copy,
     so a cache hit can only fail closed.
2. **Width report:** `speedSummary()` exports the block's speed state under
   `reportLock`, and the `gta4l s5z36:` line gains
   `bw=<tried>/<width>/<fallback>/<verified>/<host-before>/<host-after>`.
   This is the first boot that says whether the 8-bit attempt holds or fell
   back to 4-bit.
3. **No policy change:** deadline 480 s, sample 450 s, cpufreq, SPI-IPI,
   seed, trust cache, display path and every other field stay as in S5z36.

## How S5z37 decides

- **`vr=` io falls (207 s → ~60–120 s):** the per-request cost was the
  lever; the first frame should follow it down.
- **`vr=` io flat:** the caller's pattern defeats the hot-run detection; the
  number to check is `vr=` calls vs spans (a hit costs no io tick at all).
- **`bw=…/8/0/1/…20`:** the 8-bit switch holds, as the throughput already
  suggested.
- **`bw=…/4/1/1/…02`:** the switch falls back; the `wfall` and `verified`
  fields then point at the next rung's work, not this one's.
- **A failed boot:** the run cache cannot corrupt data silently, because the
  digest check still runs on every copied span; a wrong offset would stop
  the read with a verification error instead.

## Host verification

| Check | Result |
| --- | --- |
| S5z37 gate | PASS: 23 needles + 5 structural controls (`test-gta4l-s5z37.py`) |
| Verified-read harness | PASS: 32 scenarios, including a new interleaved two-stream run-cache scenario |
| Block host test | PASS: 47 scenarios, 35 mutation controls; the verify suite passes 32 scenarios |
| Kernel | `a8319bb3…`, 52,015,104 bytes; audit `out/gta4l/storage-abi-a8319bb3b3ca96`; fixed point PASS; `bw=` string present |
| Payload | `2d4c3940…`, 83,886,080 bytes; `gta4l-deadline=480`, `gta4l-sample=450`, seed `9f652bad…` |
| BOOT | `d909cb53…`, 85,688,320 bytes; first 4 KiB `f7d82a80…` |
| Preflight | 45/45 at rung `s5z37-owner-read` (HEAD `bcfa660`), including `s5z37-readahead` |
| Device | see the write record below |

## Device write (2026-11-29)

Battery 100 % (full). TWRP 3.7.1, userdata unmounted.

- The read-only S5z36 close-out passed before the write: full p69
  `8750aab2…`, image `9e17bcfa…`, first 4 KiB `8a206c2d…`, boundaries,
  RECOVERY `14e11370…`, EFS `51fa824c…`, sec_efs `3a265d58…`, userdata
  manifest `3ddf4d4f…`, OS.vroot `5f14cb46…`, SystemOS.vroot `e3cbe583…`.
- Preflight passed 45/45; its BOOT `d909cb53…`, first 4 KiB `f7d82a80…`,
  payload `2d4c3940…` and kernel `a8319bb3…` matched the local files.
- 20,920 blocks (85,688,320 bytes) written to p69 and synced; readback
  matched image `d909cb53…`, first 4 KiB `f7d82a80…`, last image block
  `0c78f1b7…`, full p69 `f209253c…` (the predicted image plus the read-only
  tail), and every protected region stayed unchanged.
- Staging removed. **The owner starts the single boot; the agent does not
  reboot the tablet.**

## Boot result (2026-11-29, 480 s deadline, owner photo)

S5z37 is consumed. The run cache is a regression:

```
gta4l s5z26: ... st=159/371/372 ...
gta4l s5z36: ... vr=426236/1596131/249711/11002/4415
  bw=8/8/0/1/0/20 ... t=376/373/379
```

| Field | S5z36 | S5z37 | Meaning |
| --- | --- | --- | --- |
| `st=` last | 349 s | **372 s** | First retired frame +23 s (+6.6 %). |
| `vr=` calls | 425,648 | 426,236 | The caller pattern did not change. |
| `vr=` lock | 1040 s | **1596 s** | More waiters queue behind each run. |
| `vr=` io | 207 s | **250 s** | +43 s of transport for the same request count. |
| `vr=` hash / copy | 11 / 4 s | 11 / 4 s | Hashing and copying are unchanged. |
| `bw=` | n/a | **8/8/0/1/0/20** | Width attempt 8, verified 8-bit, no fallback. |
| `t=` | 37.6 °C | 37.6 / 37.3 / 37.9 °C | Cool; no thermal capping. |
| `errors` | 0 | 0 | No verification or storage errors. |

- The run cache cannot pay for itself on this access pattern. A "hot" run is
  re-read in full (36 KiB) even when the following requests only need a few
  spans, so the cache adds transport work instead of removing it. Four slots
  shared by up to eight readers also evict each other.
- `bw=8/8/0/1/0/20` answers the width question independently: the 8-bit
  switch holds and never falls back, so the 4-bit/8-bit ambiguity of S5z36 is
  closed.
- The cause above is a hypothesis from the counters, not a proven mechanism;
  no further boot is spent on it.

**Decision:** the speed budget is spent. S5z35/S5z36 at ~349 s remains the
best result; the verified-read path goes back to the S5z36 behaviour behind
the `gta4l-emmc-runcache=` toggle (default off) added in the touch kernel.
Touch is the next rung (`gta4l-touch-hx83102e-plan.md`).
