# U4 native Apple USB stack on gta4l (iPadOS 18.7.12, 22H390)

Goal: the tablet enumerates to a host as Apple's usbmux device (`05ac:12ab`)
using Apple's own IOUSBDeviceFamily / AppleUSBDeviceMux / lockdownd, so the
host can show the Trust dialog and pair. Source of truth for the roadmap is
[usb-and-recovery-reboot-plan.md](usb-and-recovery-reboot-plan.md).

## What 22H390 ships

The stock 22H390 kernelcache contains (prelink info, 228 kexts):

| Bundle | Size | Notes |
| --- | --- | --- |
| `com.apple.iokit.IOUSBDeviceFamily` | 19,132 B | `IOUSBDeviceController` base class and `IOUSBDeviceConfigurator` personalities matching `IOPropertyMatch` `ConfigurationType` = `standardBringup`, `ncmBringup`, `ncmAuxBringup`, `iBridgeBringup`. Depends on `com.apple.driver.usb.AppleUSBCommon`. |
| `com.apple.driver.usb.AppleUSBCommon` | 2,591 B | Shared helpers; no personality. |
| `com.apple.driver.AppleUSBDeviceMux` | 6,502 B | `AppleUSBDeviceMux` personality on `IOUSBDeviceInterface` with `USBDeviceFunction = AppleUSBMux`. Depends only on IOUSBDeviceFamily + kpi. |
| `com.apple.driver.AppleUSBDeviceNCM` | 4,418 B | Optional network; also needs `com.apple.driver.usb.networking` and IONetworkingFamily. |
| `com.apple.driver.AppleUSBEthernetDevice` | 4,578 B | Optional network; needs IONetworkingFamily. |
| `com.apple.driver.AppleSynopsysOTGDevice` | 16,576 B | Concrete controller for the T7000 Synopsys OTG (DWC2) block; matches `AppleEmbeddedUSBNub` `usb-device,t7000`. Not usable for the SM6115 DWC3 register map. |

`com.apple.driver.AppleUSBXDCI` does not exist in 22H390 (it exists in
21H461, 34,936 B). 18.7.12 must therefore provide its own
`IOUSBDeviceController` subclass over the DWC3 device-mode programming model
already working in U2 (`package/Gta4lUsbCore.{h,c}`).

## Preliminary 22H390 class facts (stock cache, arm64 non-PAC)

Read from the prelinked kernelcache `out/ipsw/22H390/kernelcache.decompressed`:

- `IOUSBDeviceFamily`: `__TEXT` `0xfffffff005383ac0` (0x4abc), `__TEXT_EXEC`
  `0xfffffff006174000` (0x1a288), `__DATA_CONST` `0xfffffff006e89c80`
  (0x4378), `__DATA` `0xfffffff007bf7800` (0x2e0).
- Candidate class vtables in that data segment: `0xfffffff006e8c2e0`
  (235 pointer slots, 18 entries equal `___cxa_pure_virtual` = 0xfffffff0078009d8)
  and `0xfffffff006e8d028` (168 slots = IOService base).
- `AppleSynopsysOTGDevice`: `__TEXT` `0xfffffff005473b40`, `__TEXT_EXEC`
  `0xfffffff006586000`, `__DATA_CONST` `0xfffffff006ef3900` (0x16a0);
  candidate concrete vtable at `0xfffffff006ef4458` (256 slots, 5 pure),
  `0xfffffff006ef3ba0` (257 slots).
- No per-kext symbol table survives in the stock cache (`LC_SYMTAB` empty).
  Method roles must be recovered by disassembly (as with
  `scripts/derive-gta4l-legacy-display-abi.py`) or by comparing the 21H461
  `AppleUSBXDCI` subclass.

## Prerequisites already landed for U4

- ADT identity: 17 `[payload.adt] chip_id = "8011"` (iPad7,1), 18 override
  `chip_id = "8010"` (iPad7,11); `/chosen` `board-id` 12/28 and
  `security-domain` 1 through `[adt.chosen.u32]` / the 18 override.
- Lock state 3 in the 18 defaults: `aks-sls=3`.
- Union root fsid: `patches/xnu/gta4l-union-statfs-fsid.patch` in both 18
  series (same rule as `native-union-statfs-fsid.patch` on newer xnu).
- 18 prelink roots add `com.apple.iokit.IOUSBDeviceFamily` and
  `com.apple.driver.AppleUSBDeviceMux` (AppleUSBCommon arrives as a
  dependency); still inert without a controller subclass.

## Controller progress

- The 22H390 `IOUSBDeviceController` fixture and generated subclass compile
  and link: `Gta4lUsbDevice` has the 235-slot vtable, starts through base
  slot 86, and registers with `standardBringup`.
