#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Host test for the payload builder's S5z4 seed variant branch.

Uses the built artifacts when present.  The real seed/report must pass; a
missing repair report hash, a wrong root, a relabel to S5v, or a wrong DBR
hash must be rejected.  Prints SKIP without artifacts unless --require.
"""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

DEVICE = Path(__file__).resolve().parents[1]
BUILDER = DEVICE / 'scripts/build-gta4l-diagnostic-payload.py'
BASE = DEVICE / 'out/gta4l/owner-data-fixture-s5z4'
SEED = BASE / 'seed.json'
REPORT = BASE / 'seed-build.json'
DBR = BASE / 'owner-data-64-s5z4.dbr'


def load_builder():
    spec = importlib.util.spec_from_file_location('gta4l_payload', BUILDER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check(builder, seed, report, report_sha, dbr):
    builder.check_launchd_watchdog_policy(seed, report, report_sha, dbr, 'test')


def main():
    if not all(path.is_file() for path in (SEED, REPORT, DBR)):
        if '--require' in sys.argv[1:]:
            raise SystemExit('required S5z4 payload artifacts are absent')
        print('SKIP: S5z4 payload artifacts are absent')
        return 0
    builder = load_builder()
    seed = json.loads(SEED.read_text())
    report = json.loads(REPORT.read_text())
    report_sha = hashlib.sha256(REPORT.read_bytes()).hexdigest()
    check(builder, seed, report, report_sha, DBR)

    def rejected(label, mutate):
        bad_seed = copy.deepcopy(seed)
        bad_report = copy.deepcopy(report)
        mutate(bad_seed, bad_report)
        try:
            check(builder, bad_seed, bad_report, report_sha, DBR)
        except SystemExit:
            return
        raise SystemExit(f'{label} was not rejected')

    rejected('missing repair report hash',
             lambda s, r: s['metadata_repair'].pop('repair_report_sha256'))
    rejected('wrong root owner',
             lambda s, r: r['root_after'].__setitem__('User ID', '501'))
    rejected('S5v relabel',
             lambda s, r: s['launchd_disabled'].__setitem__(
                 'variant', 's5v-location-ids'))
    rejected('wrong output DBR hash',
             lambda s, r: r.__setitem__('output_dbr_sha256', '0' * 64))
    print('PASS: S5z4 payload branch accepts the repaired seed and rejects '
          'a missing repair hash, a wrong root, an S5v relabel and a wrong DBR')
    return 0


if __name__ == '__main__':
    sys.exit(main())
