#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Build the gta4l U4 native USB device-controller archive for 22H390.

Generates the stand-in declaration of the original abstract
IOUSBDeviceController (235-slot vtable, 0x230-byte instance) and its absolute
bindings into the prelinked 22H390 kernelcache, then compiles
Gta4lUsbDevice.cpp against it.
"""
import hashlib
import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IN_TREE = ((ROOT / 'kits/XnuPrelink/native_prelink.py').is_file() and
           (ROOT / '.cache/xnu-work').is_dir())
PROBE = ('kits/gta4l/Gta4lUsbDevice.cpp' if IN_TREE
         else 'package/Gta4lUsbDevice.cpp')
WORK = 'build/gta4l-usb-device'
ARCHIVE = 'build/gta4l-usb-device/libGta4lUsbDevice.a'
FIXTURE = ROOT / 'scripts' / 'usb-device-22H390.json'
CXX_RECORD = ('build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/iokit/'
              'DEVELOPMENT/IOPlatformExpert.cpo.json')
CLASS = 'IOUSBDeviceController'
CLASS_LEN = len(CLASS)

# Slot 175..234: pure methods the concrete controller implements.
PURE = {
    175: ('void', 'deviceOffBus', '(uint32_t reason)'),
    177: ('void', 'goOnBus', '(bool on)'),
    179: ('bool', 'keepConfigurations', '()'),
    180: ('IOReturn', 'handleStallEndpoint', '(uint8_t ep, bool stall)'),
    181: ('IOReturn', 'handleAbortEndpoint', '(uint8_t ep)'),
    182: ('IOReturn', 'handleSetAddressPreStatusPhase', '(uint8_t address)'),
    183: ('IOReturn', 'handleSetAddressPostStatusPhase',
          '(uint8_t address, uint64_t extra)'),
    184: ('int', 'getConnectionSpeed', '()'),
    185: ('IOReturn', 'provideEndpointIDsForConfiguration',
          '(void *configuration, uint8_t *ids)'),
    186: ('IOReturn', 'prepareConfiguration', '(void *configuration)'),
    187: ('IOReturn', 'activateEndpoint',
          '(uint8_t address, uint8_t type, uint16_t maxPacketSize, '
          'uint8_t interval)'),
    188: ('IOReturn', 'deactivateEndpoint', '(uint8_t address)'),
    189: ('void *', 'allocateBuffer', '(uint32_t options, uint32_t size)'),
    192: ('bool', 'isEndpointStalled', '(uint8_t ep)'),
    193: ('IOReturn', 'resetEndpointDataToggle', '(uint8_t ep)'),
    199: ('IOReturn', 'forceReEnumeration', '()'),
    202: ('IOReturn', 'doRemoteWakeGated', '()'),
    228: ('IOReturn', 'ioGated', '(void *request)'),
}

# Named methods of the controller's own 168..234 slots that are still
# non-pure in the original but need a concrete override.
NAMED = {
    216: ('void', 'handleControlRequestState',
          '(uint32_t oldState, uint32_t newState)'),
    225: ('IOReturn', 'handlePlatformInterest',
          '(void *refCon, uint32_t messageType, IOService *provider, '
          'void *argument, uint64_t argSize)'),
}

# Named IOUSBDeviceController overrides of IOService slots.
OVERRIDES = {
    14: ('void', 'free', '()'),
    44: ('IOReturn', 'setProperties', '(OSObject *properties)'),
    86: ('bool', 'start', '(IOService *provider)'),
    87: ('void', 'stop', '(IOService *provider)'),
    117: ('IOReturn', 'callPlatformFunction',
          '(const OSSymbol *functionName, bool waitForFunction, void *param1, '
          'void *param2, void *param3, void *param4)'),
}
MANGLED_OVERRIDES = {
    14: f'__ZN{CLASS_LEN}{CLASS}4freeEv',
    44: f'__ZN{CLASS_LEN}{CLASS}13setPropertiesEP8OSObject',
    86: f'__ZN{CLASS_LEN}{CLASS}5startEP9IOService',
    87: f'__ZN{CLASS_LEN}{CLASS}4stopEP9IOService',
    117: f'__ZN{CLASS_LEN}{CLASS}20callPlatformFunctionEPK8OSSymbolbPvS3_S3_S3_',
}


def fail(message):
    raise SystemExit(f'gta4l usb device: {message}')


def compile_unit_flags(record):
    args = list(record['arguments'])
    index = 0
    flags = []
    while index < len(args):
        value = args[index]
        if value == '-c':
            index += 1
            continue
        if value == '-o':
            index += 2
            continue
        if value == record['file'] or value.endswith('.cpo'):
            index += 1
            continue
        flags.append(value)
        index += 1
    return flags


def main():
    fixture = json.loads(FIXTURE.read_text())
    plan_path = ROOT.parent / 'kernel' / 'kernel.json'
    slide = -0x1000000
    if plan_path.is_file():
        slide = int(json.loads(plan_path.read_text())['slide'])
    slots = [int(v, 16) + slide for v in fixture['slots']]
    if len(slots) != 235:
        fail('fixture must have 235 vtable slots')
    vtable = int(fixture['vtable'], 16) + slide
    bindings = {name: int(value, 16) + slide
                for name, value in fixture['bindings'].items()}
    out = ROOT / WORK
    out.mkdir(parents=True, exist_ok=True)

    decls = []
    for slot in range(168, 235):
        if slot in PURE:
            ret, name, args = PURE[slot]
            decls.append(f'  virtual {ret} {name}{args} = 0;')
        elif slot in NAMED:
            ret, name, args = NAMED[slot]
            decls.append(f'  virtual {ret} {name}{args};')
        else:
            decls.append(f'  virtual void opaque{slot}();')
    overrides = []
    for slot in sorted(OVERRIDES):
        ret, name, args = OVERRIDES[slot]
        overrides.append(f'  virtual {ret} {name}{args} APPLE_KEXT_OVERRIDE;')
    header = f'''// SPDX-License-Identifier: BSD-2-Clause-Patent
// Generated by scripts/build-gta4l-usb-device.py. Do not edit.
// The original abstract IOUSBDeviceController of the 22H390 kernel: same
// 0x230-byte instance and 235-slot virtual order, with its meta class and
// constructor bound to the prelinked kernel's own.
#pragma once
#include <IOKit/IOService.h>
#include <libkern/c++/OSMetaClass.h>
#include <stdint.h>

class OSSymbol;

class {CLASS} : public IOService {{
  OSDeclareAbstractStructors({CLASS})
 public:
{chr(10).join(overrides)}
{chr(10).join(decls)}
  unsigned char originalPrivate[0x230 - sizeof(IOService)];
}};
'''
    (out / 'OriginalUsbDeviceControllerABI.h').write_text(header)

    assembly = [
        f'.globl __ZTV{CLASS_LEN}{CLASS}\n'
        f'.set __ZTV{CLASS_LEN}{CLASS}, {vtable - 16:#x}\n',
        f'.globl __ZN{CLASS_LEN}{CLASS}10gMetaClassE\n'
        f'.set __ZN{CLASS_LEN}{CLASS}10gMetaClassE, {bindings["metaClass"]:#x}\n',
        f'.globl __ZN{CLASS_LEN}{CLASS}C2EPK11OSMetaClass\n'
        f'.set __ZN{CLASS_LEN}{CLASS}C2EPK11OSMetaClass, {bindings["constructor"]:#x}\n',
        f'.globl __ZNK{CLASS_LEN}{CLASS}12getMetaClassEv\n'
        f'.set __ZNK{CLASS_LEN}{CLASS}12getMetaClassEv, {slots[7]:#x}\n',
    ]
    for slot, name in MANGLED_OVERRIDES.items():
        assembly.append(f'.globl {name}\n.set {name}, {slots[slot]:#x}\n')
    for slot in range(168, 235):
        if slot in PURE or slot in NAMED:
            continue
        assembly.append(
            f'.globl __ZN{CLASS_LEN}{CLASS}9opaque{slot}Ev\n'
            f'.set __ZN{CLASS_LEN}{CLASS}9opaque{slot}Ev, {slots[slot]:#x}\n')
    # Helpers the Apple controller subclasses call on the base object.
    helpers = {
        'gta4l_usbdev_start_stack': bindings['startStack'],
        'gta4l_usbdev_publish': bindings['publish'],
        'gta4l_usbdev_reset_device': bindings['resetDevice'],
        'gta4l_usbdev_complete_request': bindings['completeRequest'],
        'gta4l_usbdev_ctrl_reset': bindings['ctrlReset'],
        'gta4l_usbdev_ctrl_input_setup': bindings['ctrlInputSetup'],
        'gta4l_usbdev_ctrl_process_setup': bindings['ctrlProcessSetup'],
        'gta4l_usbdev_ctrl_input_data': bindings['ctrlInputData'],
        'gta4l_usbdev_iface_setting_count': bindings['ifaceSettingCount'],
        'gta4l_usbdev_iface_endpoint_count': bindings['ifaceEndpointCount'],
        'gta4l_usbdev_iface_endpoint_desc': bindings['ifaceEndpointDesc'],
        'gta4l_usbdev_desc_direction': bindings['descDirection'],
        'gta4l_usbdev_desc_field34': bindings['descField34'],
        'gta4l_usbdev_desc_field58': bindings['descField58'],
        'gta4l_usbdev_update_descriptor': bindings['updateDescriptor'],
    }
    for name, address in helpers.items():
        assembly.append(f'.globl _{name}\n.set _{name}, {address:#x}\n')
    (out / 'original-bindings.S').write_text(''.join(assembly))

    source = ROOT / PROBE
    if not source.is_file():
        fail(f'missing source {source}')
    entry = ROOT / CXX_RECORD
    if not entry.is_file():
        fail(f'missing compile record {entry}')
    unit = json.loads(entry.read_text().strip().rstrip(','))
    flags = compile_unit_flags(unit)
    objs = []
    for src, obj in ((source, out / 'Gta4lUsbDevice.o'),
                     (out / 'original-bindings.S', out / 'original-bindings.o')):
        if src.suffix == '.S':
            subprocess.run(['clang', '-c', '--target=arm64-apple-ios18.0',
                            str(src), '-o', str(obj)], check=True)
        else:
            subprocess.run(flags + ['-c', str(src), '-o', str(obj),
                                    '-I', str(out)],
                           cwd=unit['directory'], check=True)
        objs.append(obj)
    subprocess.run(['llvm-objcopy',
                    '--globalize-symbol=__GLOBAL__sub_I_Gta4lUsbDevice.cpp',
                    '--remove-section=__DATA,__mod_init_func',
                    str(out / 'Gta4lUsbDevice.o')], check=True)
    archive = ROOT / ARCHIVE
    archive.unlink(missing_ok=True)
    subprocess.run(['llvm-ar', 'rcs', str(archive)] +
                   [str(o) for o in objs], check=True)
    report = {
        'sources': [source.name, 'OriginalUsbDeviceControllerABI.h', 'original-bindings.S'],
        'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
        'archive_sha256': hashlib.sha256(archive.read_bytes()).hexdigest(),
        'slide': slide,
        'runtime_qualified': False,
    }
    (out / 'build-report.json').write_text(json.dumps(report, indent=2) + '\n')
    print(f'built {archive} sha256 {report["archive_sha256"]}')


if __name__ == '__main__':
    main()
