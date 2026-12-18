# gta4l battery and charging audit

Status: read-only battery audit & service verified on hardware (`18.7.12`, Rungs B0, B2 & B3a, Gens 68–77 `[H]`); the shared service and B3a keeper are also statically backported and built for 17.7.11 (`21H461`) `[S]` (Gen 140). No 17 hardware probe, PMIC/I2C write, flash, or device boot was performed for this revision.

Markers: `[S]` read in a checked-in source, captured DT, binary, or UniXNU documentation; `[C]` conclusion derived directly from `[S]`; `[H]` observed on hardware in an earlier boot; `[U]` unresolved without a targeted hardware probe or electrical specification.

---

## 1. Audited Inputs

| Input | Identity |
| --- | --- |
| Port files | `board.toml`, `porting.toml`, `package/Gta4lHandoffAudit.{c,h}`, `package/Gta4lHimaxTouch.c`, `package/ShengPlatformPower.cpp`, `docs/pmic-audit.md`, `docs/buttons-audit.md`, `docs/archlinux-gta4l-evidence.md` `[S]` |
| Live stock FDT | `device-dump/private/gta4l-dump/live.dts` and `merged.dts` (private capture; bootarg identifiers omitted) `[S]` |
| Stock DTBO entry 13 | `device-dump/private/gta4l-dump/gta4l-entry13.dts`, model `"Bengal QRD"`, `qcom,board-id = <0x1000b 0x00>` (same numbering caveat as `docs/buttons-audit.md`: dump's entry 13 is the one carrying `djn_jdi` and Bengal QRD hardware) `[S]` |
| `QcomChargerDxeLA.efi` | `Mu-Silicium/Binaries/gta4l/QcomPkg/Drivers/QcomChargerDxe/QcomChargerDxeLA.efi`, SHA-256 `31922f18cce0aba26cf087f9391ef5dc3c43f9ffc3856860b10bfeadd8ec3959` (`Include/DXE.inc:65`) `[S]` |
| `ChargerExDxe.efi` | `Mu-Silicium/Binaries/gta4l/QcomPkg/Drivers/ChargerExDxe/ChargerExDxe.efi`, SHA-256 `044df5770aa1a8f2a0e9d3d1207ad05893600c03acc88e7e82c4d80966fd69c5` (`Include/DXE.inc:64`) `[S]` |
| `QcomChargerCfg.cfg` | `Mu-Silicium/Binaries/gta4l/RawFiles/QcomChargerCfg.cfg`, SHA-256 `fd98ee23d8039e548ae4b4d3143891c9179af0d372099375b3d6fa501cad64f9` `[S]` |
| Supporting DXEs | `PmicDxeLa.efi`, `SPMIDxe.efi`, `AdcDxe.efi`, `UsbPwrCtrlDxe.efi`, `I2CDxe.efi` (`Mu-Silicium/Platforms/Samsung/gta4lPkg/Include/DXE.inc:49,50,63,66,67`) `[S]` |
| Stock/TWRP/LineageOS SM-T505N kernel | `twrp-gta4l/device/samsung/gta4l/prebuilt/Image.gz`, SHA-256 `3d3219f170c8280a01aad1c0952c4a7e0b1410c4bb730a5a552aa1062615106f` (extracted IKCONFIG + driver strings), plus `recovery/root/vendor/ueventd.rc` and `system.prop` `[S]` |
| External Linux references (behaviour only, no code copied) | LineageOS `android_kernel_samsung_sm6115` (`gta4l`/`gta4lwifi`); Arch Linux / postmarketOS (`limonabisi/archlinux-on-gta4l`, `limonabisi/linux-gta4l` `gta4l-7.2-clean`, `limonabisi/u-boot-gta4l`, pmOS/Nura `samsung-gta4l` tracker) `[S]` |
| XNU 23.6 & UniXNU references | `iokit/IOKit/pwr_mgt/IOPMPowerSource.h`, `iokit/IOKit/pwr_mgt/IOPM.h`, `iokit/Kernel/IOPMPowerSource.cpp`, built `kernel/kernel.macho` (`_ZN15IOPMPowerSource*`), `UniXNU/docs/porting/power.md`, and peer device records (`j716f`, `pipa-bxiidn`, `sheng`, `starlte`) `[S]` |

---

## 2. SM-T505N (`gta4l`) Battery & Charging Hardware Topology

The SM-T505N carries a dual-gauge / dual-charger power architecture combining Qualcomm's companion PMIC **PMI632** (on SPMI USIDs `2` and `3`), an external CellWise **CW2017** I2C fuel gauge, an external Qualcomm **SMB1355** parallel I2C slave charger, and Samsung's bit-banged **GPIO AFC** negotiation circuit `[S]`.

| Subsystem | Device / Compatible | Bus & Address | Role on Stock / LineageOS | Required for Basic XNU Readout / 5V Charge? |
| --- | --- | --- | --- | --- |
| Primary switching charger & Type-C | PMI632 SMB5 (`qcom,qpnp-smb5`, `CONFIG_QPNP_SMB5=y`) | SPMI USID `2`, periphs `0x1000..0x1600`, `0xa600` `[S]` | Main buck charger, VBUS/USBIN detection, Type-C CC/Rp state, JEITA, thermal mitigation | **Yes** (charger/plug status; HW 5V charge runs autonomously) `[S]/[C]` |
| Companion internal gauge & ADC | PMI632 QGauge (`qcom,qpnp-qg`, `CONFIG_QPNP_QG=y`) + `adc5-lite` | SPMI USID `2`, `0x4800`, `0xb100`, `0x3100`, `0x3d00` `[S]` | Hardware VBAT/IBAT/FIFO capture + SDAM state for QG SoC/aging (`sec_bat` / `qg_battery`) | Helpful secondary source (`VBAT`/`IBAT`/temps) & OCV fallback `[C]` |
| External hardware fuel gauge | CellWise `cw2017` (`cellwise,cw2017`, `CONFIG_FUELGAUGE_CW2017=y`) | `qupv3_se2_i2c` (`0x4a88000`), I2C `0x63`, IRQ TLMM GPIO `97` (`0x61`) `[S]` | Primary hardware SoC/VCELL/TEMP fuel gauge (`cw2017-bat`, `P85943` `7040 mAh`) | **Yes** (best source for accurate SoC without running `qpnp-qg` algorithm) `[C]` |
| Parallel slave charger | `qcom,smb1355` (`CONFIG_SMB1355_SLAVE_CHARGER=y`) | `qupv3_se1_i2c` (`0x4a84000`), I2C `0x0c` (`status = "ok"`), IRQ GPIO `105` (`0x69`) `[S]` | Secondary parallel current path during fast charging (`parallel-mode = 1`) | **No** (fast-charging only) `[S]/[C]` |
| Adaptive Fast Charging | Samsung `gpio_afc` (`CONFIG_AFC=y`) | PM6125 GPIO 1 (`afc_switch`) + TLMM GPIO `65` (`0x41`, `afc_data`) `[S]` | Negotiates 9V/1.67A Samsung AFC pulses on USB D+ | **No** (fast-charging only) `[S]/[C]` |
| USB-PD / ADSP `qcom_battmgr` | Not present (`no qcom,qpnp-pdphy` in DT; no ADSP `battmgr`) `[S]` | — | Even though `CONFIG_QPNP_USB_PDPHY=y` is set in IKCONFIG, neither `live.dts` nor `entry13` declares a PD PHY node | Not applicable on `gta4l` `[S]` |

### 2.1 PMI632 Primary Charger (`qcom,pmi632@2`, `qcom,qpnp-smb5`)

- `[S]` **SPMI peripheral blocks (`live.dts:4838–4916`, `gta4l-entry13.dts:4025–4103`):**
  - `qcom,chgr@1000`, `qcom,dcdc@1100`, `qcom,batif@1200`, `qcom,usb@1300`, `qcom,typec@1500`, `qcom,misc@1600`, `qcom,schgm-flash@a600`, `qcom,smb5-vbus`.
- `[S]` **Board charging limits & aging policy encoded in DT (`live.dts:4844–4867`, `entry13:4031–4054`):**
  - `qcom,fcc-max-ua = <0x2dc6c0>` (`3000 mA`), `qcom,usb-icl-ua = <0x17a6b0>` (`1550 mA`), `qcom,hvdcp2-max-icl-ua = <0x192d50>` (`1650 mA`), `qcom,otg-cl-ua = <0xf4240>` (`1000 mA`).
  - `qcom,fv-max-uv = <0x432380>` (`4400 mV`), `qcom,chg-term-current-ma = <0xffffff6a>` (`-150 mA`), `qcom,auto-recharge-soc = <0x5a>` (`90%`).
  - `qcom,sw-jeita-enable`, `qcom,step-charging-enable`, `qcom,sec-charger-config = <0x02>`, `qcom,float-option = <0x01>`.
  - `qcom,thermal-mitigation = <0x401640 0x3567e0 0x2dc6c0 0x2625a0 0x1e8480 0x16e360 0xf4240 0x7a120>` (8 current steps from `4.2 A` down to `0.5 A`).
  - Wingtech cycle-voltage aging table `wt,batt-cycle-ranges`: cycles `0..299` -> `4400 mV` (`0x432380`), `300..399` -> `4380 mV` (`0x42d560`), `400..699` -> `4360 mV` (`0x428740`), `700..999` -> `4340 mV` (`0x423920`), `1000+` -> `4290 mV` (`0x4175d0`).
- `[S]` **Key read-only SMB5 status register offsets (Qualcomm `smb5-reg.h` reference & `Image.gz` strings):**
  - `0x1006` (`BATTERY_CHARGER_STATUS_1` — charge phase: trickle/pre/fast/taper/terminate), `0x1007` (`BATTERY_CHARGER_STATUS_2`), `0x1310` (`USBIN_INT_RT_STS` — live USBIN plug/UV/OV state), `0x1506` (`TYPE_C_SNK_STATUS` — Type-C pull-up `Rp` / attach state). Note `[C]`: `live.dts` does not assign a non-default Type-C RP override, and exact bit decodes on this silicon revision remain `[U]` until read in Rung B0.

### 2.2 PMI632 Internal QGauge (`qcom,qpnp-qg`), SDAM & VADC5-Lite

- `[S]` **SPMI USID `2` gauge & telemetry peripherals (`live.dts:4608–4738, 4918–4974`, `entry13:4105–4160`):**
  - `qcom,qgauge@4800` (`status = "okay"`), `qcom,qg-sdam@b100` (`status = "okay"`), `qcom,pbs@7400`, `qcom,sdam@b600`, `bcl@3d00` (`qcom,bcl-v5`, `qcom,ibat-use-qg-adc-5a`).
  - `vadc@3100` (`qcom,spmi-adc5-lite`, `reg = <0x3100 0x100 0x3700 0x100>`): `vph_pwr` (`0x83`, pre-scale 1:3), `vbat_sns` (`0x84`, pre-scale 1:3), `usb_in_i_uv` (`0x07`), `usb_in_v_div_16` (`0x08`, 1:16), `chg_temp` (`0x09`), `die_temp` (`0x06`), `bat_therm` (`0x4a`), `bat_therm_30k` (`0x2a`), `bat_id` (`0x4b`), `conn_therm` (`0x52`), `skin_therm` (`0x53`).
- `[S]` **Battery pack profiles (`qcom,battery-data`, `live.dts:18823–19210`, `merged.dts:531–891`):**
  - Wingtech `P85943` 4.4 V **`7040 mAh`** pack entries (`qcom,qg-batt-profile-ver = 100`, `qcom,fastchg-current-ma = 3000`, `qcom,fg-cc-cv-threshold-uv = 4390 mV`, 10 kOhm NTC beta `3440`):
    - `P85943-QRD-SCUD-ATL-4V4-7040mAh` (`qcom,batt-id-kohm = 12`)
    - `P85943-QRD-SCUD-LISHEN-4V4-7040mAh` (`qcom,batt-id-kohm = 348`)
    - `P85943-QRD-Default-Battery-4V4-7040mah` (`qcom,batt-id-kohm = 1`)
  - `qpnp,qg` configures `qcom,qg-iterm-ma = <0x190>` (`400 mA`), `qcom,hold-soc-while-full`, `qcom,linearize-soc`, `qcom,qg-use-s7-ocv`.
- `[S]`/`[C]` **Crucial architectural difference vs PM8150B peers:** Unlike PM8150B's SRAM-based FG Gen4 (`0x4000..0x4400`, used on `j716f` and `pipa-bxiidn`), PMI632 **QGauge** is a **software-assisted** coulomb/ADC engine: hardware samples VBAT/IBAT/FIFO and stores SDAM persistence data (`@b100`), while `qpnp-qg` in Linux computes the full SoC model using OCV/temperature LUTs.

### 2.3 External CellWise CW2017 Hardware Fuel Gauge (`cellwise,cw2017`)

- `[S]` **I2C wiring (`live.dts:9794–9826, 11278–11303`, `entry13:3075–3081`):**
  - Bus: `qupv3_se2_i2c: i2c@4a88000` (inside `qupv3` wrap0 at `0x04AC0000`, shared with `synaptics_tcm@20`).
  - Clocks: `se-clk = 0x60`, `m-ahb = 0x68`, `s-ahb = 0x69` (GCC wrap0 clock IDs).
  - Pins: TLMM `gpio6` (SDA), `gpio7` (SCL), function `"qup2"`, drive strength `2`.
  - Device: 7-bit I2C address **`0x63`**, IRQ TLMM GPIO `97` (`0x61`, active/level `0`).
- `[S]` **Stock/LineageOS driver presence (`Image.gz` + IKCONFIG):**
  - `CONFIG_FUELGAUGE_CW2017=y`, `cw2017_probe--wt`, `cw2017-bat`, `qcom-cw2017_battery`, `cw_get_battery_ID`, `wt_batt_cycle_work`, `[cw2017] UI_SOC =%d ,remainder =%d ,soc=%d,capacity=%d`.
  - The same Wingtech `P85943` `7040 mAh` ATL / LISHEN / Default profile names appear alongside the CW2017 strings, showing Wingtech fitted and profiled a dedicated hardware CW2017 IC on `gta4l` boards.
- `[S]` **CW2017 register map (Linux CW2017 driver reference):**
  - `0x00` `REG_VERSION`, `0x02..0x03` `REG_VCELL_H/L` (14-bit ADC, `312.5 µV/LSB`), `0x04` `REG_SOC_INT` (`0..100%`), `0x05` `REG_SOC_DECIMAL` (fractional `1/256 %`), `0x06` `REG_TEMP`, `0x08` `REG_MODE_CONFIG` (sleep vs active), `0x0A` `REG_INT_CONFIG`, `0x0B` `REG_SOC_ALERT`, `0x0C..0x0D` `REG_TEMP_MAX/MIN`, `0x0E..0x0F` `REG_VOLT_ID_H/L`, `0x10..0x5F` 80-byte `REG_BATINFO`.
- `[C]` **Why CW2017 matters for XNU:** A hardware fuel gauge computing `SOC_INT`, `SOC_DECIMAL`, `VCELL`, and `TEMP` on-chip means XNU does **not** have to port Qualcomm's entire multi-thousand-line `qpnp-qg` LUT estimator just to obtain an accurate state-of-charge—provided the CW2017 is awake and initialized at XNU handoff (`[U]`).

### 2.4 External `qcom,smb1355` Parallel Charger & Samsung `gpio_afc`

- `[S]` `qcom,smb1355@c` on `qupv3_se1_i2c` (`i2c@4a84000`, pins `gpio4`/`gpio5` `qup1`, IRQ TLMM GPIO `105` `0x69`, PMI632 GPIO 2 `smb_en`, `qcom,parallel-mode = 1`, `qcom,hw-die-temp-mitigation`). Note that `qcom,smb1355@8` is `status = "disabled"`.
- `[S]` `afc` (`compatible = "gpio_afc"`): `afc_switch_gpio` = PM6125 GPIO `1` (active-low), `afc_data_gpio` = TLMM GPIO `65` (`0x41`). Stock IKCONFIG compiles `CONFIG_SMB1355_SLAVE_CHARGER=y` and `CONFIG_AFC=y`.
- `[C]` Both peripherals are high-current fast-charging accelerators (`> 1.5 A` / `9 V` negotiation) and are **unnecessary** for read-only battery/charger reporting or basic 5 V autonomous PMI632 charging.

---

## 3. UEFI & Bootloader Handoff State

- `[S]` `Mu-Silicium/Platforms/Samsung/gta4lPkg/Include/DXE.inc:49–50, 63–68` includes `I2CDxe`, `SPMIDxe`, `PmicDxeLa`, `ChargerExDxe`, `QcomChargerDxeLA`, `UsbPwrCtrlDxe`, and `AdcDxe` in the UEFI firmware volume.
- `[S]` `QcomChargerDxeLA.efi` strings show it queries **`PmicQgProtocol`** (PMI632 QGauge) and prints `uefi_entry_mV`, `uefi_exit_mV`, `uefi_entry_soc`, `ueft_exit_soc`, `ICLFinal`, `ICLMax`, `Enabled WDOG`; there are **zero** `cw2017` strings in `QcomChargerDxeLA.efi` or `ChargerExDxe.efi`.
- `[S]` `QcomChargerCfg.cfg` configures UEFI threshold charging on SM-T505N with:
  - `EnableChargerWdog = 1` (`QcomChargerCfg.cfg:150`: enable charger watchdog during charging and **disable before exiting**)
  - `ChgFvMax = 4400 mV`, `ChgFccMax = 2000 mA`, `ChargingTermCurrent = 200 mA`, `VBatEmpty = 2850 mV`
  - `BootToHLOSThresholdInMv = 3500 mV`, `EmergencyShutdownVbatt = 3200 mV`
  - `LoadBatteryProfile = FALSE`, `SocBasedBoot = FALSE`
  - `JeitaHardLimitEnable = TRUE` (`-20 / 15 / 45 / 60 °C`, soft-hot FV `-105 mV`, soft-hot/cold CC `-1000 mA`)
  - `HwAfpHotLimit = 71 °C` (PBS hardware AFP thermal shutdown if AP software stalls)
  - `PrintChargerAppDbgMsg = TRUE`, `SuspendDCIn = FALSE`, `UnknownBatteryBehavior = 3` (`Regular charging`).
- `[C]` **Handoff implications:**
  1. The configuration intends PMI632 to enter XNU with the charger watchdog **disabled** (`EnableChargerWdog = 1`, disabled before exiting), DC/USB input unsuspended, and autonomous hardware 5 V charging + hardware JEITA + `71 °C` PBS AFP thermal shutdown armed `[S]/[C]`; the actual exit state is inferred from the config and confirmed only by the Rung B0 read `[U]`. This is consistent with the tablet not resetting from a charger WDOG timeout across long iPadOS sessions `[H]`/`[C]`.
  2. Because `LoadBatteryProfile = FALSE` in UEFI and UEFI never touches CW2017, XNU cannot assume PMI632 QGauge has a loaded profile or that CW2017 is out of sleep mode after a cold boot (`[U]`).
  3. As established in `docs/pmic-audit.md:260–263`, `PmicDxe`'s EBS notification only executes `0x14`/`0x16` (`QPNPINT_REG_LATCHED_CLR`/`EN_CLR` when applicable) and `0xd1` access-enable clear—never touching SMB5/QGauge power rails `[S]`.

---

## 4. Cross-Reference Audit (LineageOS, Arch Linux / pmOS, UniXNU Peers)

### 4.1 LineageOS / Stock / TWRP (`android_kernel_samsung_sm6115`, `Image.gz`)

- `[S]` The SM-T505N kernel compiles and wires `CONFIG_QPNP_SMB5=y`, `CONFIG_QPNP_QG=y`, `CONFIG_FUELGAUGE_CW2017=y`, `CONFIG_SMB1355_SLAVE_CHARGER=y`, `CONFIG_AFC=y`, `CONFIG_BATTERY_AGE_FORECAST=y`, and `CONFIG_QCOM_SPMI_ADC5=y`.
- `[S]` TWRP's `ueventd.rc:178,326` exposes `/dev/qg_battery` and `/dev/battery_data`, and `system.prop:31` sets `ro.charger.enable_suspend=1`.
- `[S]` Kernel symbols show Samsung's `sec_bat_monitor_work` alongside Qualcomm's `qpnp_qg` / `smb5` and Wingtech's customized `cw2017_probe--wt`, confirming both gauges coexist in the vendor kernel (`cw2017-bat` + `qg_battery` + `bms`).

### 4.2 Arch Linux / postmarketOS (`limonabisi/archlinux-on-gta4l`, `linux-gta4l`)

- `[S]` `docs/archlinux-gta4l-evidence.md:40–41` records the Arch/pmOS status table as: *"Battery and charging: Working, with a reported percentage drift"* and *"Offline charging: Working in U-Boot"* (from `limonabisi/u-boot-gta4l`).
- `[S]` Upstream mainline Linux (`v6.12`+) has no `cellwise,cw2017` driver in `drivers/power/supply/` (community pmOS/Nura `samsung-gta4l` tracking notes flag `cw2017` as an out-of-tree/missing mainline gauge driver, alongside out-of-tree PMI632 SMB5/QG support).
- `[C]` The reported *"percentage drift"* on Arch Linux is consistent with using either a generic/unprofiled OCV curve or an incomplete CW2017/QGauge bring-up without Wingtech's `P85943` LUT/BATINFO data `[C]`/`[U]`.

### 4.3 UniXNU Reference Devices (`UniXNU/docs/porting/power.md`, peer repos)

| Reference Port | SoC / PMIC | Transport Used | XNU Publication & Lessons for `gta4l` |
| --- | --- | --- | --- |
| `sheng` | SM8550 | ADSP PMIC GLINK (`qcom_battmgr`) `[S]` | Uses ADSP RPC (`ShengBattmgr.c`, `ShengBattery.cpp`); **not applicable** to SM6115 (no ADSP `battmgr`) `[S]/[C]` |
| `j716f` | SM8150 / PM8150B | Direct SPMI SMB5 (`0x1000..0x1600`) + PMIC FG (`0x4000..0x4400`) `[S]` | Device-verified `IOPMPowerSource` (`NativeBattery.cpp`); added OCV fallback (`3350..4350 mV -> 5..100%`) when MSOC reads `0%` after deep discharge, and range-checks uncalibrated temp words (`5..55 °C`) `[S]` |
| `pipa-bxiidn` | SM8250 / PM8150B | Direct SPMI SMB5 + PMIC FG (`BAT_DESIGN_MAH 8840`) `[S]` | Validates SMB5 + FG decoding (`SOC`, `V`, `I`, `T`, charge stage) in host unit tests against recorded Android values `[S]` |
| `starlte` | Exynos 9810 / MAX77705 | Read-only I2C (`0x36` fuel gauge) -> `IOPMPowerSource` `[S]` | Directly analogous to reading `gta4l`'s CW2017 (`0x63`) read-only over I2C `[C]` |

---

## 5. Current `UniXNU-gta4l` Plumbing & XNU 23.6 `IOPMPowerSource` ABI

- **Register notation used below:** SPMI register addresses are written `(usid << 16) | offset`, e.g. `0x21006` is PMI632 (USID `2`) offset `0x1006`. The SPMI v5 APID map is indexed by the 12-bit PPID `(usid << 8) | periph` (e.g. PMI632 SMB5 peripheral `0x10` is PPID `0x210`, PM6125 PON `0x08` is PPID `0x008`).
- `[S]` **Current `porting.toml` state:** The `power` area is `implemented` only for `ShengPlatformPower` (`sheng-pmgr=2`), with `limits = ["No clock, regulator, battery, thermal, sleep or reset backend."]` and `next_action = ["Battery and charger readout, then a thermal limit."]`.
- `[S]` **SPMI v5 observer transport already proven on hardware (`package/Gta4lHandoffAudit.c:64–138`):**
  - `gta4l_spmi_init()` maps up to `512` SPMI v5 APIDs at `core = 0x01C40000`, `obs = 0x03E00000` (`v=50010000, n=256, err=0` `[H]` in H1).
  - Crucially, `gta4l_apid_map[4096]` **already indexes full 12-bit PPIDs** `(usid << 8) | periph` at line `:95` (`ppid = (value >> 8) & 0xfffu;`). However, `gta4l_spmi_read8(uint16_t address)` at `:106` masks the PPID down to `& 0xffu`, restricting callers to USID `0` (PM6125 PPIDs `0x008`/`0x0c4`). Giving the helper an explicit `(usid, offset)` pair (PPID `(usid << 8) | periph`, command offset `offset & 0xff`) immediately unlocks **read-only** observer transactions to PMI632 **USID `2`** (`0x0100`, `0x1006`, `0x1007`, `0x1210`, `0x1310`, `0x1506`, `0x4800`, `0x3100`, `0xb100`) using the exact allowlisted single-store observer read path already audited by `scripts/test-gta4l-handoff-audit.py`. The PM6125 PON button caller keeps USID `0` and is unchanged; the PM6125 power-key APIDs and PMI632 APIDs use separate observer channels, and the shared one-time SPMI init needs a run-once guard because the button thread and battery poll thread both call it.
  - **Probe placement (`[C]`):** `gta4l_handoff_audit_run()` is not a usable host for the battery probe: it returns early when `gta4l-backlight=1` (always set on 18) and ends in a `panic()` during `bsd_init`, before the on-media log window runs. Rung B0 is therefore a separate non-panicking background thread logging to `gta4l-log`.
- `[S]` **QUPv3 wrap0 & TLMM helpers already proven (`package/Gta4lHimaxTouch.c:33–95`):**
  - Himax touch on `qupv3_se0_spi` (`0x04A80000`) already exercises GCC wrap0 clock votes (`0x01479000` + `0x0141F000`), QUP wrapper (`0x04AC0000`), and TLMM west (`0x00500000`, where GPIO 6/7 live).
  - `cw2017@63` sits on `qupv3_se2_i2c` (`0x04A88000`) inside the same QUP wrapper (`0x04AC0000`), using `gpio6`/`gpio7` (`qup2`) and SE2 clock (`0x60`).
- `[S]` **XNU 23.6 `IOPMPowerSource` ABI compiled & exported (`kernel/kernel.macho`, `IOPMPowerSource.h`, `IOPM.h`):**
  - Symbol table of `kernel.macho` exports `IOPMPowerSource` methods (`init`, `free`, `updateStatus`, `setExternalConnected`, `setExternalChargeCapable`, `setBatteryInstalled`, `setIsCharging`, `setCurrentCapacity`, `setMaxCapacity`, `setTimeRemaining`, `setAmperage`, `setVoltage`, `setCycleCount`, `setAdapterInfo`, `setPSProperty`).
  - `IOPM.h:579–677` defines the standard keys (`"ExternalConnected"`, `"ExternalChargeCapable"`, `"BatteryInstalled"`, `"IsCharging"`, `"FullyCharged"`, `"CurrentCapacity"`, `"MaxCapacity"`, `"DesignCapacity"`, `"TimeRemaining"`, `"Amperage"`, `"Voltage"`, `"CycleCount"`, `"Temperature"`, `"AdapterDetails"` / `"Watts"` / `"AdapterVoltage"` / `"Current"` / `"FamilyCode"` including `kIOPSFamilyCodeUSBAdapter`, `kIOPSFamilyCodeUSBChargingPortDedicated`, `kIOPSFamilyCodeUSBCTypeC`).
  - **Poll-rate discipline (`cpu-scheduling-audit.md` Finding 4):** Because `IOPMPowerSource::updateStatus()` notifies clients on state changes (`IOPMPowerSource.cpp:177–216`), any `Gta4lBattery` polling timer should run slowly (e.g. `10–30 s`, or only when change flags / IRQ indicate an event), avoiding the `125 Hz`/`50 Hz` background wakeup overhead identified in `cpu-scheduling-audit.md`.

---

## 6. Safety Policy & Unresolved Questions (`[U]`)

All caveats from `docs/pmic-audit.md` remain binding: **zero SPMI/PMIC or charger I2C configuration writes** are authorized until peripheral ownership, TZ/SPMI arbiter EE permissions, and electrical/thermal bounds are verified `[S]`.

| # | Open Question | Why It Matters | Closing Check (Read-Only First) |
| --- | --- | --- | --- |
| U1 | Which PMI632 USID `2` PPIDs (`0x201`, `0x210..0x216`, `0x231`, `0x248`, `0x2b1`) are present in the live SPMI v5 APID table and return `DONE` vs `DENIED` on the observer channel? | TrustZone APID ownership can mark specific PMIC channels read-denied to HLOS. | **Closed (`[H]`, Gen 68–73):** all tested USID `2` observer reads (`0x210`, `0x211`, `0x213`, `0x215`, `0x248`) return `DONE`. |
| U2 | Does `cw2017@63` on `qupv3_se2_i2c` (`0x4a88000`) ACK at XNU handoff, is `MODE_CONFIG` (`0x08`) awake or in sleep, and do `SOC_INT` / `VCELL` / `TEMP` match TWRP? | UEFI does not touch CW2017; if left in sleep after a cold boot without Android, `cw2017` could read stale or require explicit wake + BATINFO profile write. | **Deferred (`[C]`):** SE2 probe dropped once PMI632 QGauge + P85943 OCV + `350 mOhm` IR correction tracked TWRP within 2 points (Gen 73). |
| U3 | Do PMI632 `qgauge@4800` / `qg-sdam@b100` registers return live `VBAT` / `IBAT` values without kernel-side polling kicks? | `qpnp-qg` captures IBAT (`cw2017` does not expose signed coulomb current directly); live `IBAT` and OCV fallback depend on whether UEFI/HW leaves QG conversions active. | **Closed (`[H]`, Gen 68–73):** `0x48c0`/`0x48c2` (`subtype=3`, `152588 nA/LSB`) return live `VBAT`/`IBAT` every 3 s without kicks. |
| U4 | What exact `IOPMPowerSource` keys/units does iPadOS 18.7.12 (`22H390`, `powerd` / SpringBoard) expect for battery %, `Temperature`, `DesignCapacity` (`7040 mAh`), `AppleRawCurrentCapacity`, and negative vs positive `Amperage`? | Mismatched units (e.g. `mAh` vs `0..100` for `CurrentCapacity`/`MaxCapacity`, or wrong `Temperature` tenths/hundredths °C) misreport %, "Not Charging", or false thermal warnings. | **Closed (`[H]`, Gen 70–73):** `AppleRawExternalConnected` + boolean `FullyCharged` + mAh capacity keys + `7040 mAh` + `350 mOhm` IR correction drive iPadOS UI cleanly. |
| U6 | Is the QUP SE2 GENI I2C protocol firmware loaded into `qupv3_se2_i2c` at XNU handoff (UEFI `I2CDxe` is in APRIORI, but which serial engines it touches is unknown)? | Without the loaded I2C firmware, reading CW2017 (`0x4a88000`, `0x63`) needs a full SE2 firmware load, not just a register FIFO driver; if loaded, only a small read-only FIFO driver is needed. | **Deferred (`[C]`):** dropped with CW2017 (Rung B1). |
| U5 | When a wall charger is plugged in *after* XNU boots, does autonomous PMI632 hardware keep charging and raise ICL above `500 mA` without AP register writes? | Determines whether autonomous HW charging suffices for daily iPadOS use or whether bounded keeper/ICL writes are needed. | **Closed (`[H]`, Gen 68/70/71/73):** hardware keeps autonomous charging only for ~117–120 s before PMI632's firmware-armed bark/bite WDOG switches `0x1006` to `0x47` (`stg=7` disabled), and active iPadOS draw (~550–700 mA, peaks >1 A) exceeds 500 mA USB 2.0 default. Addressed by Rung B3. |
| U7 | Do PMI632 PPIDs `0x216` (`misc`), `0x210` (`chgr`), and `0x213` (`usb`) each have an SPMI v5 APID with `write_ee == 0` in `cnfg` (`0x01c0a000 + 0x0700 + 4*apid`)? | SPMI v5 maps multiple APIDs per PPID across EEs; writing an APID owned by TZ/MODEM fails with `DENIED`. | **Closed (`[H]`, Gen 74):** PPIDs `0x210`/`0x213`/`0x216` map to APIDs 142/145/147, all `ee=0` (writable) |
| U8 | What are the live handoff values of `WD_CFG_REG` (`0x21651`), `SNARL_BARK_BITE_WD_CFG_REG` (`0x21653`), `BATTERY_CHARGER_STATUS_7` (`0x2100d`), `CHARGING_ENABLE_CMD_REG` (`0x21042`), `APSD_STATUS`/`APSD_RESULT_STATUS` (`0x21307`/`0x21308`), `USBIN_AICL_OPTIONS_CFG` (`0x21380`), and `ICL_STATUS` (`0x21107`) on PC vs. wall charger? | Confirms WDOG state, fault-gate bits, APSD DCP/float detection, and whether hardware AICL is already enabled before authorizing B3 writes. | **Closed (`[H]`, Gen 74):** idle `wd=0x62/0x8c st2=0x08 en=1 usbin=0 apsd=0/0 aicl=0x54 icl=0`; PC SDP `apsd=0x01/0x01` (SDP) `icl=10` (decimal, 500 mA); wall `apsd=0x43/0x28` (DCP+QC2.0, decimal 67/40) `icl=28` (decimal 0x1c = 1400 mA, AICL on); 0x100d=0, 0x1042=1 |

---

## 7. Staged Remediation & Implementation Roadmap

1. **Rung B0 — Read-Only PMI632 USID `2` SPMI Observer Probe (18.7.12 first):**
   - The temporary `gta4l-batt-probe=1` diagnostic was used for Gen 68 (`Gta4lBatteryProbe.c` is now removed). It proved all PMI632 USID `2` reads succeed and SMB5 raw bytes change with cable state.
   - **Rung B0 observed (2026-12-17, Gen 68):** PC attached `st1=0x03 st2=0x28 usb=0x10 typec=0x08` -> `st2=0x08` by 91 s and `st1=0x47` by 181 s; PC unplug at 271 s -> `usb=0x26 typec=0x00`; wall-charger plug at 361 s -> `st1=0x04 st2=0x28 usb=0x10 typec=0x02`; wall unplug at 391 s -> `usb=0x26 typec=0x00`. Decoding with `smb5-reg.h`: low 3 bits of `0x1006` are 3 full-on, 4 taper, 5 terminate, 7 disabled; the `0x47` transition is the PMI632 charger watchdog disabling charging about 2 minutes after plug-in, matching the Arch Linux `pmi632-chg-wdog.c` comments. USB/Type-C bits: `usb=0x10` cable present, `0x26` unplugged; `typec=0x08` USB standard Rp, `0x02` 3 A Rp. QGauge status `0x4808` bit 0 present, subtype `0x4805` = 3 (5 A current LSB 152588 nA), live voltage/current at `0x48c0`/`0x48c2` (the earlier `0x4800..0x480f` dump was the wrong register page). The USB handoff snapshot (GDSC on, DWC3 `GSNPSID=5533330a`, SMMU stream `0x120` SMR `80000120` S2CR `1` translating via CB1) is recorded in `usb-and-recovery-reboot-plan.md` U0.

2. **Rung B1 — CW2017 I2C probe (deferred):**
   - The read-only QGauge service below makes the CW2017 path optional; the SE2 probe was dropped before boot. Do not read/write CW2017 while the QGauge model is sufficient.

3. **Rung B2 — Read-Only `Gta4lBattery : public IOPMPowerSource` Service (`gta4l-battery=1`, Gen 70):**
   - Implemented 2026-12-17 in `package/Gta4lBatteryCore.c` (pure-C read-only QGauge model: voltage/current scaling, stock P85943 OCV table, coulomb count, charger stages, full latch, unplug), `Gta4lBattery.c` (SPMI USID 2 sampling every 3 s; the only store is the SPMI observer command word) and `Gta4lBatteryService.cpp` (`IOPMPowerSource` subclass attached to `getPMRootDomain`, `registerService(kIOServiceSynchronous)`, updated every 3 s).
   - Publishes `BatteryInstalled`, `ExternalConnected`, `ExternalChargeCapable`, boolean `FullyCharged` and `AppleRawExternalConnected`, `IsCharging`, `CurrentCapacity`/`MaxCapacity` (percent), `DesignCapacity` 7040 mAh, `AppleRawCurrentCapacity`/`AppleRawMaxCapacity`/`NominalChargeCapacity` mAh, `Voltage` mV, signed `Amperage` mA, `TimeRemaining`, `AtWarnLevel`/`AtCriticalLevel`, and `AdapterDetails` (`FamilyCode`, `Watts`, `AdapterVoltage`, `Current` from Type-C Rp status). No temperature source and no `Temperature` key. It is on by default in `Gta4lBattery.c` (`gta4l-battery=0` opts out); archived in `libGta4lBattery.a` for 18.7.12 and started from `bsd_init` by `patches/xnu/gta4l-battery.patch`.
   - **Static 17.7.11 (`21H461`) backport:** the same shared sources are in `board.toml` base kernel archives and force-loaded by `configs/gta4l_defconfig`; `patches/xnu-10063/gta4l-battery.patch` hooks `gta4l_battery_start()` in the 17 series before the R1 reset and U4 USB hooks, and the 17 payload command line carries `gta4l-chg-persist=1` (972 B; 984 B with the diagnostic `gta4l-log=1`). 17 kernel `85603d95…` (two passes), payload `8efdefc1…` and BOOT `e0d2e852…` were rebuilt and pass the 17 gates without booting. Static ABI check: the 21H461 `IOPMPowerSource.h`, `IOPM.h` and `IOPMPowerSource.cpp` match 22H390 and the existing 17 `kernel.macho` exports every method used (`setPSProperty`, the capacity/charger setters, `updateStatus`, `getPMRootDomain`, `receivePowerNotification`), so only 17 runtime registration/ABI and powerd key behavior remain unverified `[U]`.
   - **Verified (Gen 76):** USB-A to USB-C wall charger (DCP+QC2.0, `apsd=0x43/0x28`, decimal 67/40) plugged 237 s; `keeper pet err=0` every 15 s (17 pets), stage stayed 3/4 and never reached 7, charge rose 94→95%. The USB-C to USB-C 65 W PD charger is not detected (`usbin=0`, Gen 75). PMI632 has no USB-PD PHY even on stock Android; C-to-C charging relies on Type-C CC Rd detection (`TYPE_C_MODE_CFG` `0x21544` and `TYPE_C_MISC_STATUS` `0x2150b`), so those two registers are logged read-only from Gen 77. Gen 77 showed `tc=0x02/0x00` idle and `tc=0x02/0x18` during the C-to-C plug (`TCCDEBOUNCE_DONE | TYPEC_VBUS_ERROR`, `CC_ATTACHED` clear): `TYPE_C_MODE_CFG` already has `EN_SNK_ONLY` set, so the C-to-C brick fails at CC attach/VBUS rather than a missing config write. B3b ICL writes remain unapproved; hardware already gave 850–900 mA here and 1400 mA in Gen 74. Fields are logged in hex (`%02x`); `icl` is the decimal register value.
   - **Safety limit:** iOS powerd takes the raw plug state from `AppleRawExternalConnected`; without it, powerd holds the shown percentage as if discharging and a charging rise never reaches the screen. With `gta4l-chg-persist=0` no PMIC/charger writes run and the watchdog disables charging after about two minutes; with `=1` (owner-approved Rung B3a) only the watchdog pet (`0x1643`) and stage-7 charge-enable recovery (`0x1042`) are written. ICL writes (`0x213xx`, Rung B3b) remain unapproved.
   - Gates: `scripts/test-gta4l-battery.py` (static single-store/read-only/wiring checks plus the hosted C core test `scripts/test-gta4l-battery-core.c`) is wired into preflight. Log lines: `GTA4L-BATT p= ext= chg= full= stg= soc= v= i= ocv= raw=vvvv/iiii` and `GTA4L-BATT service published/registered`.

4. **Rung B3 (Pending Owner Approval) — PMI632 Charging Persistence & Bounded Wall-Charger ICL:**
   - **Why B3 is needed (`[H]`/`[S]`):** Gens 68, 70, and 71 proved PMI632's firmware-armed bark/bite watchdog disables charging (`0x1006` -> `0x47`, `stg=7`) ~117–120 s after plug-in (matching Arch Linux `drivers/power/supply/pmi632-chg-wdog.c` and `u-boot-gta4l` `arch/arm/mach-snapdragon/pmi632_charge.c`). In addition, Gen 73 measured active iPadOS discharge around `~550–700 mA` (peaks up to `~1023 mA`), which exceeds the default `500 mA` USB 2.0 input current limit even on a wall charger unless SMB5 USBIN ICL is lifted.
   - **Split approval into three sub-rungs:**
     1. **Rung B3.0 — Read-Only Pre-Write Audit (zero PMIC writes, booted Gen 74):** Before adding any write path, inspect SPMI v5 `cnfg` (`0x01c0a000`) for PPIDs `0x216`, `0x210`, and `0x213` (closing `U7`) and log one observer snapshot of `U8` registers (`0x21651`, `0x21653`, `0x2100d`, `0x21042`, `0x21307`, `0x21308`, `0x21380`, `0x21107`) on PC USB vs. wall charger.
     2. **Rung B3a — Minimal Watchdog Keeper & Bite Recovery (`2` registers, owner-approved 2026-12-17, implemented in Gen 75, hardware-verified in Gen 76, close-out cleanups in Gen 77, gated by `gta4l-chg-persist=1`):**
        - **Keep the hardware watchdog armed:** only pet it—never disable `WD_CFG_REG` (`0x21651`) or `SNARL_BARK_BITE_WD_CFG_REG` (`0x21653`)—so a kernel panic or wedged thread still falls back to hardware stop after ~2 minutes `[S]`/`[C]`.
        - Allowed write registers (both PMI632 USID `2`):
          - `0x21643` (`BARK_BITE_WDOG_PET_REG`, PPID `0x216` + `0x43`): write `0x01` (`BIT(0)`) every `15–21 s` (e.g. every 5th–7th `3 s` sample) while `USBIN_PLUGIN=1`, `OTG=0`, and hard-fault bits are clear.
          - `0x21042` (`CHARGING_ENABLE_CMD_REG`, PPID `0x210` + `0x42`): bite-recovery toggle (`0x00`, `100 ms` delay, `0x01`) **only** when **all** of these hold: `(0x1006 & 0x7) == 7` (`DISABLE_CHARGE`), `(0x1306 & 0x3) != 0` (`USBIN_INPUT_STATUS` present), `(0x1042 & 0x1) == 1`, `OTG == 0`, `BAT_PRESENT == 1`, `(0x100d & 0x0f) == 0` (JEITA hard hot/cold and AFP clear in `BATTERY_CHARGER_STATUS_7`), and `(0x1007 & 0x02) == 0` (`BAT_OV` clear in `BATTERY_CHARGER_STATUS_2`). Rate-limit recovery (max once per plug session or `>= 60 s` cooldown) so XNU never overrides a hardware fault shutdown `[C]`.
     3. **Rung B3b — Optional Wall-Charger `1.5 A` ICL Lift (`5` registers on PPID `0x213` only, separate approval; Gen 74 showed hardware already negotiates DCP+QC2.0 and 1400 mA autonomously, so only a 100 mA lift remains):**
        - Run **once per plug event** only when `USBIN_PLUGIN=1`, `OTG=0`, `APSD_STATUS` (`0x21307`) `BIT(0)` (`APSD_DTC_DONE`) `== 1`, `APSD_RESULT_STATUS` (`0x21308`) has **no** `SDP`/`CDP` (`bits 0, 2`) and **has** `DCP|FLOAT|OCP|QC2|QC3` (`bits 1, 3, 4, 5, 6`), and `USBIN_AICL_OPTIONS_CFG` (`0x21380` `BIT(2)` `USBIN_AICL_EN`) is confirmed `1`. PC ports (`SDP`/`CDP`) stay untouched at `500 mA`.
        - Allowed PPID `0x213` writes (matching `pmi632-chg-wdog.c` and `pmi632_charge.c`):
          1. `0x21363` (`USBIN_OPTIONS_2_CFG`): RMW mask `0x07` -> `0x00` (count float as DCP, matching stock `qcom,float-option = <1>`).
          2. `0x21370` (`USBIN_CURRENT_LIMIT_CFG`): write `30` (`1500 mA` in `50 mA` steps; below stock `1550 mA` DT limit and `2000 mA` UEFI FCC).
          3. `0x21342` (`CMD_ICL_OVERRIDE`): RMW mask `0x01` -> `0x00` (keep hardware AICL active).
          4. `0x21365` (`USBIN_LOAD_CFG`): RMW mask `0x10` -> `0x00` (`ICL_OVERRIDE_AFTER_APSD = 0`).
          5. `0x21366` (`USBIN_ICL_OPTIONS`): RMW mask `0x01` -> `0x01` (`USBIN_MODE_CHG = 1`).
        - Read back `ICL_STATUS` (`0x21107`) after `200 ms` and log achieved ICL (`icl * 50 mA`).
   - **SPMI v5 Write-Transport & Safety Gate Contract (`docs/pmic-audit.md` + `spmi-pmic-arb.c` `[S]`/`[C]`):**
     - **APID & EE ownership selection:** `cnfg` base `0x01c0a000`, `SPMI_OWNERSHIP_TABLE_REG(apid) = 0x0700 + 4 * apid` (NOTE: `+0x0700`, unlike SPMI v7's `+0x0000`). Because SPMI v5 allows multiple APIDs per PPID (`spmi-pmic-arb.c:892-920`), scan all APIDs matching `(ppid)` and pick one with `(cnfg_val & 0x7) == 0` (`write_ee == 0`), refusing any write if none is owned by `EE 0`.
     - **Least-privilege MMU mapping:** Write channel base is `chnls = 0x01e00000` with stride **`0x10000` (64 KiB) per APID** (`pmic_arb_offset_v5`: `0x10000 * apid`). Map **only a single `4 KiB` page per allowlisted APID** (`0x01e00000 + 0x10000 * apid`, size `0x1000`) rather than the 32 MiB `chnls` aperture so non-allowlisted PMIC peripherals remain unmapped at the MMU.
     - **Transaction sequence:** Write single byte to `WDATA0` (`+0x10`), `dsb sy`, write `CMD` (`+0x00`) = `(0u << 27) | ((offset & 0xffu) << 4)` (`PMIC_ARB_OP_EXT_WRITEL = 0`, `bc = 0`), poll `STATUS` (`+0x08`) for `DONE` (`BIT(0)`), and latch-disable on `FAIL|DENIED|DROPPED` (`0x0e`).
     - **Boot-arg gate & tests:** Default off (`gta4l-chg-persist=0|1|2`, `0` = read-only, `1` = B3a keeper only, `2` = B3a + B3b wall ICL). Keep the decision state machine in pure-C `Gta4lBatteryCore.c`, enforce a static `(periph, offset)` allowlist in `Gta4lBattery.c`, and update `scripts/test-gta4l-battery.py` + `scripts/test-gta4l-battery-core.c` to enforce the exact register allowlist, 4 KiB per-APID `chnls` mapping, `write_ee == 0` check, fault-refusal (`0x100d`/`0x1007`/`OTG`), and retry cap before flashing.
     - **Out of scope / permanently blocked from B3:** `ChgFvMax` (`0x1070`), `FCC` (`0x1061`), `JEITA` thresholds (`0x1090..0x109f`), `WD_CFG`/`SNARL_BARK_BITE_WD_CFG` (`0x1651`/`0x1653`), `qcom,smb1355`, Samsung `gpio_afc` (`9 V`), and all PM6125 `USID 0` regulators.
