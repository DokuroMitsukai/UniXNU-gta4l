// SPDX-License-Identifier: BSD-2-Clause-Patent
//
// gta4l board glue for the Himax HX83102E in-cell TDDI.
//
// This file owns the board resources the family protocol must not know about:
// the GCC QUP branch votes, the TLMM pinmux and GPIOs, the QUP SE0 GENI SPI
// engine, the panel table, the embedded firmware image, the interrupt route
// and the bounded diagnostic line. It is gated by the boot argument
// "gta4l-touch=1" and is inert otherwise.
//
// T1 stages are numbered so one panic photo localises a failure:
//   0 boot-argument/panel table
//   1 GCC maps, votes and halt check (no QUP register is touched before this)
//   2 pinmux and GPIO directions
//   3 SE0 snapshot, GENI SPI init/setup/clock
//   4 identification without a reset
//   5 identification after a software reset
//   6 identification after the GPIO 31 pulse (opt-in)
//   7 descriptor and partition parse
//   8 main/config upload and CRCs
//   9 firmware version readback
//  10 interrupt or polling path
#ifndef GTA4L_HIMAX_TOUCH_H
#define GTA4L_HIMAX_TOUCH_H

#include <sys/types.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define GTA4L_HIMAX_ARG "gta4l-touch"
#define GTA4L_HIMAX_SPIMODE_ARG "gta4l-touch-spimode"
#define GTA4L_HIMAX_HID_ARG "gta4l-touch-hid"
#define GTA4L_HIMAX_POLL_ARG "gta4l-touch-poll"
#define GTA4L_HIMAX_RESET_ARG "gta4l-touch-reset"
#define GTA4L_HIMAX_PANEL_ARG "gta4l-touch-panel"

#define GTA4L_HIMAX_STAGE_BOOT 0u
#define GTA4L_HIMAX_STAGE_CLOCK 1u
#define GTA4L_HIMAX_STAGE_PINS 2u
#define GTA4L_HIMAX_STAGE_SPI 3u
#define GTA4L_HIMAX_STAGE_ID 4u
#define GTA4L_HIMAX_STAGE_ID_SOFT 5u
#define GTA4L_HIMAX_STAGE_ID_GPIO 6u
#define GTA4L_HIMAX_STAGE_BLOB 7u
#define GTA4L_HIMAX_STAGE_UPLOAD 8u
#define GTA4L_HIMAX_STAGE_VERSION 9u
#define GTA4L_HIMAX_STAGE_EVENTS 10u
#define GTA4L_HIMAX_STAGE_DONE 11u

/* While stage 1 runs, the error field carries a negative progress marker so
 * one panic photo shows the last step reached. A real error replaces it.
 * Halt bits: 1 core 2x, 2 core, 4 M AHB, 8 S AHB, 16 SE0, 32 vote readback. */
#define GTA4L_HIMAX_PROGRESS_MAP (-101)
#define GTA4L_HIMAX_PROGRESS_SNAPSHOT (-102)
#define GTA4L_HIMAX_PROGRESS_VOTE (-103)
#define GTA4L_HIMAX_PROGRESS_HALT (-104)
#define GTA4L_HIMAX_PROGRESS_QUP (-105)
#define GTA4L_HIMAX_HALT_VOTE_MISSING (1u << 5)

/* One identification attempt's safe-mode diagnostics. */
struct gta4l_himax_attempt {
	volatile uint32_t conti;
	volatile uint32_t incr4;
	volatile uint32_t first;
	volatile uint32_t last;
	volatile uint32_t tries;
};

/* The panic report is a single bounded line assembled by the board glue. */
struct gta4l_himax_state {
	volatile uint32_t stage;
	volatile int32_t error;
	volatile uint32_t panel_default;
	volatile uint32_t spi_mode;
	volatile uint32_t clock_hz;
	volatile uint32_t reset_path;
	volatile uint32_t id[4];
	volatile uint32_t se_proto;
	volatile uint32_t se_fw_revision;
	volatile uint32_t rcg_cfg;
	volatile uint32_t rcg_cmd;
	volatile uint32_t halt_mask;
	volatile uint32_t blob_parts;
	volatile uint32_t main_crc;
	volatile uint32_t cfg_crc_sw;
	volatile uint32_t cfg_crc_hw;
	volatile uint32_t main_tries;
	volatile uint32_t cfg_tries;
	volatile uint32_t fw_version;
	volatile uint32_t cid_version;
	volatile uint32_t panel_version;
	volatile uint32_t irq_attached;
	volatile uint32_t irq_count;
	volatile uint32_t poll_count;
	volatile uint32_t event_count;
	volatile uint32_t down_count;
	volatile uint32_t up_count;
	volatile uint32_t checksum_fail;
	volatile uint32_t raw_events;
	volatile uint32_t edge_count;
	volatile uint32_t low_samples;
	volatile uint32_t read_count;
	volatile uint32_t read_errors;
	volatile uint32_t decode_errors;
	volatile uint32_t zero_reports;
	volatile uint32_t exception_count;
	volatile uint32_t last_hdr;
	volatile uint32_t fallback_reports;
	volatile uint32_t last_count;
	volatile uint32_t last_x;
	volatile uint32_t last_y;
	volatile uint32_t max_id;
	volatile uint32_t hid_requested;
	volatile uint32_t hid_reports;
	volatile uint32_t reads;
	volatile uint32_t writes;
	volatile uint32_t bus_errors;
	volatile uint32_t geni_irq;
	volatile uint32_t geni_status;
	volatile uint32_t geni_snap;
	volatile uint32_t pin_ctl[6];
	volatile uint32_t pin_io[6];
	volatile uint32_t loopback_ok;
	volatile uint32_t loopback_rx;
	struct gta4l_himax_attempt attempt[3];
	volatile uint32_t event_ms;
};

extern struct gta4l_himax_state gta4l_himax;

void gta4l_himax_preflight(void);
void gta4l_himax_start(void);
void gta4l_himax_run(void);
int gta4l_himax_report(char *out, size_t size);

#ifdef __cplusplus
}
#endif

#endif /* GTA4L_HIMAX_TOUCH_H */
