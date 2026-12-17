// SPDX-License-Identifier: BSD-2-Clause-Patent
/*
 * Read-only PMI632 QGauge battery model.
 *
 * Register facts and scaling follow the PMI632 QGauge block used by the
 * upstream qcom_qg driver and the stock Wingtech P85943 profile:
 *   - 0xc0 voltage raw, 194637 nV/LSB, 0x8000 reset marker;
 *   - 0xc2 current raw, 152588 nA/LSB (subtype 3, 5 A) or 305176 (10 A),
 *     signed, positive out of the battery;
 *   - 0x08 bit 0 battery present; 0x05 subtype.
 * The percentage is counted from the current and started from the profile's
 * open-circuit-voltage table. This is intentionally read-only: no register
 * configuration and no charger control.
 */
#include "Gta4lBattery.h"

#define BATT_V_LSB_NV 194637
#define BATT_I_LSB_5A_NA 152588
#define BATT_I_LSB_10A_NA 305176
#define BATT_ADC_RESET 0x8000u
#define BATT_VBAT_MIN_UV 2000000
#define BATT_VBAT_MAX_UV 5000000
#define BATT_RESISTANCE_UOHM 350000
#define BATT_VMAX_UV 4400000
#define BATT_VMIN_UV 3400000
#define BATT_FULL_UA 150000
#define BATT_CHARGING_UA 30000
#define BATT_FULL_BELOW_MAX_UV 60000
#define BATT_EMPTY_ABOVE_VMIN_UV 100000
#define BATT_SETTLE_UA 300000
#define BATT_SETTLE_DIV 16
#define BATT_REST_UA 50000
#define BATT_REST_MS (10u * 60u * 1000u)
#define BATT_DRIFT_UA 1000000
#define BATT_DRIFT_PCT 25
#define BATT_DRIFT_DONE_PCT 5
#define BATT_MAX_GAP_MS 30000u

struct ocv_point {
	int uv;
	int percent;
};

/* Stock P85943-QRD-SCUD-ATL-4V4-7040mAh profile at 25 C. */
static const struct ocv_point batt_ocv_table[] = {
	{4377700, 100}, {4356100, 98}, {4332300, 96}, {4308500, 94},
	{4284700, 92}, {4260800, 90}, {4237400, 88}, {4214300, 86},
	{4191400, 84}, {4168600, 82}, {4146200, 80}, {4124600, 78},
	{4103500, 76}, {4083000, 74}, {4062700, 72}, {4043200, 70},
	{4024600, 68}, {4006700, 66}, {3990000, 64}, {3975500, 62},
	{3959500, 60}, {3936300, 58}, {3909600, 56}, {3890700, 54},
	{3877400, 52}, {3866700, 50}, {3858100, 48}, {3851000, 46},
	{3843600, 44}, {3836000, 42}, {3829100, 40}, {3823300, 38},
	{3818200, 36}, {3813600, 34}, {3809800, 32}, {3805900, 30},
	{3801900, 28}, {3797700, 26}, {3791500, 24}, {3782300, 22},
	{3771500, 20}, {3759800, 18}, {3746300, 16}, {3729700, 14},
	{3714900, 12}, {3706400, 10}, {3704000, 9}, {3702500, 8},
	{3700600, 7}, {3696000, 6}, {3671900, 5}, {3628200, 4},
	{3570500, 3}, {3491700, 2}, {3369000, 1}, {3000000, 0},
};

static int
batt_abs(int value)
{
	return value < 0 ? -value : value;
}

static int64_t
batt_clamp64(int64_t value, int64_t low, int64_t high)
{
	if (value < low) {
		return low;
	}
	if (value > high) {
		return high;
	}
	return value;
}

void
gta4l_battery_state_init(struct gta4l_battery_state *state)
{
	if (state == 0) {
		return;
	}
	state->counting = 0;
	state->anchored = 0;
	state->full_latched = 0;
	state->full_seen = 0;
	state->empty_seen = 0;
	state->resyncing = 0;
	state->last_present = 1;
	state->last_external = 0;
	state->last_charging = 0;
	state->last_full = 0;
	state->last_percent = -1;
	state->last_stage = 0;
	state->last_vbat_uv = 0;
	state->last_ibat_ua = 0;
	state->design_uah = (int64_t)GTA4L_BATTERY_DESIGN_MAH * 1000;
	state->full_uah = state->design_uah;
	state->charge_uah = 0;
	state->last_ms = 0;
	state->samples = 0;
	state->persist_plugged = 0;
	state->persist_last_pet_ms = 0;
	state->persist_last_recover_ms = 0;
	state->persist_recovers = 0;
}

