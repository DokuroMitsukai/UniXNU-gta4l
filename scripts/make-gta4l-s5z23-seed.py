#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Build the S5z23 1 GiB plain-framebuffer Data seed manifest and report.

The seed is the approved S5z12 256 MiB raw seed grown to 1 GiB with
scripts/grow-gta4l-seed-scratch.py, then edited on macOS by
scripts/edit-gta4l-s5z23-seed-macos.py to add the three CoreAnimation
plain-framebuffer preferences for root and mobile.

Everything is pinned: the S5z12 parent, the grow result, the four preference
files (owner, mode, bytes and hash), the tree inventory, and the packed DBR.
The generator refuses to write anything on a mismatch.

Usage: make-gta4l-s5z23-seed.py --grow grow.json --prefs prefs.json \
           --dbr owner-data-1024-s5z23.dbr --out-dir DIR \
           [--s5z12-dir DIR]
"""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_S5Z12 = ROOT / 'out/gta4l/owner-data-fixture-s5z12'
S5Z12_RAW_SHA256 = (
    '335cee21825ded60179ec2df6f254e488fdb1e7eb1e471cd5779fc4963033373')
S5Z12_DBR_SHA256 = (
    'ce13aaf5088751e63922288351036fb34647b8d99e9d82eb18364abfd458135e')
S5Z12_BYTES = 256 * 1024 ** 2
GROWN_BYTES = 1024 * 1024 ** 2
VARIANT = 's5z23-grow-1024-plainfb'
VOLUME_UUID = 'A3168F05-0F99-42FE-AA9F-F0276C1AFBB1'
S5Z23_RAW_SHA256 = (
    '6533d83e9dd006be5bc1bef73eebe98ac01f016d66ac2e7240aa23c951b35c70')
S5Z23_DBR_SHA256 = (
    '9f652bad500a6414356b1c2cbb0e64bffe640165b38c0eab4d082bb98b56ec49')
S5Z23_DBR_BYTES = 2556144
S5Z23_TREE_SHA256 = (
    'fdb1e51234f572a7e80edeedfb1e500dcf67b56730621f6f1109a95bd2126029')
S5Z23_TREE_ENTRIES = 224
S5Z23_REGULAR_FILES = 48
S5Z23_REGULAR_BYTES = 613250
# Hash of the macOS edit tool revision that produced the seed. The later
# cleanup (unused constant and debug print) does not change the artifact, so
# the recorded revision is pinned.
S5Z23_EDIT_TOOL_SHA256 = (
    '6fc8323330c7282a087b15aa1281c769bf6a3977b8103b1e491d5ebf23a918fe')
PREF_IDENTITY = {
    'root/Library/Preferences/backboardd.plist': (
        'fd296e4e9288a53160f03a4ceaa7df47ee08a8d829b1b0aca0373569f8b18baf',
        0, 0, '0644', 143, 'added'),
    'root/Library/Preferences/.GlobalPreferences.plist': (
        'fd296e4e9288a53160f03a4ceaa7df47ee08a8d829b1b0aca0373569f8b18baf',
        0, 0, '0644', 143, 'added'),
    'mobile/Library/Preferences/backboardd.plist': (
        'fd296e4e9288a53160f03a4ceaa7df47ee08a8d829b1b0aca0373569f8b18baf',
        501, 501, '0600', 143, 'added'),
    'mobile/Library/Preferences/.GlobalPreferences.plist': (
        'c3d813d4a20bc93f61c00fa15e65e274db9e3d002a489885eb0f430d5c3edec2',
        501, 501, '0600', 190, 'changed'),
}
VALUES = {
    'CAEnableDeepFramebuffer': False,
    'CAEnableFramebufferCompression': False,
    'CAEnableIOSurfaceCompression': False,
}
POLICY_LABELS = {'com.apple.watchdogd', 'com.apple.locationd',
                 'com.apple.identityservicesd'}
SCRIPTS = ROOT / 'scripts'


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def need(condition, message):
    if not condition:
        raise SystemExit(message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--grow', type=Path, required=True)
    parser.add_argument('--prefs', type=Path, required=True)
    parser.add_argument('--dbr', type=Path, required=True)
    parser.add_argument('--out-dir', type=Path, required=True)
    parser.add_argument('--s5z12-dir', type=Path, default=DEFAULT_S5Z12)
    args = parser.parse_args()

    grow = json.loads(args.grow.read_text())
    prefs = json.loads(args.prefs.read_text())

    need(grow.get('source_bytes') == S5Z12_BYTES and
         grow.get('target_bytes') == GROWN_BYTES and
         grow.get('capacity_before') == S5Z12_BYTES and
         grow.get('capacity_after') == GROWN_BYTES and
         grow.get('resize_returncode') == 0,
         'grow report is not the approved 256 MiB -> 1 GiB grow')
    need(prefs.get('pass') is True and prefs.get('remount_verified') is True,
         'preference report did not pass')
    need(prefs.get('source_raw_sha256') and
         prefs.get('output_raw_sha256') == S5Z23_RAW_SHA256 and
         prefs.get('output_raw_bytes') == GROWN_BYTES,
         'preference report output is not the approved S5z23 raw')
    need(prefs.get('volume_uuid_before') == VOLUME_UUID ==
         prefs.get('volume_uuid_after') and
         prefs.get('container_capacity_after') == GROWN_BYTES,
         'volume UUID or container capacity changed')
    need(prefs.get('tree_inventory_after_sha256') == S5Z23_TREE_SHA256 and
         prefs.get('tree_entries_after') == S5Z23_TREE_ENTRIES and
         prefs.get('regular_files_after') == S5Z23_REGULAR_FILES and
         prefs.get('regular_bytes_after') == S5Z23_REGULAR_BYTES,
         'preference report tree does not match the approved seed')
    need(prefs.get('fseventsd_removed') is True and
         prefs.get('fseventsd_absent') is True,
         'fseventsd remained in the seed')
    need(prefs.get('removed_paths') == [] and
         prefs.get('added_paths') == sorted(
             path for path, item in PREF_IDENTITY.items()
             if item[5] == 'added'),
         'unexpected added or removed paths')

    stated = {item['path']: item for item in prefs.get('prefs', [])}
    need(set(stated) == set(PREF_IDENTITY),
         'preference report does not list the four files')
    for path, (digest, uid, gid, mode, size, state) in PREF_IDENTITY.items():
        item = stated[path]
        need(item['sha256'] == digest and item['uid'] == uid and
             item['gid'] == gid and item['mode'] == mode and
             item['bytes'] == size and item['state'] == state,
             '%s identity differs from the approved file' % path)
        for key, value in VALUES.items():
            need(item['values'].get(key) is value,
                 '%s has %s != false' % (path, key))

    packed = prefs.get('packed') or {}
    need(sha256(args.dbr) == S5Z23_DBR_SHA256 == packed.get('sha256') and
         args.dbr.stat().st_size == S5Z23_DBR_BYTES == packed.get('bytes') and
         packed.get('logical_sha256') == S5Z23_RAW_SHA256 and
         packed.get('logical_bytes') == GROWN_BYTES and
         packed.get('roundtrip') is True,
         'DBR does not match the approved packed identity')

    s5z12_seed = json.loads((args.s5z12_dir / 'seed.json').read_text())
    s5z12_report = json.loads((args.s5z12_dir / 'seed-build.json').read_text())
    need(s5z12_seed['variant'] == 's5z12-grow-256' and
         s5z12_seed['sha256'] == S5Z12_RAW_SHA256 and
         s5z12_seed['bytes'] == S5Z12_BYTES and
         s5z12_seed['packed_metadata']['encoded_sha256'] == S5Z12_DBR_SHA256,
         'S5z12 parent seed manifest differs from the approved seed')
    need(s5z12_report['output_raw_sha256'] == S5Z12_RAW_SHA256 and
         s5z12_report['output_dbr_sha256'] == S5Z12_DBR_SHA256 and
         set(s5z12_seed['launchd_disabled']['plist']) == POLICY_LABELS,
         'S5z12 parent report or policy differs')

    out = args.out_dir
    out.mkdir(parents=True, exist_ok=True)
    grow_sha = sha256(SCRIPTS / 'grow-gta4l-seed-scratch.py')
    edit_sha = S5Z23_EDIT_TOOL_SHA256
    grow_report_sha = sha256(args.grow)
    prefs_report_sha = sha256(args.prefs)

    plain_framebuffer = {
        'values': dict(VALUES),
        'files': [dict({'path': path}, **{
            'uid': item[1], 'gid': item[2], 'mode': item[3],
            'bytes': item[4], 'sha256': item[0], 'state': item[5]})
            for path, item in sorted(PREF_IDENTITY.items())],
        'mobile_global': stated[
            'mobile/Library/Preferences/.GlobalPreferences.plist']['values'],
        'tool': 'scripts/edit-gta4l-s5z23-seed-macos.py',
        'tool_sha256': edit_sha,
        'report_sha256': prefs_report_sha,
        'grow_report_sha256': grow_report_sha,
        'host_fseventsd_restarted': prefs.get('host_fseventsd_restarted'),
        'forced_unmount': prefs.get('forced_unmount'),
    }

    report = dict(s5z12_report)
    report.update({
        'variant': VARIANT,
        'source_raw_sha256': S5Z12_RAW_SHA256,
        'source_dbr_sha256': S5Z12_DBR_SHA256,
        'source_raw_logical_bytes': S5Z12_BYTES,
        'source_regular_files': prefs['regular_files_before'],
        'source_regular_bytes': prefs['regular_bytes_before'],
        'output_raw_sha256': S5Z23_RAW_SHA256,
        'output_dbr_sha256': S5Z23_DBR_SHA256,
        'output_dbr_bytes': S5Z23_DBR_BYTES,
        'output_raw_logical_bytes': GROWN_BYTES,
        'output_bytes': GROWN_BYTES,
        'apfs_container_bytes': GROWN_BYTES,
        'volume_uuid': VOLUME_UUID,
        'output_regular_files': prefs['regular_files_after'],
        'output_regular_bytes': prefs['regular_bytes_after'],
        'tree_added': prefs['added_paths'],
        'tree_removed': prefs['removed_paths'],
        'tree_changed': prefs['changed_paths'],
        'tree_inventory_before_sha256':
            prefs['tree_inventory_before_sha256'],
        'tree_inventory_after_sha256': S5Z23_TREE_SHA256,
        'tree_entries': S5Z23_TREE_ENTRIES,
        'mounted_with_owners': True,
        'readonly_verification': True,
        'remount_verified': prefs.get('remount_verified'),
        'fseventsd_removed': prefs.get('fseventsd_removed'),
        'fseventsd_absent': prefs.get('fseventsd_absent'),
        'pass': prefs.get('pass'),
        'verified': True,
        'run_as_uid': 0,
        'tool': 'scripts/make-gta4l-s5z23-seed.py',
        'tool_sha256': sha256(Path(__file__)),
        'grow_tool': 'scripts/grow-gta4l-seed-scratch.py',
        'grow_tool_sha256': grow_sha,
        'plain_framebuffer': plain_framebuffer,
    })
    report_path = out / 'seed-build.json'
    report_path.write_text(json.dumps(report, indent=2) + '\n')

    seed = dict(s5z12_seed)
    seed.update({
        'seed': 'S5z23 1 GiB grow of the S5z12 Data seed with the three '
                'CoreAnimation plain-framebuffer preferences for root and '
                'mobile; same UUID and launchd policy',
        'variant': VARIANT,
        'bytes': GROWN_BYTES,
        'sha256': S5Z23_RAW_SHA256,
        'packed_metadata': {'bytes': GROWN_BYTES,
                            'sha256': S5Z23_RAW_SHA256,
                            'encoded_bytes': S5Z23_DBR_BYTES,
                            'encoded_sha256': S5Z23_DBR_SHA256,
                            'packed': True},
        'parent': {'raw_sha256': S5Z12_RAW_SHA256,
                   'dbr_sha256': S5Z12_DBR_SHA256,
                   'policy_sha256':
                       s5z12_seed['launchd_disabled']['sha256']},
        'growth': {'source_raw_sha256': S5Z12_RAW_SHA256,
                   'source_dbr_sha256': S5Z12_DBR_SHA256,
                   'target_logical_bytes': GROWN_BYTES,
                   'apfs_container_bytes': GROWN_BYTES,
                   'volume_uuid_preserved': True,
                   'tree_inventory_sha256': S5Z23_TREE_SHA256,
                   'tree_entries': S5Z23_TREE_ENTRIES,
                   'grow_tool_sha256': grow_sha,
                   'edit_tool_sha256': edit_sha,
                   'grow_report_sha256': grow_report_sha,
                   'prefs_report_sha256': prefs_report_sha},
        'plain_framebuffer': plain_framebuffer,
        'source_regular_files': prefs['regular_files_before'],
        'source_regular_bytes': prefs['regular_bytes_before'],
        'output_regular_files': prefs['regular_files_after'],
        'output_regular_bytes': prefs['regular_bytes_after'],
    })
    seed['launchd_disabled'] = dict(s5z12_seed['launchd_disabled'])
    seed['launchd_disabled']['variant'] = VARIANT
    seed['launchd_disabled']['builder_report_sha256'] = sha256(report_path)
    (out / 'seed.json').write_text(json.dumps(seed, indent=2) + '\n')
    print(json.dumps({'seed_sha256': sha256(out / 'seed.json'),
                      'report_sha256': sha256(report_path),
                      'tree_inventory_sha256': S5Z23_TREE_SHA256,
                      'raw_sha256': S5Z23_RAW_SHA256,
                      'dbr_sha256': S5Z23_DBR_SHA256}, indent=2))


if __name__ == '__main__':
    main()
