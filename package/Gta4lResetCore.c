// SPDX-License-Identifier: BSD-2-Clause-Patent
/* Pure-C model for the gta4l Rung R1 recovery reboot button sequence and PON
 * restart-reason encoding; host-tested by scripts/test-gta4l-reset-core.c. */
#include "Gta4lResetCore.h"

int
gta4l_reset_step(struct gta4l_reset_sm *sm, uint32_t keys, uint64_t now_ns)
{
	uint64_t elapsed;

	switch (sm->state) {
	case GTA4L_RESET_IDLE:
		if (keys == GTA4L_RESET_KEY_VOLUP) {
			sm->state = GTA4L_RESET_VOLUP_PRESSED;
			sm->press_ns = now_ns;
		}
		return 0;

	case GTA4L_RESET_VOLUP_PRESSED:
		if (keys == GTA4L_RESET_KEY_VOLUP) {
			if (now_ns - sm->press_ns > GTA4L_RESET_TAP_MAX_NS) {
				sm->state = GTA4L_RESET_IDLE;
			}
			return 0;
		}
		elapsed = now_ns - sm->press_ns;
		if (keys == 0u && elapsed <= GTA4L_RESET_TAP_MAX_NS) {
			sm->state = GTA4L_RESET_SEEN_VOLUP;
			sm->mark_ns = now_ns;
		} else {
			sm->state = GTA4L_RESET_IDLE;
		}
		return 0;

	case GTA4L_RESET_SEEN_VOLUP:
		if (keys == 0u) {
			if (now_ns - sm->mark_ns > GTA4L_RESET_WINDOW_NS) {
				sm->state = GTA4L_RESET_IDLE;
			}
			return 0;
		}
		if (keys == GTA4L_RESET_KEY_VOLDOWN &&
		    now_ns - sm->mark_ns <= GTA4L_RESET_WINDOW_NS) {
			sm->state = GTA4L_RESET_VOLDOWN_PRESSED;
			sm->press_ns = now_ns;
		} else {
			sm->state = GTA4L_RESET_IDLE;
		}
		return 0;

	case GTA4L_RESET_VOLDOWN_PRESSED:
		if (keys == GTA4L_RESET_KEY_VOLDOWN) {
			if (now_ns - sm->press_ns > GTA4L_RESET_TAP_MAX_NS) {
				sm->state = GTA4L_RESET_IDLE;
			}
			return 0;
		}
		elapsed = now_ns - sm->press_ns;
		if (keys == 0u && elapsed <= GTA4L_RESET_TAP_MAX_NS) {
			sm->state = GTA4L_RESET_SEEN_VOLDOWN;
			sm->mark_ns = now_ns;
		} else {
			sm->state = GTA4L_RESET_IDLE;
		}
		return 0;

	case GTA4L_RESET_SEEN_VOLDOWN:
		if (keys == 0u) {
			if (now_ns - sm->mark_ns > GTA4L_RESET_WINDOW_NS) {
				sm->state = GTA4L_RESET_IDLE;
			}
			return 0;
		}
		if (keys == GTA4L_RESET_KEY_POWER &&
		    now_ns - sm->mark_ns <= GTA4L_RESET_WINDOW_NS) {
			sm->state = GTA4L_RESET_POWER_HELD;
			sm->press_ns = now_ns;
		} else {
			sm->state = GTA4L_RESET_IDLE;
		}
		return 0;

	case GTA4L_RESET_POWER_HELD:
		if (keys != GTA4L_RESET_KEY_POWER) {
			sm->state = GTA4L_RESET_IDLE;
			return 0;
		}
		if (now_ns - sm->press_ns >= GTA4L_RESET_HOLD_NS) {
			sm->state = GTA4L_RESET_FIRED;
			return 1;
		}
		return 0;

	case GTA4L_RESET_FIRED:
		if (keys == 0u) {
			sm->state = GTA4L_RESET_IDLE;
		}
		return 0;

	default:
		sm->state = GTA4L_RESET_IDLE;
		return 0;
	}
}

uint8_t
gta4l_reset_pon_spare(uint8_t old, unsigned reason)
{
	return (uint8_t)((old & 0x01u) | ((reason & 0x7fu) << 1));
}
