#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""S5z12 seed chain tests: the measured 256 MiB grow of the approved S5z5 seed.

Checks the real artifacts in out/gta4l/owner-data-fixture-s5z12 against the
builder's S5z12 chain. Each identity mutation must be refused, the generator
must reproduce the committed manifest byte for byte, and the generator must
refuse a measurement that did not pass. Host-only; no device, no image build.
"""
import copy
import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'out/gta4l/owner-data-fixture-s5z12'
DBR = OUT / 'owner-data-256-s5z12.dbr'
BUILDER = ROOT / 'scripts/build-gta4l-diagnostic-payload.py'
GENERATOR = ROOT / 'scripts/make-gta4l-s5z12-seed.py'


def load_builder():
    spec = importlib.util.spec_from_file_location('gta4l_payload_builder', BUILDER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def report_digest(report):
    return hashlib.sha256((json.dumps(report, indent=2) + '\n').encode()).hexdigest()


def main():
    build = load_builder()
    seed = json.loads((OUT / 'seed.json').read_text())
    report = json.loads((OUT / 'seed-build.json').read_text())
    measure = json.loads((OUT / 'measure.json').read_text())

    # Pinned constants agree with the measured artifacts they name.
    assert build.S5Z12_RAW_SHA256 == measure['after']['raw_sha256']
    assert build.S5Z12_DBR_SHA256 == measure['grown_dbr']['sha256']
    assert build.S5Z12_DBR_BYTES == measure['grown_dbr']['bytes']
    assert build.S5Z12_TREE_SHA256 == measure['after']['tree_sha256']
    assert build.S5Z12_TREE_ENTRIES == measure['after']['entries']
    assert DBR.stat().st_size == build.S5Z12_DBR_BYTES
    print('PASS constants match the measured grow')

    # The real grown seed passes the approved chain.
    digest = report_digest(report)
    assert seed['launchd_disabled']['builder_report_sha256'] == digest
    build.check_launchd_watchdog_policy(seed, report, digest, DBR, 'positive')
    print('PASS real S5z12 seed accepted by the S5z5-rooted chain')

    def refused(name, edit_seed=None, edit_report=None):
        s = copy.deepcopy(seed)
        r = copy.deepcopy(report)
        if edit_seed:
            edit_seed(s)
        if edit_report:
            edit_report(r)
        # Keep the report link honest so only the named mutation can fail.
        s['launchd_disabled']['builder_report_sha256'] = report_digest(r)
        try:
            build.check_launchd_watchdog_policy(s, r, report_digest(r), DBR, name)
        except SystemExit as error:
            return str(error)
        raise AssertionError('%s: accepted a mutated seed' % name)

    def set_root_mode(r):
        for key in ('root', 'root_before', 'root_after'):
            r[key] = dict(r[key], Mode='drwxrwxr-x')

    cases = [
        ('tree entry changed', None, lambda r: r.update(tree_changed=['x'])),
        ('tree entry added', None, lambda r: r.update(tree_added=['x'])),
        ('tree inventory changed', None,
         lambda r: r.update(tree_inventory_after_sha256='0' * 64)),
        ('tree entry count changed', None, lambda r: r.update(tree_entries=216)),
        ('container not 256 MiB', None,
         lambda r: r.update(apfs_container_bytes=64 * 1024 ** 2)),
        ('volume UUID changed', None,
         lambda r: r.update(volume_uuid='00000000-0000-0000-0000-000000000000')),
        ('root mode changed', None, set_root_mode),
        ('not verified read-only', None,
         lambda r: r.update(readonly_verification=False)),
        ('not mounted with owners', None,
         lambda r: r.update(mounted_with_owners=False)),
        ('output raw changed', None, lambda r: r.update(output_raw_sha256='1' * 64)),
        ('source raw is not S5z5', None,
         lambda r: r.update(source_raw_sha256='2' * 64)),
        ('source policy changed', None,
         lambda r: r.update(source_policy=dict(r['source_policy'],
                                               plist={'com.apple.watchdogd': True}))),
        ('skip-setup additions changed', None,
         lambda r: r.update(skip_setup=dict(r['skip_setup'],
                                            additions_manifest_sha256='3' * 64))),
        ('parent raw changed',
         lambda s: s['parent'].update(raw_sha256='4' * 64), None),
        ('seed raw changed', lambda s: s.update(sha256='5' * 64), None),
        ('packed encoding changed',
         lambda s: s['packed_metadata'].update(encoded_sha256='6' * 64), None),
        ('growth tree pin changed',
         lambda s: s['growth'].update(tree_inventory_sha256='7' * 64), None),
        ('launchd policy labels changed',
         lambda s: s['launchd_disabled'].update(
             plist={'com.apple.watchdogd': True}), None),
        ('launchd variant not approved',
         lambda s: s['launchd_disabled'].update(variant='s5z13-unknown'), None),
    ]
    # Each mutation must be refused by the check it targets, not by another one.
    reason = {
        'tree entry changed': 'must change no tree entry',
        'tree entry added': 'must change no tree entry',
        'tree inventory changed': 'differs from the measured S5z5 tree',
        'tree entry count changed': 'differs from the measured S5z5 tree',
        'container not 256 MiB': 'container is not 256 MiB',
        'volume UUID changed': 'approved Data UUID',
        'root mode changed': 'not 0:0 0755',
        'not verified read-only': 'read-only owners-on mount',
        'not mounted with owners': 'read-only owners-on mount',
        'output raw changed': 'output identity differs',
        'source raw is not S5z5': 'not the approved S5z5 seed',
        'source policy changed': 'approved S5v file',
        'skip-setup additions changed': 'skip_setup differs',
        'parent raw changed': 'parent provenance',
        'seed raw changed': 'seed manifest identity',
        'packed encoding changed': 'packed metadata',
        'growth tree pin changed': 'growth provenance',
        'launchd policy labels changed': "must be {",
        'launchd variant not approved': 'is not approved',
    }
    for name, edit_seed, edit_report in cases:
        message = refused(name, edit_seed, edit_report)
        assert reason[name] in message, (name, message)
    print('PASS %d identity mutations refused' % len(cases))

    # The generator reproduces the committed manifest byte for byte.
    with tempfile.TemporaryDirectory(prefix='gta4l-s5z12-') as tmp:
        tmp = Path(tmp)
        subprocess.run([sys.executable, '-B', str(GENERATOR), '--measure',
                        str(OUT / 'measure.json'), '--dbr', str(DBR),
                        '--out-dir', str(tmp)], check=True, stdout=subprocess.DEVNULL)
        for name in ('seed.json', 'seed-build.json'):
            assert (tmp / name).read_bytes() == (OUT / name).read_bytes(), name
    print('PASS generator reproduces seed.json and seed-build.json')

    # The generator refuses a measurement that did not pass.
    with tempfile.TemporaryDirectory(prefix='gta4l-s5z12-bad-') as tmp:
        tmp = Path(tmp)
        bad = dict(measure, **{'pass': False})
        (tmp / 'measure.json').write_text(json.dumps(bad))
        result = subprocess.run([sys.executable, '-B', str(GENERATOR), '--measure',
                                 str(tmp / 'measure.json'), '--dbr', str(DBR),
                                 '--out-dir', str(tmp / 'out')],
                                capture_output=True, text=True)
        assert result.returncode != 0 and 'did not pass' in result.stderr
    print('PASS generator refuses a failed measurement')
    print('PASS S5z12 seed chain')


if __name__ == '__main__':
    main()
