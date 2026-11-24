# S5z8 host candidate: container-manager dependency census

Status: **consumed.** Flashed once to p69 (BOOT `8ee04ca6…`, post-write
`0ddef710…`) and booted once by the owner; the owner-boot result is
transcribed in the S5z9 record. The read-only close-out has no separate
record; S5z9's pre-write read matched `0ddef710…`, which establishes that
readback only. Never reboot or reflash S5z8. The host qualification below
(kernel `9e706482…`, preflash 34/34) is unchanged. S5z6 is consumed; S5z7 was
never flashed.

## Question and scope

The exact-target audit proves that the container class cache's
`waitForSynchronizationToComplete` queues work with `dispatch_async` and
waits using `dispatch_sync`; the normal constructor passes a NULL target
queue. This is a readiness dependency, not proof of a queue cycle or of
PID 61's live request. See [the host audit](phase-ab-host-audit.md).

S5z8 tests whether the resolved container manager itself has an IPC dependency
or instead samples as other wait classes. It is a diagnostic experiment,
not a demonstrated display fix. No queue behavior, container metadata,
daemon policy, AKS answer, deadline, root/trust or storage policy is changed.

## Changes

- Select `gta4l-census-second-hop.patch` after the S5z7 patch series and add
  `gta4l-s5z8-label.patch`.
- Keep the first `l0=` census. Final `l=` switches subjects only with an
  explicit `<pid>:mcm-[us]>` prefix. Two bounded batches, no recursion,
  generation/cycle checks and a 40-character final cap.
- Require the second-hop test against applied candidate source with
  `--require`; do not self-apply a patch to manufacture a gate pass.
- Require `gta4l s5z8:` in the candidate kernel for the S5z8 rung.
- Retain all seed, source, ABI, display, payload and packaging gates.

Details and compiled rejecting controls: [second-hop record](census-second-hop.md).

## Inputs to keep unchanged

Reuse the S5z7 64 MiB packed Data seed, original owner trust bundle, five
root/storage tokens and kernel arguments. RAM Data disables exactly
watchdogd, locationd and identityservicesd. The existing public chip-id
placeholder is retained deliberately for this disposable RAM-only diagnostic;
it is not hardware-backed data protection or persistent key storage.

The pinned BOOT baseline preserves firmware, boot DTB, boot kernel section
and partition geometry. Only the payload ramdisk changes. No protected
partition or persistent userdata write is part of host qualification.

## Qualification and evidence

Preserve S5z7's kernel/plan before canonical preparation. Build with the
existing toolchain and Python 3.11, using the matching prior storage ABI
audit for bootstrap. Re-audit the new kernel, rebuild to a hash fixed point
and run the positive/negative ABI suite. Then build a fresh payload and BOOT
in a new output directory and run every hash-bound preflash gate.

Local build/results/logs belong under
`out/gta4l/s5z8-host-qualification-20261122/` and artifacts under
`out/gta4l/ram-root-emmc-s5z8-second-hop-evidence/`. Failed attempts are
retained; no success is implied until those reports pass.

## Kernel and storage-ABI qualification (2026-11-22)

Source: the S5z8 series (`patches/xnu/series`, SHA-256 `d2e21399…`), whose
tree is the one committed as the second-hop and S5z8 selection commits.
Commit rewrites since then changed only messages, not trees.

| Item | Result |
| --- | --- |
| Preserved S5z7 kernel | `c558f8bf…` (51,937,280 bytes), `preserved-s5z7/` |
| Bootstrap build against S5z7 audit | exit 0 |
| Storage-ABI fixed point | audit `storage-abi-c558f8bf2c8c0f` → build → `9e706482…` → same kernel, pass |
| Kernel | `9e70648254ba538c5da4f6a4ed1f2f95a40b80a9cff79b85653277dcfa7e8c94`, 51,937,280 bytes |
| Storage-ABI audit | `out/gta4l/storage-abi-9e70648254ba53` |
| ABI controls (`test-gta4l-storage-abi.py --artifacts`) | pass |

Patch digests in the fixed-point record: second hop `7151c865…`, S5z8 label
`faec5ba1…`, plus the bounded-walk, owner-identity and S5z7 label patches
unchanged. Logs and `s5z8-fixedpoint.json` are in the local evidence
directory `out/gta4l/s5z8-host-qualification-20261122/`.

The gate suite runs `build-and-gate-s5z8.py`: payload, BOOT packaging against
the pinned v5 baseline, and preflash with rung `s5z8-second-hop`. Its
preflash must include the applied-source second-hop runtime suite and the
`gta4l s5z8:` kernel-label check.

## Host preflash result (2026-11-22)

| Item | Result |
| --- | --- |
| Gates | 34 of 34 pass, including `census-second-hop-runtime`, `s5z8-kernel-label`, `display-post-link`, `census-owner-runtime`, `census-bounded-walk-runtime`, `storage-abi-test` and `skip-setup-seed` |
| Report | `out/gta4l/ram-root-emmc-s5z8-second-hop-evidence/preflash-report.json`, SHA-256 `e4e28fcf…`, `git_head` `8863162` |
| Payload | `41954e8c…`, 80 MiB, same args, seed and trust bundle as S5z7 |
| BOOT | `8ee04ca6…` (85,688,320 bytes), packaged against the pinned v5 baseline |
| Kernel | `9e706482…` |

Limits: the report binds the code commit `8863162`. The docs commit that
records this result moves HEAD, so the report must be regenerated at the final
commit before any flash decision. Two self-referential symlinks
(`mach.development.bcm2837.link` under `build/xnu`) are dangling. They come from
the XNU link step, sit outside the kit, patch and firmware links the
restoration fix covers, and were not investigated further.

No flash helper was run. No device access, flash or owner boot occurred.
This is host qualification only, not a display or hardware result.

No flash helper, device access or owner boot is authorized by this record.
