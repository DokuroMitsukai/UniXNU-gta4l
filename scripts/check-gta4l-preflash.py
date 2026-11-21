#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Run the S5z2 pre-flash gates and bind the result to the exact images.

The report is written to ``--out``.  The flash helper must refuse unless the
report says every gate passed and the BOOT/kernel hashes it recorded still
match the files being written.  There is no override.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

DEVICE = Path(__file__).resolve().parents[1]
IN_TREE = (DEVICE / 'kits/XnuPrelink/native_prelink.py').is_file()
if IN_TREE:
    TREE = DEVICE.parent / 'kernel'
else:
    TREE = (DEVICE.parent / 'UniXNU/out/gta4l/ipados-17.7.11-21H461'
            '/gta4l/tree')

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--kernel', type=Path, required=True)
parser.add_argument('--boot', type=Path, required=True)
parser.add_argument('--payload', type=Path, required=True)
parser.add_argument('--audit', type=Path, required=True)
parser.add_argument('--negative-source', type=Path, required=True,
                    help='saved pre-fix kern_exec.c for the G1 control')
parser.add_argument('--seed', type=Path,
                    help='packed Data seed when the rung changes it')
parser.add_argument('--seed-manifest', type=Path,
                    help='S5z4 target metadata manifest')
parser.add_argument('--seed-report', type=Path,
                    help='macOS repair report for the seed')
parser.add_argument('--seed-build-report', type=Path,
                    help='seed-build.json recorded by the payload')
parser.add_argument('--rung', required=True)
parser.add_argument('--out', type=Path, required=True)
args = parser.parse_args()


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(name, command):
    result = subprocess.run(command, cwd=DEVICE, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)
    entry = {'name': name, 'command': command, 'returncode': result.returncode,
             'pass': result.returncode == 0,
             'tail': result.stdout.strip().splitlines()[-6:]}
    if not entry['pass']:
        print(f'FAIL {name}')
        for line in entry['tail']:
            print('  ' + line)
    else:
        print(f'PASS {name}')
    return entry


gates = []
gates.append(run('G1-format', [
    sys.executable, '-B', 'scripts/check-gta4l-format.py',
    '--json', str(args.out.with_suffix('.format.json'))]))
gates.append(run('G1-negative-control', [
    sys.executable, '-B', 'scripts/check-gta4l-format.py', '--expect-fail',
    '--source', f'kern_exec.c={args.negative_source}']))
gates.append(run('G3-pairing-and-G4-render', [
    sys.executable, '-B', 'scripts/test-gta4l-panic-bound.py']))
gates.append(run('display-diagnostics', [
    sys.executable, '-B', 'scripts/test-gta4l-display-diagnostics.py']))
gates.append(run('panic-format', [
    sys.executable, '-B', 'scripts/test-gta4l-panic-format.py']))
gates.append(run('storage-abi-test', [
    sys.executable, '-B', 'scripts/test-gta4l-storage-abi.py',
    '--artifacts', str(args.audit)]))
gates.append(run('payload-builder-self-test', [
    sys.executable, '-B', 'scripts/test-gta4l-diagnostic-payload.py']))
gates.append(run('packager-self-test', [
    sys.executable, '-B', 'scripts/test-gta4l-diagnostic-package.py']))
gates.append(run('boot-image-self-test', [
    sys.executable, '-B', 'scripts/test-gta4l-boot-image.py']))
gates.append(run('display-post-link', [
    sys.executable, '-B', 'scripts/check-gta4l-legacy-display.py',
    '--kernel', str(args.kernel),
    '--build', str(TREE / 'build/native-legacy-display'),
    '--require-key-store',
    '--output', str(args.out.with_suffix('.display.json'))]))
manifest = json.loads(args.payload.with_suffix(
    '.img.manifest.json').read_text())
seed_args = (args.seed, args.seed_manifest, args.seed_report,
             args.seed_build_report)
if any(seed_args) and not all(seed_args):
    raise SystemExit('provide --seed, --seed-manifest, --seed-report and '
                     '--seed-build-report together')
if args.rung.lower().startswith('s5z4') and not all(seed_args):
    raise SystemExit('S5z4 requires the seed metadata gate')
seed_json = None
if all(seed_args):
    seed_json = args.out.with_suffix('.seed.json')
    volume_uuid = (manifest.get('data_seed') or {}).get('volume_uuid')
    seed_command = [
        sys.executable, '-B', 'scripts/check-gta4l-seed-metadata.py',
        '--seed', str(args.seed), '--manifest', str(args.seed_manifest),
        '--report', str(args.seed_report), '--json', str(seed_json)]
    if volume_uuid:
        seed_command += ['--volume-uuid', str(volume_uuid)]
    gates.append(run('seed-metadata', seed_command))
    gates.append(run('seed-metadata-self-test', [
        sys.executable, '-B', 'scripts/test-gta4l-seed-metadata.py',
        '--require']))
    gates.append(run('s5z4-variant-self-test', [
        sys.executable, '-B', 'scripts/test-gta4l-s5z4-seed-variant.py',
        '--require']))

