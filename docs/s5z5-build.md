# S5z5 build record: reference Skip-Setup seed

Date: 2026-11-21. Scope: apply the UniXNU reference Skip-Setup seed edits to
the S5z4 seed. This is a **non-purely-diagnostic** rung: it adds the
preferences and container directories that the reference procedure creates
before a device boots to SpringBoard. It changes no selector answer, daemon
policy, AKS refusal, trust/root/storage path, kernel, deadline or 60 Hz
policy, and it does not write an activation record.

## Why this rung

S5z4 restored the RAM Data metadata and changed userland, but produced no
frame. New in S5z4: 10 signal exits, a ScreenTimeAgent abort and six
`brk #1` traps, first in mobileactivationd. Symbolizing the original 21H461
`usr/libexec/mobileactivationd` (`9eccf095…`) showed `main+0x1eecc0` is the
`os_crash` after `"Failed to copy container path(s)."` (`main`, line 280).
It is taken when `container_system_path_for_identifier`
(`com.apple.mobileactivationd`) or
`container_system_group_path_for_identifier` for
`systemgroup.com.apple.regulatory_images`, `systemgroup.apple.pisco.suinfo`
or `systemgroup.com.apple.mobileactivationd` returns NULL.

The S5z4 seed contains no `/private/var/containers` and none of the
Skip-Setup preferences. UniXNU `/guide/skip-setup` and
`scripts/seed-data-skip-setup.py` create
`containers/{Bundle,Data/System,Shared/SystemGroup,Temp}` and merge five
preference domains. gta4l's `board.toml` named `scripts/seed-data-skip-setup.py`
as `skip_setup_tool`, but that file was a print-only stub: every rung has
`skip_setup: false` in UniXNU `payload.json`, and the directories and
preferences were never applied. This rung applies them.

## Seed change

Base: the verified S5z4 seed `609a4221…` packed / `7c7cf28b…` raw.

Added exactly 12 entries, with explicit owners because the reference tool's
`-owners off` mount would store uid 99 and undo part of the S5z4 repair:

| Entry | Owner | Mode |
| --- | --- | --- |
| `containers`, `containers/Bundle`, `containers/Data`, `containers/Data/System`, `containers/Shared`, `containers/Shared/SystemGroup`, `containers/Temp` | `0:0` | `0755` |
| `mobile/Library/Preferences/com.apple.migration.plist` | `501:501` | `0600` |
| `mobile/Library/Preferences/com.apple.springboard.plist` | `501:501` | `0600` |
| `mobile/Library/Preferences/com.apple.purplebuddy.plist` | `501:501` | `0600` |
| `mobile/Library/Preferences/com.apple.purplebuddy.notbackedup.plist` | `501:501` | `0600` |
| `mobile/Library/Preferences/com.apple.managedconfiguration.notbackedup.plist` | `501:501` | `0600` |

Values are the reference values: `com.apple.migration`
`LastSystemVersion=21H461` and `DMUserDataDisposition` matching the IPSW;
Setup done flags; the seven mini-buddy flags false; the managed-configuration
flag false; and `com.apple.springboard` `BKNoWatchdogs`,
`FBLaunchWatchdogExceptions`, `MCForceShowCloudConfigurationUI` plus
`SBDisableAutoDim`, `SBDontDimOrLockOnAC` and `SBDisableIdleSleep`
(`--no-auto-dim`, for a board whose key path is offline).

Nothing that existed changed. The tool refuses if a target path exists,
mounts with owners on, and after a remount requires every pre-existing
entry to keep its type, owner, group, mode, size, symlink target and
regular-file content, plus the same root and volume UUID. The Linux checker
independently decoded both seeds and found the 208 S5z4 entries byte-identical
in content and metadata, with the policy and inventory unchanged.

| Field | Value |
| --- | --- |
| Output packed DBR | `575026c2d16deb6ebbf87bd9ebf30e29074a249ce83c9c33d17547ae3934ddf8` |
| Output raw APFS | `8f7de1eeca80c9c895bf20381c097ab498bb1d9ae82049484d957fc670dc8f18` |
| Entries | 220 (208 + 12) |
| Regular files / bytes | 45 / 612720 |
| S5z4 inventory | `3ce1ab01…`, unchanged |
| Policy | 127 bytes, `015edbb5…`, unchanged |
| Volume UUID | `A3168F05-0F99-42FE-AA9F-F0276C1AFBB1`, unchanged |
| Root | `0:0`, `drwxr-xr-x` |
| Measured free bytes | 65,499,136 before, 65,474,560 after |
| Additions manifest | `d3bc883d5e4daf2745912fd5aee81fd2a9c465b90c9196a0a3044c8250c07329` |
| Reference table | `416c6e12edc4ac0ce872e65558de326d9c3774f4acef7fee4536ede1a1269345` |
| macOS report | `498935a1…` |
| seed-build.json | `e0e41e3da4471147462a2cfbfa12029327b488977a4c53dc5d6ec1726ce9a728` |
| seed.json | `521389c0ea0019fd5376dca1054c3f376e1a3aabb413bdd11855e132233767b2` |

