# S5z35: raise both clusters, lower the deadline to 600 s

Status: **consumed (one BOOT-only write, one owner boot).** S5z35 is spent:
the first retired frame fell from 453 s to 348 s. Do not boot or reflash it.
S5z35 wrote the highest non-turbo performance state of both SM6115 clusters
through `qcom,cpufreq-hw` before userland starts, printed the chosen index,
the hardware vote and the current core clock, and lowered the diagnostic
deadline from 900 to 600 s. S5z34 is
consumed: the repaired instructions proved the timer (`tv=1/0ms`), proved
native SGIs (`ib=536/1`) and showed the A73 cluster at its lowest step
(`mhz=…/300/300/300/300`). See `docs/s5z34-build.md`. Do not reboot or
reflash S5z28–S5z34.

## Why this rung

S5z34's per-core clock line is the first direct measurement of what the boot
environment leaves the CPUs at:

- four A53 cores at **1305 MHz** (Linux maximum 1804.8 MHz),
- four A73 cores at **300 MHz** (Linux maximum 2016 MHz, and 300 is the
  lowest table row).

The A73 cluster is therefore the slowest part of the machine, which explains
why four extra cores changed nothing and why the first frame stayed at
429–453 s. The kernel never requests a performance state; Linux does it
through `qcom,cpufreq-hw`.

The SM6115 ADT describes that block as two 4 KiB domains:

- `0x0f521000` (`freq-domain0`, A53),
- `0x0f523000` (`freq-domain1`, A73).

The register layout is the one Linux `drivers/cpufreq/qcom-cpufreq-hw.c`
uses for `qcom,cpufreq-hw` (`qcom_soc_data`):

| Item | Offset / rule |
| --- | --- |
| Enable | `0x0`, bit 0 must be set or the domain is skipped |
| Frequency table | `0x110`, up to 12 rows, 32 bytes each |
| Row decode | source bits 31:30 (1 = XO), multiplier bits 7:0, core count bits 18:16 (1 = turbo) |
| Performance state | `0x920` (write the row index) |
| Per-core lanes | add `4 * lane` at `0x920` when `0xbc` bit 0 is set |
| Current vote | `0x704`, low 10 bits × 19.2 MHz |

## Changes

1. **`patches/xnu/gta4l-s5z35-cpufreq.patch`:**
   - `gta4l_cpufreq_init()` maps both domains with `ml_io_map`, checks the
     enable bit, selects the highest XO row that is not a single-core turbo
     entry, writes the performance state (and the per-core lanes when the
     block reports per-core DCVS), and records the current vote in MHz.
   - A failure is reported as a negative index (`-2` map, `-3` disabled,
     `-4` no usable row) and no write happens.
   - It runs once from `load_init_program`, before launchd and before the
     3.29 GB shared-cache mapping, so the kernel phase can use the higher
     clocks too.
   - The `gta4l s5z34:` line gains `cf=<index>/<vote MHz>,<index>/<vote MHz>
     now=<current core MHz>` and now starts on its own row.
2. **`board.toml`:** `gta4l-cpufreq=1`. The deadline itself is a payload
   argument; the S5z35 builder passes `gta4l-deadline=600`.
3. **Gates:** new `scripts/test-gta4l-s5z35.py` pins both bases, the
   `qcom_soc_data` offsets, the XO/non-turbo choice, the guard-before-write
   order, the single call site, the `cf=`/`now=` fields and the line
   separator; preflight rung `s5z35-owner-read` adds the `s5z35-cpufreq`
   gate.

Unchanged: the eMMC core and block driver, the 1 GiB seed `9f652bad…`, the
trust cache, the display path, the 60 s display wait, the console-base mask,
the five text fixups, `gta4l-sample=570`, 16 KiB stacks, GopFramebuffer
`f035c47`, the slot-345 guard, the `gta4l s5z26:` line and every other
field.

## Why the deadline drops to 600 s

The first retired frame landed at 429, 450 and 453 s across the SMP rungs,
and `ready` at 167–173 s. A 600 s deadline keeps about 150 s of margin after
the Lock Screen and still fires the `gta4l-sample=570` sample. The cost is
that the late timeline entries (`tl=690/773/855`) print as `-`; S5z35 does
not use them. Once touch works the deadline panic has to become opt-in
altogether, because it kills a usable system.

## Host verification

| Check | Result |
| --- | --- |
| S5z35 gate | PASS: 16 needles + 3 structural controls (`test-gta4l-s5z35.py`) |
| S5z34 gate | PASS: re-pinned to the current line (newline + trailing comma) |
| Kernel | `c9002891…`, 51,998,720 bytes; audit `out/gta4l/storage-abi-c900289102a31e`; `gta4l-cpufreq` and `cf=`/`now=` strings present; two `ml_io_map` calls in `load_init_program` |
| Fixed point | PASS; the S5z34 audit `storage-abi-62faa67d025614` built `c9002891…`; the rebuild under the new audit reproduced it |
| Payload | `42b253d6…`, 83,886,080 bytes; line carries `gta4l-deadline=600` and `gta4l-cpufreq=1`; seed `9f652bad…` |
| BOOT | `a0857ac4…`, 85,688,320 bytes; first 4 KiB `0085388d…` |
| Preflight | 43/43 at rung `s5z35-owner-read` (HEAD `1683ba4`), including `s5z34-instructions`, `s5z35-cpufreq`, `s5z35-kernel-label`, `s5z35-armcpu-timer`, `s5z35-smp-wiring` and `s5z35-seed` |

