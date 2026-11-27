#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Grow a copy of a bare-APFS Data seed to a larger container (macOS, unprivileged).

The source raw image is copied, extended with zeros to --target-bytes, and
attached WITHOUT mounting, so macOS writes nothing into the volume (a writable
mount adds .fseventsd and changes the root mtime). The APFS container is then
resized with ``diskutil apfs resizeContainer``. Only a container whose capacity
equals the source image size is resized, so a host disk can never be touched.

Usage: grow-gta4l-seed-scratch.py SRC.raw DST.raw --target-bytes N
Writes a JSON summary to stdout. Refuses to overwrite DST.
"""
import argparse
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess


def container_for(devs):
    listing = plistlib.loads(subprocess.check_output(
        ['diskutil', 'apfs', 'list', '-plist']))
    names = [dev.rsplit('/', 1)[-1] for dev in devs]
    found = []
    for container in listing.get('Containers', []):
        for store in container.get('PhysicalStores', []):
            ident = store.get('DeviceIdentifier', '')
            if any(ident == name or name.startswith(ident + 's') for name in names):
                found.append((container, ident))
                break
    if len(found) != 1:
        raise SystemExit('expected one container on %s, found %d'
                         % (','.join(names), len(found)))
    return found[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    parser.add_argument('--target-bytes', type=int, required=True)
    args = parser.parse_args()
    source_bytes = args.source.stat().st_size
    if args.target_bytes <= source_bytes or args.target_bytes % 4096:
        raise SystemExit('target must be a larger page-aligned size')
    if args.destination.exists():
        raise SystemExit('refusing to overwrite %s' % args.destination)
    shutil.copyfile(args.source, args.destination)
    os.truncate(args.destination, args.target_bytes)

    report = {'source_bytes': source_bytes, 'target_bytes': args.target_bytes}
    attach = plistlib.loads(subprocess.check_output([
        'hdiutil', 'attach', '-nomount', '-imagekey', 'diskimage-class=CRawDiskImage',
        '-plist', str(args.destination)]))
    entries = attach.get('system-entities', [])
    # macOS 27 lists the whole disk before the APFS partition; older releases
    # list the container/partition first. Pick the APFS entity explicitly.
    apfs = [entry for entry in entries
            if entry.get('volume-kind') == 'apfs' or
            entry.get('content-hint') == '41504653-0000-11AA-AA11-00306543ECAC']
    devs = [entry['dev-entry'] for entry in entries]
    store = (apfs or entries)[0]['dev-entry']
    try:
        container, store_id = container_for(devs)
        ref = container['ContainerReference']
        report['container'] = ref
        report['container_store'] = store_id
        report['capacity_before'] = container['CapacityCeiling']
        if container['CapacityCeiling'] != source_bytes:
            raise SystemExit('refusing: container is %d bytes, not the %d-byte seed'
                             % (container['CapacityCeiling'], source_bytes))
        result = subprocess.run(['diskutil', 'apfs', 'resizeContainer', ref, '0'],
                                capture_output=True, text=True)
        report['resize_returncode'] = result.returncode
        report['resize_tail'] = (result.stdout + result.stderr)[-400:]
        if result.returncode != 0:
            raise SystemExit('resizeContainer failed; see resize_tail')
        report['capacity_after'] = container_for(devs)[0]['CapacityCeiling']
    finally:
        subprocess.run(['hdiutil', 'detach', '/dev/' + report.get('container_store', store.rsplit('/', 1)[-1])],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