Reference identities: UniXNU upstream `seed-data-skip-setup.py`
`6a1d6275…`; local `3ed867a` `f7b0313f…`; gta4l tool `f34e5405…`;
`packed_ramdisk.py` `efb5fac2…`. The Mac and Linux emit byte-identical
plists, so the applied preferences are the reviewed bytes.

## Kernel, payload and BOOT

| Field | Value |
| --- | --- |
| Kernel | reused S5z3 `b6e90cc3…`, label `gta4l s5z3:` |
| Storage-ABI audit | `out/gta4l/storage-abi-b6e90cc3dc72`, 190/181/live native 4K |
| Payload | `59935823a4b832f192a66aa7e226188a69b5fcef07e3bc5e164818e7e10c2fc8` |
| Payload size | 80 MiB |
| Arguments | `sheng-pmgr=2 gta4l-deadline=900 gta4l-sample=570 offline-key-events=1 sheng-aks=1` |
| Diagnostic | `emmc-block-3-root-data` |
| BOOT | `86ebefb10868ff5bec0ec14cbf0697f5b351f9668d9025def8caee5d864305cf` |
| BOOT bytes / blocks | 85,688,320 / 20,920 |
| First 4 KiB | `407115bdb48e8886e53ab0f80800603753d10251ad48792d081fced417567ea1` |

The kernel is reused intentionally: the seed change needs no kernel change,
and rebuilding only to change the panic label would add a kernel and audit
for no behavioral gain. **S5z5 is identified by the payload/BOOT hashes,
not the label.** Do not attribute a later line to the consumed S5z4 BOOT.

## Gates

- `scripts/check-gta4l-skip-setup-seed.py` (Linux, read-only): 220 entries,
  208 S5z4 entries byte-identical and unchanged in metadata, the 12
  additions exact (including the emitted plist bytes), policy exact, report
  bindings to the S5z4 base, volume UUID and root.
- `scripts/test-gta4l-skip-setup.py`: exact additions, owners and modes,
  plist values, determinism, overwrite refusal, tampered manifest rejection,
  and the verifier rejects changed, missing and extra entries.
- `scripts/test-gta4l-s5z5-seed-variant.py --require`: the payload branch
  accepts the real seed and rejects a missing record, a wrong build, a wrong
  owner, a changed list, an S5z4 relabel, a wrong DBR and a wrong parent.
- `scripts/check-gta4l-preflash.py --rung s5z5` requires the seed,
  skip-setup and base arguments; runs the skip-setup checker and both new
  self-tests; binds the seed DBR/raw, additions manifest, base seed and base
  manifest, and the S5z4 repair report to the payload.
- Existing gates: format, full summary pairing, display diagnostics, panic
  format, storage ABI, payload/packager/BOOT self-tests, display post-link,
  S5z4 seed and variant tests. All pass.

## Device state

A fresh read-only preflight on 2026-11-21 matched the consumed S5z4 state:
full p69 `22f30a95…`, image `b9c3849c…`, first 4 KiB `f9f3a848…`,
protected partitions, userdata manifest and both vroots. The image was
pushed, rehashed on the device, written as exactly 20,920 x 4,096 bytes to
`/dev/block/mmcblk0p69`, synced and read back:

| Region | Post-write value |
| --- | --- |
| Image region | `86ebefb10868ff5bec0ec14cbf0697f5b351f9668d9025def8caee5d864305cf` |
| First 4 KiB | `407115bdb48e8886e53ab0f80800603753d10251ad48792d081fced417567ea1` |
| Last image block | `0c78f1b7…` |
| After-image block | `ad7facb2…` |
| Last partition block | `575bebc5…` |
| Full p69 | `a1f3b253c63a50dab150d54e5b5a1f1855b6a3d7810f0d7037e0cdf6d3ce895f` |
| RECOVERY / EFS / sec_efs | `14e11370…` / `51fa824c…` / `3a265d58…` |

The device staging copy was removed. The flash helper required the all-pass
pre-flight report at commit `10e1d7b…`, which binds seed `575026c2…`, base
`609a4221…`, additions manifest `d3bc883d…`, kernel `b6e90cc3…`, payload
`59935823…` and BOOT `86ebefb1…`. The owner booted it once; S5z5 is
consumed and **must never be booted or reflashed again**. Its read-only TWRP
close-out is still pending because the tablet was disconnected. The boot line
and its decode are below.

## Owner boot result (consumed)

The boot printed the reused `gta4l s5z3:` label (the kernel is unchanged),
so S5z5 is identified by payload `59935823…` and BOOT `86ebefb1…`, never by
the label.