int
gta4l_battery_decode_voltage_uv(unsigned raw)
{
	uint64_t value;

	if (raw == BATT_ADC_RESET) {
		return -1;
	}
	value = ((uint64_t)raw * BATT_V_LSB_NV) / 1000u;
	if (value < (uint64_t)BATT_VBAT_MIN_UV ||
	    value > (uint64_t)BATT_VBAT_MAX_UV) {
		return -1;
	}
	return (int)value;
}

int
gta4l_battery_decode_current_ua(unsigned raw, unsigned subtype)
{
	int16_t signed_raw = (int16_t)(raw & 0xffffu);
	int32_t lsb = subtype == 3u ? BATT_I_LSB_5A_NA : BATT_I_LSB_10A_NA;
	int64_t value;

	if ((raw & 0xffffu) == BATT_ADC_RESET) {
		return -0x7fffffff - 1;
	}
	value = (int64_t)signed_raw * (int64_t)lsb;
	/* The gauge reports positive current flowing out of the battery. */
	return (int)(-(value / 1000));
}

int
gta4l_battery_ocv_soc(int ocv_uv)
{
	unsigned int i;
	unsigned int count = (unsigned int)(sizeof(batt_ocv_table) /
	    sizeof(batt_ocv_table[0]));

	if (count == 0u) {
		return 0;
	}
	if (ocv_uv >= batt_ocv_table[0].uv) {
		return 100;
	}
	for (i = 1u; i < count; i++) {
		if (ocv_uv >= batt_ocv_table[i].uv) {
			const struct ocv_point *hi = &batt_ocv_table[i - 1u];
			const struct ocv_point *lo = &batt_ocv_table[i];
			int64_t span = (int64_t)hi->uv - (int64_t)lo->uv;
			int64_t offset = (int64_t)ocv_uv - (int64_t)lo->uv;
			int64_t pct = (int64_t)lo->percent * span +
			    (int64_t)(hi->percent - lo->percent) * offset;
			return (int)((pct + span / 2) / span);
		}
	}
	return 0;
}

static int
batt_typec_kind(int typec, int external)
{
	if (!external || typec < 0) {
		return 0;
	}
	if ((typec & 0x08) != 0) {
		return 1;
	}
	if ((typec & 0x04) != 0) {
		return 2;
	}
	if ((typec & 0x02) != 0) {
		return 3;
	}
	return 0;
}

static void
batt_adapter(int kind, int *mv, int *ma, int *watts)
{
	*ma = 0;
	*mv = 5000;
	if (kind == 1) {
		*ma = 500;
	} else if (kind == 2) {
		*ma = 1500;
	} else if (kind == 3) {
		*ma = 3000;
	}
	*watts = (*mv * *ma + 500000) / 1000000;
}

