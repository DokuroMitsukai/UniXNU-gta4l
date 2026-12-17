/* SPDX-License-Identifier: BSD-2-Clause-Patent */
#ifndef GTA4L_USB_CORE_H
#define GTA4L_USB_CORE_H

#include <stdint.h>

#define GTA4L_USB_ARG "gta4l-usb"
/* Stage bits: 1 audit read-only, 2 GCC/BCR/QUSB2 PHY, 4 QSCRATCH/DWC3. */
#define GTA4L_USB_STAGE_AUDIT 0x1u
#define GTA4L_USB_STAGE_PHY 0x2u
#define GTA4L_USB_STAGE_DWC3 0x4u
#define GTA4L_USB_STAGE_ALL 0x7u

#define GTA4L_USB_DSTS_SPEED_MASK 0x7u
#define GTA4L_USB_DSTS_LINK_SHIFT 18u
#define GTA4L_USB_DSTS_LINK_MASK 0xfu
#define GTA4L_USB_DSTS_HIGHSPEED 0u
#define GTA4L_USB_DSTS_U0 0u

/* PM6125/PMI632 board QUSB2 values from live.dts. */
#define GTA4L_USB_QUSB2_TUNE2_EFUSE_BIT_POS 25u
#define GTA4L_USB_QUSB2_TUNE2_EFUSE_BITS 4u
#define GTA4L_USB_QUSB2_TUNE2_EFUSE_CORRECTION (-8)

/* QUSB2 TUNE2 high-nibble update from the efuse value and correction.
 * Mirrors qusb_phy_get_tune2_param: unfused (0) leaves the register alone,
 * the correction is applied only when the raw value is nonzero and within
 * the driver's valid range (<= 5 and >= -10). */
uint8_t gta4l_usb_qusb2_tune2(uint32_t efuse, int correction,
    uint8_t current);

/* GCC USB30 prim GDSC reports PWR_ON in bit 31 (e.g. f8222000). */
int gta4l_usb_gdsc_on(uint32_t gdsc);

/* GCC branch CBCR: bit 0 enable, bit 31 clock off. */
int gta4l_usb_clk_enabled(uint32_t cbcr);

/* DWC3 DSTS fields. */
uint32_t gta4l_usb_dsts_speed(uint32_t dsts);
uint32_t gta4l_usb_dsts_link(uint32_t dsts);
int gta4l_usb_dsts_is_hs(uint32_t dsts);

#endif
