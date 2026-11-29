# gta4l bounded host-local SDHCI initialization

Status: diagnostic only (`package/Gta4lSdhciHostInit.c`), superseded for
normal boots by the eMMC core in [storage.md](storage.md). Its v2 image booted
on the tablet and completed the host-local stages: the standard reset
self-cleared, the internal clock became stable, and bus power, card clock and
vendor power state were unchanged. This page is the write contract that
`scripts/oracle-gta4l-sdhci-host-init.py` parses; the bring-up record is in
the maintainer-local archived copy at tag `archive/bringup-history-20261129` (not published).

## Purpose

The next probe may initialize only controller-local state that does not require
the eMMC rails or the card. It must not submit a command, touch the data/FIFO
window, program DMA, enable bus power, enable the card clock, acknowledge a
vendor power request, or write storage.

The probe is opt-in:

```text
gta4l-sdhci-host-init=1
```

If the argument is absent there must be no controller or GCC mapping and no
register access. If `gta4l-sdhci-audit=1` or `gta4l-sdhci-snapshot=1` is also
present, the probe must refuse before any mapping so an earlier panic cannot
hide the requested test.

## Power prerequisite

The live FDT resolves the controller supplies as RPM-SMD resources:

| Property | Phandle | Live node | Regulator |
| --- | --- | --- | --- |
| `vdd-supply` | `0x1f7` | `/soc/qcom,rpm-smd/rpm-regulator-ldoa24/regulator-l24` | `pm6125_l24` |
| `vdd-io-supply` | `0x1f0` | `/soc/qcom,rpm-smd/rpm-regulator-ldoa11/regulator-l11` | `pm6125_l11` |

The same live node reports:

- L24 range `2,704,000`–`3,600,000` µV, `qcom,init-voltage` `2,704,000` µV.
- L11 range `1,704,000`–`1,952,000` µV, `qcom,init-voltage` `1,704,000` µV.
- SDHCI `qcom,vdd-voltage-level` `2,960,000` µV.
- SDHCI `qcom,vdd-io-voltage-level` `1,800,000` µV.
- `qcom,vdd-io-always-on` and `qcom,vdd-io-lpm-sup` are present as booleans.

These are board-description values, not proof of the XNU-time rail state. The
recovery L24 reading was internally inconsistent, and the XNU handoff has not
measured either rail.

No Qualcomm RPM, RPMh, SPMI or regulator component is present in this tree.
`ShengPlatformPower.cpp` publishes the original Apple PMGR nub; it is not a
Qualcomm regulator or power-domain driver. There is therefore no supported XNU
mechanism in this tree to enable, disable or set L24/L11.

**Decision: the power stage is blocked.** The first host-init probe must keep
`SDHCI_POWER_CONTROL` bus power off, keep the card clock off, and not clear or
acknowledge `CORE_PWRCTL_STATUS`. A future power milestone must first implement
and test an XNU RPM/SPMI/regulator path or prove a retained-rail contract.

The pinned mainline gta4l port is consistent with, but does not establish, the
retained-rail reading. It enables
`sdhc_1` without `vmmc-supply` or `vqmmc-supply`; `pm6125_l24a` and
`pm6125_l11a` are defined but unreferenced. Its RPM path is GLINK over
`sram@45f0000`, and its regulator driver returns cached state only, with no
hardware readback. The port relies on the eMMC/L11/L24 rail enable and voltage
state left by firmware, which it does not read back. The SDHCI
`core_vendor_spec` pad-switch bits are not inherited: the probe's `0xa9c` write
clears them and `caps == 0` prevents re-enable. That is a reference design, not
proof of the XNU-time state. The archived `docs/rpm-power-interface.md` and
`docs/linux-regulator-lifecycle.md` (maintainer-local tag `archive/bringup-history-20261129`)
give the `drivers/mmc/host/sdhci-msm.c` line ranges in the pinned
`https://github.com/limonabisi/linux-gta4l` commit
`cf5f763f0ef8a5b4d8bb4163833cba1160c51894`.

`SDHCI_POWER_CONTROL == 0` is not evidence that L24/L11 are off or on. It only
reports the controller's own bus-power bit.

## Shared placement

The bounded host-init probe stays in `UniXNU-gta4l` because its preconditions,
write set and report are board handoff policy for this tablet. Reusable SM6115
controller register definitions and operations belong in
`UniXNU-sm6115-common` only when a second consumer needs the same contract; do
not move the board policy there prematurely.

A future RPM-SMD/SPMI/regulator path is different: it is an SoC-wide resource
contract, not a gta4l SDHCI detail. Implement and test it in the shared SM6115
component, then let the board select it through the DTS supplies. The SDHCI
probe must not grow a private regulator driver.

## Proposed stages

### Stage 0 — preconditions

- Map only the controller 4 KiB window and the GCC SDCC1 4 KiB page.
- Read and validate the v5 MCI version; an unexpected major version refuses
  before the GCC mapping and before any write.
- Capture standard, vendor and GCC state.
- Refuse if the card clock is enabled, bus power is enabled, CMD/DAT inhibit is
  set, or the SDCC1 block reset is asserted.
- Refuse if the apps/AHB/ICE branches are not enabled and not unhalted, or if
  the apps RCG is not the observed parent-4/divider-1/MN-off configuration.
