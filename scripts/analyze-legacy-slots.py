#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Locate IOMobileFramebufferLegacy methods and the slots they call.

Two queries, both static and read-only:

* ``--string`` maps a ``__PRETTY_FUNCTION__`` string to its logging function
  and to the vtable slot that function occupies.
* ``--vcalls`` lists every virtual call inside one function, in order, with the
  slot each call goes through.

The 22H390 class facts are derived this way rather than by adding offsets to
the 21H461 slot numbers: the two classes do not insert methods uniformly.

Example::

    analyze-legacy-slots.py kernel.macho --string \\
        'virtual bool IOMobileFramebufferLegacy::start(IOService *)'
    analyze-legacy-slots.py kernel.macho --vcalls 0xfffffff004c20420
"""
import argparse
import json
from pathlib import Path
import re
import struct
import sys

from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM

FAMILY = 'com.apple.iokit.IOMobileGraphicsFamily'
MD = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
FIELD = re.compile(r'(x\d+), \[(x\d+), #(0x[0-9a-f]+)\]')


class Kernel:
    def __init__(self, path):
        self.path = Path(path)
        self.plan = json.loads(self.path.with_suffix('.json').read_text())
        self.data = self.path.read_bytes()
        self.segments = []
        at = 32
        for _ in range(struct.unpack_from('<I', self.data, 16)[0]):
            command, size = struct.unpack_from('<II', self.data, at)
            if command == 0x19:
                self.segments.append(struct.unpack_from('<QQQQ', self.data, at + 24))
            at += size
        extents = {entry['segment']: entry for entry in self.plan['extents']
                   if entry['module'] == FAMILY}
        self.text = self.read(extents['__TEXT']['va'], extents['__TEXT']['size'])
        self.text_va = extents['__TEXT']['va']
        self.exec = self.read(extents['__TEXT_EXEC']['va'],
                             extents['__TEXT_EXEC']['size'])
        self.exec_va = extents['__TEXT_EXEC']['va']
        self.vtable, self.slots = self.find_vtable()
        self.targets = {struct.unpack('<Q', self.read(self.vtable + 8 * i, 8))[0]: i
                        for i in range(self.slots)}

    def read(self, va, length):
        for vm, vs, fo, fs in self.segments:
            if vm <= va and va + length <= vm + min(vs, fs):
                return self.data[fo + va - vm:fo + va - vm + length]
        return b''

    def word(self, va):
        return struct.unpack('<Q', self.read(va, 8))[0]

    def find_vtable(self):
        best = (None, 0)
        for pc in range(self.exec_va, self.exec_va + len(self.exec) - 12, 4):
            a, b, c = struct.unpack_from('<3I', self.read(pc, 12))
            if a & 0x9f00001f != 0x90000008 or b & 0xffc003ff != 0x91000108 \
                    or c != 0x91004108:
                continue
            imm = ((a >> 5) & 0x7ffff) * 4 + ((a >> 29) & 3)
            if imm & (1 << 20):
                imm -= 1 << 21
            vtable = (pc & ~4095) + (imm << 12) + ((b >> 10) & 4095) + 16
            count = 0
            while count < 1024 and self.word(vtable + 8 * count):
                count += 1
            if count >= 300:
                best = (vtable, count)
        if best[0] is None:
            raise SystemExit('no 358+ slot family vtable found')
        return best

    def slot_of(self, address):
        for delta in range(0, 0x40, 4):
            if address - delta in self.targets:
                return self.targets[address - delta]
        return None

    def function_start(self, pc):
        for back in range(0, 0x2000, 4):
            code = next(MD.disasm(self.read(pc - back, 4), pc - back), None)
            if code and code.mnemonic == 'stp' and 'x29' in code.op_str:
                return code.address
        return pc

    def string_sites(self, needle):
        offset = self.text.find(needle.encode() + b'\0')
        if offset < 0:
            return []
        target = self.text_va + offset
        sites = []
        for i in range(0, len(self.exec) - 8, 4):
            a, b = struct.unpack_from('<2I', self.exec, i)
            if a & 0x9f000000 != 0x90000000 or b & 0xffc00000 != 0x91000000:
                continue
            if a & 31 != b & 31:
                continue
            imm = ((a >> 5) & 0x7ffff) << 2 | ((a >> 29) & 3)
            if imm & (1 << 20):
                imm -= 1 << 21
            pc = self.exec_va + i
            if (pc & ~4095) + (imm << 12) + ((b >> 10) & 0xfff) == target:
                sites.append(pc)
        return sites

    def this_fields(self, start, length):
        """Offsets touched relative to the method's ``this``.

        Tracks register copies, immediate adds and the stack spills that the
        -O0 21H461 bodies use for ``this`` (``stur x0,[x29,#-8]`` then
        ``ldur x8,[x29,#-8]``), so the same scan works on both builds.
        """
        tracked = {'x0': 0}
        spilled = {}
        seen = {}
        frame = 0
        for code in MD.disasm(self.read(start, length), start):
            op, args = code.mnemonic, code.op_str
            try:
                written = {MD.reg_name(reg) for reg in code.regs_access()[1]}
            except Exception:
                written = set()
            explicit = None
            stack = re.search(r'\[(x29|sp)(?:, #(-?0x[0-9a-f]+))?\]', args)
            if op in ('stur', 'str') and stack:
                slot = int(stack.group(2), 16) if stack.group(2) else 0
                src = args.split(',')[0].strip()
                if src in tracked:
                    spilled[(stack.group(1), slot)] = tracked[src]
                    continue
            if op in ('ldur', 'ldr') and stack:
                slot = int(stack.group(2), 16) if stack.group(2) else 0
                dst = args.split(',')[0].strip()
                key = (stack.group(1), slot)
                if key in spilled:
                    tracked[dst] = spilled[key]
                    explicit = dst
            if op == 'mov' and ',' in args:
                dst, src = [v.strip() for v in args.split(',', 1)]
                if src in tracked:
                    tracked[dst] = tracked[src]
                    explicit = dst
            elif op in ('add', 'sub') and args.count(',') == 2:
                dst, src, imm = [v.strip() for v in args.split(',')]
                if src in tracked and imm.startswith('#'):
                    delta = int(imm[1:], 16)
                    tracked[dst] = tracked[src] + (delta if op == 'add' else -delta)
                    explicit = dst
                elif op == 'sub' and dst == 'sp':
                    frame += int(imm[1:], 16) if imm.startswith('#') else 0
            elif op in ('ldr', 'str', 'ldrb', 'strb', 'ldrh', 'strh') and ',' in args:
                match = re.search(r'\[(x\d+)(?:, #(0x[0-9a-f]+))?\]', args)
                if match and match.group(1) in tracked:
                    offset = tracked[match.group(1)]
                    if match.group(2):
                        offset += int(match.group(2), 16)
                    seen[offset] = seen.get(offset, 0) + 1
            elif op in ('ldp', 'stp'):
                match = re.search(r'\[(x\d+)(?:, #(0x[0-9a-f]+))?\]', args)
                if match and match.group(1) in tracked:
                    base = tracked[match.group(1)] + (int(match.group(2), 16)
                                                      if match.group(2) else 0)
                    seen[base] = seen.get(base, 0) + 1
                    seen[base + 8] = seen.get(base + 8, 0) + 1
            for reg in written:
                if reg != explicit and re.fullmatch(r'x\d+', reg):
                    tracked.pop(reg, None)
        return sorted(seen.items())

    def virtual_calls(self, start, length):
        last = {}
        calls = []
        for code in MD.disasm(self.read(start, length), start):
            if code.mnemonic == 'ldr':
                match = FIELD.match(code.op_str)
                if match and match.group(1) == match.group(2):
                    last[match.group(1)] = int(match.group(3), 16) // 8
            elif code.mnemonic in ('blr', 'br') and code.op_str in last:
                calls.append((code.address, last[code.op_str]))
        return calls


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kernel', type=Path)
    parser.add_argument('--string', action='append', default=[])
    parser.add_argument('--vcalls')
    parser.add_argument('--fields')
    parser.add_argument('--length', type=lambda v: int(v, 0), default=0x900)
    args = parser.parse_args()
    kernel = Kernel(args.kernel)
    print(f'{kernel.path.name}: vtable {kernel.vtable:#x}, {kernel.slots} slots')
    for needle in args.string:
        for pc in kernel.string_sites(needle):
            start = kernel.function_start(pc)
            print(f'{needle} -> xref {pc:#x}, function {start:#x}, '
                  f'slot {kernel.slot_of(start)}')
    if args.fields:
        start = int(args.fields, 16)
        print(f'this-relative fields in {start:#x}:')
        for offset, count in kernel.this_fields(start, args.length):
            print(f'  {offset:#x} ({count})')
    if args.vcalls:
        start = int(args.vcalls, 16)
        print(f'virtual calls in {start:#x}:')
        for pc, slot in kernel.virtual_calls(start, args.length):
            print(f'  {pc:#x} slot {slot}')


if __name__ == '__main__':
    sys.exit(main())