## Device write (2026-11-28)

Battery 100% (full). TWRP 3.7.1, userdata unmounted.

- The read-only S5z34 close-out passed before the write: full p69
  `5f4b2e75…`, image `dbf5b5b0…`, first 4 KiB `1a7083be…`, after-image
  `ad7facb2…`, last partition block `575bebc5…`, RECOVERY `14e11370…`, EFS
  `51fa824c…`, sec_efs `3a265d58…`, userdata manifest `3ddf4d4f…`, OS.vroot
  `5f14cb46…` and SystemOS.vroot `e3cbe583…`.
- Preflight passed 43/43 at HEAD `1683ba4`; the report's BOOT hash
  `a0857ac4…`, payload `42b253d6…` and kernel `c9002891…` matched the local
  files.
- Bridge and device staging hashed `a0857ac4…`; 20,920 blocks (85,688,320
  bytes) written to p69 and synced.
- Readback: image `a0857ac4…`, first 4 KiB `0085388d…`, last image block
  `0c78f1b7…`, after-image block `ad7facb2…`, last partition block
  `575bebc5…`, full p69 `66372833…` (the predicted image plus the read-only
  device tail), protected partitions, userdata manifest and both vroots
  unchanged.
- Staging removed. **The owner starts the single boot; the agent does not
  reboot the tablet.**

## Boot result (2026-11-28, 600 s deadline, owner photo)

S5z35 is consumed. Both clusters accepted the write and the boot got
substantially faster:

```
gta4l s5z26: up=632 ready=153 ...
  emmc=427960 vrfy=1362216 np=256 bad=0 errors=0 ...
  abn4=Kaleidoscope/337/11/2/b;mount_hfs/309/256/2/1
  st=159/347/348
gta4l s5z34: ... cf=7/2995,8/2995 now=1764
  tl=609/617/624
```

| Field | S5z34 | S5z35 | Meaning |
| --- | --- | --- | --- |
| `ready` | 173 s | **153 s** | Userland start 20 s earlier (−12 %). |
| `st` | 180/452/453 | **159/347/348** | First retired frame **348 s, −105 s (−23 %)**. |
| `cf=` | — | **`7/2995,8/2995`** | Both domains took the write; 7 and 8 are the top non-turbo rows (A53 table 8 rows, A73 table 9 rows). |
| `now=` | — | **1764** | The boot CPU (A53) is near its 1804.8 MHz maximum. |
| `emmc=`/`vrfy=` | 431797/1374178 | 427960/1362216 | Storage and verification clean, `errors=0`. |

- **`2995` is a wrong decode.** Both domains report the same impossible
  value, so the `0x704` low-10-bit × 19.2 MHz rule does not hold on this
  block. S5z36 prints the raw words instead.
- **The A73 post-write clock is unmeasured.** `mhz=1305…/300…` is sampled in
  `initCPU`, before `gta4l_cpufreq_init()` runs, so the A73 row is stale.
  `now=` only covers the boot CPU.
- **`ready` fell 12 % for a 35 % clock rise**, so the kernel phase is mostly
  eMMC transfer plus verified-read hashing, not CPU. SpringBoard start to
  first frame fell about 30 %.
- **The Lock Screen shows the gesture bar with no "Press Home" text**, so the
  S5z34 `/buttons` node (`home-button-type = 2`) makes SpringBoard treat the
  tablet as a device without a Home button. Swipe-up unlock waits on touch.
- `abn4` still lists the Kaleidoscope SIGSEGV and adds `mount_hfs/309/256`;
  neither stopped the Lock Screen.

## How S5z35 decides

- **`cf=<index>/1804,<index>/2016 now≈1805`:** both clusters took the
  maximum row; the boot-time effect is then the next measurement.
- **`cf=` negative:** read the code: `-2` map, `-3` disabled block, `-4` no
  usable row. Negative values mean no write happened.
- **`cf=` positive but `now=` still low:** the hardware is capping the
  request (thermal limiter or a stale vote); the next rung reads the
  thermal-sensor window.
- **The first frame drops well below 452 s:** the clock was the lever; the
  next speed rung is the eMMC/verification path.
- **A hang before the deadline:** the payload can drop `gta4l-cpufreq=1`
  without a kernel rebuild.

## Device gate

Read-only S5z34 close-out first: full p69 `5f4b2e75…`, image `dbf5b5b0…`,
first 4 KiB `1a7083be…`, after-image `ad7facb2…`, last partition block
`575bebc5…`, RECOVERY `14e11370…`, EFS `51fa824c…`, sec_efs `3a265d58…`,
userdata manifest `3ddf4d4f…`, OS.vroot `5f14cb46…`, SystemOS.vroot
`e3cbe583…`. One BOOT-only write, then the owner starts the single boot;
the agent never reboots the tablet.
