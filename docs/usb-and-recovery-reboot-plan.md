# gta4l USB Data, Charging Integration, and Reboot-to-Recovery Plan

Status: docs-only audit and architecture plan (`[S]` source/DT/binary verified, `[C]` derived conclusion, `[H]` prior hardware observation, `[U]` unresolved pending probe). No code, build config, or device state was modified for this document. Scope is `ipados-18.7.12-22H390` first; 17.7.11 follows once 18 is finished. Recovery-entry implementation (stage R1 and the reset reads from U0) is deferred.

Cross-references: [battery-charging-audit.md](battery-charging-audit.md), [pmic-audit.md](pmic-audit.md), [firmware-handoff.md](firmware-handoff.md), [log-capture-audit.md](log-capture-audit.md), [flashing.md](flashing.md), [ipados-18.7.12-migration-plan.md](ipados-18.7.12-migration-plan.md).

---

## 1. Executive Summary & `sheng` vs. `gta4l` Architectural Delta

### Three Decisive Findings

1. **`gta4l` is USB 2.0 High-Speed only (`QUSB2`), much simpler than `sheng` (`[S]`/`[C]`):**
   Upstream `UniXNU/QcomDwc3` targets SM8550 (`sheng`), which requires an eUSB2 PHY, PM8550B SPMI repeater, QMP USB3 SuperSpeed combo PHY, PS5169 I2C retimer, RPMh RSC/cmd-db votes, and ADSP GLINK UCSI role negotiation. On SM6115 (`gta4l` / `gta4lwifi`), the Type-C receptacle is wired for **USB 2.0 only** (`maximum-speed = "high-speed"` in `limonabisi/linux-gta4l` `sm6115-samsung-gta4l.dts:720-723`), with a CMOS `qcom,qusb2phy` at `0x01613000` (`[S]`). No eUSB2 repeater, QMP SuperSpeed bring-up, retimer, or UCSI stack is needed for USB data (`[C]`).
2. **Critical `21H461` (`17.7.11`) vs. `22H390` (`18.7.12`) kernelcache split (`[S]`/`[C]`):**
   Inspecting the decompressed IPSW kernelcaches directly proves:
   - `ipados-17.7.11-21H461` (`iPad7,1`, `T8011`) **includes** `com.apple.driver.AppleUSBXDCI`, `com.apple.driver.usb.AppleUSBXHCI`, `IOUSBDeviceFamily`, `AppleUSBDeviceMux`, `AppleUSBDeviceNCM`, `AppleUSBEthernetDevice`, and `IOUSBHostFamily` (`[S]`).
   - `ipados-18.7.12-22H390` (`iPad7,11`, `T8010`, the last non-PAC `arm64` iPadOS 18 target) has **zero `AppleUSBXDCI`** and **zero `AppleUSBXHCI`** symbols/bundles (`[S]`). Its built-in device controller driver is `AppleSynopsysOTGDevice` (DWC2), though `com.apple.iokit.IOUSBDeviceFamily` (`IOUSBDeviceController`), `AppleUSBDeviceMux`, `AppleUSBDeviceNCM`, `AppleUSBEthernetDevice`, and `IOUSBHostFamily` (`EHCI`/`OHCI`) are present (`[S]`).
   - **Design consequence (`[C]`):** Split USB data into **Track 1** (minimal standalone DWC3 USB 2.0 CDC-ACM serial gadget for `scripts/debug_terminal.py`, working identically on both 17 and 18 without Apple USB kexts or pairing) and **Track 2** (native Apple `usbmux`/`lockdownd`: subclass `AppleUSBXDCI` on `21H461`, or subclass `IOUSBDeviceController` directly on `22H390`).
3. **Two verified SM-T505N / SM-T500 reboot-to-recovery paths (`[S]`):**
   Samsung ABL on `gta4l` lacks Qualcomm `fastboot boot`; the flashing and log-pull environment is TWRP on `RECOVERY` (`docs/log-capture-audit.md:30,62`). Two recovery-entry paths exist:
   - **Path A (recommended, zero eMMC writes):** Write PM6125 PON `QPNP_PON_SOFT_RB_SPARE` (`0x088f`) + IMEM `restart_reason` (`0x0c12565c = 0x77665502`) and call `PSCI SYSTEM_RESET` (`0x84000009`), matching LineageOS `msm-poweroff.c:529-532` and `qpnp-power-on.c:374-380` (`[S]`).
   - **Path B (proven fallback on `gta4l`, zero SPMI writes):** Write Android BCB (`"boot-recovery"`) to `p46 misc` (`LBA 0x153400..0x153bff`) and call `PSCI SYSTEM_RESET`, matching `limonabisi/u-boot-gta4l` (`[S]`), subject to an explicit `docs/flashing.md` Rule 1 exception.

### Hardware & Stack Comparison

