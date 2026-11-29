#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Host regression test for the S5z4 Data seed metadata gate.

Uses the built S5z4 artifacts when present: the repaired DBR must pass, the
unrepaired S5v DBR must fail, and mutations of the target inventory, one
target entry or the repair report must be rejected.  Prints SKIP when the
gitignored artifacts are absent.
"""
from pathlib import Path
import json
import subprocess
import sys
import tempfile

DEVICE = Path(__file__).resolve().parents[1]
CHECKER = DEVICE / 'scripts/check-gta4l-seed-metadata.py'
BASE = DEVICE / 'out/gta4l/owner-data-fixture-s5z4'
SEED = BASE / 'owner-data-64-s5z4.dbr'
MANIFEST = BASE / 's5z4-seed-manifest.json'
REPORT = BASE / 'owner-data-64-s5z4-report.json'
S5V = DEVICE / 'out/gta4l/owner-data-fixture-s5v/owner-data-64-s5v.dbr'


def run(seed, manifest, report=None, expect_fail=False):
    command = [sys.executable, '-B', str(CHECKER), '--seed', str(seed),
               '--manifest', str(manifest)]
    if report is not None:
        command += ['--report', str(report)]
    if expect_fail:
        command.append('--expect-fail')
    return subprocess.run(command, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True)


def main():
    if not all(path.is_file() for path in (SEED, MANIFEST, REPORT, S5V)):
        if '--require' in sys.argv[1:]:
            raise SystemExit('required S5z4 seed artifacts are absent')
        print('SKIP: S5z4 seed artifacts are absent')
        return 0
    result = run(SEED, MANIFEST, REPORT)
    if result.returncode:
        print(result.stdout)
        raise SystemExit('repaired seed was rejected')
    result = run(S5V, MANIFEST, expect_fail=True)
    if result.returncode:
        print(result.stdout)
        raise SystemExit('S5v seed was not rejected')
    with tempfile.TemporaryDirectory(prefix='gta4l-seed-gate-') as td:
        temp = Path(td)
        wrong = json.loads(MANIFEST.read_text())
        wrong['target_inventory_sha256'] = '0' * 64
        path = temp / 'wrong-inventory.json'
        path.write_text(json.dumps(wrong))
        if run(SEED, path).returncode == 0:
            raise SystemExit('wrong target inventory was accepted')
        wrong = json.loads(MANIFEST.read_text())
        wrong['entries']['db']['User ID'] = '501'
        path = temp / 'wrong-entry.json'
        path.write_text(json.dumps(wrong))
        if run(SEED, path).returncode == 0:
            raise SystemExit('wrong target entry was accepted')
        wrong = json.loads(REPORT.read_text())
        wrong['output_dbr_sha256'] = '0' * 64
        path = temp / 'wrong-report.json'
        path.write_text(json.dumps(wrong))
        if run(SEED, MANIFEST, path).returncode == 0:
            raise SystemExit('wrong repair report was accepted')
    print('PASS: S5z4 seed gate accepts the repaired seed and rejects S5v, '
          'a wrong inventory, a wrong entry and a wrong report')
    return 0


if __name__ == '__main__':
    sys.exit(main())