void
gta4l_battery_step(struct gta4l_battery_state *state,
    const struct gta4l_battery_inputs *in, struct gta4l_battery_sample *out)
{
	int vbat_uv;
	int ibat_ua = 0;
	int ocv_uv;
	int present;
	int external;
	int stage;
	int terminated;
	int chg_state;
	int soc;
	int64_t settle;
	uint64_t gap_ms;

	if (state == 0 || in == 0 || out == 0) {
		return;
	}
	out->valid = 0;
	out->samples = state->samples;
	if (in->voltage_raw < 0) {
		return;
	}
	vbat_uv = gta4l_battery_decode_voltage_uv((unsigned)in->voltage_raw);
	if (vbat_uv < 0) {
		return;
	}
	if (in->current_raw >= 0) {
		int decoded = gta4l_battery_decode_current_ua(
		    (unsigned)in->current_raw,
		    in->subtype >= 0 ? (unsigned)in->subtype : 0u);
		if (decoded != (-0x7fffffff - 1)) {
			ibat_ua = decoded;
		}
	}
	present = in->present_raw >= 0 ? (in->present_raw & 1) :
	    state->last_present;
	external = in->usb_plug > 0 && !(in->otg > 0);
	stage = in->charger_status >= 0 ? (in->charger_status & 7) :
	    state->last_stage;
	if (!external) {
		stage = 0;
	}
	ocv_uv = vbat_uv - (int)(((int64_t)ibat_ua *
	    BATT_RESISTANCE_UOHM) / 1000000);

	if (!state->counting) {
		state->charge_uah = (int64_t)gta4l_battery_ocv_soc(ocv_uv) *
		    state->full_uah / 100;
		state->counting = 1;
	} else {
		gap_ms = in->now_ms >= state->last_ms ?
		    in->now_ms - state->last_ms : 0u;
		if (gap_ms <= BATT_MAX_GAP_MS) {
			int64_t avg_ua = ((int64_t)ibat_ua +
			    state->last_ibat_ua) / 2;
			state->charge_uah += (avg_ua * (int64_t)gap_ms) /
			    3600000;
		} else if (gap_ms >= BATT_REST_MS &&
		    batt_abs(ibat_ua) < BATT_REST_UA) {
			state->charge_uah = (int64_t)gta4l_battery_ocv_soc(
			    ocv_uv) * state->full_uah / 100;
			state->anchored = 1;
		} else {
			int64_t rest_ua = ibat_ua < 0 ? ibat_ua : 0;
			state->charge_uah += (rest_ua * (int64_t)gap_ms) /
			    3600000;
		}
	}
	state->last_ms = in->now_ms;

	/* Settle toward OCV only on battery: while external is set the
	 * charger holds the voltage up, and a disabled charger leaves the
	 * count parked there instead of climbing toward the OCV table. */
	if (!state->anchored && !external && batt_abs(ibat_ua) < BATT_SETTLE_UA) {
		settle = (int64_t)gta4l_battery_ocv_soc(ocv_uv) *
		    state->full_uah / 100;
		state->charge_uah += (settle - state->charge_uah) /
		    BATT_SETTLE_DIV;
	}
	if (state->anchored && !external && batt_abs(ibat_ua) <
	    BATT_DRIFT_UA) {
		int vsoc = gta4l_battery_ocv_soc(ocv_uv);
		int csoc = (int)(batt_clamp64(state->charge_uah, 0,
		    state->full_uah) * 100 / state->full_uah);
		int diff = batt_abs(vsoc - csoc);

		if (!state->resyncing && diff > BATT_DRIFT_PCT) {
			state->resyncing = 1;
		}
		if (state->resyncing) {
			settle = (int64_t)vsoc * state->full_uah / 100;
			state->charge_uah += (settle - state->charge_uah) /
			    BATT_SETTLE_DIV;
			if (diff <= BATT_DRIFT_DONE_PCT) {
				state->resyncing = 0;
			}
		}
	} else {
		state->resyncing = 0;
	}

	chg_state = external ? stage : -1;
	terminated = external && chg_state == 5;
	if (terminated) {
		state->charge_uah = state->full_uah;
		state->full_latched = 1;
		state->full_seen = 1;
		state->anchored = 1;
	} else if (!external || ibat_ua < -BATT_CHARGING_UA) {
		state->full_latched = 0;
	}
	if (!external && vbat_uv < BATT_VMIN_UV + BATT_EMPTY_ABOVE_VMIN_UV &&
	    ibat_ua > -BATT_FULL_UA) {
		state->charge_uah = 0;
		state->empty_seen = 1;
		state->anchored = 1;
	}

	state->charge_uah = batt_clamp64(state->charge_uah, 0,
	    state->full_uah);
	soc = (int)((state->charge_uah * 100 + state->full_uah / 2) /
	    state->full_uah);
	if (soc == 0 && vbat_uv >= BATT_VMIN_UV +
	    BATT_EMPTY_ABOVE_VMIN_UV) {
		soc = 1;
	}
	if (soc == 100 && !state->full_latched) {
		soc = 99;
	}
	if (state->full_latched) {
		soc = 100;
	}

	out->valid = 1;
	out->present = present;
	out->external = external;
	out->full = present && state->full_latched;
	if (!present) {
		out->charging = 0;
		out->full = 0;
	} else if (!external) {
		out->charging = 0;
	} else if (state->full_latched) {
		out->charging = 0;
	} else if (chg_state >= 1 && chg_state <= 4) {
		out->charging = 1;
	} else if (chg_state < 0 && ibat_ua > BATT_CHARGING_UA) {
		out->charging = 1;
	} else {
		out->charging = 0;
	}
	out->percent = soc;
	out->stage = stage;
	out->voltage_mv = vbat_uv / 1000;
	out->current_ma = ibat_ua / 1000;
	out->ocv_mv = ocv_uv / 1000;
	out->design_mah = GTA4L_BATTERY_DESIGN_MAH;
	out->full_mah = (int)(state->full_uah / 1000);
	out->raw_mah = (int)(state->charge_uah / 1000);
	out->adapter_kind = batt_typec_kind(in->typec_status, external);
	batt_adapter(out->adapter_kind, &out->adapter_voltage_mv,
	    &out->adapter_current_ma, &out->adapter_watts);
	out->time_remaining_min = 0xffff;
	if (present && batt_abs(out->current_ma) > 20) {
		unsigned long long mamps = (unsigned long long)
		    batt_abs(out->current_ma);
		unsigned long long capacity = (unsigned long long)
		    (out->charging ? 100 - soc : soc) *
		    (unsigned long long)GTA4L_BATTERY_DESIGN_MAH / 100;
		unsigned long long mins = capacity * 60 / mamps;

		if (mins < 0x7fffu) {
			out->time_remaining_min = (int)mins;
		}
	}
	out->voltage_raw = in->voltage_raw;
	out->current_raw = in->current_raw;
	state->last_present = present;
	state->last_external = external;
	state->last_charging = out->charging;
	state->last_full = out->full;
	state->last_percent = soc;
	state->last_stage = stage;
	state->last_vbat_uv = vbat_uv;
	state->last_ibat_ua = ibat_ua;
	state->samples++;
	out->samples = state->samples;
}