| Subsystem | Upstream `sheng` (SM8550, iPadOS 27 `24A446`) `[S]` | Target `gta4l` / `gta4lwifi` (SM6115, `21H461` & `22H390`) `[S]`/`[C]` |
| --- | --- | --- |
| USB controller | DWC3 at `0x0a600000`, Apple window `+0xc000`, QSCRATCH `+0xf8800`, GIC INTID `165` | `usb0: ssusb@4e00000`, window `0x04e0c000`, QSCRATCH `0x04ef8800`, DWC3 SPI `0xff` (INTID `287`) `[S]` |
| PHY & max speed | eUSB2 + PM8550B repeater + QMP USB3 combo + PS5169 retimer (USB 3 `10 Gbps`) | `qusb_phy0@0x01613000` (`qcom,qusb2phy`, UTMI/CMOS) only; board wired for USB 2.0 HS (`480 Mbps`) `[S]` |
| Rail control | RPMh RSC (`0x17a20000`) + `cmd-db` (`0x81c60000`) | RPM-SMD (`pm6125_l4a`, `pm6125_l12a`, `pm6125_l15a`) `[S]`; check UEFI EBS handoff state first `[U]` |
| SMMU | `0x15000000` stream `0x40`, stage-1 WB-ISH identity context | `apps_smmu@0x0c600000` (`qcom,qsmmu-v500`) stream `0x120`, `qcom,gsi-disable-io-coherency` `[S]` |
| Cable role & charging | ADSP GLINK `qcom_battmgr` + UCSI + MiPPS (`ShengChargeAuth.c`) | Direct SPMI PMI632 SMB5 (`USID 2`) + I2C CW2017 (`0x63`); no ADSP battmgr, no PD PHY, no UCSI `[S]` |
| Apple USB kexts | `AppleUSBXDCI` + `AppleUSBXHCI` (`arm64e` PAC ABI fixtures) | `21H461`: `AppleUSBXDCI` + `AppleUSBXHCI` (non-PAC `arm64`); `22H390`: **no `AppleUSBXDCI`/`XHCI`**, only `IOUSBDeviceController` `[S]` |
| Automated return target | PMIC SDAM PPID `0x071:0x48 = 2` -> ABL Fastboot (`BootReset.c`) | PM6125 PON `0x088f` + IMEM `0x0c12565c = 0x77665502` (or `p46 misc` BCB) -> TWRP `RECOVERY` `[S]`/`[C]` |

---

## 2. How Upstream `UniXNU` and `sheng` Implement USB, Charging, and Reset

### 2.1 USB Data (`UniXNU/docs/porting/usb.md`, `UniXNU/QcomDwc3`, `UniXNU-sheng/package/UsbProbe.cpp`) `[S]`

- **Board probe & deferred registration (`UsbProbe.cpp`):** Gated by `usb=1`. A worker thread brings up clocks/resets/PHYs/SMMU (`qcom_dwc3_bring_up()`), loads Apple's controller kext(s) via `OSKextLoadKextWithIdentifier()`, runs `OSMetaClass::preModLoad` -> static constructors -> `OSMetaClass::postModLoad`, and publishes the provider nub (`qcom_dwc3_publish()`).
- **Provider & interrupt bridge (`QcomDwc3.cpp` `QcomDwc3Nub`):** Subclasses `IOService`, attaches device memory (`kCore + 0xc000`, `0x1000` bytes), routes the GIC SPI through `armcpu_spi_attach` / `armcpu_spi_mask`, and publishes `usb-drd0` with `"configuration-string" = "standardMuxOnly"`, `"u1-init-disable"`, and `"u2-init-disable"`.
- **Apple class integration & cache coherence (`QcomDwc3.cpp`):**
  - `AppleUSBXDCI` performs **no DMA cache maintenance**, so `QcomDwc3` assigns the controller's SMMU stream a stage-1 identity-mapped context with write-back inner-shareable (`WB-ISH`) memory attributes rather than leaving it in bypass.
  - Key `AppleUSBXDCI` overrides on `sheng`: `XDCI_KEEP_CONFIGURATIONS()` (slot 179 returning `false` because no `IOPort` transport object exists), `XDCI_TRANSPORT_ACTIVE()` returning `true`, `XDCI_POWER_ON()`/`OFF()` toggling QSCRATCH VBUS override, and `XDCI_PARAMETERS()` setting 1 event buffer/interrupter.
  - Prelink roots in `sheng` `board.toml`: adds USB device/host families alongside existing roots; ABI bindings come from kernelcache JSON fixtures (`scripts/gen-usb27-abi.py`, `gen-usb27-host-abi.py`).
- **Host pairing requirements (`UniXNU/docs/porting/usb.md#5`):** Requires matching `chip-id`, `board-id`, and `security-domain` (mismatch causes Mac to ask for software update), `aks-sls=3` (prevents passcode prompt after Trust), and XNU patch `native-union-statfs-fsid` (prevents silent `UserDeniedPairing` without dialog).
- **Live host tooling (`UniXNU/scripts/debug_terminal.py`):** Attaches over USB CDC using exact `(vid, pid, serial_number)` matching (`matching_ports()`), streams continuous kernel logs, dispatches bounded diagnostic commands (`info`, `uptime`, `usb`, `logs`), captures screens/shell, and sends `reboot.fastboot` / `reboot.status`.

### 2.2 Charging (`UniXNU/docs/porting/power.md`, `ShengBattery.cpp`, `ShengBattmgr.c`) `[S]`

- `sheng` delegates both PD/PPS/MiPPS charging policy and UCSI Type-C notifications to its ADSP `pmic_glink` firmware (`qcom_battmgr`). `ShengBattery.cpp` pushes VBUS online state to USB (`qcom_dwc3_vbus(int)`) and polls UCSI over GLINK (`qcom_ucsi_*`).
- As audited in [battery-charging-audit.md](battery-charging-audit.md), SM6115 has **no** ADSP `battmgr` and **no** PD PHY (`qcom,qpnp-pdphy`). All USB-side charging state on `gta4l` comes directly from PMI632 USID `2` SMB5/Type-C SPMI registers, paired with CellWise CW2017 (`0x63` on `qupv3_se2_i2c`) for SoC/VCELL/temp.

