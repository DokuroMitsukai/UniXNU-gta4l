#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""S5z23 seed chain tests: the 1 GiB plain-framebuffer seed.

Checks the real artifacts in out/gta4l/owner-data-fixture-s5z23 against the
builder's S5z23 chain. Each identity mutation must be refused, and the
generator must reproduce the committed manifest byte for byte. Host-only; no
device, no image build.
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
OUT = ROOT / 'out/gta4l/owner-data-fixture-s5z23'
DBR = OUT / 'owner-data-1024-s5z23.dbr'
GROW = OUT / 'grow.json'
PREFS = OUT / 'prefs.json'
BUILDER = ROOT / 'scripts/build-gta4l-diagnostic-payload.py'
GENERATOR = ROOT / 'scripts/make-gta4l-s5z23-seed.py'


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
    prefs = json.loads(PREFS.read_text())

    assert build.S5Z23_RAW_SHA256 == prefs['output_raw_sha256']
    assert build.S5Z23_DBR_SHA256 == prefs['packed']['sha256']
    assert build.S5Z23_DBR_BYTES == prefs['packed']['bytes']
    assert build.S5Z23_TREE_SHA256 == prefs['tree_inventory_after_sha256']
    assert build.S5Z23_TREE_ENTRIES == prefs['tree_entries_after']
    assert DBR.stat().st_size == build.S5Z23_DBR_BYTES
    print('PASS constants match the measured seed')

    digest = report_digest(report)
    assert seed['launchd_disabled']['builder_report_sha256'] == digest
    build.check_launchd_watchdog_policy(seed, report, digest, DBR, 'positive')
    print('PASS real S5z23 seed accepted by the S5z12-rooted chain')

    def refused(name, edit_seed=None, edit_report=None):
        s = copy.deepcopy(seed)
        r = copy.deepcopy(report)
        if edit_seed:
            edit_seed(s)
        if edit_report:
            edit_report(r)
        s['launchd_disabled']['builder_report_sha256'] = report_digest(r)
        try:
            build.check_launchd_watchdog_policy(s, r, report_digest(r), DBR, name)
        except SystemExit as error:
            return str(error)
        raise AssertionError('%s: accepted a mutated seed' % name)

    cases = [
        ('tree entry changed', None, lambda r: r.update(tree_changed=['x'])),
        ('tree entry added', None, lambda r: r.update(tree_added=['x'])),
        ('tree inventory changed', None,
         lambda r: r.update(tree_inventory_after_sha256='0' * 64)),
        ('tree entry count changed', None, lambda r: r.update(tree_entries=225)),
        ('container not 1 GiB', None,
         lambda r: r.update(apfs_container_bytes=256 * 1024 ** 2)),
        ('volume UUID changed', None,
         lambda r: r.update(volume_uuid='00000000-0000-0000-0000-000000000000')),
        ('root mode changed', None,
         lambda r: [r.update({key: dict(r[key], Mode='drwxrwxr-x')})
                    for key in ('root', 'root_before', 'root_after')]),
        ('not remount verified', None,
         lambda r: r.update(remount_verified=False)),
        ('fseventsd present', None, lambda r: r.update(fseventsd_absent=False)),
        ('output raw changed', None, lambda r: r.update(output_raw_sha256='1' * 64)),
        ('source raw is not S5z12', None,
         lambda r: r.update(source_raw_sha256='2' * 64)),
        ('pref hash changed',
         lambda s: s['plain_framebuffer']['files'][0].update(sha256='3' * 64),
         lambda r: r['plain_framebuffer']['files'][0].update(sha256='3' * 64)),
        ('plain framebuffer value changed',
         lambda s: s['plain_framebuffer']['values'].update(
             CAEnableDeepFramebuffer=True),
         lambda r: r['plain_framebuffer']['values'].update(
             CAEnableDeepFramebuffer=True)),
        ('mobile locale lost',
         lambda s: s['plain_framebuffer']['mobile_global'].pop('AppleLocale'),
         lambda r: r['plain_framebuffer']['mobile_global'].pop('AppleLocale')),
        ('parent raw changed',
         lambda s: s['parent'].update(raw_sha256='4' * 64), None),
        ('seed raw changed', lambda s: s.update(sha256='5' * 64), None),
        ('packed encoding changed',
         lambda s: s['packed_metadata'].update(encoded_sha256='6' * 64), None),
        ('growth tree pin changed',
         lambda s: s['growth'].update(tree_inventory_sha256='7' * 64), None),
        ('plain framebuffer manifest changed',
         lambda s: s['plain_framebuffer']['values'].update(
             CAEnableIOSurfaceCompression=True), None),
        ('launchd variant not approved',
         lambda s: s['launchd_disabled'].update(variant='s5z24-unknown'), None),
    ]
    reason = {
        'tree entry changed': 'tree delta',
        'tree entry added': 'tree delta',
        'tree inventory changed': 'tree inventory',
        'tree entry count changed': 'tree inventory',
        'container not 1 GiB': 'container is not 1 GiB',
        'volume UUID changed': 'approved Data UUID',
        'root mode changed': 'not 0:0 0755',
        'not remount verified': 'read-only owners-on remount',
        'fseventsd present': 'must not carry fseventsd',
        'output raw changed': 'output identity differs',
        'source raw is not S5z12': 'not the approved S5z12 seed',
        'pref hash changed': 'identity differs',
        'plain framebuffer value changed': 'values differ',
        'mobile locale lost': 'mobile global preferences differ',
        'parent raw changed': 'parent provenance',
        'seed raw changed': 'seed manifest identity',
        'packed encoding changed': 'packed metadata',
        'growth tree pin changed': 'growth provenance',
        'plain framebuffer manifest changed':
            'differs between manifest and report',
        'launchd variant not approved': 'is not approved',
    }
    for name, edit_seed, edit_report in cases:
        message = refused(name, edit_seed, edit_report)
        assert reason[name] in message, (name, message)
    print('PASS %d identity mutations refused' % len(cases))

    with tempfile.TemporaryDirectory(prefix='gta4l-s5z23-') as tmp:
        tmp = Path(tmp)
        subprocess.run([sys.executable, '-B', str(GENERATOR), '--grow', str(GROW),
                        '--prefs', str(PREFS), '--dbr', str(DBR),
                        '--out-dir', str(tmp)], check=True,
                       stdout=subprocess.DEVNULL)
        for name in ('seed.json', 'seed-build.json'):
            assert (tmp / name).read_bytes() == (OUT / name).read_bytes(), name
    print('PASS generator reproduces seed.json and seed-build.json')

    with tempfile.TemporaryDirectory(prefix='gta4l-s5z23-bad-') as tmp:
        tmp = Path(tmp)
        bad = dict(prefs, **{'pass': False})
        (tmp / 'prefs.json').write_text(json.dumps(bad))
        result = subprocess.run([sys.executable, '-B', str(GENERATOR),
                                 '--grow', str(GROW), '--prefs', str(tmp / 'prefs.json'),
                                 '--dbr', str(DBR), '--out-dir', str(tmp / 'out')],
                                capture_output=True, text=True)
        assert result.returncode != 0 and 'did not pass' in result.stderr
    print('PASS generator refuses a failed preference report')
    print('PASS S5z23 seed chain')


if __name__ == '__main__':
    main()
