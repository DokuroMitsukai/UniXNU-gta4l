/* SPDX-License-Identifier: BSD-2-Clause-Patent */
/* Host unit test for the pure-C gta4l QGauge battery model. */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include "Gta4lBattery.h"

static struct gta4l_battery_inputs
input(int vruv, int iua, int subtype, int plug, int stage, int typec)
{
	struct gta4l_battery_inputs in = {0};
	long long vraw = ((long long)vruv * 1000 + 194637 / 2) / 194637;
	long long lsb = subtype == 3 ? 152588 : 305176;
	long long iraw = (-(long long)iua * 1000 +
	    (iua >= 0 ? lsb / 2 : -lsb / 2)) / lsb;

	in.voltage_raw = vraw & 0xffff;
	in.current_raw = iraw & 0xffff;
	in.subtype = subtype;
	in.present_raw = 1;
	in.usb_plug = plug;
	in.otg = 0;
	in.charger_status = stage;
	in.typec_status = typec;
	return in;
}

int
main(void)
{
	struct gta4l_battery_state st;
	struct gta4l_battery_inputs in;
	struct gta4l_battery_sample out;

	assert(gta4l_battery_decode_voltage_uv(0x8000) < 0);
	assert(gta4l_battery_decode_voltage_uv(0) < 0);
	assert(gta4l_battery_decode_voltage_uv(19780) == 3849919);
	assert(gta4l_battery_decode_current_ua(0xf333, 3) > 499000 &&
	    gta4l_battery_decode_current_ua(0xf333, 3) < 501000);
	assert(gta4l_battery_decode_current_ua(0x07ae, 3) < -298000 &&
	    gta4l_battery_decode_current_ua(0x07ae, 3) > -301000);
	assert(gta4l_battery_decode_current_ua(0x8000, 3) < -1000000000);
	assert(gta4l_battery_ocv_soc(4377700) == 100);
	assert(gta4l_battery_ocv_soc(3866700) == 50);
	assert(gta4l_battery_ocv_soc(3000000) == 0);
	assert(gta4l_battery_ocv_soc(2500000) == 0);
	assert(gta4l_battery_ocv_soc(4070000) > 71 &&
	    gta4l_battery_ocv_soc(4070000) < 75);

	gta4l_battery_state_init(&st);
	assert(st.design_uah == 7040000 && st.full_uah == 7040000);

	/* PC attached: 3.85 V, +500 mA, full-on charging, USB standard Rp. */
	in = input(3850000, 500000, 3, 1, 3, 0x08);
	in.now_ms = 10000;
	gta4l_battery_step(&st, &in, &out);
	assert(out.valid && out.present && out.external && out.charging);
	assert(!out.full && out.stage == 3 && out.adapter_kind == 1);
	assert(out.voltage_mv > 3840 && out.voltage_mv < 3860);
	assert(out.current_ma > 490 && out.current_ma < 510);
	/* 350 mOhm IR correction: 3.85 V at +500 mA reads 3.675 V OCV. */
	assert(out.percent >= 5 && out.percent <= 8);
	assert(out.design_mah == 7040 && out.full_mah == 7040);
	assert(out.adapter_current_ma == 500 && out.adapter_voltage_mv == 5000);

	/* Ten seconds later at +1 A: the count rises, not the voltage. */
	{
		int raw_before = out.raw_mah;
		in = input(3850000, 1000000, 3, 1, 3, 0x08);
		in.now_ms = 20000;
		gta4l_battery_step(&st, &in, &out);
		assert(out.valid && out.external && out.charging);
		assert(out.raw_mah >= raw_before);
	}

	/* Wall charger, Type-C 3 A Rp. */
	in = input(3850000, 0, 3, 1, 4, 0x02);
	in.now_ms = 30000;
	gta4l_battery_step(&st, &in, &out);
	assert(out.external && out.charging && out.stage == 4);
	assert(out.adapter_kind == 3 && out.adapter_current_ma == 3000);

	/* Watchdog disabled charging: cable in, stage 7, no charging. */
	in = input(3850000, 0, 3, 1, 7, 0x08);
	in.now_ms = 40000;
	gta4l_battery_step(&st, &in, &out);
	assert(out.valid && out.external && !out.charging && !out.full);
	assert(out.stage == 7);

	/* Plug-in near full: high voltage, low current, full-on stage must
	 * keep charging and must not latch full or jump to 100%. */
	in = input(4352000, 135000, 3, 1, 3, 0x02);
	in.now_ms = 45000;
	gta4l_battery_step(&st, &in, &out);
	assert(out.valid && out.external && out.charging && !out.full);
	assert(out.percent < 100 && out.stage == 3);

	/* Charger disabled by the watchdog: plugged, no current. The count
	 * must hold instead of settling up toward the open-circuit table. */
	in = input(4334000, 0, 3, 1, 7, 0x02);
	in.now_ms = 55000;
	gta4l_battery_step(&st, &in, &out);
	{
		int before = out.percent;

		for (int i = 0; i < 30; i++) {
			in.now_ms += 10000;
			gta4l_battery_step(&st, &in, &out);
		}
		assert(out.valid && out.external && !out.charging && !out.full);
		assert(out.percent == before);
	}

	/* Charge termination: full at 100%, not charging. */
	in = input(4380000, 0, 3, 1, 5, 0x08);
	in.now_ms = 50000;
	gta4l_battery_step(&st, &in, &out);
	assert(out.valid && out.external && out.full && !out.charging);
	assert(out.percent == 100 && out.stage == 5);

	/* Unplugged: full latch clears, adapter kind disappears. */
	in = input(4200000, -300000, 3, 0, 0, 0x00);
	in.now_ms = 60000;
	gta4l_battery_step(&st, &in, &out);
	assert(out.valid && !out.external && !out.charging && !out.full);
	assert(out.adapter_kind == 0 && out.current_ma < -290 &&
	    out.current_ma > -310);

	/* Loaded discharge matches the stock gauge: 4.09 V at -650 mA is
	 * about 4.32 V OCV, near 95%. */
	gta4l_battery_state_init(&st);
	in = input(4090000, -650000, 3, 0, 0, 0);
	in.now_ms = 1000;
	gta4l_battery_step(&st, &in, &out);
	assert(out.valid && !out.external && out.percent >= 93 &&
	    out.percent <= 97);

	/* Invalid voltage sample is not published. */
	in = input(3850000, 0, 3, 1, 3, 0x08);
	in.voltage_raw = 0x8000;
	in.now_ms = 70000;
	gta4l_battery_step(&st, &in, &out);
	assert(!out.valid);

	/* Charger off while a cable is in: discharging. */
	in = input(3850000, -300000, 3, 0, 0, 0x00);
	in.now_ms = 80000;
	gta4l_battery_step(&st, &in, &out);
	assert(out.valid && !out.external && !out.charging);

	/* Rung B3a keeper: pet every 15 s, refuse faults, recover stage 7. */
	{
		struct gta4l_battery_state ps;
		struct gta4l_persist_decision d;

		gta4l_battery_state_init(&ps);
		in = input(4300000, 0, 3, 1, 3, 0x02);
		in.now_ms = 1000;
		in.status2 = 0x08;
		in.status7 = 0x00;
		in.usbin_status = 0x03;
		in.chg_enable = 1;
		gta4l_battery_step(&ps, &in, &out);
		gta4l_battery_persist_step(&ps, &in, &out, 0, &d);
		assert(!d.pet && !d.recover && !d.fault);
		gta4l_battery_persist_step(&ps, &in, &out, 1, &d);
		assert(d.pet && !d.recover && !d.fault);
		in.now_ms = 15999;
		gta4l_battery_persist_step(&ps, &in, &out, 1, &d);
		assert(!d.pet);
		in.now_ms = 16000;
		gta4l_battery_persist_step(&ps, &in, &out, 1, &d);
		assert(d.pet);
		in.now_ms = 31000;
		in.status2 = 0x0a;
		gta4l_battery_persist_step(&ps, &in, &out, 1, &d);
		assert(d.fault && !d.pet && !d.recover);
		in.status2 = 0x08;
		in = input(4300000, 0, 3, 1, 7, 0x02);
		in.now_ms = 40000;
		in.status2 = 0x08;
		in.status7 = 0x00;
		in.usbin_status = 0x03;
		in.chg_enable = 1;
		gta4l_battery_step(&ps, &in, &out);
		assert(out.stage == 7 && out.external && !out.charging);
		gta4l_battery_persist_step(&ps, &in, &out, 1, &d);
		assert(d.recover && d.pet);
		in.now_ms = 50000;
		gta4l_battery_persist_step(&ps, &in, &out, 1, &d);
		assert(!d.recover);
		in.now_ms = 100000;
		gta4l_battery_persist_step(&ps, &in, &out, 1, &d);
		assert(d.recover);
		in = input(4300000, -500000, 3, 0, 0, 0x00);
		in.now_ms = 110000;
		gta4l_battery_step(&ps, &in, &out);
		gta4l_battery_persist_step(&ps, &in, &out, 1, &d);
		assert(!d.pet && !d.recover && !d.fault);
	}

	printf("PASS gta4l battery core: decode, OCV table, coulomb count, "
	    "charger stages, full latch and unplug\n");
	return 0;
}
