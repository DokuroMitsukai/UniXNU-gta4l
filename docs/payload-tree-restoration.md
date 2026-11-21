# Diagnostic payload tree restoration

## Cause and repair (2026-11-22)

`scripts/build-gta4l-diagnostic-payload.py` builds with a temporary device
copy so the tracked `board.toml` stays unchanged. The shared UniXNU
`prepare()` calls `tree.assemble()` even for a payload-only build; that
repoints `tree/kits/gta4l`, `tree/patches/xnu` and `tree/.cache/firmware`
at the temporary device. Removing that copy left dangling source links.

S5z7's display post-link gate correctly rejected the missing
`kits/gta4l/Gta4lLegacyDisplayProbe.cpp`. The real board probe and stubs
still match their archive report hashes (`6d76f13f…` and `5555b7fb…`).

Cleanup now runs `unixnu tree -D <real-device>` before deleting temporary
sources, including after a failed build/checker and with `--keep-workdir`.
It requires the expected tree and rejects any remaining symlink into the
temporary workdir. A failed restoration returns an error and retains the
temporary sources. Restoration uses the canonical resolver, not hand-edited
links or a checker fallback. It can fetch dependencies; it is not offline.

After tree restoration, a second gate failure exposed the checker's literal
S5z6 label requirement. `check-gta4l-legacy-display.py` now recognizes the
explicit S5z6 and S5z7 labels, retaining the sample/tail field requirements.
No original-family, archive, source-hash or key-store gate was removed.

## Verification

From the device repository:

```sh
TMPDIR=/tmp/opencode python3.11 -B scripts/test-gta4l-diagnostic-payload.py
python3.11 -B scripts/test-gta4l-display-diagnostics.py
```

The payload stand-in simulates the shared tree links. It covers success,
build failure, checker failure, kept workdir and restoration failure with
live temporary links retained. A falsely successful restoration that leaves
a temporary link is rejected too. Running the new regression against the
pre-repair builder rejects its dangling links.

The display test executes the actual summary predicate, accepts both known
labels and rejects missing fields, absent labels and unknown labels.

Real-tree recovery command, from the shared checkout:

```sh
PATH=/tmp/opencode/gta4l-python311/bin:$PATH \
  python3.11 -B unixnu tree -D ../UniXNU-gta4l
```

Recovery succeeded without rebuilding or changing these artifacts:

| Artifact | SHA-256 |
| --- | --- |
| Kernel | `c558f8bf2c8c0ff549ee5df6323f4e67fa82c682a9fe7781cfbe09984d78c34b` |
| Payload | `b84c5cfc4f175b01fa0c40a98f6baba294bed722039ce4d4f98eb5cb583a8f54` |
| BOOT | `075270e1d6afff94372d9a5755d63a54ca9b69d9ac4326a1b6ed299c331a3b1f` |

Local recovery log, before/after hashes and gate results are under
`out/gta4l/payload-tree-restoration-20261122/`. S5z7 artifacts remain in
`out/gta4l/ram-root-emmc-s5z7-owner-evidence/`; the original failed preflash
report is preserved. The recovery gate report is recorded separately.

The final report `preflash-final.json` passes all **32 gates**, including
display post-link, storage ABI and payload-builder regressions. Its SHA-256
is `4711a483b86014e453e20a82b1069851df31506586f6959e188018b23d802867`.
`qualification-result.json` binds the four changed script hashes and confirms
that the three artifact hashes above remained unchanged.

`git diff --check` and Python/TOML parsing pass. The repository record checker
still fails on existing configuration evidence without a command; that
unrelated historical record debt is not repaired here. No source commit or
publication is made by this change.

Host-only work: no new QEMU run, device access, flash, boot or demonstrated
display frame. The wider eMMC block test previously timed out after 1200
seconds; its rerun with a 7200-second limit passed in 1170.76 seconds
(exit 0, no timeout). This is separate from preflash. Results are in
`emmc-block-result.json`; `emmc-block.log` SHA-256 is
`6a6b7f4fbacb7048e3c6e46d38ee4a58987c365886e4462b45d6310e18f9f700`
under the recovery evidence directory.
