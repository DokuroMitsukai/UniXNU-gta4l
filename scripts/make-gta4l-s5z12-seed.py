#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Build the S5z12 256 MiB Data seed manifest and report from the S5z5 seed.

The grown seed is the S5z5 seed (raw 8f7de1ee…, DBR 575026c2…) with its Data
container grown 64 -> 256 MiB on macOS. Every value that the grow changed is
taken from the read-only measurement (measure-gta4l-seed-growth.py); everything
else is copied from the S5z5 manifest and report. The generator refuses to write
anything unless the measurement passed and its values match the S5z5 identities.

Usage: make-gta4l-s5z12-seed.py --measure measure.json --dbr owner-data-256-s5z12.dbr
           --out-dir DIR  [--s5z5-dir DIR]
"""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_S5Z5 = ROOT / 'out/gta4l/owner-data-fixture-s5z5'
S5Z5_RAW_SHA256 = '8f7de1eeca80c9c895bf20381c097ab498bb1d9ae82049484d957fc670dc8f18'
S5Z5_DBR_SHA256 = '575026c2d16deb6ebbf87bd9ebf30e29074a249ce83c9c33d17547ae3934ddf8'
S5Z5_BYTES = 64 * 1024 ** 2
# The S5z12 grow was measured with this revision of the grow tool. The hash is
# part of the committed report; later host-portability fixes to the tool do not
# change the recorded S5z12 artifact, so the generator pins the historical
# revision instead of hashing the current file.
S5Z12_GROW_TOOL_SHA256 = (
    'd09b094708c5f4cbe9fd9630bca8070e4a071cdc3164afcf1adddbb364e10c78')
GROWN_BYTES = 256 * 1024 ** 2
VARIANT = 's5z12-grow-256'
POLICY_LABELS = {'com.apple.watchdogd', 'com.apple.locationd',
                 'com.apple.identityservicesd'}
VOLUME_UUID = 'A3168F05-0F99-42FE-AA9F-F0276C1AFBB1'
SCRIPTS = ROOT / 'scripts'


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def need(condition, message):
    if not condition:
        raise SystemExit(message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--measure', type=Path, required=True)
    parser.add_argument('--dbr', type=Path, required=True)
    parser.add_argument('--out-dir', type=Path, required=True)
    parser.add_argument('--s5z5-dir', type=Path, default=DEFAULT_S5Z5)
    args = parser.parse_args()

    m = json.loads(args.measure.read_text())
    before, after = m['before'], m['after']
    dbr = m['grown_dbr']
    need(m['pass'] is True and m['roundtrip'] is True,
         'measurement did not pass; refusing to build the seed')
    need(m['tree_diffs'] == [], 'file tree changed during the grow')
    need(before['raw_sha256'] == S5Z5_RAW_SHA256,
         'measured source is not the S5z5 raw')
    need(after['container_capacity'] == GROWN_BYTES and
         before['container_capacity'] == S5Z5_BYTES,
         'container sizes are not 64 -> 256 MiB')
    need(after['volume_uuid'] == VOLUME_UUID == before['volume_uuid'],
         'volume UUID changed or is not the approved Data UUID')
    need(after['root'] == {'mode': '0o755', 'uid': 0, 'gid': 0,
                           'mtime': after['root']['mtime'], 'type': 'dir'},
         'grown root is not 0:0 0755')
    need(set(after['launchd_disabled'] or {}) == POLICY_LABELS,
         'launchd policy labels differ from the approved three')
    need(sha256(args.dbr) == dbr['sha256'] and
         args.dbr.stat().st_size == dbr['bytes'],
         'DBR file does not match the measurement')
    need(dbr['logical_sha256'] == after['raw_sha256'] and
         dbr['logical_bytes'] == GROWN_BYTES,
         'DBR logical identity does not match the grown raw')

    s5z5_seed = json.loads((args.s5z5_dir / 'seed.json').read_text())
    s5z5_report = json.loads((args.s5z5_dir / 'seed-build.json').read_text())
    need(s5z5_seed['sha256'] == S5Z5_RAW_SHA256 and
         s5z5_seed['packed_metadata']['encoded_sha256'] == S5Z5_DBR_SHA256,
         'S5z5 seed manifest identity differs from the approved S5z5 seed')
    need(s5z5_report['output_raw_sha256'] == S5Z5_RAW_SHA256 and
         s5z5_report['output_dbr_sha256'] == S5Z5_DBR_SHA256,
         'S5z5 report identity differs from the approved S5z5 seed')
    need(set(s5z5_seed['launchd_disabled']['plist']) == POLICY_LABELS,
         'S5z5 policy labels differ')

    out = args.out_dir
    out.mkdir(parents=True, exist_ok=True)
    tool_sha = sha256(SCRIPTS / 'measure-gta4l-seed-growth.py')
    grow_sha = S5Z12_GROW_TOOL_SHA256
    tree_sha = after['tree_sha256']

    report = dict(s5z5_report)
    report.update({
        'variant': VARIANT,
        'source_raw_sha256': S5Z5_RAW_SHA256,
        'source_dbr_sha256': S5Z5_DBR_SHA256,
        'source_raw_logical_bytes': S5Z5_BYTES,
        'source_regular_files': s5z5_report['output_regular_files'],
        'source_regular_bytes': s5z5_report['output_regular_bytes'],
        'output_raw_sha256': after['raw_sha256'],
        'output_dbr_sha256': dbr['sha256'],
        'output_dbr_bytes': dbr['bytes'],
        'output_raw_logical_bytes': GROWN_BYTES,
        'output_bytes': GROWN_BYTES,
        'apfs_container_bytes': after['container_capacity'],
        'volume_uuid': VOLUME_UUID,
        'packed_ramdisk_sha256': m['packer_sha256'],
        'tree_added': [],
        'tree_removed': [],
        'tree_changed': [],
        'tree_inventory_before_sha256': before['tree_sha256'],
        'tree_inventory_after_sha256': tree_sha,
        'tree_entries': after['entries'],
        'mounted_with_owners': True,
        'readonly_verification': True,
        'verified': True,
        'run_as_uid': 501,
        'tool': 'scripts/measure-gta4l-seed-growth.py',
        'tool_sha256': tool_sha,
        'grow_tool': 'scripts/grow-gta4l-seed-scratch.py',
        'grow_tool_sha256': grow_sha,
    })
    report_path = out / 'seed-build.json'
    report_path.write_text(json.dumps(report, indent=2) + '\n')

    seed = dict(s5z5_seed)
    seed.update({
        'seed': 'S5z12 256 MiB grow of the S5z5 Data seed: same tree, UUID and '
                'launchd policy; container grown on macOS (no writable mount)',
        'bytes': GROWN_BYTES,
        'sha256': after['raw_sha256'],
        'packed_metadata': {'bytes': GROWN_BYTES,
                            'sha256': after['raw_sha256'],
                            'encoded_bytes': dbr['bytes'],
                            'encoded_sha256': dbr['sha256'],
                            'packed': True},
        'variant': VARIANT,
        'parent': {'raw_sha256': S5Z5_RAW_SHA256,
                   'dbr_sha256': S5Z5_DBR_SHA256,
                   'policy_sha256': s5z5_seed['launchd_disabled']['sha256']},
        'growth': {'source_raw_sha256': S5Z5_RAW_SHA256,
                   'target_logical_bytes': GROWN_BYTES,
                   'apfs_container_bytes': after['container_capacity'],
                   'volume_uuid_preserved': True,
                   'tree_inventory_sha256': tree_sha,
                   'tree_entries': after['entries'],
                   'grow_tool_sha256': grow_sha,
                   'measure_tool_sha256': tool_sha},
        'source_regular_files': s5z5_report['output_regular_files'],
        'source_regular_bytes': s5z5_report['output_regular_bytes'],
        'output_regular_files': s5z5_report['output_regular_files'],
        'output_regular_bytes': s5z5_report['output_regular_bytes'],
    })
    seed['launchd_disabled'] = dict(s5z5_seed['launchd_disabled'])
    seed['launchd_disabled']['variant'] = VARIANT
    seed['launchd_disabled']['builder_report_sha256'] = sha256(report_path)
    (out / 'seed.json').write_text(json.dumps(seed, indent=2) + '\n')
    print(json.dumps({'seed_sha256': sha256(out / 'seed.json'),
                      'report_sha256': sha256(report_path),
                      'tree_inventory_sha256': tree_sha,
                      'raw_sha256': after['raw_sha256'],
                      'dbr_sha256': dbr['sha256']}, indent=2))


if __name__ == '__main__':
    main()