### 2.3 Reboot, Filesystem Sync, and Unattended Return (`BootReset.c`, `BootResetCore.h`, `BootPower.h`, `BootLog.c`) `[S]`

Upstream `UniXNU-sheng` separates reset logic cleanly into four pieces that map directly to `gta4l`:

1. **Pure-C register core with host unit tests (`BootResetCore.h`):** Isolates SPMI arbiter version checks, APID discovery, EE ownership checks (`cnfg + 4*apid`), and read-modify-write + readback verification of the reboot-reason byte so a host test harness can validate all failure codes before touching hardware.
2. **Board SPMI + PSCI implementation (`BootReset.c`, `BootPower.h`):**
   - Uses `ml_io_map_unmappable(..., 7 /* VM_WIMG_IO */)` for temporary MMIO windows; **never** unmaps permanent `ml_io_map()` mappings (which panics `kmem_free` under lock).
   - Probes `PSCI_VERSION` (`0x84000000`) and `PSCI_FEATURES` (`0x8400000a`) for `SYSTEM_OFF` (`0x84000008`) and `SYSTEM_RESET` (`0x84000009`).
   - Installs `PE_halt_restart` via atomic CAS (`boot_reset_install_platform()`) so normal OS shutdown/restart uses PSCI.
   - Refuses to write the reboot reason if the target APID's EE owner != `0`, leaving hardware untouched on refusal.
   - Supports **pre-arming** (`boot_reset_mark_bootloader()`) early on timed/unattended boots so even a watchdog bite or hard reset returns to the service environment.
3. **Clean sync before reset (`BootLog.c:448-451`):** Triggers orderly reboot with `reboot_kernel(0 /* RB_AUTOBOOT */, ...)` instead of raw reset whenever userspace/APFS is running, ensuring disks and persistent log buffers sync before PSCI reset fires.
4. **Timed auto-return (`autoreset` / `arm-sheng-recovery-return.py`):** In XNU, a deadline timer flushes `BootLog`, marks the return reason, and calls `reboot_kernel(RB_AUTOBOOT)`. On the recovery side, `arm-sheng-recovery-return.py` keeps an ADB timer running while in recovery.

---

## 3. SM6115 (`gta4l`) USB Hardware Specification

All addresses below come directly from the captured SM-T505N live device tree (`device-dump/private/gta4l-dump/live.dts`), DTBO (`gta4l-entry13.dts`), LineageOS SM6115 clock driver (`gcc-bengal.c`), Arch/pmOS DTS (`sm6115-samsung-gta4l.dts`), and `Mu-Silicium/Platforms/Samsung/gta4lPkg` `[S]`.

### 3.1 Controller, Clocks, Resets, PHY, and SMMU

| Block | Base / Offset | Verified Values & Notes | Source `[S]` |
| --- | --- | --- | --- |
| DWC3 (`usb0: ssusb@4e00000`) | `0x04e00000` (`0x100000`) | Core regs `0x04e00000..0x04e0cd00`; global/Apple window `+0xc000` (`0x04e0c000`); `GSNPSID` `+0xc120`; QSCRATCH `+0xf8800` (`0x04ef8800`) | `live.dts:5757-5790` |
| USB Interrupts | GICv3 SPIs | DWC3 core SPI `0xff` (INTID `287`); wrapper `pwr_event` SPI `0x12e` (`302`), `ss_phy` `0x1a6` (`422`), `hs_phy` `0x104` (`260`) | `live.dts:5767,5791` |
| SMMU (`apps_smmu`) | `0x0c600000` (`0x80000`), SID `0x120` | `qcom,qsmmu-v500`, `qcom,skip-init`, 3-level tables; `usb0` `iommus = <&apps_smmu 0x120 0>`; `qcom,gsi-disable-io-coherency` | `live.dts:5761,5780,8944` |
| GCC Base & GDSC | `0x01400000`; GDSC `+0x1a004` | `gcc_usb30_prim_gdsc` (`0x0141a004`); bit 0 `SW_COLLAPSE`, bit 31 `PWR_ON` | `live.dts:5643` |
| GCC BCR Resets | `0x01400000 + offset` | `GCC_USB30_PRIM_BCR` `+0x1a000`, `GCC_QUSB2PHY_PRIM_BCR` `+0x1c000`, `GCC_USB_PHY_CFG_AHB2PHY_BCR` `+0x1d000` (must write `1` then explicit `0`) | `gcc-bengal.c:3755-3761` |
| GCC RCGs | `0x01400000 + offset` | `master_clk_src` `+0x1a01c` (`133.33 MHz` / HS `66.67 MHz`); `mock_utmi_clk_src` `+0x1a034` (`19.2 MHz`, postdiv `+0x1a04c`); `phy_aux_clk_src` `+0x1a060` | `gcc-bengal.c:820,1790-1850`; `live.dts:5775-5776` |
| GCC Branch Clocks | `0x01400000 + offset` | `master` `+0x1a010`, `sleep` `+0x1a014`, `mock_utmi` `+0x1a018`, `phy_com_aux` `+0x1a054`, `phy_pipe` `+0x1a058` (`BRANCH_HALT_SKIP`), `aggre_axi` `+0x1a080`, `cfg_noc_axi` `+0x1a084`, `ahb2phy_usb` `+0x1d008`, `clkref` `+0x9f000` | `gcc-bengal.c:1907,2500,3202,3356-3448` |
| QUSB2 PHY (`qusb_phy0`) | `0x01613000` (`0x180`) | `qcom,qusb2phy`, `phy_type = "utmi"`, `cmos`; aux: `tcsr_clamp_dig_n_1p8` `0x003cb250`, `tune2_efuse_addr` `0x01b40258` (bits `28:25`, corr `-8`), `eud_enable_reg` `0x01612000` | `live.dts:5837-5857` |
| QUSB2 PHY Rails | PM6125 RPM-SMD LDOs | `pm6125_l4a` (`vdd` ~0.925–0.97 V), `pm6125_l12a` (`vdda18` 1.8 V), `pm6125_l15a` (`vdda33` ~3.1 V) | `live.dts:1317,1485,1548,5841`; `sm6115-samsung-gta4l.dts:730` |

