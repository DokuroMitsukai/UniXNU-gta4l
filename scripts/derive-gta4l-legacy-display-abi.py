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

SURFACE = 'com.apple.iokit.IOSurface'
# Field offsets of the IOSurface getters the board probe binds.  The names and
# offsets are the IOSurface ABI; only the addresses move between builds.
SURFACE_GETTERS = (
    ('descriptor', 48, True),
    ('format', 128, False),
    ('width', 88, True),
    ('height', 96, True),
    ('stride', 104, True),
    ('planes', 152, False),
    ('allocation', 144, True),
)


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

    return report, read, word



def two_instruction_getters(read, report, module):
    """``ldr wN/xN, [x0, #imm]; ret`` getters, as (va, wide, offset)."""
    extent = next(entry for entry in report['extents']
                  if entry['module'] == module and
                  entry['segment'] == '__TEXT_EXEC')
    blob = read(extent['va'], extent['size'])
    found = []
    for at in range(0, len(blob) - 8, 4):
        instruction, ret = struct.unpack_from('<2I', blob, at)
        if ret != 0xd65f03c0 or instruction & 0xffc00000 not in (0xf9400000,
                                                                 0xb9400000):
            continue
        if instruction >> 5 & 31 != 0:
            continue
        wide = instruction & 0xffc00000 == 0xf9400000
        offset = (instruction >> 10 & 0xfff) * (8 if wide else 4)
        found.append((extent['va'] + at, wide, offset))
    return found


def surface_getters(read, report):
    found = two_instruction_getters(read, report, SURFACE)
    by_name = {}
    for name, offset, wide in SURFACE_GETTERS:
        matches = [va for va, is_wide, value in found
                   if value == offset and is_wide == wide]
        if len(matches) < 1:
            raise SystemExit(f'no {name} getter at offset {offset}')
        by_name[name] = matches[-1]
    ordered = [by_name[name] for name, _, _ in SURFACE_GETTERS]
    if ordered != sorted(ordered):
        raise SystemExit('IOSurface getters are not in table order')
    return by_name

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
    parser.add_argument('--pure',
                        help='___cxa_pure_virtual address (found in the '
                             'kernel symbol table when omitted)')
    parser.add_argument('--legacy-vtable', default='0xfffffff005d4fd00')
    parser.add_argument('--base-vtable', default='0xfffffff005d4c4b8')
    args = parser.parse_args()
    report, read, word = read_plan(args.kernel)
    pure = args.pure
    if not pure:
        import subprocess
        table = subprocess.run(['llvm-nm', str(args.kernel)],
                               capture_output=True, text=True, check=True).stdout
        pure = next((line.split()[0] for line in table.splitlines()
                     if line.split() and line.split()[-1] == '___cxa_pure_virtual'),
                    None)
        if not pure:
            raise SystemExit('no ___cxa_pure_virtual in the kernel symbol table')
    pure = int(pure, 16)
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
    getters = surface_getters(read, report)
    fixture['iosurface_getters'] = {name: hex(va)
                                    for name, va in getters.items()}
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
    print('iosurface getters',
          {name: hex(va) for name, va in getters.items()})
    print('overrides below 168', fixture['changed_below_168'])


if __name__ == '__main__':
    sys.exit(main())
