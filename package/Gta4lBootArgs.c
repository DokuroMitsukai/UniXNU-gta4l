// SPDX-License-Identifier: BSD-2-Clause-Patent
/*
 * Built-in gta4l boot-argument defaults.
 *
 * PE_parse_boot_argn falls back to this string only when the key is absent
 * from the command line; the command line always wins and key=0 disables a
 * default. Without Gta4lBootArgsData.h (no defaults configured) the string is
 * empty and lookup behaves exactly as before.
 */
#include <stddef.h>

#if __has_include("Gta4lBootArgsData.h")
#include "Gta4lBootArgsData.h"
#else
#define GTA4L_BOOT_ARGS_DEFAULTS ""
#endif

const char *
gta4l_boot_args_default(void)
{
	return GTA4L_BOOT_ARGS_DEFAULTS;
}

void
gta4l_boot_args_log(void)
{
	extern void kprintf(const char *format, ...);
	const char *defaults = gta4l_boot_args_default();

	if (defaults[0] != '\0') {
		kprintf("GTA4L-BOOTARGS %s\n", defaults);
	}
}
