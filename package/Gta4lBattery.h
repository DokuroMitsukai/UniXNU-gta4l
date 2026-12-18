/* SPDX-License-Identifier: BSD-2-Clause-Patent */
#ifndef GTA4L_BATTERY_H
#define GTA4L_BATTERY_H

#include <stdint.h>

#define GTA4L_BATTERY_ARG "gta4l-battery"
#define GTA4L_BATTERY_PERSIST_ARG "gta4l-chg-persist"
#define GTA4L_BATTERY_PERSIST_MAX 1
#define GTA4L_BATTERY_PERSIST_PET_MS 15000u
#define GTA4L_BATTERY_PERSIST_RECOVER_MS 60000u
#define GTA4L_BATTERY_PERSIST_RECOVER_MAX 4u
#define GTA4L_BATTERY_DESIGN_MAH 7040
#define GTA4L_BATTERY_POLL_MS 3000u

struct gta4l_battery_inputs {
	uint64_t now_ms;
	int voltage_raw;    /* QG 0xc0 raw, -1 unavailable */
	int current_raw;    /* QG 0xc2 raw, -1 unavailable */
	int subtype;        /* QG peripheral subtype at 0x05, -1 unavailable */
	int present_raw;    /* QG_STATUS1 at 0x08, -1 unavailable */
	int usb_plug;       /* 1 cable present, 0 none, -1 unavailable */
	int otg;            /* 1 OTG boost on, 0 off, -1 unavailable */
	int charger_status; /* BATTERY_CHARGER_STATUS_1 low 3 bits, -1 unavailable */
	int typec_status;   /* TYPE_C_SNK_STATUS raw, -1 unavailable */
	int usbin_status;    /* USBIN_INPUT_STATUS raw, -1 unavailable */
	int status2;         /* BATTERY_CHARGER_STATUS_2 raw, -1 unavailable */
	int status7;         /* BATTERY_CHARGER_STATUS_7 raw, -1 unavailable */
	int chg_enable;      /* CHARGING_ENABLE_CMD raw, -1 unavailable */
};

struct gta4l_battery_sample {
	int valid;
	int present;
	int external;
	int charging;
	int full;
	int percent;
	int stage;
	int voltage_mv;
	int current_ma;
	int ocv_mv;
	int time_remaining_min;
	int design_mah;
	int full_mah;
	int raw_mah;
	int adapter_kind; /* 0 none, 1 USB standard, 2 1.5 A, 3 3.0 A */
	int adapter_voltage_mv;
	int adapter_current_ma;
	int adapter_watts;
	int voltage_raw;
	int current_raw;
	uint32_t samples;
};

struct gta4l_battery_state {
	int counting;
	int anchored;
	int full_latched;
	int full_seen;
	int empty_seen;
	int resyncing;
	int last_present;
	int last_external;
	int last_charging;
	int last_full;
	int last_percent;
	int last_stage;
	int last_vbat_uv;
	int last_ibat_ua;
	int64_t charge_uah;
	int64_t full_uah;
	int64_t design_uah;
	uint64_t last_ms;
	uint32_t samples;
	int persist_plugged;
	uint64_t persist_last_pet_ms;
	uint64_t persist_last_recover_ms;
	uint32_t persist_recovers;
};

struct gta4l_persist_decision {
	int pet;
	int recover;
	int fault;
};

#ifdef __cplusplus
extern "C" {
#endif
void gta4l_battery_state_init(struct gta4l_battery_state *state);
int gta4l_battery_decode_voltage_uv(unsigned raw);
int gta4l_battery_decode_current_ua(unsigned raw, unsigned subtype);
int gta4l_battery_ocv_soc(int ocv_uv);
void gta4l_battery_step(struct gta4l_battery_state *state,
    const struct gta4l_battery_inputs *in, struct gta4l_battery_sample *out);
void gta4l_battery_persist_step(struct gta4l_battery_state *state,
    const struct gta4l_battery_inputs *in,
    const struct gta4l_battery_sample *sample, int mode,
    struct gta4l_persist_decision *out);
void gta4l_battery_report(const struct gta4l_battery_sample *sample);
#ifdef __cplusplus
}
#endif

#endif /* GTA4L_BATTERY_H */