### 3.2 Board QUSB2 Init Sequence (`live.dts:5849`, `gta4l-entry13.dts:3120`) `[S]`

Verified `(value, offset)` pairs inside `0x01613000`:
`(0xf8, 0x80)`, `(0x30, 0x84)`, `(0x81, 0x88)`, `(0xc7, 0x8c)`, `(0x30, 0x08)`, `(0x79, 0x0c)`, `(0x21, 0x10)`, `(0x14, 0x9c)`, `(0x80, 0x04)`, `(0x9f, 0x1c)`, `(0x00, 0x18)`, with `tune2_efuse` bits `28:25` correction applied and `tcsr_clamp_dig_n_1p8` (`0x003cb250`) de-asserted per `phy-qcom-qusb2.c` (`[S]`/`[C]`). Note `Lux12138/NativeDwc3` (`SM8150`) used Synopsys Femto HS PHY (`phy-msm-snps-hs.c`), whereas SM6115 truly uses `qcom,qusb2phy` (`[S]`).

### 3.3 QSCRATCH & UEFI Handoff Considerations `[S]`/`[U]`

- **Clock-gated register reads (`[C]`):** GCC (`0x01400000`) and SMMU (`0x0c600000`) registers may be read unconditionally. The QUSB2 PHY (`0x01613000`) may be read only after its `ahb2phy_usb` branch (`0x0141d008`) and PHY GDSC/clock show enabled; DWC3 (`0x04e00000`) may be read only after `gcc_usb30_prim_gdsc` (`0x0141a004`) is on and the USB branch clocks show running. Reading an unclocked block can hang the bus.

- **UTMI clock select (`QSCRATCH + 0x08`):** Because USB 2.0 mode does not run the QMP PIPE clock (`125 MHz`), QSCRATCH must select the UTMI clock (`selectUtmiClock()` in `QcomDwc3.cpp`, matching `dwc3_qcom_select_utmi_clk`), and DWC3 `GUSB3PIPECTL`/`GCTL` must stay High-Speed (`DCFG.DEVSPD = 0`) `[C]`.
- **UEFI teardown check (`[S]`/`[U]`):** `Mu-Silicium` runs `UsbPwrCtrlDxe`, `UsbfnDwc3Dxe`, `UsbDeviceDxe`, `UsbConfigDxe`, and `XhciDxe`, and `docs/firmware-handoff.md:353-385` documents `ExitBootServices` controller teardown (`UsbConfigDxe`/`UsbfnDwc3Dxe`/`XhciDxe`) with `UfsSmmuConfigForOtherBootDev=1`. Whether `pm6125_l4a`/`l12a`/`l15a` or `gcc_usb30_prim_gdsc` remain enabled after EBS must be read-only checked in Rung U0 (`[U]`).
- **SMMU coherence choice (`[C]`):** `Mu-Silicium` `S2CR` / bank assignment for SID `0x120` after `ExitBootServices` is unverified (`[U]`). For **Track 1** (custom CDC-ACM driver), explicit `clean/invalidate` DCache around TRBs and buffers works even under bypass if `SID 0x120` stays bypass; for **Track 2** (Apple USB stack, which does no cache maintenance), stream `0x120` **must** get an `ArmSmmu4K` stage-1 WB-ISH identity context bank.

---

## 4. USB Data Architecture (Two-Track Plan)

```
Track 1 (Immediate Automation, 17 & 18)        Track 2 (Native Apple USB Stack)
---------------------------------------        --------------------------------
DWC3 HS + QUSB2 + EP0/Bulk IN+OUT              21H461 (17): QcomDwc3 : AppleUSBXDCI
  -> USB CDC-ACM serial (no Apple kexts)       22H390 (18): Gta4lUsb : IOUSBDeviceController
  -> scripts/debug_terminal.py                 -> IOUSBDeviceFamily / AppleUSBDeviceMux / NCM
  -> Live msgbuf + "reboot.recovery"           -> macOS Finder / lockdownd / idevicediagnostics
```

### 4.1 Track 1: Minimal DWC3 USB 2.0 CDC-ACM Console (Recommended First) `[C]`

