# S5z8 host candidate: container-manager dependency census

Status: host qualification in progress; **not flashed or hardware-booted**.
S5z6 is consumed. S5z7 remains preserved and deliberately unflashed.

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

No flash helper, device access or owner boot is authorized by this record.
