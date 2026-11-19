// SPDX-License-Identifier: BSD-2-Clause-Patent
// Weak link-time fallbacks for the optional shared boot-progress hooks.
//
// The Legacy display probe was written for boards whose kernel carries the
// shared boot-progress layer.  gta4l S5s has CONFIG_XNU_BOOT_PROGRESS=0, so
// those symbols are absent.  These weak definitions keep the probe's
// optional null checks meaningful without changing the display path: the
// prepare hook reports "no writer active", the anchor declines, and the
// stage text is discarded.  A real strong implementation, if the board
// enables it later, overrides every definition here.
#include <stdint.h>

__attribute__((weak)) int
boot_progress_prepare_scanout(void)
{
	return 1;
}

__attribute__((weak)) void
boot_progress_cancel_scanout(void)
{
}

__attribute__((weak)) void
boot_progress_stage(const char *stage)
{
	(void)stage;
}

__attribute__((weak)) int
boot_progress_pulse_anchor(uintptr_t base, uint64_t bytes, unsigned width,
    unsigned height, unsigned stride)
{
	(void)base;
	(void)bytes;
	(void)width;
	(void)height;
	(void)stride;
	return 0;
}