kernel_sha = sha256(args.kernel)
boot_sha = sha256(args.boot)
payload_sha = sha256(args.payload)
audit = json.loads((args.audit / 'interface-audit.json').read_text())

bindings = {
    'kernel_sha256': kernel_sha,
    'boot_sha256': boot_sha,
    'payload_sha256': payload_sha,
    'kernel_bytes': args.kernel.stat().st_size,
    'boot_bytes': args.boot.stat().st_size,
    'first_4k_sha256': hashlib.sha256(
        args.boot.read_bytes()[:4096]).hexdigest(),
    'payload_kernel_sha256': manifest.get('kernel', {}).get('sha256'),
    'audit_candidate_sha256': audit.get('candidate_sha256'),
    'audit_slots': audit.get('method_slots'),
    'audit_bindings': audit.get('kernel_bindings'),
    'audit_live_native_4k': audit.get('live_native_4k'),
}
checks = {
    'kernel_matches_payload': bindings['payload_kernel_sha256'] == kernel_sha,
    'audit_matches_kernel': bindings['audit_candidate_sha256'] == kernel_sha,
    'boot_size': bindings['boot_bytes'] == 85688320,
    'slots': bindings['audit_slots'] == 190,
    'bindings': bindings['audit_bindings'] == 181,
    'native_4k': bindings['audit_live_native_4k'] is True,
}
if seed_json is not None:
    seed = json.loads(seed_json.read_text())
    data_seed = manifest.get('data_seed') or {}
    packed = data_seed.get('packed') or {}
    bindings.update({
        'seed_dbr_sha256': sha256(args.seed),
        'seed_raw_sha256': seed.get('raw_sha256'),
        'seed_inventory_sha256': seed.get('inventory_sha256'),
        'seed_target_inventory_sha256': seed.get('target_inventory_sha256'),
        'seed_policy_sha256': seed.get('policy_sha256'),
        'seed_manifest_sha256': sha256(args.seed_manifest),
        'seed_report_sha256': sha256(args.seed_report),
        'payload_seed_dbr_sha256': packed.get('encoded_sha256'),
        'payload_seed_raw_sha256': packed.get('sha256'),
        'payload_seed_report_sha256': (data_seed.get('report') or {}).get(
            'sha256'),
        'seed_build_report_sha256': sha256(args.seed_build_report),
        'seed_repair_report_sha256': sha256(args.seed_report),
        'seed_manifest_sha256': sha256(args.seed_manifest),
        'payload_seed_manifest_sha256':
            (data_seed.get('metadata_repair') or {}).get('manifest_sha256'),
        'payload_seed_repair_report_sha256':
            (data_seed.get('metadata_repair') or {}).get(
                'repair_report_sha256'),
        'seed_target_inventory_sha256':
            seed.get('target_inventory_sha256'),
        'payload_seed_target_inventory_sha256':
            (data_seed.get('metadata_repair') or {}).get(
                'target_inventory_sha256'),
    })
    checks.update({
        'seed_matches_payload_dbr':
            bindings['payload_seed_dbr_sha256'] == bindings['seed_dbr_sha256'],
        'seed_raw_matches_payload':
            bindings['payload_seed_raw_sha256'] == bindings['seed_raw_sha256'],
        'seed_build_report_matches_payload':
            bindings['payload_seed_report_sha256'] ==
            bindings['seed_build_report_sha256'],
        'seed_repair_report_matches_payload':
            bindings['payload_seed_repair_report_sha256'] ==
            bindings['seed_repair_report_sha256'],
        'seed_manifest_matches_payload':
            bindings['payload_seed_manifest_sha256'] ==
            bindings['seed_manifest_sha256'],
        'seed_inventory_matches_payload':
            bindings['payload_seed_target_inventory_sha256'] ==
            bindings['seed_target_inventory_sha256'],
        'seed_policy':
            bindings['seed_policy_sha256'] ==
            '015edbb5239dddf5c99326c6c84691eb6d3a311e78501819504303ee3a6419f4',
    })
for name, value in checks.items():
    if not value:
        print(f'FAIL binding {name}')
    gates.append({'name': f'binding-{name}', 'pass': value, 'tail': []})

head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=DEVICE,
                      stdout=subprocess.PIPE, text=True).stdout.strip()
report = {
    'rung': args.rung,
    'git_head': head,
    'pass': all(gate['pass'] for gate in gates),
    'bindings': bindings,
    'gates': gates,
}
args.out.parent.mkdir(parents=True, exist_ok=True)
args.out.write_text(json.dumps(report, indent=2) + '\n')
print(f'report {args.out} pass={report["pass"]}')
sys.exit(0 if report['pass'] else 1)
