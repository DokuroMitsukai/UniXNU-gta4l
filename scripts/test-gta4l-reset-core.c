/* SPDX-License-Identifier: BSD-2-Clause-Patent */
/* Host unit test for the pure-C gta4l R1 recovery-reboot core. */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "Gta4lResetCore.h"

#define MS(x) ((uint64_t)(x) * 1000000ull)

static void
valid_taps(struct gta4l_reset_sm *sm, uint64_t *t)
{
	assert(!gta4l_reset_step(sm, GTA4L_RESET_KEY_VOLUP, *t));
	*t += MS(80);
	assert(!gta4l_reset_step(sm, 0, *t));
	*t += MS(200);
	assert(!gta4l_reset_step(sm, GTA4L_RESET_KEY_VOLDOWN, *t));
	*t += MS(90);
	assert(!gta4l_reset_step(sm, 0, *t));
	*t += MS(250);
}

int
main(void)
{
	struct gta4l_reset_sm sm = {0};
	uint64_t t = 0;

	/* PON GEN2 SOFT_RB_SPARE (bits 7:1, bit 0 preserved). */
	assert(GTA4L_RESET_HOLD_NS == 3000000000ull);
	assert(GTA4L_RESET_IMEM_RESTART_OFF == 0x65cu);
	assert(GTA4L_RESET_IMEM_RECOVERY == 0x77665502u);
	assert(gta4l_reset_pon_spare(0x00, 0x01) == 0x02);
	assert(gta4l_reset_pon_spare(0x01, 0x01) == 0x03);
	assert(gta4l_reset_pon_spare(0xfe, 0x01) == 0x02);
	assert(gta4l_reset_pon_spare(0x55, 0x01) == 0x03);
	assert(gta4l_reset_pon_spare(0xaa, 0x7f) == 0xfe);
	assert(gta4l_reset_pon_spare(0x01, 0x7f) == 0xff);
	assert(gta4l_reset_pon_spare(0x00, 0x81) == 0x02);

	/* Valid sequence: VolUp tap, VolDown tap, Power held 3 s. */
	valid_taps(&sm, &t);
	assert(!gta4l_reset_step(&sm, GTA4L_RESET_KEY_POWER, t));
	t += MS(2900);
	assert(!gta4l_reset_step(&sm, GTA4L_RESET_KEY_POWER, t));
	t += MS(100);
	assert(gta4l_reset_step(&sm, GTA4L_RESET_KEY_POWER, t) == 1);
	t += MS(20);
	assert(gta4l_reset_step(&sm, GTA4L_RESET_KEY_POWER, t) == 0);
	t += MS(20);
	assert(!gta4l_reset_step(&sm, 0, t));
	assert(sm.state == GTA4L_RESET_IDLE);

	/* Works again after release with fresh taps. */
	t += MS(100);
	valid_taps(&sm, &t);
	assert(!gta4l_reset_step(&sm, GTA4L_RESET_KEY_POWER, t));
	t += MS(3000);
	assert(gta4l_reset_step(&sm, GTA4L_RESET_KEY_POWER, t) == 1);
	t += MS(20);
	assert(!gta4l_reset_step(&sm, 0, t));

	/* Wrong order: VolUp tap then Power (no VolDown). */
	memset(&sm, 0, sizeof(sm));
	t = 0;
	assert(!gta4l_reset_step(&sm, GTA4L_RESET_KEY_VOLUP, t));
	t += MS(80);
	assert(!gta4l_reset_step(&sm, 0, t));
	t += MS(200);
	assert(!gta4l_reset_step(&sm, GTA4L_RESET_KEY_POWER, t));
	t += MS(3000);
	assert(gta4l_reset_step(&sm, GTA4L_RESET_KEY_POWER, t) == 0);

	/* Window expired between VolUp and VolDown. */
	memset(&sm, 0, sizeof(sm));
	t = 0;
	assert(!gta4l_reset_step(&sm, GTA4L_RESET_KEY_VOLUP, t));
	t += MS(80);
	assert(!gta4l_reset_step(&sm, 0, t));
	t += MS(1200);
	assert(!gta4l_reset_step(&sm, GTA4L_RESET_KEY_VOLDOWN, t));
	t += MS(80);
	assert(!gta4l_reset_step(&sm, 0, t));
	assert(sm.state == GTA4L_RESET_IDLE);
	t += MS(200);
	assert(!gta4l_reset_step(&sm, GTA4L_RESET_KEY_POWER, t));
	t += MS(3000);
	assert(gta4l_reset_step(&sm, GTA4L_RESET_KEY_POWER, t) == 0);

	/* Window expired between VolDown release and Power press. */
	memset(&sm, 0, sizeof(sm));
	t = 0;
	valid_taps(&sm, &t);
	t += MS(1200);
	assert(!gta4l_reset_step(&sm, GTA4L_RESET_KEY_POWER, t));
	t += MS(3000);
	assert(gta4l_reset_step(&sm, GTA4L_RESET_KEY_POWER, t) == 0);

	/* Power+VolDown chord (PMIC 6.72 s reset chord) is rejected. */
	memset(&sm, 0, sizeof(sm));
	t = 0;
	valid_taps(&sm, &t);
	assert(!gta4l_reset_step(&sm, GTA4L_RESET_KEY_POWER |
	    GTA4L_RESET_KEY_VOLDOWN, t));
	t += MS(3000);
	assert(gta4l_reset_step(&sm, GTA4L_RESET_KEY_POWER |
	    GTA4L_RESET_KEY_VOLDOWN, t) == 0);
	/* VolUp+Power chord (screenshot) is rejected too. */
	memset(&sm, 0, sizeof(sm));
	t = 0;
	valid_taps(&sm, &t);
	assert(!gta4l_reset_step(&sm, GTA4L_RESET_KEY_POWER |
	    GTA4L_RESET_KEY_VOLUP, t));
	t += MS(3000);
	assert(gta4l_reset_step(&sm, GTA4L_RESET_KEY_POWER |
	    GTA4L_RESET_KEY_VOLUP, t) == 0);

	/* Other key added during the Power hold aborts. */
	memset(&sm, 0, sizeof(sm));
	t = 0;
	valid_taps(&sm, &t);
	assert(!gta4l_reset_step(&sm, GTA4L_RESET_KEY_POWER, t));
	t += MS(1000);
	assert(!gta4l_reset_step(&sm, GTA4L_RESET_KEY_POWER |
	    GTA4L_RESET_KEY_VOLDOWN, t));
	t += MS(2500);
	assert(gta4l_reset_step(&sm, GTA4L_RESET_KEY_POWER, t) == 0);

	/* Early release before 3 s does not fire; re-press needs new taps. */
	memset(&sm, 0, sizeof(sm));
	t = 0;
	valid_taps(&sm, &t);
	assert(!gta4l_reset_step(&sm, GTA4L_RESET_KEY_POWER, t));
	t += MS(2500);
	assert(!gta4l_reset_step(&sm, 0, t));
	assert(sm.state == GTA4L_RESET_IDLE);
	t += MS(100);
	assert(!gta4l_reset_step(&sm, GTA4L_RESET_KEY_POWER, t));
	t += MS(3000);
	assert(gta4l_reset_step(&sm, GTA4L_RESET_KEY_POWER, t) == 0);

	/* Long Volume-Up press (> 1 s tap) is rejected. */
	memset(&sm, 0, sizeof(sm));
	t = 0;
	assert(!gta4l_reset_step(&sm, GTA4L_RESET_KEY_VOLUP, t));
	t += MS(1200);
	assert(!gta4l_reset_step(&sm, 0, t));
	assert(sm.state == GTA4L_RESET_IDLE);
	t += MS(100);
	assert(!gta4l_reset_step(&sm, GTA4L_RESET_KEY_VOLDOWN, t));
	t += MS(80);
	assert(!gta4l_reset_step(&sm, 0, t));
	t += MS(200);
	assert(!gta4l_reset_step(&sm, GTA4L_RESET_KEY_POWER, t));
	t += MS(3000);
	assert(gta4l_reset_step(&sm, GTA4L_RESET_KEY_POWER, t) == 0);

	/* Volume-Down held too long is rejected. */
	memset(&sm, 0, sizeof(sm));
	t = 0;
	assert(!gta4l_reset_step(&sm, GTA4L_RESET_KEY_VOLUP, t));
	t += MS(80);
	assert(!gta4l_reset_step(&sm, 0, t));
	t += MS(200);
	assert(!gta4l_reset_step(&sm, GTA4L_RESET_KEY_VOLDOWN, t));
	t += MS(1200);
	assert(!gta4l_reset_step(&sm, 0, t));
	assert(sm.state == GTA4L_RESET_IDLE);

	printf("PASS gta4l reset core\n");
	return 0;
}