- Do not overwrite an unexpected state merely to force the test to proceed.

### Stage 1 — GCC verification, no writes

The audit already observed the only configuration this probe accepts:

- `ac=00004221`, `ahb=00000001`, `ice=00004229`: `CBCR_CLOCK_ENABLE` set and
  `CBCR_CLK_OFF` clear.
- `bcr=00000000`: SDCC1 block reset not asserted.
- `cmd=00000000`: no RCG update in progress and root not off.
- `cfg=00000401`: source select 4 (`GPLL6`), divider encoding 1, M/N mode off.
- `m=00000001`, `n=000000fe`, `d=000000fd`.

Stage 1 only reads and checks these conditions. It does not reprogram a
branch, PLL, RCG or the block reset. Preserving the already-running
configuration is safer than replaying a Linux initialization sequence.

### Stage 2 — interrupt suppression and controller reset

- If `INT_ENABLE` or `SIGNAL_ENABLE` is nonzero, write zero to suppress
  signalling for the polling-only probe. Record the prior values.
- Write `SDHCI_SOFTWARE_RESET = SDHCI_RESET_ALL` (`0x2F = 0x01`).
- Poll for self-clear with a bounded deadline.
- Capture post-reset standard and vendor state. Do not assume the pre-reset
  vendor values survive. Revalidate the MCI version and require bus power and
  card clock still off.

### Stage 3 — internal clock only

- Read `SDHCI_CLOCK_CONTROL`.
- Write `(old & ~SDHCI_CLOCK_CARD_EN) | SDHCI_CLOCK_INT_EN`; do not set the card
  clock bit.
- Poll for `SDHCI_CLOCK_INT_STABLE` and `SDHCI_CLOCK_INT_EN`.
- Read the register once more immediately after the stable poll read and require
  the same stable bits before any stage-4 access.
- Require `SDHCI_CLOCK_CARD_EN == 0` after the write.
- The controller may be at the existing nominal 384 MHz SDCC1 apps rate; the
  probe does not measure it and does not program a card-clock divider.

### Stage 4 — power, blocked

No power-control, regulator, VDDCX, interconnect or vendor power-request write
is issued. After the final clock confirmation, read `PRESENT_STATE`,
`POWER_CONTROL`, `INT_ENABLE`, `SIGNAL_ENABLE`, `SOFTWARE_RESET`,
`CORE_GENERICS`, `CORE_PWRCTL_STATUS`, `CORE_PWRCTL_MASK`,
`CORE_VENDOR_SPEC`, `CORE_DDR_CONFIG` and `CORE_DLL_STATUS`; the oracle
requires these final observations `[S]`. Report:

```text
HOST INIT REPORT: host-local stages complete; power stage blocked;
vendor state reported, not enforced
```

### Stage 5 — report

Report before/after values and completed stages with an intentional panic. No
card command follows. The report does not reject an unexpected vendor value or a
pending vendor power request; it only surfaces them.

## Write contract

| Offset | Width | Register | Write | Preconditions | Expected | Deadline | Failure |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `0x34` | 32 | Interrupt Status Enable | `0` | mapped, version valid | reads `0` | immediate | report last value |
| `0x38` | 32 | Interrupt Signal Enable | `0` | mapped, version valid | reads `0` | immediate | report last value |
| `0x2F` | 8 | Software Reset | `SDHCI_RESET_ALL` (`0x01`) | interrupts suppressed | self-clears to `0` | 10 ms and fixed loop cap | reset timeout |
| `0x2C` | 16 | Clock Control | `(old & ~0x0004) \| 0x0001` | post-reset, card clock off | `INT_EN` and `INT_STABLE` set, `CARD_EN` clear | 10 ms and fixed loop cap | clock timeout |

No other write is permitted. In particular:

- no `SDHCI_POWER_CONTROL` write;
- no vendor `CORE_SWRST`, `CORE_PWRCTL_CLEAR`, `CORE_PWRCTL_CTL` or DLL write;
- no GCC branch/RCG/PLL/BCR write;
- no CQHCI, ICE, SMMU or data-window access;
- no command, response, data, DMA or storage access.

## Timeout and reporting

Use a monotonic source that does not depend on the XNU timebase conversion path
being available at this early point. The conservative choice is the ARM generic
counter (`CNTVCT_EL0`) with the documented 19.2 MHz SM6115 timebase:

- 10 ms budget = `192,000` counter ticks.
- Every poll also has a fixed iteration cap so a stuck counter cannot create an
  unbounded loop.
- Each failure reports the stage, last observed register value and whether the
  counter advanced.
- A deadline cannot protect against an MMIO transaction that itself hangs;
  that limitation remains.

Suggested report shape:

```text
GTA4L-SDHCI HOST INIT REPORT: host-local stages complete; power stage blocked; vendor state reported, not enforced
GTA4L-SDHCI HOST INIT BEFORE ps=... clk=... pwr=... ie=... se=... ...
GTA4L-SDHCI HOST INIT GCC bcr=... ac=... ahb=... ice=... cmd=... cfg=...
GTA4L-SDHCI HOST INIT AFTER ps=... clk=... pwr=... ie=... se=... reset=...
```
