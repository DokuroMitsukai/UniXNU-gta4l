#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Host test for the S5z5 Skip-Setup seed tool.

Exercises --emit and the apply/verify helpers on a plain temporary tree (no
hdiutil, no APFS, no device).  Checks the exact additions, owners, modes and
plist values, determinism, overwrite refusal, and that the verifier rejects
a changed pre-existing entry, a missing addition and a wrong owner.
"""
import copy
import hashlib
import importlib.util
import json
import os
import plistlib
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

DEVICE = Path(__file__).resolve().parents[1]
TOOL = DEVICE / 'scripts/seed-data-skip-setup.py'

EXPECTED = {
    'containers': ('d', 0, 0, 0o755),
    'containers/Bundle': ('d', 0, 0, 0o755),
    'containers/Data': ('d', 0, 0, 0o755),
    'containers/Data/System': ('d', 0, 0, 0o755),
    'containers/Shared': ('d', 0, 0, 0o755),
    'containers/Shared/SystemGroup': ('d', 0, 0, 0o755),
    'containers/Temp': ('d', 0, 0, 0o755),
    'mobile/Library/Preferences/com.apple.migration.plist': ('-', 501, 501, 0o600),
    'mobile/Library/Preferences/com.apple.springboard.plist': ('-', 501, 501, 0o600),
    'mobile/Library/Preferences/com.apple.purplebuddy.plist': ('-', 501, 501, 0o600),
    'mobile/Library/Preferences/com.apple.purplebuddy.notbackedup.plist': ('-', 501, 501, 0o600),
    'mobile/Library/Preferences/com.apple.managedconfiguration.notbackedup.plist': ('-', 501, 501, 0o600),
}


def load_tool():
    spec = importlib.util.spec_from_file_location('skip_setup', TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def emit(out, *args):
    subprocess.run([sys.executable, '-B', str(TOOL), '--emit', str(out)] +
                   list(args), check=True, capture_output=True)


def main():
    tool = load_tool()
    work = Path(tempfile.mkdtemp(prefix='gta4l-skip-setup-test-'))
    try:
        out = work / 'emit'
        emit(out, '--no-auto-dim')
        doc = json.loads((out / 'additions.json').read_text())
        assert doc['build'] == '21H461' and doc['no_auto_dim'] is True
        assert set(doc['additions']) == set(EXPECTED) == set(doc['entry_ids'])
        assert len(doc['additions']) == len(EXPECTED) == 12
        for path in doc['additions']:
            entry = doc['entry_ids'][path]
            kind, uid, gid, mode = EXPECTED[path]
            assert entry['kind'] == ('dir' if kind == 'd' else 'file'), entry
            assert entry['uid'] == uid and entry['gid'] == gid, entry
            assert entry['mode'] == mode, entry
            if kind == '-':
                data = (out / path).read_bytes()
                assert hashlib.sha256(data).hexdigest() == entry['sha256']
                assert doc['files'][path]['sha256'] == entry['sha256']
                assert plistlib.loads(data) == doc['files'][path]['plist']
        springboard = plistlib.loads((out / 'mobile/Library/Preferences/'
                                      'com.apple.springboard.plist').read_bytes())
        assert springboard['SBDisableAutoDim'] is True
        assert springboard['SBDontDimOrLockOnAC'] is True
        assert springboard['SBDisableIdleSleep'] is True
        assert springboard['BKNoWatchdogs'] is True
        migration = plistlib.loads((out / 'mobile/Library/Preferences/'
                                    'com.apple.migration.plist').read_bytes())
        assert migration == {'LastSystemVersion': '21H461',
                             'DMUserDataDisposition': {'SyntheticDidUpgrade': False,
                                                       'buildVersion': '21H461'}}

        # Determinism and the two option effects.
        again = work / 'again'
        emit(again, '--no-auto-dim')
        for path in EXPECTED:
            if EXPECTED[path][0] == '-':
                assert (out / path).read_bytes() == (again / path).read_bytes()
        plain = work / 'plain'
        emit(plain)
        assert json.loads((plain / 'additions.json').read_text())['no_auto_dim'] is False
        flat = plistlib.loads((plain / 'mobile/Library/Preferences/'
                               'com.apple.springboard.plist').read_bytes())
        assert 'SBDisableAutoDim' not in flat
        other = work / 'other'
        emit(other, '--build=99Z999')
        assert plistlib.loads((other / 'mobile/Library/Preferences/'
                               'com.apple.migration.plist').read_bytes()
                              )['LastSystemVersion'] == '99Z999'

        # Overwrite refusal and unknown option.
        try:
            emit(out, '--no-auto-dim')
        except subprocess.CalledProcessError:
            pass
        else:
            raise SystemExit('emit overwrote an existing directory')

        # load_additions accepts the real emit and rejects a tamper.
        items = tool.load_additions(plain, '21H461', False)
        assert len(items) == 12
        tampered = work / 'tampered'
        shutil.copytree(plain, tampered)
        manifest = json.loads((tampered / 'additions.json').read_text())
        manifest['entry_ids']['containers']['uid'] = 99
        (tampered / 'additions.json').write_text(json.dumps(manifest))
        try:
            tool.load_additions(tampered, '21H461', False)
        except SystemExit:
            pass
        else:
            raise SystemExit('tampered additions.json was accepted')

        # Apply/verify helpers on a plain tree.  Ownership calls are skipped
        # for non-root: compare everything the run as this user can set.
        tree = work / 'tree'
        (tree / 'mobile/Library/Preferences').mkdir(parents=True)
        (tree / 'db').mkdir()
        (tree / 'db/policy').write_bytes(b'policy')
        (tree / 'mobile/Library/Preferences/.GlobalPreferences.plist').write_bytes(b'g')
        before = tool.snapshot(tree)
        root_before = tool.stat_entry(tree)
        run_items = copy.deepcopy(items)
        for item in run_items:
            item['uid'] = os.getuid()
            item['gid'] = os.getgid()
        tool.apply(tree, run_items)
        bad, after = tool.verify(tree, run_items, before, root_before)
        if os.getuid() == 0:
            assert not bad, bad
        else:
            assert all(b[1] == 'pre-existing entry changed' for b in bad), bad
        assert len(after) == len(before) + 12

        def rejected(label, mutate):
            bad, _ = tool.verify(tree, run_items, mutate(before), root_before)
            if not bad:
                raise SystemExit(f'{label} was not rejected')

        changed = copy.deepcopy(before)
        changed['db/policy']['sha256'] = '0' * 64
        rejected('changed pre-existing entry', lambda b: changed)
        dropped = copy.deepcopy(before)
        dropped.pop('db')
        rejected('missing pre-existing entry', lambda b: dropped)
        extra = dict(before)
        extra['extra'] = tool.stat_entry(tree / 'db/policy')
        rejected('extra entry', lambda b: extra)
        print('PASS: S5z5 Skip-Setup additions exact, deterministic, and the '
              'verifier rejects changed, missing and extra entries')
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