- **Why first:** Completely decouples live log streaming and remote `reboot.recovery` automation from Apple's pairing checks, prelink changes, and the missing `AppleUSBXDCI` class in `22H390`.
- **Design reference:** Community [`Lux12138/nabu-usb-cdc`](https://github.com/Lux12138/nabu-usb-cdc) (`Dwc3` + QCOM GCC/PHY init + EP0 state machine + CDC-ACM Bulk IN/OUT, tested on XNU 17.7.11) paired with upstream `UniXNU/scripts/debug_terminal.py` (`[S]`).
- **Minimal feature set for `gta4l`:**
  - Single CDC-ACM interface (or dual if later adding KDPF), exposing fixed USB VID/PID and deterministic serial so `debug_terminal.py --vid ... --pid ... --serial ...` binds deterministically.
  - Background ring drainer streaming `msgbufp` / `BootLog` lines while USB is connected + DTR asserted.
  - Bounded command handler supporting `ping`, `info`, `usb`, `reboot.status`, and **`reboot.recovery`** (plus future KDP if needed).

### 4.2 Track 2: Native Apple USB (`usbmux`, `lockdownd`, NCM) `[S]`/`[C]`

| Target OS | Controller Subclass Path | Prelink & Pairing Checklist |
| --- | --- | --- |
| **`21H461` (`17.7.11`)** | Adapt `QcomDwc3Xdci` subclassing `com.apple.driver.AppleUSBXDCI` (non-PAC `arm64` ABI JSON fixture: vtable/offsets only, no PAC discriminator brute-force needed) `[C]` | Prelink `AppleUSBXDCI`, `IOUSBDeviceFamily`, `AppleUSBDeviceMux`, `AppleUSBDeviceNCM`, `AppleUSBEthernetDevice`. Force HS (`DCFG.DEVSPD = 0`), QSCRATCH UTMI clock, `ArmSmmu4K` WB-ISH context on SID `0x120` `[C]`. |
| **`22H390` (`18.7.12`)** | **`AppleUSBXDCI` does not exist in `22H390`** (`[S]`). Build an ABI fixture for `IOUSBDeviceController` (`IOUSBDeviceFamily`) and implement a `Gta4lUsbDevice : public IOUSBDeviceController` subclass over DWC3 (or examine `AppleSynopsysOTGDevice` as template) `[C]` | Prelink `IOUSBDeviceFamily`, `AppleUSBDeviceMux`, `AppleUSBDeviceNCM`, `AppleUSBEthernetDevice`. Same DWC3 HS + `ArmSmmu4K` WB-ISH requirement `[C]`. |

**Pairing mismatches currently present in `src/UniXNU-gta4l/board.toml` (`[S]`/`[C]`):**
- `[payload.adt] chip_id = "444"` (`board.toml:279`): must match the active OS profile's iPad `chip-id` (`32784` / `0x8010` for `22H390` `iPad7,11`; `32785` / `0x8011` for `21H461` `iPad7,1`) and supply `board-id` (`28` vs `12`) and `security-domain` (`1`) in `adt.chosen.u32` (note `ipados-18.7.12-22H390/profile.toml:40-41` already records `chip_id = 32784`, `board_id = 28`, while `21H461` records `chip_id = 32785`, `board_id = 12`).
- `aks-sls=3` (`board.toml` omits it today on 17 and 18): needed to avoid passcode prompt after Trust.
- `native-union-statfs-fsid`: verify whether present/applicable to prevent silent `UserDeniedPairing` with no dialog on screen.

**VBUS & Cable Role (`[S]`/`[C]`):** Instead of `sheng`'s UCSI GLINK channel, feed `vbus` from read-only PMI632 USID `2` SPMI observer reads (`0x1310` `USBIN_INT_RT_STS`, `0x1506` `TYPE_C_SNK_STATUS` from [battery-charging-audit.md](battery-charging-audit.md#21-pmi632-primary-charger-qcompmi6322-qcomqpnp-smb5)). Host mode (`IOUSBHostFamily` + `pmi632_vbus` 5V OTG boost) is deferred.

---

## 5. USB Charging Integration

- **Baseline behavior (`[S]`/`[H]`):** As established in [battery-charging-audit.md](battery-charging-audit.md#3-uefi--bootloader-handoff-state), `QcomChargerDxeLA.efi` + `QcomChargerCfg.cfg` hand off to XNU with the charger watchdog **disabled** (`EnableChargerWdog = 1` disables before EBS), DC/USB input unsuspended, autonomous PMI632 5 V charging enabled, hardware JEITA active, and `71 °C` PBS AFP thermal cutoff armed.
- **Critical USB PHY vs. APSD interaction (`[S]`/`[C]`):**
  In `gta4l-entry13.dts:4039`, `qcom,qpnp-smb5` declares `dpdm-supply = <&qusb_phy0>`. PMI632 runs USB charger-type detection (**APSD**) over `D+/D-` through `qusb_phy0` on cable attach to distinguish SDP (`500 mA`), CDP (`1.5 A`), and DCP (`1.55 A`).
  - **Pitfall:** Resetting `GCC_QUSB2PHY_PRIM_BCR` or taking over `qusb_phy0` *while* PMI632 is actively running APSD on initial plug can corrupt D+/D- detection, stranding a wall charger at 500 mA ICL (`[C]`).
  - **Mitigation:** Coordinate with PMI632 USBIN/APSD status (wait for APSD completion or check `USBIN_INT_RT_STS` `0x1310` / `TYPE_C_SNK_STATUS` `0x1506` before pulling up D+ for USB device enumeration), and **only** assert D+ pull-up / DWC3 `RUN_STOP` when host VBUS is present and data role is device (`[C]`).
- **Reporting to iPadOS (`[S]`/`[C]`):** Implement `Gta4lBattery : public IOPMPowerSource` (Rungs B0–B2 in `battery-charging-audit.md`) publishing `ExternalConnected`, `ExternalChargeCapable`, `IsCharging`, and `AdapterDetails` (`FamilyCode`: `kIOPSFamilyCodeUSBAdapter` / `kIOPSFamilyCodeUSBCTypeC`) from PMI632 USID `2` + CW2017 (`0x63`).
- **Deferred fast charging (`[C]`):** `qcom,smb1355@c` (parallel charger on `qupv3_se1_i2c`) and Samsung `gpio_afc` (9 V bit-bang on TLMM GPIO 65 + PM6125 GPIO 1) stay disabled in initial bring-up; `5 V` autonomous PMI632 charging is safe and sufficient while plugged into a build host.

---

## 6. Reboot to Recovery (TWRP) from Inside iPadOS & Automation Loop

Because `docs/log-capture-audit.md` and `docs/flashing.md` already use `twrp-gta4l` on `RECOVERY` (with `adb pull` and `dd` BOOT flashing, plus APFS RO support), programmatically entering **recovery** from inside iPadOS closes the entire automated build -> flash -> boot -> log-pull -> re-flash loop without Samsung ABL fastboot limitations `[C]`.

### 6.1 Hardware Mechanisms Verified for SM6115 (`gta4l` / `gta4lwifi`)

#### Path A — PM6125 PON + IMEM + PSCI Reset (Recommended, Zero eMMC Writes) `[S]`/`[C]`

Derived directly from `live.dts:800-862, 4305-4340` and `LineageOS/android_kernel_samsung_sm6115` (`drivers/power/reset/msm-poweroff.c:529-588`, `drivers/input/misc/qpnp-power-on.c:91,374-380`, `include/linux/input/qpnp-power-on.h:49-57`):

1. **SPMI v5 arbiter & PON ownership check (read-only first, matching `BootResetCore.h`):**
   - Arbiter windows (`live.dts:4307`): `core = 0x01c40000`, `chnls = 0x01e00000`, `obsrvr = 0x03e00000`, `cnfg = 0x01c0a000`, `qcom,ee = 0`.
   - Find APID mapped to **PM6125 `qcom,power-on@800` (USID `0`, periph `0x08` -> 12-bit PPID `0x008`)** in `core + 0x2000 + 4*apid`, and verify `cnfg + 4*apid` owner bits `2:0 == 0` (`EE 0`).
   - Read `PON_PERPH_SUBTYPE` (`0x0805`) over observer channel to verify **PON gen1 vs gen2** bit shift (`qpnp-power-on.c:374-380`):
     - `PON_GEN2`: `QPNP_PON_SOFT_RB_SPARE` (`0x088f`) uses `bits 7:1` (`mask 0xfe`), write `PON_RESTART_REASON_RECOVERY` (`0x01`) shifted left by 1 (`0x02`), preserving bit `0`.
     - `PON_GEN1`: uses `bits 7:2` (`mask 0xfc`), write `0x01 << 2` (`0x04`), preserving bits `1:0`.
   - Read back `0x088f` over observer channel to verify the update landed (`[C]`).
2. **IMEM `restart_reason` cookie (`live.dts:800, 812-815`, `msm-poweroff.c:532`):**
   - Map `0x0c125000` (`0x1000`, `qcom,msm-imem`) unmappable (`ml_io_map_unmappable(..., 7)` — avoiding permanent `ml_io_map` panic noted in `sheng` `BootReset.c:66`).
   - Write **`0x77665502`** (4-byte LE) to `0x0c12565c` (`+0x65c`, `qcom,msm-imem-restart_reason`) and verify readback. (For reference: `0x77665501` = normal boot / download, `0x77665500` = bootloader.)
   - **Ensure Upload/Download trap is clear:** verify `dload_type@1c` (`0x0c12501c`) and `tcsr-boot-misc-detect` (`0x003d3000`) are not set to download mode so Samsung ABL does not trap to Upload Mode (`[S]`/`[C]`).
3. **Hard reset & PSCI invoke (`BootReset.c`, `msm-poweroff.c:515,610`):**
   - Check `PSCI_FEATURES` (`0x8400000a`) for `PSCI_SYSTEM_RESET` (`0x84000009`) at boot (already proven PSCI 1.0 on SM6115 for SMP CPU bring-up `[S]`).
   - Issue `smc #0` with `x0 = 0x84000009`. Keep `PS_HOLD` (`0x0440b000 = 0`, `live.dts:858`) only as last-resort fallback if PSCI returns.

*Wait-for-verify caveat (`[U]`):* Exact PM6125 PON APID EE ownership under TZ (`EE 0` vs TZ-owned write denial) and whether Samsung ABL inspects PON `0x088f`, IMEM `0x0c12565c`, or both on SM-T505N/SM-T500 must be proven once in Rung U0/R1. Also check whether Samsung `PON_POWER_OFF_HARD_RESET` (`PS_HOLD_RST_CTL` `0x085a/0x085b` / `WARM` vs `HARD` reset config) is already left by UEFI/PSCI so IMEM survives reset (`[U]`).

#### Path B — Android BCB in `p46 misc` + PSCI Reset (Zero SPMI Writes, Fallback) `[S]`/`[C]`

- Proven working on `gta4l` in `limonabisi/u-boot-gta4l` (`qcom-phone.env`):
  `bcb load mmc 0 misc; bcb set command boot-recovery; bcb set recovery recovery; bcb store; reset`.
- In `gta4l-gpt.bin`, `p46 misc` is LBA `0x153400..0x153bff` (`1 MiB`, 512-byte sectors) `[S]`.
- Writing a standard 2 KiB Android `bootloader_message` (`command[32] = "boot-recovery"`, `recovery[768] = "recovery\n"`) via `Gta4lEmmc` + flushing eMMC + `PSCI SYSTEM_RESET` requires **zero** PMIC SPMI writes (`[C]`).
- **Policy caveat:** `misc` is outside `BOOT` and `userdata`; using Path B requires an explicit owner-approved exception to `docs/flashing.md` Rule 1 and TWRP's recovery startup typically clears `misc` automatically (`[C]`).

### 6.2 Clean OS Shutdown & Sync (Mandatory for Persistent APFS Data) `[S]`/`[C]`

`18.7.12` now defaults to persistent Data (`gta4l-data-persist=3`, commit `c93c742`) and uses `gta4l-log=1`. Resetting abruptly via raw `PSCI` skips APFS unmount and can dirty or corrupt persistent Data (`[C]`):
- Wire **`PE_halt_restart`** (`BootReset.c` pattern) so `kPERestartCPU` checks an atomic `gta4l_reboot_target` (`NORMAL` vs `RECOVERY`): when `RECOVERY` is armed, write PM6125 `0x088f` + IMEM `0x0c12565c` (or BCB) right before `PSCI SYSTEM_RESET`.
- Trigger all software-initiated recovery reboots through **`reboot_kernel(0 /* RB_AUTOBOOT */, (char *)"recovery")`** (matching `BootLog.c:450`), giving `launchd` and APFS a clean `SIGTERM` + filesystem sync before `PE_halt_restart` executes the reset (`[C]`).

### 6.3 Trigger Paths & Automated Development Loop `[C]`

> **Current manual reality (2026-12-18):** the owner still reboots the tablet
> manually. Once in TWRP, the command that actually reboots back into UniXNU is
> `adb shell /system/bin/twrp reboot`; plain `adb reboot` does not work from
> this TWRP. Automatic iPadOS -> TWRP reboot is what Rung R1 below is for.

1. **Host USB command (`reboot.recovery` over Track 1 CDC-ACM):**
   Host runs `debug_terminal.py --command reboot.recovery` -> device flushes `BootLog`, sets recovery target, calls `reboot_kernel(RB_AUTOBOOT)` -> tablet boots straight into TWRP -> host runs `adb wait-for-recovery`, pulls `gta4l-log` via `scripts/pull-gta4l-log.sh`, runs `check-gta4l-preflash.py`, and flashes the next `BOOT` image.
2. **In-OS / Local trigger:**
   - `sysctl -w kern.gta4l_reboot_mode=recovery` followed by `reboot` (or SpringBoard UI restart), or an opt-in boot arg `gta4l-reboot-recovery=1` routing normal OS restarts to TWRP.
   - Once Track 2 (`usbmux`/`lockdownd`) works: `idevicediagnostics restart` from macOS/Linux automatically flows through `reboot_kernel(RB_AUTOBOOT)` -> `PE_halt_restart` -> TWRP (`[C]`).
3. **Timed Auto-Return (`gta4l-autoreset=<seconds>`):**
   Replaces manual power-cycling on headless/hung diagnostic runs: pre-arms recovery mode early (or sets it at expiry) and runs `reboot_kernel(RB_AUTOBOOT)` at deadline (`BootLog.c` pattern). **Governance (`[S]`):** Keep automated reboot strictly **opt-in** behind explicit boot-arg / `reboot.recovery` command and owner approval per `docs/flashing.md` Rule 4; non-diagnostic daily boots must never hijack normal reboots unexpectedly.
4. **`kernel_args` budget check (`[S]`):** the cap is fixed by the 1,024-byte `CommandLine` ABI in DarwinBoot (`BootArgs.h:21`) and XNU (`BOOT_LINE_LENGTH 1024`); `payload.py` enforces 1,000 bytes. The 18 `board.toml` line was 997 bytes. Five dead args (`fb-base`, `fb-width`, `fb-height`, `fb-stride`, `panel-rot`) are read by nothing in the built 18 kernel or UEFI drivers and are removed (997 -> 920). The remaining board-stable args move to a compiled-in defaults string appended by `PE_boot_args()` only when a key is absent from the command line (command line wins; `key=0` opts out; raw-token consumers see the same effective line), leaving only `gta4l-log`, `gta4l-data-persist`, `serial`, `debug`, `keepsym`, `-no_corpses` and `cpus` on the command line (70 bytes; 82 with `gta4l-log=1`). New USB/battery/recovery switches such as `gta4l-usb=1`, `gta4l-battery=1` and `gta4l-reset=1` therefore fit without adding long cmdline strings (`[C]`).

---

## 7. Staged Implementation Roadmap & Open Questions (`[U]`)

### Roadmap

| Stage | Scope | Gate / Acceptance Criterion |
| --- | --- | --- |
| **U0** | **Read-only USB Handoff Probe** (zero writes to PON/IMEM/misc/PHY; reset reads deferred) | Log `gcc_usb30_prim_gdsc` (`0x0141a004`) + USB branch clocks; QUSB2 (`0x01613000`) only when its clock is on; DWC3 `GSNPSID` (`0x04e0c120`) only when GDSC and clocks are on; SMMU SID `0x120` SMR/S2CR state; PMI632 `0x1310`/`0x1506` (`battery-charging-audit` Rung B0). The USB/SMMU state was observed in Gen 68; the probe code was folded into the read-only battery service. |
| **R1** | **Deferred: Host-tested Reboot-to-Recovery** (`Gta4lResetCore.h` + `Gta4lReset.c`); R1.0 read-only probe in Gen 78 | Deferred until battery/USB work is complete. Then: read-only `PSCI` version & `SYSTEM_RESET` feature, SPMI v5 APID & `ee` owner for PPID `0x008` + subtype `0x0805` + `0x088f`, IMEM `0x0c12565c`; pure-C host unit tests (gen1/gen2 mask, EE ownership refusal, readback mismatch, IMEM cookie); single opt-in device test proving `reboot_kernel(RB_AUTOBOOT)` -> `PE_halt_restart` lands in TWRP cleanly with persistent Data & `gta4l-log=1` intact (`0` torn/missing blocks). |
| **U1** | **DWC3 + QUSB2 + SMMU HW Bring-up** | Stage-wise init (`Gta4lUsbPhy` + GCC + BCR deassert + QUSB2 init + QSCRATCH UTMI select + VBUS override gated on PMI632 `0x1310` / after APSD), returning valid `GSNPSID` & `DSTS.CONNECTSPD = HS`. |
| **U2** | **Track 1: Standalone CDC-ACM + `reboot.recovery`** | Mac/Linux host enumerates CDC serial; `debug_terminal.py` receives live `msgbuf` stream; `reboot.recovery` transitions OS cleanly into TWRP. |
| **U3** | **Battery & USB Charging Service** | Execute `battery-charging-audit.md` Rungs B0–B2 (`IOPMPowerSource`), verify APSD wall-charger current (`> 500 mA`) isn't degraded by QUSB2 init. |
| **U4** | **Track 2: Native Apple `usbmux`/`lockdownd`** | Update ADT `chip-id`/`board-id`/`security-domain` + `aks-sls=3` + `statfs` fsid; bring up `ArmSmmu4K` WB-ISH context on SID `0x120`; implement `AppleUSBXDCI` (`21H461`) / `IOUSBDeviceController` (`22H390`); verify Trust dialog & `lockdownd` pair. |
| **U5** | **Deferred Extras** | Host mode (`IOUSBHostFamily` + `pmi632_vbus` OTG 5 V boost), `smb1355` parallel charger, Samsung `gpio_afc`. |

### Unresolved Hardware Questions (`[U]`) to Close in Rung U0

| ID | Open Question | Impact |
| --- | --- | --- |
| U1 | Is SPMI v5 APID for PM6125 PON (`PPID 0x008`) owned by `EE 0` (writable from XNU), or write-protected by TZ? | Determines whether Path A writes `0x088f` directly or relies on IMEM `0x0c12565c` alone / falls back to Path B (`p46 misc`). |
| U2 | What value is in PON `0x0805` (subtype: gen1 vs gen2), and does Samsung ABL honor IMEM `0x77665502` alone vs requiring both `0x088f` + IMEM + warm reset vs cold PSCI reset? | Prevents hard-resetting into Android/loop instead of TWRP when `reboot.recovery` runs. |
| U3 | After `UsbfnDwc3Dxe`/`UsbConfigDxe` `ExitBootServices`, do `pm6125_l4a`/`l12a`/`l15a` stay powered on, or must XNU send RPM-SMD LDO votes over SMD/GLINK? | Determines whether a minimal RPM-SMD client is needed before `qusb_phy0` responds. |
| U4 | What SMMU `S2CR`/`CB` state does `Mu-Silicium` (`UfsSmmuConfigForOtherBootDev=1`) leave for SID `0x120`? | Tells Track 1 if bypass+cache-ops work, and confirms which CB slot `ArmSmmu4K` can claim for Track 2 without colliding with eMMC/display. |

### Deferred (after battery/USB work)

- **U0 observed (2026-12-17, Gen 68):** after EBS the GCC USB GDSC is on (`f8222000`, PWR_ON), every USB branch CBCR is enabled including `ahb2phy_usb` (`9`), DWC3 `GSNPSID=5533330a` and QSCRATCH+8=`4` are readable; apps_smmu `scr0=00250406 id0=4c017e32 id1=50000030 id2=00005111 num_smr=50`, and stream `0x120` matches SMR index 2 `80000120` with `s2cr=00000001` (type translate, CB index 1). UEFI therefore leaves USB clocks/power and an active SMMU translation context on stream `0x120`.
- Reset-path reads (`PSCI` version/`SYSTEM_RESET`, PM6125 PON APID/EE owner/subtype `0x0805`/`0x088f`, IMEM `0x0c12565c`).
- Stage R1 reboot-to-recovery (`PE_halt_restart`, IMEM cookie + PSCI first; PON `0x088f` write or `misc` BCB only with explicit owner approval).
- Stages U4 (native Apple USB) and U5 (host mode, SMB1355, Samsung AFC).
- Porting stages U1-U3 to `21H461`.