```text
gta4l s5z3: up=932 ready=297 pid1=launchd pb=1 ram=84/9431/0 emmc=203791 vrfy=1008026 np=163 bad=0 sr=1/3/0/0/54 union=1/14809021 ex=3/383 xh=260 ns=1/2/8/9/o=0/2/0/0/121 s2=profiled/177/6 j=0/0/0/-1/none mem=6504/87973/0 ml=70 pg=112990/71053/208246 m0=602/6233/89156/0 a=11111 m1=2/1/R/2:98:lsd w=2/1/R/2:98:lsd,2/1/S dsp=10/0/1/1/1/1/0 1200x2000 s0/1 p0/0 w0/0/0 f0 v0/60/0/0/0/1/0 c=4/0 n=4 C55:backboar:0:15/12 F57/2c7 L50/2c7 C90:MobileGe:0:2/1 F28/2f0 L28/2f0 +2 h=4:0/0,5:0/0,6:1/0,72:0/0,79:2/2,12:1/1,15:1/1,22:1/1,27:1/1,28:1/1,29:1/1,33:1/1,8:2/0,88:1/0+4 aks=3/0/0/109/517/30 f10=119:security/20/e00002c7 f31=226:profiled/8/e00002c7 u=105/506/30 pres=cd1/la1/cs1/loc0/ids0/kbd1 sb=1/0/0/0/0 data=16384/9917 owner-root: trust=1 apple=80 decision=1 accepted=1 ro=1 drv=online=1 win=2 errors=0 recov=0 offline=0 mount=1 abn4=profiled/177/6/2/6;findmydevice/141/6/2/6 objc=none/0 tramp=0 brk=SB:none;LA:none;X:none @kern_exec.c:8699
```

| Field | S5z4 | S5z5 | Reading |
| --- | --- | --- | --- |
| `brk X:` | mobileactivationd x6 at `main+0x1eecc0` | `none` | The container-path trap is **gone**: the missing `/private/var/containers` and group directories caused it. |
| signal exits `o=` | 10 | 2 | Crash-looping fell sharply; total exits 443 -> 383. |
| `s2` / `abn4` | ScreenTimeAgent abort; transparencyd exit 1 | `profiled/177/6`, `findmydevice/141/6` | Both SIGABRT. The last selector-31 caller was pid 226, so profiled was relaunched and kept being refused; a link to the AKS refusals is a hypothesis, not an observed cause. |
| Data free blocks | 10,400 | 9,917 | 483 blocks more used, consistent with the new container directories being populated. |
| `m1` / `w` | `2:100:lsd` | `2:98:lsd` | **Same state-2 special-reply wait.** The PID change is not progress. |
| selectors 4/5/72; prepare/swap/frame | 0 | 0 | No display lifecycle and no frame. |
| AKS | 23 errors | 30: selector 10 x20 at `security`, selector 31 x8 at `profiled` | The old state-only component still refuses key wrapping. |
| storage, root, trust | clean | clean | `bad=0`, owner-root accepted, `ro=1`, no recovery/offline. |

**Conclusion:** the container hypothesis is confirmed for mobileactivationd
and disproved as the cause of the display stall. No further seed edit is
justified. The next change must address the `lsd` wait or the key-store
refusal; S5z6 does both.

The read-only close-out ran on 2026-11-21 with the tablet in TWRP
(3.7.1_12-0_YFMARCO, battery 94%, Data unmounted) and **passed**: full p69
`a1f3b253…`, image `86ebefb1…`, first 4 KiB `407115bd…`, last/after-image/
last-partition blocks `0c78f1b7…`/`ad7facb2…`/`575bebc5…`, RECOVERY
`14e11370…`, EFS `51fa824c…`, sec_efs `3a265d58…`, userdata manifest
`3ddf4d4f…`, OS.vroot `5f14cb46…` and SystemOS.vroot `e3cbe583…` all still
match the pre-write state. The boot changed no protected partition, manifest
or vroot. S5z5 remains consumed; do not boot it again.

## What this rung can and cannot show

A frame is **not promised**. The change supplies the container root and the
reference Setup/migration/SpringBoard preferences that the procedure
documents. If mobileactivationd stops crashing and the containers appear,
the missing directory was the cause of that trap. If the same lsd wait
persists, this behavioral hypothesis is disproved for the display path and
the next step targets lsd, not more seed edits.

The preferences include `BKNoWatchdogs` and `--no-auto-dim`; both are part
of the reference procedure, not a panic-policy change (the kernel panic at
the deadline still fires) and not an assertion of display success.

No AKS 10/31 answer, daemon policy, trust/root/storage, kernel, deadline or
60 Hz behavior was changed. No activation record, keybag, container
metadata or foreign LaunchServices database was written.
