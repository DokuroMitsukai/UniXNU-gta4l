/* SPDX-License-Identifier: BSD-2-Clause-Patent */
#ifndef GTA4L_RESET_CORE_H
#define GTA4L_RESET_CORE_H

#include <stdint.h>

#define GTA4L_RESET_ARG "gta4l-r1"

/* Button sequence: Volume-Up tap, Volume-Down tap, then hold Power.
 * Times are nanoseconds; Power alone has no PMIC S2 reset enabled and the
 * Power+Volume-Down chord needs 6.72 s, so a 3 s hold is safe. */
#define GTA4L_RESET_KEY_POWER 0x01u
#define GTA4L_RESET_KEY_VOLDOWN 0x02u
#define GTA4L_RESET_KEY_VOLUP 0x04u
#define GTA4L_RESET_WINDOW_NS 1000000000ull
#define GTA4L_RESET_TAP_MAX_NS 1000000000ull
#define GTA4L_RESET_HOLD_NS 3000000000ull
#define GTA4L_RESET_POLL_MS 20u

/* PM6125 PON GEN2 recovery restart reason and the IMEM cookie. */
#define GTA4L_RESET_PON_REASON_RECOVERY 0x01u
#define GTA4L_RESET_IMEM_RESTART_OFF 0x65cu
#define GTA4L_RESET_IMEM_RECOVERY 0x77665502u

enum gta4l_reset_state {
	GTA4L_RESET_IDLE = 0,
	GTA4L_RESET_VOLUP_PRESSED,
	GTA4L_RESET_SEEN_VOLUP,
	GTA4L_RESET_VOLDOWN_PRESSED,
	GTA4L_RESET_SEEN_VOLDOWN,
	GTA4L_RESET_POWER_HELD,
	GTA4L_RESET_FIRED,
};

struct gta4l_reset_sm {
	int state;
	uint64_t press_ns;
	uint64_t mark_ns;
};

/* Returns 1 once when Power has been held alone for GTA4L_RESET_HOLD_NS
 * after a Volume-Up tap then a Volume-Down tap. Any chord, timeout, wrong
 * key or early release returns to IDLE (0). */
int gta4l_reset_step(struct gta4l_reset_sm *sm, uint32_t keys,
    uint64_t now_ns);

/* GEN2 SOFT_RB_SPARE bits 7:1 = reason << 1; bit 0 is preserved. */
uint8_t gta4l_reset_pon_spare(uint8_t old, unsigned reason);

/* Programmatic recovery reboot trigger (used by the U2 bulk command).
 * Returns 0 without rebooting when the R1 hook/thread is not ready. */
int gta4l_reset_recovery(void);

/* Returns 1 when lockdownd cleared NVRAM auto-boot for EnterRecovery.
 * reboot_kernel() calls this to take RB_QUICK so the R1 hook resets to TWRP. */
int gta4l_reset_recovery_pending(void);

#endif
