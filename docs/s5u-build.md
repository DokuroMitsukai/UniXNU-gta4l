# S5u build record

Date: 2026-11-19. Scope: diagnostic-only follow-up to S5t. This rung changes
what the panic summary observes; it does not change display, storage, trust,
root-union, AKS selector behavior, the Data seed or any daemon policy.

## Why S5u

S5t reached the expected 480 s deadline with SpringBoard alive, but no frame
reached the display backend's validator. Its summary could not distinguish a
scene that never produced a swap from an earlier user-client refusal: it
printed only the busiest client, two selectors, and a `wait=` field whose six
flags were always true (a 0/1 process lookup compared with `>= 0`).

S5u fixes the presence field and adds bounded observations at the same seam:

- every retained display client's pid/name/type, calls/fails/in-flight calls,
  first and last returned failure;
- a selector histogram with calls/errors/in-flight and an explicit omitted
  count;
- selector 12 requested ordinal, selector 79 key/index/scalar/output metadata,
  and the +5836/+5840 display state words;
- notification-port registration count and last type/status;
- AKS failed selectors and bounded per-process opens/calls/errors.

It does not answer any selector with fabricated success. Selectors 57, 79 and
12 (GetColorRemapMode, GetBlock and RequestPowerChange) keep their original
unsupported paths, and AKS selector 10 remains key wrapping and is refused.

## Changes

- `patches/xnu/gta4l-legacy-display-panic.patch`: label `gta4l s5u:`; `dsp`
  608 bytes, `pres` 96 bytes, AKS reserve 176; corrected presence comparisons;
  the suffix keeps storage/trust health, SpringBoard/backboardd, RAM Data,
  free/wired pages, abnormal exits, ObjC/signal names and the trampoline
  counter. Historical `tick=`, verify bytes, eMMC block count, detailed
  namespace counts, `top3`, `odesc` and `sodesc` are dropped to make room.
- `package/Gta4lLegacyDisplayProbe.cpp`: per-selector entry/return counters
  (in-flight is derived), first/last failure, registration overflow, selector
  12/79 argument metadata, state words, PM counters, bounded client/histogram
  printing. Raw object and GOP pointers remain absent.
- `package/Gta4lKeyStoreProbe.cpp`: bounded current-process table, failed
  selector list (`err=`), top failing process (`p=`) and the existing
  preferred state selectors. No scalar inputs, structures, keys or secrets are
  captured.
- `scripts/test-gta4l-display-diagnostics.py`: static checks and negative
  controls for the old `>= 0` bug, a missing AKS failure list, a raw-pointer
  print and selector-10 success.
- `scripts/test-gta4l-panic-bound.py`: S5u label, buffers, field order and
  presence checks.

## Kernel

| Field | Value |
| --- | --- |
| SHA-256 | `1d834cf53a97922dcd732be68e44708fdb5e613b39869c6d3403736ead98aa91` |
| Bytes | 51,916,800 |
| Source | 21H461 `d8b80295118e` + the tracked board patch series |
| Display/key-store post-link check | PASS (`out/gta4l/s5u-display-check.json`) |
| Original display family | `2e044ee6...`, unchanged |
| Key-store archive | `fd277ac83f291ff6e62ae651d5df1a9dfb9ca5519922970be3971fffad64ed86` |
| Key-store report | `349f46f600bba639f436a7bc9c78701c1577149c91188dd6c2f021f89a5e93a3` |
| Storage-ABI audit | `out/gta4l/storage-abi-1d834cf53a97`, 190 slots / 181 bindings / native 4K |
| Storage-ABI test | PASS |

The two-stage bootstrap used the S5t final-kernel audit
`out/gta4l/storage-abi-8635881c7831` for the block archive gate. The final
kernel was audited after the last relink and no kernel build followed that
audit. The AppleKeyStoreState archive build passed its actual ARM64/iOS 17
object audit with `-Werror`.

## Host suites

| Suite | Result |
| --- | --- |
| `test-gta4l-panic-bound.py` | PASS; `dsp`/`pres`/`aks` before `brk` |
| `test-gta4l-display-diagnostics.py` | PASS; negative controls rejected |
| `test-gta4l-panic-format.py` | PASS; 89 bytes spare |
| `test-gta4l-boot-image.py` | PASS |
| `test-gta4l-diagnostic-package.py` | PASS |
| `test-gta4l-diagnostic-payload.py` | PASS |
| `test-gta4l-storage-abi.py` | PASS |
| `AppleKeyStoreState/test_closed_boundary.py` | PASS (host `-Wno-misleading-indentation` shim only) |
| `test-gta4l-emmc.py` | PASS, 221 scenarios / 137 mutation controls |
| `test-gta4l-emmc-probe.py` | PASS, 196 scenarios / 100 mutation controls |
| `test-gta4l-emmc-block.py` | PASS, 528 adapter / 29 verified-read / 47 core + 35 mutation controls |

## Safety boundary

No forced-success selector, power-state write, PM completion, vsync force,
job disable, `-no_corpses`, seed change or catalog pin change is part of
S5u. Selectors 57/79/12 keep their original unsupported paths, and AKS
selector 10 remains key wrapping and is refused. The diagnostic summary is
read-only and bounded; it prints no keys, scalar inputs, structures or raw
object/GOP pointers.

## Device step

The read-only TWRP preflight matched the S5t post state exactly: p69
`1e63f2ec…`, first 4 KiB `b3d3b17f…`, last image block `0c78f1b7…`,
after-image `ad7facb2…`, last partition block `575bebc5…`, RECOVERY/EFS/
sec_efs `14e11370/51fa824c/3a265d58`, userdata manifest `3ddf4d4f…`,
OS.vroot `5f14cb46…`, SystemOS.vroot `e3cbe583…`, battery 100% and
userdata unmounted.

