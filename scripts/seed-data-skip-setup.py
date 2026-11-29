#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Apply the UniXNU Skip-Setup seed edits to a copy of a packed Data seed.

  seed-data-skip-setup.py BASE.dbr OUTPUT.dbr [--no-auto-dim] [--build=BUILD]
      [--packed-ramdisk PATH] [--expect-base-sha256 HEX] [--report PATH]
      [--additions DIR]
  seed-data-skip-setup.py --emit DIR [--no-auto-dim] [--build=BUILD]

Values and directories are the UniXNU reference
scripts/seed-data-skip-setup.py (upstream SHA-256 6a1d6275...; local
3ed867a f7b0313f...).  Unlike the reference, which mounts with owners off and
so stores uid 99, this board tool mounts with owners on as root and gives
every addition an explicit owner: preferences mobile 501:501 0600,
container directories 0:0 0755.  Nothing that already exists is changed:
the tool refuses if a target path exists, and after a remount it verifies
that every pre-existing entry keeps its type, owner, group, mode, size,
symlink target and regular-file content, and that the volume root and UUID
are unchanged.

--emit writes the exact preference bytes and additions.json on any host, so
a Linux checker can compare the seed byte for byte and the macOS apply step
can copy bytes rather than regenerate them.  The apply form needs macOS
(hdiutil) and root.
"""
import hashlib
import importlib.util
import json
import os
import plistlib
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

DEFAULT_BUILD = '21H461'
MOBILE = 501
PREFS = 'mobile/Library/Preferences'
CONTAINER_DIRS = ('containers', 'containers/Bundle', 'containers/Data',
                  'containers/Data/System', 'containers/Shared',
                  'containers/Shared/SystemGroup', 'containers/Temp')
MINI_BUDDY = ('ShouldRunDiagnosticsMiniBuddy', 'ShouldRunHSA2MiniBuddy',
              'ShouldRunKeychainSyncMiniBuddy', 'ShouldRunMesaMiniBuddy',
              'ShouldRunPaymentMiniBuddy', 'ShouldRunStandardMiniBuddy',
              'SilentICDPUpgrade')


def preferences(build, no_auto_dim):
    """The reference preference domains, merged into empty files."""
    springboard = {
        'BKNoWatchdogs': True,
        'FBLaunchWatchdogExceptions': {'com.apple.purplebuddy': 100.0},
        'MCForceShowCloudConfigurationUI': False,
    }
    if no_auto_dim:
        springboard.update({'SBDisableAutoDim': True,
                            'SBDontDimOrLockOnAC': True,
                            'SBDisableIdleSleep': True})
    return {
        'com.apple.migration': {
            'LastSystemVersion': build,
            'DMUserDataDisposition': {'SyntheticDidUpgrade': False,
                                      'buildVersion': build}},
        'com.apple.springboard': springboard,
        'com.apple.purplebuddy': {
            'SetupDone': True, 'SetupFinishedAllSteps': True,
            'SetupVersion': 11, 'daemonizeNeedsToRun': False},
        'com.apple.purplebuddy.notbackedup': {k: False for k in MINI_BUDDY},
        'com.apple.managedconfiguration.notbackedup': {
            'LockdownActivationIndicatesCloudConfigurationAvailable': False},
    }


def additions(build, no_auto_dim):
    """Ordered additions: directories parent-first, then files."""
    items = []
    for path in CONTAINER_DIRS:
        items.append({'path': path, 'kind': 'dir', 'uid': 0, 'gid': 0,
                      'mode': 0o755})
    for name, values in preferences(build, no_auto_dim).items():
        data = plistlib.dumps(values, fmt=plistlib.FMT_BINARY)
        items.append({'path': f'{PREFS}/{name}.plist', 'kind': 'file',
                      'uid': MOBILE, 'gid': MOBILE, 'mode': 0o600,
                      'data': data, 'values': values})
    return items


def mode_string(kind, mode):
    return ('d' if kind == 'dir' else '-') + stat.filemode(mode)[1:]


REFERENCE_SHA256 = {
    'upstream_main':
        '6a1d6275e55e1b835b63c26e6b42a2f8c1a4b66a81cd2ce1433d1668f4e9000a',
    'local_3ed867a':
        'f7b0313fb0fae5c97936e9fb896ef03b1572dff28dc97d16a5099897f20806f5'}


def detail(items):
    """Full metadata and plist view, as recorded in the apply report."""
    out = []
    for item in items:
        entry = {'path': item['path'], 'kind': item['kind'],
                 'User ID': str(item['uid']), 'Group ID': str(item['gid']),
                 'Mode': mode_string(item['kind'], item['mode']),
                 'Size': '', 'Symbolic Link': ''}
        if item['kind'] == 'file':
            entry['Size'] = str(len(item['data']))
            entry['sha256'] = hashlib.sha256(item['data']).hexdigest()
            entry['plist'] = item['values']
        out.append(entry)
    return out


def describe(items, build, no_auto_dim):
    entry_ids = {}
    for item in items:
        entry_ids[item['path']] = {
            'kind': item['kind'], 'uid': item['uid'], 'gid': item['gid'],
            'mode': item['mode'],
            **({'sha256': hashlib.sha256(item['data']).hexdigest()}
               if item['kind'] == 'file' else {})}
    return {'schema_version': 1, 'tool': 'gta4l seed-data-skip-setup',
            'reference': 'UniXNU scripts/seed-data-skip-setup.py',
            'reference_sha256': dict(REFERENCE_SHA256),
            'build': build, 'no_auto_dim': no_auto_dim,
            'additions': [item['path'] for item in items],
            'entry_ids': entry_ids}


FIELDS = ('Mode', 'User ID', 'Group ID', 'Size', 'Symbolic Link')


def canonical(entries, paths, root):
    """The S5z4 inventory hash, computed over the manifest paths and root."""
    data = {}
    for path in paths:
        entry = entries[path]
        item = {k: entry[k] for k in FIELDS}
        if entry.get('Mode', '').startswith('l'):
            item['Mode'] = 'l---------'
            item['Size'] = ''
        data[path] = item
    data['/'] = {k: root[k] for k in FIELDS}
    return hashlib.sha256(json.dumps(data, sort_keys=True,
                                     separators=(',', ':')).encode()).hexdigest()


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def decode_dbr(path, out):
    blob = Path(path).read_bytes()
    magic, version, page, logical, count = struct.unpack_from('<8sIIQQ', blob)
    if (magic, version, page) != (b'DBRDISK1', 1, 4096):
        raise SystemExit('not a DBRDISK1 image')
    if logical % page or count > 65536 or count > (len(blob) - 32) // 16:
        raise SystemExit('invalid DBR header')
    raw = bytearray(logical)
    cursor = 32 + 16 * count
    end = 0
    for index in range(count):
        offset, length = struct.unpack_from('<QQ', blob, 32 + 16 * index)
        if (not length or offset % page or length % page or offset < end or
                offset > logical or length > logical - offset or
                length > len(blob) - cursor):
            raise SystemExit('invalid DBR extent')
        raw[offset:offset + length] = blob[cursor:cursor + length]
        cursor += length
        end = offset + length
    if cursor != len(blob):
        raise SystemExit('trailing DBR bytes')
    Path(out).write_bytes(raw)
    return hashlib.sha256(blob).hexdigest(), hashlib.sha256(raw).hexdigest()


def stat_entry(path):
    info = os.lstat(path)
    kind = ('l' if stat.S_ISLNK(info.st_mode) else
            'd' if stat.S_ISDIR(info.st_mode) else '-')
    return {'Mode': kind + stat.filemode(info.st_mode)[1:],
            'User ID': str(info.st_uid), 'Group ID': str(info.st_gid),
            'Size': str(info.st_size) if kind == '-' else '',
            'Symbolic Link': os.readlink(path) if kind == 'l' else ''}


def snapshot(mount):
    """Metadata and regular-file content of every entry below mount."""
    tree = {}
    for top, dirs, files in os.walk(mount):
        dirs.sort()
        for name in sorted(dirs) + sorted(files):
            full = os.path.join(top, name)
            rel = os.path.relpath(full, mount)
            entry = stat_entry(full)
            if entry['Mode'].startswith('-'):
                entry['sha256'] = sha256_file(full)
            tree[rel] = entry
    return tree


def attach(raw, mount):
    mount.mkdir(parents=True, exist_ok=True)
    result = plistlib.loads(subprocess.check_output(
        ['hdiutil', 'attach', '-imagekey', 'diskimage-class=CRawDiskImage',
         '-nobrowse', '-owners', 'on', '-mountpoint', str(mount),
         '-plist', str(raw)]))
    requested = mount.resolve()
    volumes = [e for e in result.get('system-entities', [])
               if e.get('mount-point') and
               Path(e['mount-point']).resolve() == requested]
    if len(volumes) != 1:
        raise SystemExit('expected exactly one mounted Data volume')
    return volumes[0]['dev-entry']


def detach(device):
    subprocess.run(['hdiutil', 'detach', device], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def load_additions(directory, build, no_auto_dim):
    """Use emitted bytes when given, otherwise regenerate them."""
    items = additions(build, no_auto_dim)
    if directory is None:
        return items
    manifest = json.loads((directory / 'additions.json').read_text())
    expected = describe(items, build, no_auto_dim)
    trimmed = {k: v for k, v in manifest.items() if k != 'files'}
    if trimmed != expected:
        raise SystemExit('emitted additions.json differs from this tool/options')
    for item in items:
        if item['kind'] != 'file':
            continue
        data = (directory / item['path']).read_bytes()
        entry = trimmed['entry_ids'][item['path']]
        if hashlib.sha256(data).hexdigest() != entry['sha256']:
            raise SystemExit(f'emitted {item["path"]} hash differs')
        item['data'] = data
    return items


def apply(mount, items):
    for item in items:
        full = mount / item['path']
        if os.path.lexists(full):
            raise SystemExit(f'refuse: {item["path"]} already exists')
    if not (mount / PREFS).is_dir():
        raise SystemExit(f'the seed has no {PREFS}; wrong base image?')
    for item in items:
        full = mount / item['path']
        if item['kind'] == 'dir':
            os.mkdir(full, 0o700)
            os.chown(full, item['uid'], item['gid'])
            os.chmod(full, item['mode'])
        else:
            fd = os.open(full, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            try:
                view = memoryview(item['data'])
                while view:
                    written = os.write(fd, view)
                    view = view[written:]
                os.fchown(fd, item['uid'], item['gid'])
                os.fchmod(fd, item['mode'])
                os.fsync(fd)
            finally:
                os.close(fd)


def verify(mount, items, before, root_before):
    bad = []
    after = snapshot(mount)
    expected = set(before) | {item['path'] for item in items}
    if set(after) != expected:
        bad.append(('path set', sorted(set(after) ^ expected)[:10]))
    for path, entry in before.items():
        if after.get(path) != entry:
            bad.append((path, 'pre-existing entry changed'))
    for item in items:
        actual = after.get(item['path'])
        if actual is None:
            continue
        want = {'Mode': mode_string(item['kind'], item['mode']),
                'User ID': str(item['uid']), 'Group ID': str(item['gid']),
                'Size': str(len(item['data'])) if item['kind'] == 'file' else '',
                'Symbolic Link': ''}
        if item['kind'] == 'file':
            want['sha256'] = hashlib.sha256(item['data']).hexdigest()
        if actual != want:
            bad.append((item['path'], actual, want))
    if stat_entry(mount) != root_before:
        bad.append(('/', 'volume root changed'))
    return bad, after


def load_packed(path):
    spec = importlib.util.spec_from_file_location('packed_ramdisk', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def parse(argv):
    opts = {'no_auto_dim': False, 'build': DEFAULT_BUILD, 'emit': None,
            'packed': None, 'expect': None, 'report': None,
            'additions': None, 'base_manifest': None, 'base_report': None,
            'positional': []}
    it = iter(argv)
    for arg in it:
        if arg == '--no-auto-dim':
            opts['no_auto_dim'] = True
        elif arg.startswith('--build='):
            opts['build'] = arg.split('=', 1)[1]
        elif arg == '--emit':
            opts['emit'] = Path(next(it))
        elif arg == '--packed-ramdisk':
            opts['packed'] = Path(next(it))
        elif arg == '--expect-base-sha256':
            opts['expect'] = next(it)
        elif arg == '--report':
            opts['report'] = Path(next(it))
        elif arg == '--additions':
            opts['additions'] = Path(next(it))
        elif arg == '--base-manifest':
            opts['base_manifest'] = Path(next(it))
        elif arg == '--base-report':
            opts['base_report'] = Path(next(it))
        elif arg.startswith('--'):
            sys.exit(f'unknown option {arg}\n' + __doc__)
        else:
            opts['positional'].append(arg)
    return opts


def default_packed():
    here = Path(__file__).resolve().parent
    for candidate in (here / 'packed_ramdisk.py',
                      here.parent.parent / 'UniXNU' /
                      'drivers/DarwinBoot/Test/packed_ramdisk.py'):
        if candidate.is_file():
            return candidate
    sys.exit('packed_ramdisk.py not found; pass --packed-ramdisk')


def main():
    opts = parse(sys.argv[1:])
    if opts['emit'] is not None:
        if opts['positional']:
            sys.exit('--emit takes no positional arguments')
        items = additions(opts['build'], opts['no_auto_dim'])
        out = opts['emit']
        if out.exists():
            sys.exit(f'refuse to overwrite {out}')
        out.mkdir(parents=True)
        for item in items:
            if item['kind'] == 'file':
                target = out / item['path']
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(item['data'])
        doc = describe(items, opts['build'], opts['no_auto_dim'])
        doc['files'] = {item['path']: {
            'Size': str(len(item['data'])),
            'sha256': hashlib.sha256(item['data']).hexdigest(),
            'plist': item['values']}
            for item in items if item['kind'] == 'file'}
        (out / 'additions.json').write_text(json.dumps(doc, indent=2) + '\n')
        print(f'emitted {len(items)} additions to {out}')
        return 0
    if len(opts['positional']) != 2:
        sys.exit(__doc__)
    if sys.platform != 'darwin' or os.geteuid() != 0:
        sys.exit('the apply form runs as root on macOS (hdiutil, owners on)')
    base = Path(opts['positional'][0]).resolve()
    output = Path(opts['positional'][1]).resolve()
    report_path = opts['report'] or output.with_suffix('.json')
    if output.exists() or report_path.exists():
        sys.exit('refuse to overwrite an existing output or report')
    items = load_additions(opts['additions'], opts['build'],
                           opts['no_auto_dim'])
    packed_path = opts['packed'] or default_packed()
    packed = load_packed(packed_path)
    work = Path(tempfile.mkdtemp(prefix='gta4l-skip-setup-'))
    report = describe(items, opts['build'], opts['no_auto_dim'])
    report['additions_detail'] = detail(items)
    report['files'] = {
        item['path']: {'Size': str(len(item['data'])),
                       'sha256': hashlib.sha256(item['data']).hexdigest(),
                       'plist': item['values']}
        for item in items if item['kind'] == 'file'}
    if opts['additions'] is not None:
        doc = describe(items, opts['build'], opts['no_auto_dim'])
        report['skip_setup'] = {
            'reference_sha256': dict(REFERENCE_SHA256),
            'build': opts['build'], 'no_auto_dim': opts['no_auto_dim'],
            'additions': doc['additions'],
            'entry_ids': doc['entry_ids'],
            'additions_manifest_sha256': sha256_file(
                opts['additions'] / 'additions.json'),
            'reference_table_sha256': hashlib.sha256(json.dumps(
                doc, sort_keys=True, separators=(',', ':')).encode()).hexdigest(),
        }
    base_manifest = base_report = None
    if opts['base_manifest'] is not None:
        base_manifest = json.loads(opts['base_manifest'].read_text())
    if opts['base_report'] is not None:
        base_report = json.loads(opts['base_report'].read_text())
    try:
        raw = work / 'seed.raw'
        base_dbr, base_raw = decode_dbr(base, raw)
        report.update(base_dbr_sha256=base_dbr, base_raw_sha256=base_raw)
        if opts['expect'] and base_dbr != opts['expect']:
            sys.exit(f'base DBR {base_dbr} != expected {opts["expect"]}')
        if base_report is not None:
            if (base_report.get('output_dbr_sha256') != base_dbr or
                    base_report.get('output_raw_sha256') != base_raw):
                sys.exit('base seed is not the output of the base report')
        mount = work / 'mnt'
        device = attach(raw, mount)
        try:
            info = plistlib.loads(subprocess.check_output(
                ['diskutil', 'info', '-plist', device]))
            report['volume_uuid'] = info.get('VolumeUUID')
            vfs = os.statvfs(mount)
            report['free_bytes_before'] = vfs.f_bavail * vfs.f_frsize
            root_before = stat_entry(mount)
            report['root'] = root_before
            report['root_before'] = root_before
            before = snapshot(mount)
            report['entries_before'] = len(before)
            if base_manifest is not None:
                missing = [path for path in base_manifest['entries']
                           if path not in before]
                if missing:
                    sys.exit(f'base seed lacks {missing[:5]} from the base '
                             'manifest')
                inventory = canonical(before, base_manifest['entries'],
                                      root_before)
                if inventory != base_manifest['target_inventory_sha256']:
                    sys.exit('base seed inventory differs from the base '
                             'manifest')
                report['base_inventory_sha256'] = inventory
            apply(mount, items)
            subprocess.run(['sync'], check=True)
        finally:
            detach(device)
        device = attach(raw, mount)
        try:
            info = plistlib.loads(subprocess.check_output(
                ['diskutil', 'info', '-plist', device]))
            if info.get('VolumeUUID') != report['volume_uuid']:
                sys.exit('volume UUID changed')
            vfs = os.statvfs(mount)
            report['free_bytes_after'] = vfs.f_bavail * vfs.f_frsize
            bad, after = verify(mount, items, before, root_before)
            report['entries_after'] = len(after)
            report['root_after'] = stat_entry(mount)
        finally:
            detach(device)
        if bad:
            report['verification_failures'] = [str(b) for b in bad[:20]]
            sys.exit(f'verification failed: {bad[:5]}')
        with raw.open('rb') as stream:
            stream.seek(32)
            if stream.read(4) != b'NXSB':
                sys.exit('the edited image is no APFS container any more')
        metadata = packed.pack(raw, output)
        if base_manifest is not None:
            report['metadata_repair'] = {
                'manifest_sha256': sha256_file(opts['base_manifest']),
                'target_inventory_sha256':
                    base_manifest.get('target_inventory_sha256'),
                'output_inventory_sha256':
                    report.get('base_inventory_sha256'),
                'changes': len(base_manifest.get('changes') or []),
                'fixture_only': base_manifest.get('fixture_only'),
                'source_dbr_sha256': base_manifest.get('source_dbr_sha256'),
                'source_raw_sha256': base_manifest.get('source_raw_sha256'),
                'output_dbr_sha256': base_dbr,
                'output_raw_sha256': base_raw,
                'policy_sha256':
                    '015edbb5239dddf5c99326c6c84691eb6d3a311e78501819504303ee3a6419f4',
                'verified': True, 'run_as_uid': 0,
                'mounted_with_owners': True,
                'repair_report_sha256':
                    sha256_file(opts['base_report'])
                    if opts['base_report'] else None,
            }
        source_regular = [p for p, e in before.items()
                          if e['Mode'].startswith('-')]
        output_regular = [p for p, e in after.items()
                          if e['Mode'].startswith('-')]
        policy = {'path': '/private/var/db/com.apple.xpc.launchd/'
                         'disabled.plist',
                  'plist': {'com.apple.watchdogd': True,
                            'com.apple.locationd': True,
                            'com.apple.identityservicesd': True},
                  'uid': 0, 'gid': 0, 'mode': '0644',
                  'bytes': 127,
                  'sha256': '015edbb5239dddf5c99326c6c84691eb6d3a311e78501819504303ee3a6419f4'}
        report.update(
            variant='s5z5-skip-setup',
            source_raw_logical_bytes=metadata['bytes'],
            source_regular_files=len(source_regular),
            source_regular_bytes=sum(int(before[p]['Size'])
                                     for p in source_regular),
            output_regular_files=len(output_regular),
            output_regular_bytes=sum(int(after[p]['Size'])
                                     for p in output_regular),
            apfs_container_bytes=metadata['bytes'],
            source_policy=policy, policy=policy,
            policy_bytes_sha256=policy['sha256'],
            tree_added=sorted(set(after) - set(before)),
            tree_removed=sorted(set(before) - set(after)),
            tree_changed=[],
            output_dbr_sha256=metadata['encoded_sha256'],
            output_raw_sha256=metadata['sha256'],
            output_bytes=metadata['bytes'],
            output_dbr_bytes=metadata['encoded_bytes'],
            packed_ramdisk_sha256=sha256_file(packed_path),
            tool_sha256=sha256_file(__file__),
            mounted_with_owners=True, run_as_uid=os.getuid(),
            verified=True)
        if sha256_file(output) != report['output_dbr_sha256']:
            sys.exit('packed output hash differs from the packer metadata')
        report_path.write_text(json.dumps(report, indent=2) + '\n')
        print(json.dumps({k: v for k, v in report.items()
                          if k != 'additions'}, indent=2))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
