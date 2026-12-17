/* SPDX-License-Identifier: BSD-2-Clause-Patent */
/* Host unit test for the pure-C gta4l U1 USB helpers. */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include "Gta4lUsbCore.h"

int
main(void)
{
	/* TUNE2: bits 28:25, low nibble preserved, correction -8. */
	assert(gta4l_usb_qusb2_tune2(0u, -8, 0x30) == 0x30);
	assert(gta4l_usb_qusb2_tune2(8u << 25, -8, 0x30) == 0x30);
	assert(gta4l_usb_qusb2_tune2(9u << 25, -8, 0x30) == 0x10);
	assert(gta4l_usb_qusb2_tune2(3u << 25, -8, 0x30) == 0xb0);
	assert(gta4l_usb_qusb2_tune2(0xfu << 25, -8, 0x3a) == 0x7a);
	assert(gta4l_usb_qusb2_tune2(0xfu << 25, 0, 0x30) == 0xf0);
	assert(gta4l_usb_qusb2_tune2(0xfu << 25, -8, 0x35) == 0x75);
	/* Out-of-range correction keeps the raw nibble. */
	assert(gta4l_usb_qusb2_tune2(0xfu << 25, 6, 0x30) == 0xf0);
	assert(gta4l_usb_qusb2_tune2(0xfu << 25, -11, 0x30) == 0xf0);

	assert(gta4l_usb_gdsc_on(0xf8222000u) == 1);
	assert(gta4l_usb_gdsc_on(0x00000000u) == 0);
	assert(gta4l_usb_clk_enabled(0x00000009u) == 1);
	assert(gta4l_usb_clk_enabled(0x80000009u) == 0);
	assert(gta4l_usb_clk_enabled(0x00000008u) == 0);

	assert(gta4l_usb_dsts_speed(0x00000000u) == 0);
	assert(gta4l_usb_dsts_link(0x00000000u) == 0);
	assert(gta4l_usb_dsts_is_hs(0x00000000u) == 1);
	assert(gta4l_usb_dsts_is_hs(0x00000001u) == 0);
	assert(gta4l_usb_dsts_is_hs(0x00140000u) == 0);
	assert(gta4l_usb_dsts_speed(0x00000005u) == 5);
	assert(gta4l_usb_dsts_link(0x000c0000u) == 3);

	printf("PASS gta4l usb core\n");
	return 0;
}