/*
 * Rung B3a persistence decision: pet the armed PMI632 watchdog while a
 * charger is present with faults clear, and recover a watchdog-disabled
 * charge only at stage 7 after the fault gates read clear. Pure decision
 * code; the driver performs the two allowlisted SPMI writes.
 */
void
gta4l_battery_persist_step(struct gta4l_battery_state *state,
    const struct gta4l_battery_inputs *in,
    const struct gta4l_battery_sample *sample, int mode,
    struct gta4l_persist_decision *out)
{
	if (out == 0) {
		return;
	}
	out->pet = 0;
	out->recover = 0;
	out->fault = 0;
	if (state == 0 || in == 0 || sample == 0 || mode < 1) {
		return;
	}
	if (!sample->valid || !sample->external) {
		state->persist_plugged = 0;
		state->persist_last_pet_ms = 0;
		state->persist_last_recover_ms = 0;
		state->persist_recovers = 0;
		return;
	}
	if (!state->persist_plugged) {
		state->persist_plugged = 1;
		state->persist_last_pet_ms = 0;
		state->persist_last_recover_ms = 0;
		state->persist_recovers = 0;
	}
	if (sample->present == 0 || in->usb_plug <= 0 || in->otg > 0 ||
	    in->status2 < 0 || in->status7 < 0 ||
	    (in->status2 & 0x02) != 0 || (in->status7 & 0x0f) != 0) {
		out->fault = 1;
		return;
	}
	if (state->persist_last_pet_ms == 0 ||
	    in->now_ms < state->persist_last_pet_ms ||
	    in->now_ms - state->persist_last_pet_ms >=
	    GTA4L_BATTERY_PERSIST_PET_MS) {
		out->pet = 1;
		state->persist_last_pet_ms = in->now_ms;
	}
	if (sample->stage == 7 && in->usbin_status >= 0 &&
	    (in->usbin_status & 0x03) != 0 && in->chg_enable >= 0 &&
	    (in->chg_enable & 0x01) == 1 &&
	    state->persist_recovers < GTA4L_BATTERY_PERSIST_RECOVER_MAX &&
	    (state->persist_last_recover_ms == 0 ||
	    in->now_ms < state->persist_last_recover_ms ||
	    in->now_ms - state->persist_last_recover_ms >=
	    GTA4L_BATTERY_PERSIST_RECOVER_MS)) {
		out->recover = 1;
		state->persist_last_recover_ms = in->now_ms;
		state->persist_recovers++;
	}
}
