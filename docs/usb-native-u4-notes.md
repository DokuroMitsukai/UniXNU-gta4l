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

## Controller work remaining

1. Derive a 22H390 ABI fixture for `IOUSBDeviceController` (vtable slots,
   pure slots, instance size, constructor/destructor/metaclass bindings) and
   decide the subclass surface from 21H461 `AppleUSBXDCI` +
   `AppleSynopsysOTGDevice` disassembly.
2. Implement a minimal high-speed-only DWC3 `IOUSBDeviceController` subclass:
   register window at core + 0xc000 (`GSNPSID`, `GCTL`, `DCFG`, `DCTL`,
   `DEVTEN`, `GEVT*`, `DALEPENA`, `DEP*`), GIC SPI 287 through
   `armcpu_spi_attach`/`armcpu_spi_mask`, EP0 control transfers, endpoint
   enable/disable, one or two TRBs per endpoint, and explicit D-cache
   clean/invalidate around TRBs and transfer buffers (`FlushPoC_DcacheRegion`).
   Keeping cache maintenance in our subclass means stream `0x120` can stay on
   the firmware SMMU context (no SMMU writes needed).
3. Publish the controller as an IOService with the `configuration-string`
   `standardMuxOnly` property (as QcomDwc3 does) so configd's
   `USBDeviceConfiguration` creates the standard/Mux configuration and
   IOUSBDeviceFamily builds the device interface nub; AppleUSBDeviceMux then
   attaches for `USBDeviceFunction = AppleUSBMux`.
4. Hardware steps: enumerate `05ac:12ab` on a host, confirm device descriptor
   / configuration, see the Trust dialog and `lockdownd` pairing.

Deferred: AppleUSBDeviceNCM / AppleUSBEthernetDevice and their networking
dependencies; host mode; Type-C role switching (gta4l is USB 2.0 only and the
cable provider is the PMI632 charger path).