The owner approved the BOOT-only write. Exactly 20,920 x 4,096 bytes were
written to `/dev/block/mmcblk0p69`, synced and read back:

| Region | Value |
| --- | --- |
| Complete image region | `217e947787b7ee2b2c3fbcde6d6ec91e0f904b41971b9a994360d93eea6072b7` |
| First 4 KiB | `7a264fb587ab6a3349ad5da70ec76a56bf07069daf5bfb3c72d88af15e7438a7` |
| Last image block | `0c78f1b7…` |
| Block after image | `ad7facb2…` |
| Last partition block | `575bebc5…` |
| Full p69 after write | `e4aba713ee93a9642115dbff29e9df08a3a6decc363681cd343bf88c12b50c79` |

RECOVERY, EFS and sec_efs are unchanged. The device `/tmp` copy was removed.

## Owner boot result

The single owner boot reached the expected `gta4l-deadline=480` panic at
`up=509` (`ready=296`), with no reported UI frame. The owner did not supply a
photo, so this record does not claim a display observation beyond the text
report. Storage and trust were clean (`bad=0`, driver online with zero errors,
recoveries or offline events), RAM Data had 12,916 of 16,384 blocks free, and
SpringBoard was alive with one start and no exit or recorded trap.

The corrected `pres=` field shows all six daemons running: chronod,
liveactivitiesd, contextstored, locationd, identityservicesd and keybagd. This
proves presence only, not an IPC wait edge.

The display opened four clients and every open was interposed (`n=4`, `c=4/0`).
backboardd (pid 56) made 15 calls with 12 failures and none in flight; its first
failure was selector 57 (GetColorRemapMode, which has a userland fallback) and
its last was selector 50. The `h=` histogram began at selector 6, so no client
called selectors 0 through 5. In the unchanged framework, `SwapBegin` issues
selector 4 and `SwapEnd` issues selector 5. Neither was called: no swap was
attempted. Selector 6 (SwapWait) succeeded once, selector 8 (GetDisplaySize)
succeeded twice, and no notification-port registration occurred (`reg=0`).
Display power reported requested and powered state both 1.

The unsupported display returns are not the observed blocker. They match
tb128fu's GopFramebuffer fork, which supplies the same `getDotPitch`,
`supportedFrameInfo` and power paths and still draws its home screen. MobileGestalt
(pid 92) received `kIOReturnNotFound` for selector 28 (GetDotPitch) because the
GOP provider has no `dot-pitch` property; no value was invented.

AppleKeyStore answered its state queries without error. The summary records 27
opens, 104 calls and 11 errors, all 11 on selector 10 (key wrapping), which
remains refused. Selectors 7/14/17/35 had 27/1/35/3 calls and zero errors. The
four-entry process table retained only the first four callers, so the
selector-10 requester cannot be identified from this boot.

## Read-only close-out

Re-measured on the tablet after the owner boot without writing:

| Region | Value |
| --- | --- |
| Full p69 | `e4aba713ee93a9642115dbff29e9df08a3a6decc363681cd343bf88c12b50c79` |
| Image region (20,920 x 4 KiB) | `217e947787b7ee2b2c3fbcde6d6ec91e0f904b41971b9a994360d93eea6072b7` |
| First 4 KiB | `7a264fb587ab6a3349ad5da70ec76a56bf07069daf5bfb3c72d88af15e7438a7` |
| Last image block (20,919) | `0c78f1b7f84cba6d89c4c490a2eaa3bcb49a9b1a697e5019309d65f5732b3730` |
| Block after image (20,920) | `ad7facb2586fc6e966c004d7d1d16b024f5805ff7cb47c7a85dabd8b48892ca7` |
| Last partition block (24,575) | `575bebc549d8bdf8b6e397da0fc13b7a98d4414b67c98be21eac3e4b4c19d71a` |
| RECOVERY | `14e11370c40fd5b70a3dba1d49283e938001141c9d5f8de6685653e6a793f5ae` |
| EFS | `51fa824c4bea060f6bf42ee9c1a8c95657a35e3f872a8799f5762963a12f37bd` |
| sec_efs | `3a265d587700b3e4899f7d13617c3cd3ae9aa3c9972d8d47f04f9b13b9c05970` |
| userdata manifest (first 4 KiB) | `3ddf4d4f494a8e6387da12b5cca9af627119abc1a345a84c867afbae93cf989f` |
| OS.vroot (47,481,120 bytes at 9,382,658,048) | `5f14cb46c74da9cfd64a456d589c845d81ffe3e7547fd035ca3a1961c9eefcb8` |
| SystemOS.vroot (25,804,800 bytes at 9,430,142,976) | `e3cbe58362060689f806cc81ecd5569debedcfa0b8df4da9875bbd79ba01afc8` |

Battery was 100% and userdata was unmounted. The first full-partition read
returned 91 extra bytes of command output; it was rejected before hashing and
the exact-length `exec-out dd` read was used. The compressed EFS and sec_efs
backups in `out/gta4l/ram-root-emmc-b10.13-stack-dma-evidence/` decompress to
16,777,216 bytes each and match the device hashes. No write was issued. S5u is
consumed; never boot or reflash it again.

## Not done

- No swap ever started, so no `SwapBegin`/`SwapEnd` validation result exists.
- No additional launchd job disables, `-no_corpses`, forced-success selector,
  power-state write, PM completion or vsync force is part of S5u.
- AKS selector 10 remains key wrapping and is refused; the failing caller was
  outside the bounded process table.
