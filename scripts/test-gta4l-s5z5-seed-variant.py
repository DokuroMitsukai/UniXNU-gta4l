#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Host test for the payload builder's S5z5 Skip-Setup seed variant.

Uses the built artifacts when present.  The real seed/report must pass; a
missing skip_setup record, a wrong build, a wrong owner, an S5z4 relabel, a
changed addition list or a wrong output DBR hash must be rejected.  Prints
SKIP without artifacts unless --require.
"""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

DEVICE = Path(__file__).resolve().parents[1]
BUILDER = DEVICE / 'scripts/build-gta4l-diagnostic-payload.py'
BASE = DEVICE / 'out/gta4l/owner-data-fixture-s5z5'
SEED = BASE / 'seed.json'
REPORT = BASE / 'seed-build.json'
DBR = BASE / 'owner-data-64-s5z5.dbr'
ADDITIONS = BASE / 'additions'


def load_builder():
    spec = importlib.util.spec_from_file_location('gta4l_payload', BUILDER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    if not all(path.exists() for path in (SEED, REPORT, DBR, ADDITIONS)):
        if '--require' in sys.argv[1:]:
            raise SystemExit('required S5z5 payload artifacts are absent')
        print('SKIP: S5z5 payload artifacts are absent')
        return 0
    builder = load_builder()
    seed = json.loads(SEED.read_text())
    report = json.loads(REPORT.read_text())
    report_sha = hashlib.sha256(REPORT.read_bytes()).hexdigest()

    def check(bad_seed, bad_report, sha=report_sha, dbr=DBR):
        builder.check_launchd_watchdog_policy(
            bad_seed, bad_report, sha, dbr, 'test')

    check(seed, report)

    def rejected(label, mutate, sha=None, dbr=None):
        bad_seed = copy.deepcopy(seed)
        bad_report = copy.deepcopy(report)
        mutate(bad_seed, bad_report)
        try:
            check(bad_seed, bad_report,
                  sha or report_sha, dbr or DBR)
        except SystemExit:
            return
        raise SystemExit(f'{label} was not rejected')

    rejected('missing skip_setup',
             lambda s, r: s.pop('skip_setup'))
    rejected('wrong build',
             lambda s, r: s['skip_setup'].__setitem__('build', '99Z999'))
    rejected('wrong owner',
             lambda s, r: s['skip_setup']['entry_ids']['containers'].__setitem__(
                 'uid', 99))
    rejected('changed addition list',
             lambda s, r: s['skip_setup']['additions'].pop())
    rejected('S5z4 relabel',
             lambda s, r: s['launchd_disabled'].__setitem__(
                 'variant', 's5z4-owner-repair'))
    rejected('wrong output DBR hash',
             lambda s, r: r.__setitem__('output_dbr_sha256', '0' * 64))
    rejected('wrong parent',
             lambda s, r: s['parent'].__setitem__('raw_sha256', '0' * 64))
    print('PASS: S5z5 payload branch accepts the Skip-Setup seed and rejects '
          'a missing record, a wrong build, a wrong owner, a changed list, '
          'an S5z4 relabel, a wrong DBR and a wrong parent')
    return 0


if __name__ == '__main__':
    sys.exit(main())