- Base `start` must be followed by Apple's publish helper
  `0xfffffff0061820bc` (bound as `gta4l_usbdev_publish`); it creates the
  string table `[self+0x138]`, control request `[self+0x1b8]`, and publishes
  the device. Without it the next configurator/createUSBDevice path crashed
  on the null string table.
- With publish fixed, `IOUSBDeviceConfigurator::start` accepts the controller
  and logs `controller->createUSBDevice()=0x00000000` (an `IOReturn` success,
  not a pointer). `AppleUSBDeviceMux` then instantiates and calls
  `allocateBuffer(options, size)` (slot 189, two arguments only; the mask is
  derived by the controller from `[this+0x1c0]` and passed as
  `inTaskWithPhysicalMask(kernel_task, options | 0x20, size, -(uint64_t)cline)`).
  Slot 185 takes `(interfaces, uint8_t *ids)`, slot 186 takes the
  configuration, and slot 187 takes `(address, type, maxPacketSize, interval)`.
- Mux calls `allocateBuffer(0x2, 32768)` for its write buffers; returning null
  logs `allocateUSBWriteBuffers() failed to allocate write IO buffer 0`.
  The next build returns a contiguous `IOBufferMemoryDescriptor` and also
  initializes `com.apple.driver.usb.AppleUSBCommon` before the family/Mux kexts.

## Controller implementation (Gens 98–131)

- ABI: `scripts/usb-device-22H390.json` and `scripts/build-gta4l-usb-device.py`
  bind the 235-slot abstract `IOUSBDeviceController` vtable, meta class,
  constructor and controller helpers; `package/Gta4lUsbDevice.cpp` implements
  `Gta4lUsbDevice : IOUSBDeviceController`.
- Startup order: initialise `com.apple.driver.usb.AppleUSBCommon`,
  `com.apple.iokit.IOUSBDeviceFamily` and `com.apple.driver.AppleUSBDeviceMux`
  CPP via `OSKext::lookupKextWithIdentifier` + `OSRuntimeInitializeCPP` before
  `OSMetaClass::preModLoad`/`postModLoad` of our class. Create the
  `usb-drd0` platform nub with vendor/product `0x05ac`/`0x12ab`,
  strings, versions, attributes `0xc0` and `configuration-string=standardBringup`
  behind `gta4l-usb-stack=1`; attach/start the controller and call Apple's
  publish helper `gta4l_usbdev_publish` (`0xfffffff0061820bc`). It creates the
  string table `[self+0x138]`, the control request `[self+0x1b8]`, and exposes
  the service that `IOUSBDeviceConfigurator` and `AppleUSBDeviceMux` use.
- Workloop rule: `IOUSBDeviceController::start` creates its command gate on
  `getWorkLoop()`, and `AppleUSBDeviceMux` runs on the same workloop. Mux
  `bmsRetain`/`bmsRelease` assert `IOWorkLoop::onThread()`; completion callbacks
  must therefore execute on that workloop thread. A separate hardware polling
  thread panics in `AppleUSBDeviceMux::freeBufferList` → `bmsRelease` when a
  session-attached `USBWriteBuffer` completes. Handing completions over with
  `IOInterruptEventSource` or an `IOCommandGate` action still either runs on
  the caller thread or deadlocks when base control processing holds the
  workloop gate (`SET_CONFIGURATION 0`). The implementation instead polls all
  DWC3 events from an `IOTimerEventSource` created with
  `kIOTimerEventSourceOptionsPriorityWorkLoop` and added to the controller
  workloop; its action re-arms 1 ms and calls `u4_poll_events()` on the
  workloop thread. No separate U4 hardware thread exists.
- DWC3 device mode: SM6115 DWC3 at core + `0xc000`; QSCRATCH UTMI/VBUS select
  in `Gta4lUsb.c`; explicit D-cache clean/invalidate for TRBs and bounce buffers
  (`FlushPoC_DcacheRegion`/`dc ivac`), leaving SMMU stream `0x120` untouched.
  EP0 control transfers use the base control request and
  `gta4l_usbdev_ctrl_*` helpers; bulk ep2 OUT and ep3 IN use one active request
  per endpoint plus a 16-entry pending ring because `AppleUSBDeviceMux` queues
  two bulk-IN writes back-to-back (for example a 4-byte header then a 297-byte
  response, producing 40-byte and 333-byte USB packets). `allocateBuffer`
  returns an `IOBufferMemoryDescriptor` with physical mask from `[this+0x1c0]`;
  Mux allocates two 32 KiB write buffers.
