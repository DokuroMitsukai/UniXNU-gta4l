# S5z4 build record: RAM Data metadata repair

Date: 2026-11-21. Scope: **non-purely-diagnostic** repair of the RAM Data
seed's APFS POSIX metadata. It changes no selector answer, daemon policy,
AKS refusal, trust/root/storage path, seed contents, deadline or 60 Hz
policy. The kernel is the exact consumed S5z3 kernel; only the Data seed,
payload, BOOT and evidence differ.

## Why this rung

S5z3 showed the sampled SpringBoard thread waiting on pid 101 `lsd` at 602 s
and 932 s. A host-only audit of the S5v seed found a measured metadata
defect: 207 of 208 entries stored `99:99`, all 205 entries with a shipped
21H461 counterpart differed in uid/gid, seven directory modes were narrowed,
one timezone symlink pointed into a host extraction tree, and the APFS volume
root was `501:20` instead of `0:0`. `lsd` and the container services are
plausible consumers of these paths, but causality is not proven.

## Seed repair

| Field | Value |
| --- | --- |
| Source seed | S5v `a19fe3f4…` packed / `73e9f0cd…` raw |
| Repaired packed DBR | `609a4221fac08f732e9b8cd4b47886ffc7b7f383be27ad97db7ded172f785602` |
| Repaired raw APFS | `7c7cf28bf08b074e0881f3c81c4f0a773b178222401607297f6062e426eb21f5` |
| Target manifest | `c603e6e220e2ac6ed8593fda3a546a615d25b15c813f2392a4ea8d6a94528006` |
| Target inventory | `3ce1ab01398d37da8a0bca0ec57b27f2d19217bfa7ec32863d9d925e005bded9` |
| macOS repair report | `d04e797c6742a6c7714dc3f9c526dbd263d49738bd5588d69ff68e28e533e45b` |
| Entries / changes | 208 / 205 |
| Fixture-only entries preserved | `keybags`, `mobile/tmp`, policy |
| Root after repair | `0:0`, `drwxr-xr-x` |
| Policy | 127 bytes, `0:0 0644`, `015edbb5…`, unchanged |

The repaired DBR was independently decoded and checked on Linux: all 208
entries match the manifest, the target inventory hash matches, the policy
bytes match, and the macOS report's output hashes, source hashes, volume
UUID, root and manifest hash match. The independent reviewer additionally
parsed APFS inode 2 and confirmed the root and all 205 entries against the
pinned 21H461 OS image.

The three fixture-only paths were preserved rather than invented: `keybags`
and `mobile/tmp` remain `99:99` because the shipped OS tree has no
counterpart; the launchd policy remains root-owned `0644`.

### Known residual seed differences

- The macOS repair added an 11-byte `com.apple.provenance` xattr to the 40
  regular files; the manifest and inventory cover POSIX owner/group/mode/
  symlink, not xattrs.
- The seed copies remain uncompressed and one preference file lacks the
  resource fork present on the OS volume. These are inherited from S5v, not
  introduced by this rung; file contents match.
- Timestamps and the packed output are not bit-reproducible across repair
  runs. The hashes above identify this exact artifact.
- `keybags` and `mobile/tmp` remain at `99:99`; no original reference was
  available to justify changing them.

## Kernel, payload and BOOT

| Field | Value |
| --- | --- |
| Kernel | S5z3 `b6e90cc3…`, 51,916,800 bytes, label `gta4l s5z3:` (reused) |
| Storage-ABI audit | `out/gta4l/storage-abi-b6e90cc3dc72`, 190/181/live native 4K |
| Payload | `d22b40c39a5142a5d1c85afc964276b688658db1823dcda2a09017f6b7eaef09` |
| Payload size | 80 MiB |
| Seed in payload | repaired DBR `609a4221…` / raw `7c7cf28b…` |
| Arguments | `sheng-pmgr=2 gta4l-deadline=900 gta4l-sample=570 offline-key-events=1 sheng-aks=1` |
| Diagnostic | `emmc-block-3-root-data` |
| BOOT | `b9c3849c4debeeb740798de766f8e005721c09f7b4c5633c544ee9b07e3f4262` |
| BOOT bytes / blocks | 85,688,320 / 20,920 |
| First 4 KiB | `f9f3a848016297e060c897767f60b6cc629f41b2f3879c5c3060b12834886a79` |

