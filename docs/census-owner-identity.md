# Census per-call ownership and process identity

Date: 2026-11-21. Additive changes on board baseline
`a5a3948510e78ca3fc35efed4d4066d77e5edf3c`, shared UniXNU
`f7b0c1c473652537311683cfdd9b067875bb9431`, XNU
`d8b80295118ef25ac3a784134bcf95cd8e88109f` (10063.141.1).
This follows [the traversal-bound repair](census-bounded-walk.md).

## Changes

`patches/xnu/gta4l-census-owner-identity.patch` follows the traversal repair;
the subsequent `gta4l-s5z7-label.patch` distinguishes the fresh candidate.
SHA-256: `99e5563447d3f40a4a99de0e49bc1f36f27f00e219de31abfeba2e3b6b64e5d8`.

- Removed `gta4l_knote_owner_last`; no shared PID relay remains in the
  resulting `kern_event.c` or `kern_exec.c`.
- The locked knote helper captures PID and `proc_pidversion()` together while
  the existing special-reply linkage protects the owner. It takes no new
  lock or process reference under the port lock.
- Nullable per-call PID/generation outputs flow through the thread sampler
  and the process sampler. Both outputs reset before any early return.
  The first and final deadline samples retain their own PID/generation pair.
- After the port unlock, the label helper takes a process reference, rejects
  generation mismatch, copies the long process name, then releases the ref.
  A second generation check precedes task access in the census; PID reuse
  between label resolution and enumeration is rejected too.
- The census retains its existing process reference through bounded thread
  enumeration, then releases it before classifying the retained threads.
- Exact `containermanagerd` maps to `mcm-u`; exact
  `containermanagerd_system` maps to `mcm-s`. Other names over six characters
  are labeled `other`, not guessed from a shared prefix. Short names such as
  `lsd` remain readable. These are process-name labels, not executable
  attestation; the process can change its name.
- Labels remain at most 12 characters including PID. Invalid PIDs, missing or
  replaced processes and insufficient buffers produce no partial label or
  valid owner output. No process-generation value is printed.
- Nested census thread samples request no outer ownership outputs. No stack
  inspection, task suspension, extra port-lock nesting, policy change or new
  process lookup under a port/thread lock was added.

The target defines `PID_MAX=99999`, `MAXCOMLEN=16` and
`proc_name_t[2*MAXCOMLEN+1]`. The guarded host seam uses those sizes rather
than treating the long name as `p_comm`.

## Verification

`scripts/test-gta4l-census-owner.py` compiles the actual locked-owner,
label-rendering, thread-sampling, process-sampling and census function bodies.
Its mock process/port/thread APIs enforce reference and lock boundaries.
The seam combines kernel translation units, so it declares weak linkage
before the thread helper and maps Mach-O `weak_import` to host `weak`;
this is not an ABI substitution in the real kernel source.

The positive test forces backboardd sampling between SpringBoard sampling
and its thread-reference release, checks both independent PID/generation
pairs, then checks the nested container-manager census. It also covers:

- generation mismatch during name resolution and again before census;
- exact agent/system names and both misleading name-prefix cases;
- zero/small buffers and no partial identity;
- missing processes, missing task, inactive reply port and null thread;
- early-output reset, process/thread/port reference balance and no nested
  port locks or process lookup under a thread/port lock.

Ten compiled runtime controls are rejected: restored shared relay, label
reuse, census reuse, short-name lookup, system-prefix alias, agent-prefix
alias, missing process release, stale PID output, stale generation output
and lost captured generation. Every control must compile and then fail a
runtime check; compiler errors do not count as successful rejection.

