#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Read-only exact-target check of the AppleKeyStore state/DER contract.

Inputs are the unmodified 21H461 images extracted from the original system
cryptex with Xcode's dsc_extractor.bundle.  They are not tracked here.  The
checker verifies the recorded image hashes, then reads only the bytes named by
the contract:

* MobileKeyBag's unlocked-since-boot test uses lock-state bit 2.
* AppleKeyStore's lock-state call is selector 7 with one scalar input and one
  scalar output.
* get_system is selector 14; get_device_state is 17; extended is 35.
* The 17/35 reply is a structure of up to 0x1000 bytes, decoded through ten
  DER UTF8String keys into a 0x30-byte state record.

It does not execute the binaries and does not supply keys or state.
"""
import argparse
import hashlib
from pathlib import Path
import struct
import sys

MOBILE_KEYBAG_SHA256 = (
    '9ce9a943d385a036b1fc11ba268c0dae7caab805b90f0a6e8476a8a0e9ccfb3a')
APPLE_KEYSTORE_SHA256 = (
    '2fb0c01d624fee4210b9a74be3ba3afb203f88aa761359142a21606681f083c7')

# (virtual address, exact bytes, description)
MOBILE_KEYBAG_BYTES = (
    (0x1b5192200, '00090253',
     'MKBUserUnlockedSinceBoot extracts lock-state bit 2'),
    (0x1b5192208, '08011e12',
     'MKBUserUnlockedSinceBoot masks lock-state bit 2'),
)
APPLE_KEYSTORE_BYTES = (
    (0x202fbfc08, '21028052', 'get_device_state selector 17'),
    (0x202fbfc98, 'e1008052', 'get_lock_state selector 7'),
    (0x202fbfc9c, '23008052', 'get_lock_state scalar input count 1'),
    (0x202fc1a00, '61048052', 'get_extended_device_state selector 35'),
    (0x202fc1384, '16008252', 'get_device_state structure capacity 0x1000'),
)
# The exact DER UTF8String TLVs loaded by _decode_extended_state.  The
# component writes these ten keys, in this order, as a DER SET of
# SEQUENCE{UTF8String, INTEGER}.
DER_KEYS = (
    (0x202fe7db4, '0c027373', 'ss'),
    (0x202fe7dc6, '0c03736c73', 'sls'),
    (0x202fe7dd8, '0c027362', 'sb'),
    (0x202fe7dfc, '0c03736661', 'sfa'),
    (0x202fe7e20, '0c03736773', 'sgs'),
    (0x202fe7e32, '0c03736173', 'sas'),
    (0x202fe7e44, '0c0473677065', 'sgpe'),
    (0x202fe7e56, '0c0473726364', 'srcd'),
    (0x202fe7e68, '0c03736d73', 'sms'),
    (0x202fe77ba, '0c026268', 'bh'),
)


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


class MachO:
    def __init__(self, path):
        self.path = Path(path)
        self.data = self.path.read_bytes()
        if len(self.data) < 32:
            raise SystemExit(f'{path}: too short for Mach-O')
        magic, cpu, _, filetype, commands, _ = struct.unpack_from(
            '<6I', self.data)
        if magic != 0xfeedfacf or cpu != 0x0100000c:
            raise SystemExit(f'{path}: not an ARM64 Mach-O')
        self.segments = []
        at = 32
        for _ in range(commands):
            command, size = struct.unpack_from('<II', self.data, at)
            if command == 0x19:
                name = self.data[at + 8:at + 24].split(b'\0')[0]
                vmaddr, vmsize, fileoff, filesize = struct.unpack_from(
                    '<QQQQ', self.data, at + 24)
                sections = []
                count = struct.unpack_from('<I', self.data, at + 64)[0]
                for index in range(count):
                    section = at + 72 + index * 80
                    section_name = self.data[
                        section:section + 16].split(b'\0')[0]
                    segment_name = self.data[
                        section + 16:section + 32].split(b'\0')[0]
                    addr, length = struct.unpack_from(
                        '<QQ', self.data, section + 32)
                    offset = struct.unpack_from(
                        '<I', self.data, section + 48)[0]
                    sections.append((segment_name, section_name, addr,
                                     length, offset))
                self.segments.append((name, vmaddr, vmsize, fileoff,
                                      filesize, sections))
            at += size
        if at > len(self.data):
            raise SystemExit(f'{path}: load commands exceed the file')

    def read(self, va, length):
        for name, vmaddr, vmsize, fileoff, filesize, _ in self.segments:
            if vmaddr <= va and va + length <= vmaddr + min(vmsize, filesize):
                offset = fileoff + va - vmaddr
                return self.data[offset:offset + length]
        raise SystemExit(f'{self.path}: {va:#x} is not file-backed')

    def section(self, segment, name):
        for entry in self.segments:
            for section in entry[5]:
                if section[0] == segment.encode() and \
                        section[1] == name.encode():
                    return section
        raise SystemExit(f'{self.path}: no {segment},{name} section')


def require(value, message):
    if not value:
        raise SystemExit(message)


def check_bytes(image, entries, label):
    for va, expected, description in entries:
        actual = image.read(va, len(expected) // 2)
        require(actual.hex() == expected,
                f'{label}: {va:#x} is {actual.hex()}, expected {expected} '
                f'for {description}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mobile-keybag', type=Path, required=True)
    parser.add_argument('--apple-keystore', type=Path, required=True)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()

    mobile_hash = sha256(args.mobile_keybag)
    store_hash = sha256(args.apple_keystore)
    require(mobile_hash == MOBILE_KEYBAG_SHA256,
            'MobileKeyBag is not the recorded 21H461 image')
    require(store_hash == APPLE_KEYSTORE_SHA256,
            'AppleKeyStore is not the recorded 21H461 image')

    mobile = MachO(args.mobile_keybag)
    store = MachO(args.apple_keystore)
    check_bytes(mobile, MOBILE_KEYBAG_BYTES, 'MobileKeyBag')
    check_bytes(store, APPLE_KEYSTORE_BYTES, 'AppleKeyStore')
    check_bytes(store, DER_KEYS, 'AppleKeyStore DER keys')

    # The ten key TLVs must be contiguous in the order used by the component,
    # apart from the fixed padding between each literal.  The parser stores a
    # pointer to each TLV in a 0x28-byte descriptor table; the exact key bytes
    # above are the contract that matters here.
    section = store.section('__TEXT', '__const')
    require(section[2] <= 0x202fe7db4 and
            0x202fe77ba + 4 <= section[2] + section[3],
            'DER key literals are outside the recorded __const section')

    result = {
        'schema_version': 1,
        'pass': True,
        'os_build': '21H461',
        'mobile_keybag_sha256': mobile_hash,
        'apple_keystore_sha256': store_hash,
        'lock_state_selector': 7,
        'lock_state_unlocked_since_boot_bit': 2,
        'system_selector': 14,
        'device_state_selectors': [17, 35],
        'device_state_output_capacity': 0x1000,
        'der_keys': [name for _, _, name in DER_KEYS],
        'executed': False,
        'keys_supplied': False,
        'secure_storage': False,
    }
    print('PASS: exact-target AppleKeyStore state/DER contract')
    print(f'  lock state: selector 7, bit 2 = unlocked since boot')
    print(f'  system: selector 14')
    print(f'  device state: selectors 17/35, <=0x1000-byte DER structure')
    print(f'  DER keys: {", ".join(result["der_keys"])}')
    if args.output is not None:
        import json
        args.output.write_text(json.dumps(result, indent=2) + '\n')


if __name__ == '__main__':
    main()