The kernel is intentionally reused: the seed repair needs no kernel change,
and rebuilding only to change the panic label would create another kernel
and audit for no behavioral gain. The deadline line will still say
`gta4l s5z3:`. **S5z4 is identified by the payload/BOOT hashes, not the
label.** Do not attribute a later S5z4 panic line to the consumed S5z3 BOOT.

## Gates

- `scripts/check-gta4l-seed-metadata.py`: repaired DBR passes 208 entries,
  exact owners/groups/modes/symlink, root from the repair report, policy,
  target inventory, source/output report hashes and volume UUID.
- `scripts/test-gta4l-seed-metadata.py --require`: accepts the repaired seed
  and rejects S5v, a wrong inventory, a wrong entry and a wrong report.
- `scripts/test-gta4l-s5z4-seed-variant.py --require`: payload builder S5z4
  branch accepts the real seed/report and rejects a missing repair report
  hash, a wrong root, an S5v relabel and a wrong DBR hash.
- `scripts/check-gta4l-preflash.py` now requires all seed arguments for the
  S5z4 rung, binds the seed DBR/raw to the payload, binds the macOS repair
  report and the seed-build report separately, binds the target manifest and
  inventory, and rejects a skipped seed gate.
- Existing gates: format, full summary pairing, display diagnostics, panic
  format, storage ABI, payload/packager/BOOT self-tests, display post-link.
  All pass. The eMMC block suites were last run on the identical kernel and
  audit in S5z3; this rung changes only the Data seed.

## Independent review

The reviewer independently confirmed the repaired DBR, all 205 metadata
changes, the root inode and the policy, and found no seed-byte defect. It
did find release-blocking gate defects: the pre-flash report compared the
macOS repair report against the payload's seed-build report, so no all-pass
report could also verify the seed; the seed gate was optional; and the
checker did not bind the report's manifest/source/volume identity. Those
were fixed before this record, and the pre-flash report now passes with the
seed gate required. Remaining tool findings (the macOS script does not
re-verify its packed output or record the packer hash; xattrs are not in the
inventory) are documented as residual risks; the actual DBR was verified
independently on Linux and by the reviewer.

## Device state

A fresh preflight on 2026-11-21 matched the consumed S5z3 state (full p69
`83c10482…`, image `075aa30c…`, first 4 KiB `9a67c06f…`, protected
partitions, manifest and both vroots). The image was pushed, rehashed on the
device, written as exactly 20,920 x 4,096 bytes to `/dev/block/mmcblk0p69`,
synced and read back:

| Region | Post-write value |
| --- | --- |
| Image region | `b9c3849c4debeeb740798de766f8e005721c09f7b4c5633c544ee9b07e3f4262` |
| First 4 KiB | `f9f3a848016297e060c897767f60b6cc629f41b2f3879c5c3060b12834886a79` |
| Last image block | `0c78f1b7…` |
| After-image block | `ad7facb2…` |
| Last partition block | `575bebc5…` |
| Full p69 | `22f30a95440d0b0044639c0576bce23170227f83ae03a3d1029c8c5acbb4c468` |
| RECOVERY / EFS / sec_efs | `14e11370…` / `51fa824c…` / `3a265d58…` |

The device staging copy was removed. The flash helper required the all-pass
pre-flash report at commit `179a424…`, which binds the repaired seed
`609a4221…`, target inventory `3ce1ab01…`, manifest `c603e6e2…`, macOS
repair report `d04e797c…`, kernel `b6e90cc3…`, payload `d22b40c3…` and
BOOT `b9c3849c…`. Exactly one owner boot is pending; **do not boot S5z4
twice**. After the boot, record the `gta4l s5z3:` line (the kernel label is
reused) and close out against full p69 `22f30a95…`.

## What this rung can and cannot show

A frame is **not promised**. The repaired seed removes a measured ownership,
mode, symlink and root defect before `lsd` and the container services run.
If the same `lsd` wait persists, this behavioral hypothesis is disproved and
the evidence points elsewhere. Do not follow it with random daemon disables
or AKS guesses. Success is judged by the same observations as S5z3: the
SpringBoard wait, selectors 4/5/72, prepare/swap/frame, and unchanged
storage/trust/AKS/protected partitions.

No AKS 10/31 answer, daemon policy, trust/root/storage, seed contents,
deadline or 60 Hz behavior was changed.
