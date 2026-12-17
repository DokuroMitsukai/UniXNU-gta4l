// SPDX-License-Identifier: BSD-2-Clause-Patent
/* Pure-C helpers for the gta4l U1 USB bring-up; host-tested by
 * scripts/test-gta4l-usb-core.c. */
#include "Gta4lUsbCore.h"

uint8_t
gta4l_usb_qusb2_tune2(uint32_t efuse, int correction, uint8_t current)
{
	uint32_t mask;
	uint32_t value;

	mask = (1u << GTA4L_USB_QUSB2_TUNE2_EFUSE_BITS) - 1u;
	value = (efuse >> GTA4L_USB_QUSB2_TUNE2_EFUSE_BIT_POS) & mask;
	if (value == 0u) {
		return current;
	}
	if (correction > 5 || correction < -10) {
		/* Driver warns and keeps the raw value. */
	} else if (correction != 0) {
		value = ((uint32_t)((int)value + correction)) & mask;
		if (value == 0u) {
			return current;
		}
	}
	return (uint8_t)((current & 0x0fu) | ((value & 0x0fu) << 4));
}

int
gta4l_usb_gdsc_on(uint32_t gdsc)
{
	return (gdsc & (1u << 31)) != 0u;
}

int
gta4l_usb_clk_enabled(uint32_t cbcr)
{
	return (cbcr & 1u) != 0u && (cbcr & (1u << 31)) == 0u;
}

uint32_t
gta4l_usb_dsts_speed(uint32_t dsts)
{
	return dsts & GTA4L_USB_DSTS_SPEED_MASK;
}

uint32_t
gta4l_usb_dsts_link(uint32_t dsts)
{
	return (dsts >> GTA4L_USB_DSTS_LINK_SHIFT) & GTA4L_USB_DSTS_LINK_MASK;
}

int
gta4l_usb_dsts_is_hs(uint32_t dsts)
{
	return gta4l_usb_dsts_speed(dsts) == GTA4L_USB_DSTS_HIGHSPEED &&
	    gta4l_usb_dsts_link(dsts) == GTA4L_USB_DSTS_U0;
}