The full isolated combined-source test report is
`out/gta4l/census-owner-host-build-20261121/host-tests.json`: all six runs
passed (both compiled suites with the default compiler and Clang, plus the
panic-bound and six-variant gates). It binds patch and test-script digests.
Reproduction of the isolated combined source is in
[the traversal repair record](census-bounded-walk.md#host-verification).
Both runtime suites are mandatory preflash gates.

## Kernel build attempts

The consumed kernel `cb44c9f6ea6761077b96743269739946cecc2b7d88bafe92851ff6bfa416d066`
and seven baseline source files were preserved under
`out/gta4l/census-owner-host-build-20261121/` before canonical preparation.
Do not reflash or boot that preserved image.

From the shared checkout:

```sh
PATH=/tmp/opencode/gta4l-python311/bin:$PATH \
UNIXNU_TOOLCHAIN=$HOME/slopcode/toolchain \
python3.11 -B unixnu build kernel -D ../UniXNU-gta4l -j 8
```

The session-local `python3` symlink under `/tmp/opencode/gta4l-python311/bin`
points to `/usr/bin/python3.11`; no system interpreter or toolchain was
replaced. The initial invocation failed on the absent default
`/opt/unixnu-linux` toolchain. The second found the existing local toolchain
and applied both patches, but a child selected Python 3.9 and failed importing
`tomllib`. The invocation above supplies Python 3.11 for child scripts.
These failed attempts are preserved, not reported as successful builds.
The Python-selected invocation then correctly refused a mismatched default
storage audit. Selecting the existing audit that actually matches consumed
kernel `cb44c9f6...` allowed compilation/prelink to complete:
`f7892fa07388763f275c79c7b9c577f93b5d4e08b79996d8f04fe3b8a7f2e2f3`,
51,937,280 bytes. The completed result/log are
`build-result-qualified-baseline.json` and `kernel-build-qualified-baseline.log`
under the local evidence directory. The log SHA-256 is
`bebfb87b9ae2713a88b1eaede3fb40a69891f270714f35b46a2b4226580a2f6c`.

Fresh `scripts/audit-gta4l-storage-interface.py` Linux/QEMU qualification of
that exact intermediate kernel passed 190 slots / 181 bindings / live native
4K in `out/gta4l/storage-abi-f7892fa0738876`. A subsequent S5z7 label build
and its candidate-specific audit/fixed point are separate qualification steps;
the intermediate audit cannot qualify a different hash.

No payload, preflash pass or hardware result is implied by the host tests
or intermediate kernel/QEMU qualification. The actual consumed
S5z6 `contai` identity cannot be recovered retroactively. A future diagnostic
would distinguish the two names but would not itself prove the display cause.

## Further read-only functional audit

In the unchanged 21H461 ContainerManagerCommon code, the two predicate blocks
passed to the protection setter are at `0x1cec5f8ec` (directory) and
`0x1cec5f938` (file). The directory predicate skips existing protection class
2. The file predicate skips class 2 and an already equal class; otherwise it
permits the change unless changeType bit 2 requires requested <= existing
class. The enclosing file path maps requested class 0 to 3 before constructing
its block. These predicates do not directly query MKB or wait for unlock.

The fast-queue serialization block at `0x1cec5f7bc` obtains `privileged`,
`containerCache`, `dataContainerMetadata` and `containerIdentity`, then calls
`entryForContainerIdentity:error:` and `metadataWithError:`. This identifies
the cache/metadata dependency, not the behavior of those deeper methods or
the actual live request behind S5z6's PID 61.

Initial packed-seed metadata was independently checked against compiled
structures from [linux-apfs-rw at a pinned revision](https://github.com/linux-apfs/linux-apfs-rw/blob/6cf6de8ad6fa4cb634a700b5d0436d73ee01942c/apfs_raw.h).
Header SHA-256: `2e50592cb80cc5ff8e9c7420f002a8664a329b069dccbaed23a45e26cf3a4651`.
The compiled offsets (`apfs_fs_flags` 264, `apfs_role` 964) agree with the
earlier manual reads. The latest checksum-valid APFS volume superblock in
the unchanged seed has UNENCRYPTED=1 and role NONE=0. The local report is
`out/gta4l/census-owner-host-build-20261121/apfs-layout-audit.json`.
This is not the consumed boot's mutable RAM state, not proof of an APFS
failure and not justification to alter roles/encryption. In particular, the
target setter already tolerates ENOTSUP from GET-protection-class.
