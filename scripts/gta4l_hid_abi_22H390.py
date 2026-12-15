# SPDX-License-Identifier: BSD-2-Clause-Patent
"""The original IOHIDDevice that the vendored ShengHidInput NativeHidInput derives from, in the
gta4l iPadOS 18.7.12 (22H390) prelinked kernel. Values are the kernel's, not a kernel-build
artifact; shared by build-gta4l-hid-input.py and check-gta4l-hid-abi.py.

Measured from the 22H390 prelinked kernel: IOHIDFamily 2115.140.4.703.2 has the same
207-slot IOHIDDevice shape and 0xd0-byte instance as 17.7.11; only the addresses moved.
"""

VPTR = 0xfffffff005d64698                     # IOHIDDevice's vtable (the symbol __ZTV11IOHIDDevice is 16 bytes before)
SLOTS = 207                                   # an abstract device: 207 slots, slot 180 (newReportDescriptor) pure
BINDINGS = {'__ZN11IOHIDDeviceC2EPK11OSMetaClass': 0xfffffff004c7ae5c, '__ZN11IOHIDDeviceD2Ev': 0xfffffff004c7ae80,
            '__ZN11IOHIDDevice10gMetaClassE': 0xfffffff006be2960, '__ZTV11IOHIDDevice': VPTR - 16}
# IOHIDDevice's own implementations by vtable slot: the 18 IOService slots it overrides and its slots 168 to 206.
KEXT_SLOTS = {
    0: 0xfffffff004c7ae84, 1: 0xfffffff004c7ae88, 7: 0xfffffff004c7ae8c, 12: 0xfffffff004ca3608, 14: 0xfffffff004c7af68,
    21: 0xfffffff004c7aefc, 23: 0xfffffff004cab200, 76: 0xfffffff004c7c740, 81: 0xfffffff004c7c518,
    82: 0xfffffff004c7c524, 86: 0xfffffff004c7b228, 87: 0xfffffff004c7c530, 91: 0xfffffff004cab09c,
    92: 0xfffffff004c7de54, 93: 0xfffffff004c7df6c, 101: 0xfffffff004c7cb30, 132: 0xfffffff004c7e290,
    140: 0xfffffff004c7dfa4, 168: 0xfffffff004c7dbb0, 169: 0xfffffff004c7dbb8, 170: 0xfffffff004c7ccc8,
    171: 0xfffffff004c7e490, 172: 0xfffffff004c7e498, 173: 0xfffffff004c7e4a0, 174: 0xfffffff004c7e4a8,
    175: 0xfffffff004c7e4b0, 176: 0xfffffff004c7e4b8, 177: 0xfffffff004c7e4c0, 178: 0xfffffff004cab2f8,
    179: 0xfffffff004cab33c, 181: 0xfffffff004c7e4c8, 182: 0xfffffff004c7e568, 183: 0xfffffff004c7e69c,
    184: 0xfffffff004c7e8d0, 185: 0xfffffff004c7e8c0, 186: 0xfffffff004c7e8e4, 187: 0xfffffff004c7e9d4,
    188: 0xfffffff004c7eae4, 189: 0xfffffff004c7eb70, 190: 0xfffffff004c7eb8c, 191: 0xfffffff004c7eba4,
    192: 0xfffffff004c7ec68, 193: 0xfffffff004c7ec70, 194: 0xfffffff004c7ec90, 195: 0xfffffff004c7ecb0,
    196: 0xfffffff004c7ecb8, 197: 0xfffffff004c7ecc0, 198: 0xfffffff004c7f1a0, 199: 0xfffffff004c7f22c,
    200: 0xfffffff004c7e780, 201: 0xfffffff004c7f360, 202: 0xfffffff004c7f484, 203: 0xfffffff004caba28,
    204: 0xfffffff004c7f578, 205: 0xfffffff004c7fcbc, 206: 0xfffffff004c7fcc4}
OVERRIDES = [0, 1, 7, 12, 14, 21, 23, 76, 81, 82, 86, 87, 91, 92, 93, 101, 132, 140]
OWNED = [0, 1, 7, 14, 86, 87, 111, 171, 173, 180]   # NativeHidInput's own slots, as UniXNU's builder requires
# Instructions the kernel executes at the bound entry points: constructor with vtable store, handleStart's calls of
# slots 168 and 180, and handleReport forwarding the timestamp, report, type and options.
CODE = {0xfffffff004c7ae5c: 'fd7bbfa9fd03009193ec0094488700d008211a9108410091080000f9fd7bc1a8c0035fd6',
        0xfffffff004c7b410: '680240f908a142f9e00313aae10314aa00013fd640330036680240f908d142f9e1630091e00313aa00013fd6c0320035e00f40f9',
        0xfffffff004c7e518: '680240f9081543f9e00313aae20316aae30315aae40314aa00013fd6'}