- Lockdownd: `disable-jobs` defaults include
  `com.apple.locationd,com.apple.identityservicesd,com.apple.fairplayd.A2`.
  `fairplayd.A2` otherwise leaves lockdownd blocked in a timeout-less MIG call
  to `fairplayd.A2` (MIG IDs 1200–1203); no `FairPlayIOKit` prelink root is
  needed. `AppleUSBDeviceMux` sends `lockdownd`'s QueryType response and the
  host usbmuxd/lockdownd path stays alive.
- Required identity prerequisites remain: ADT chip-id `8010` (iPad7,11),
  `/chosen` board-id 28 and security-domain 1, `aks-sls=3`, the union statfs
  fsid patch, and the prelink roots for IOUSBDeviceFamily/AppleUSBDeviceMux.
- Host-triggered recovery (Gen 131): lockdownd's `EnterRecovery` calls
  `IORegistryEntrySetCFProperty("auto-boot", CFData("false"))` on
  `IODeviceTree:/options` before `reboot3(0)`. `IODTPlatformExpert::createNub`
  was replacing the published `/options` `IODTNVRAM` with an `IOPlatformDevice`
  nub, so the write was denied by sandbox class and `setProperties` was
  unsupported; the 18-only `gta4l-options-nvram.patch` skips the `options` nub.
  `package/Gta4lReset.c` reads `auto-boot` through `PEReadNVRAMProperty`; the
  `gta4l-reset.patch` `reboot_kernel` hook forces `RB_QUICK` while it is
  `false`, and `r1_halt_restart` treats the cached flag as recovery armed so
  the existing PON spare + IMEM cookie + PSCI reset lands in TWRP.

## Hardware verification

- Gen 128 (`u4ab`, kernel `9f7a7968…`) enumerated on the host as `05ac:12ab`
  with `AppleUSBDeviceMux` active; 514 completion-request logs matched 514
  completion-done logs, host `usbmuxd` connected (`v2.0`), and `idevice_id -l`
  listed the device on 11 polls. `idevicepair pair` reached `Please accept the
  trust dialog on the screen` and the host `ideviceinfo -k DeviceName` returned
  `iPad`.
- Gen 129 (`u4ac`, same kernel with `gta4l-usb-return=600`) showed the Trust
  dialog after the display came up; after the owner tapped Trust,
  `idevicepair pair` returned `SUCCESS: Paired`, `idevicepair validate`
  returned `SUCCESS: Validated pairing`, the host pair record was written, and
  `ideviceinfo` (full and `-s`) reported `DeviceName: iPad`,
  `ProductType: iPad7,11`, `ProductVersion: 18.7.12`, `BuildVersion: 22H390`,
  `TrustedHostAttached: true`, `ActivationState: Activated`.
- Gen 130 (`u4ad`, kernel `aaeb91a0…`) removes all temporary per-transfer,
  packet, Mux dump and property/log-flusher instrumentation and the Mux
  `DebugLevel=9` override, retaining only error/lifecycle logs and the
  workloop-timer architecture. Gates pass (`check-gta4l-boot-image`,
  `check-gta4l-embedded-kernel`, HID ABI, log window, boot-args, pairing, USB,
  reset, battery, reboot-probe, panic-format); 17.7.11 rebuilds byte-identical
  kernel `bfc3f49b…`. On Gen 130 the host enumerated the cleaned image, `idevicepair validate` succeeded, `ideviceinfo -k TrustedHostAttached` returned `true`, `-k DeviceName` returned `iPad` and `-k ProductType` returned `iPad7,11` in 1.5 s each. On the later Gen 131 cold boot, host `usbmuxd` rejected the saved pair record and the tablet required a fresh Trust tap.
- Gen 131 (`u4ae`, kernel `5faf89ac…`, AMFI `e4b16bc5…`, payload kernel
  `3b038264…`, BOOT `e6731a40…`) fixes `/options` to remain `IODTNVRAM` and
  routes `EnterRecovery` through the R1 reset. After the owner tapped Trust,
  `idevicepair validate` succeeded, `ideviceenterrecovery` printed
  `Device is successfully switching to recovery mode.` (`rc=0`), and TWRP
  came back 32 s later. The complete log generation 131 (311 blocks, 213,906 B,
  0 missing/torn) records the NVRAM write `auto-boot as data with size 0x5`,
  `GTA4L-R1 auto-boot off`, `GTA4L-R1 halt type=1 armed=1`, the PON/IMEM
  readbacks and `reset recovery=1`; `GTA4L-USB auto return armed 600 s` shows
  the timer was not reached. TWRP battery: 98%, 4,320,000 uV, -136,261 uA,
  Charging, 7,063,000.

Deferred: AppleUSBDeviceNCM / AppleUSBEthernetDevice and their networking
dependencies; host mode; Type-C role switching (gta4l is USB 2.0 only and the
cable provider is the PMI632 charger path).
