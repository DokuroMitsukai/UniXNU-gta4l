// SPDX-License-Identifier: BSD-2-Clause-Patent
/*
 * Built-in gta4l boot-argument defaults.
 *
 * PE_boot_args returns the effective command line: the bootloader command
 * line followed by every built-in default whose key is not already present.
 * Both PE_parse_boot_argn and raw-token consumers (the eMMC block token
 * counts and the touch panel scan) see the same string, and a key on the
 * command line always wins (key=0 disables a default). Without
 * Gta4lBootArgsData.h (no defaults configured) the string is empty.
 */
#include <stddef.h>

#if __has_include("Gta4lBootArgsData.h")
#include "Gta4lBootArgsData.h"
#else
#define GTA4L_BOOT_ARGS_DEFAULTS ""
#endif

#define GTA4L_BOOT_LINE_LENGTH 1024u

const char *
gta4l_boot_args_default(void)
{
	return GTA4L_BOOT_ARGS_DEFAULTS;
}

static int
gta4l_boot_args_key_matches(const char *start, size_t length,
    const char *key, size_t key_length)
{
	size_t i;

	if (length == 0u || start[0] == '-') {
		return 0;
	}
	for (i = 0; i < length && start[i] != '='; i++) {
	}
	if (i != key_length) {
		return 0;
	}
	for (i = 0; i < key_length; i++) {
		if (start[i] != key[i]) {
			return 0;
		}
	}
	return 1;
}

static int
gta4l_boot_args_has_key(const char *line, const char *key, size_t key_length)
{
	const char *p = line;
	const char *start;
	size_t length;

	while (*p != '\0') {
		while (*p == ' ' || *p == '\t') {
			p++;
		}
		start = p;
		while (*p != '\0' && *p != ' ' && *p != '\t') {
			p++;
		}
		length = (size_t)(p - start);
		if (gta4l_boot_args_key_matches(start, length, key,
		    key_length)) {
			return 1;
		}
	}
	return 0;
}

const char *
gta4l_boot_args_effective(const char *command_line)
{
	static char buffer[GTA4L_BOOT_LINE_LENGTH];
	static int ready;
	const char *defaults = gta4l_boot_args_default();
	const char *p;
	size_t length = 0;
	size_t i;

	if (ready) {
		return buffer;
	}
	if (command_line != NULL) {
		while (command_line[length] != '\0' &&
		    length < sizeof(buffer) - 1u) {
			buffer[length] = command_line[length];
			length++;
		}
	}
	buffer[length] = '\0';
	p = defaults;
	while (*p != '\0') {
		const char *start;
		const char *eq;
		size_t arg_len;

		while (*p == ' ' || *p == '\t') {
			p++;
		}
		start = p;
		while (*p != '\0' && *p != ' ' && *p != '\t') {
			p++;
		}
		arg_len = (size_t)(p - start);
		if (arg_len == 0u) {
			break;
		}
		eq = start;
		while (eq < start + arg_len && *eq != '=') {
			eq++;
		}
		if (!gta4l_boot_args_has_key(buffer, start,
		    (size_t)(eq - start))) {
			if (length + 1u + arg_len < sizeof(buffer)) {
				buffer[length++] = ' ';
				for (i = 0; i < arg_len; i++) {
					buffer[length++] = start[i];
				}
				buffer[length] = '\0';
			}
		}
	}
	ready = 1;
	return buffer;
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
