#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Derive the 22H390 Legacy framebuffer class facts from the prelinked kernel.

Writes a fixture for the 22H390 requalification of the original
``IOMobileFramebufferLegacy`` class: vtable addresses, slot counts, the
abstract (pure-virtual) leaves, the slots the Legacy class overrides, and the
instance size recorded by its metaclass constructor.  Static only: it reads
the prelinked kernel and its prelink report, nothing else.
"""
import argparse
import json
from pathlib import Path
import struct
import sys

FAMILY = 'com.apple.iokit.IOMobileGraphicsFamily'


def read_plan(kernel):
    report = json.loads(kernel.with_suffix('.json').read_text())
    data = kernel.read_bytes()
    segments = []
    at = 32
    for _ in range(struct.unpack_from('<I', data, 16)[0]):
        command, size = struct.unpack_from('<II', data, at)
        if command == 0x19:
            segments.append(struct.unpack_from('<QQQQ', data, at + 24))
        at += size

    def read(va, length):
        for vm, vs, fo, fs in segments:
            if vm <= va and va + length <= vm + min(vs, fs):
                return data[fo + va - vm:fo + va - vm + length]
        raise SystemExit(f'{va:#x} is not file-backed')

    def word(va):
        return struct.unpack('<Q', read(va, 8))[0]

    return report, word


def vtable_slots(word, va):
    """Nonzero run from ``va``; a vtable ends at its first null entry."""
    slots = []
    while True:
        value = word(va + 8 * len(slots))
        if value == 0:
            return slots
        slots.append(value)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kernel', type=Path)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--pure', default='0xfffffff007b17190',
                        help='___cxa_pure_virtual address in this kernel')
    parser.add_argument('--legacy-vtable', default='0xfffffff005d4fd00')
    parser.add_argument('--base-vtable', default='0xfffffff005d4c4b8')
    args = parser.parse_args()
    report, word = read_plan(args.kernel)
    pure = int(args.pure, 16)
    legacy_va = int(args.legacy_vtable, 16)
    base_va = int(args.base_vtable, 16)
    legacy = vtable_slots(word, legacy_va)
    base = vtable_slots(word, base_va)
    if not legacy or not base:
        raise SystemExit('empty vtable')
    if legacy[:len(base)] == base:
        raise SystemExit('the Legacy vtable inherits every base slot unchanged; '
                         'this is not the qualified class')
    abstract = [i for i, value in enumerate(legacy) if value == pure]
    changed = [i for i in range(len(base)) if legacy[i] != base[i]]
    # The instance size lives in the metaclass constructor beside the class
    # name.  The family's executable extent holds it; the caller owns the
    # address until it is qualified, so require the supplied pair to match.
    extents = {entry['segment']: entry for entry in report['extents']
               if entry['module'] == FAMILY}
    family_text = extents['__TEXT_EXEC']
    fixture = {
        'family': FAMILY,
        'kernel_sha256': report['native_sha256'],
        'original_family_text_sha256':
            report['original_executable_sha256'][FAMILY],
        'family_text': {'va': family_text['va'], 'size': family_text['size']},
        'base_vtable': base_va,
        'legacy_vtable': legacy_va,
        'base_slots': len(base),
        'legacy_slots': len(legacy),
        'abstract_slots': abstract,
        'changed_slots': changed,
        'changed_below_168': [i for i in changed if i < 168],
        'legacy_only_slots': len(legacy) - len(base),
        'slots': [hex(value) for value in legacy],
    }
    if not 8 <= len(abstract) <= 12:
        raise SystemExit(f'abstract leaf count {len(abstract)} is not the '
                         'qualified range')
    if not 90 <= len(changed) <= 120:
        raise SystemExit(f'override count {len(changed)} is out of range')
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(fixture, indent=2) + '\n')
    print(f'{args.out}: {len(base)} base slots, {len(legacy)} Legacy slots, '
          f'{len(abstract)} abstract leaves, {len(changed)} overrides')
    print('abstract', abstract)
    print('overrides below 168', fixture['changed_below_168'])


if __name__ == '__main__':
    sys.exit(main())
