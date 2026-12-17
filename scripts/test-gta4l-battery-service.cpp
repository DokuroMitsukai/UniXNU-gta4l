/* SPDX-License-Identifier: BSD-2-Clause-Patent */
/* Host test for Gta4lBatteryService.cpp against minimal IOKit stubs. */
#include <cassert>
#include <cstdio>
#include <cstring>
#include <string>

#include <IOKit/IOService.h>
#include "Gta4lBattery.h"

extern "C" void gta4l_battery_report(const struct gta4l_battery_sample *);

static int
count_logs(const char *needle)
{
	int count = 0;

	for (const std::string &line : stubLogs()) {
		if (line.find(needle) != std::string::npos) {
			count++;
		}
	}
	return count;
}

static const stub::Prop &
prop(const IOPMPowerSource *ps, const char *key)
{
	auto it = ps->props.find(key);

	assert(it != ps->props.end());
	return it->second;
}

int
main(void)
{
	struct gta4l_battery_sample s;
	IOPMrootDomain domain;
	IOPMPowerSource *ps;

	IOService::sDomain = &domain;
	memset(&s, 0, sizeof(s));
	gta4l_battery_report(&s);
	assert(IOPMPowerSource::sLast == nullptr);

	/* First valid sample: charging on a USB-A adapter. */
	memset(&s, 0, sizeof(s));
	s.valid = 1;
	s.present = 1;
	s.external = 1;
	s.charging = 1;
	s.full = 0;
	s.stage = 0;
	s.percent = 56;
	s.voltage_mv = 4100;
	s.current_ma = 500;
	s.time_remaining_min = 90;
	s.design_mah = 7040;
	s.raw_mah = 4000;
	s.full_mah = 4200;
	s.adapter_kind = 1;
	s.adapter_watts = 5;
	s.adapter_voltage_mv = 5000;
	s.adapter_current_ma = 500;
	gta4l_battery_report(&s);
	ps = IOPMPowerSource::sLast;
	assert(ps != nullptr);
	assert(ps->registered && ps->attached_to == &domain);
	assert(std::string(ps->serviceName) == "Gta4lBattery");
	assert(ps->installed && ps->external && ps->externalCapable &&
	    ps->charging);
	assert(ps->currentCapacity == 56 && ps->maxCapacity == 100);
	assert(ps->voltage == 4100 && ps->amperage == 500);
	assert(!ps->atWarn && !ps->atCritical && ps->timeRemaining == 90);
	assert(ps->updateStatusCount == 1);
	assert(domain.notificationCount == 1);
	assert(domain.lastNotification ==
	    (kIOPMSetACAdaptorConnected | kIOPMSetValue));
	assert(count_logs("GTA4L-BATT service registered") == 1);
	assert(count_logs("GTA4L-BATT service published 56% 4100mV 500mA "
	    "stage=0 ext=1 charging=1 full=0") == 1);

	assert(prop(ps, "FullyCharged").kind == stub::Kind::Boolean &&
	    !prop(ps, "FullyCharged").boolean);
	assert(prop(ps, "DesignCapacity").kind == stub::Kind::Number &&
	    prop(ps, "DesignCapacity").number == 7040);
	assert(prop(ps, "AppleRawCurrentCapacity").number == 4000);
	assert(prop(ps, "AppleRawMaxCapacity").number == 4200);
	assert(prop(ps, "NominalChargeCapacity").number == 4200);
	assert(prop(ps, "AppleRawExternalConnected").kind ==
	    stub::Kind::Boolean && prop(ps, "AppleRawExternalConnected").boolean);
	assert(prop(ps, "Internal").kind == stub::Kind::Symbol &&
	    prop(ps, "Internal").symbol == "Internal");
	assert(prop(ps, "InternalBattery").kind == stub::Kind::Symbol &&
	    prop(ps, "InternalBattery").symbol == "InternalBattery");
	const stub::Prop &adapter = prop(ps, "AdapterDetails");
	assert(adapter.kind == stub::Kind::Dictionary);
	assert(adapter.dictionary.at(kIOPMPSAdapterDetailsFamilyKey) ==
	    kIOPSFamilyCodeUSBAdapter);
	assert(adapter.dictionary.at(kIOPMPSAdapterDetailsWattsKey) == 5);
	assert(adapter.dictionary.at(kIOPMPSAdapterDetailsVoltage) == 5000);
	assert(adapter.dictionary.at(kIOPMPSAdapterDetailsAmperageKey) == 500);

	/* Second sample: full on a Type-C adapter; no new notification/log. */
	s.charging = 0;
	s.full = 1;
	s.stage = 4;
	s.percent = 100;
	s.current_ma = 0;
	s.raw_mah = 5000;
	s.full_mah = 6000;
	s.adapter_kind = 2;
	s.adapter_watts = 18;
	s.adapter_voltage_mv = 9000;
	s.adapter_current_ma = 2000;
	gta4l_battery_report(&s);
	assert(ps->updateStatusCount == 2);
	assert(domain.notificationCount == 1);
	assert(!ps->charging && ps->currentCapacity == 100);
	assert(prop(ps, "FullyCharged").boolean);
	assert(prop(ps, "AppleRawCurrentCapacity").number == 5000);
	assert(prop(ps, "AppleRawMaxCapacity").number == 6000);
	assert(prop(ps, "NominalChargeCapacity").number == 6000);
	assert(prop(ps, "AdapterDetails").dictionary.at(
	    kIOPMPSAdapterDetailsFamilyKey) == kIOPSFamilyCodeUSBCTypeC);
	assert(prop(ps, "AdapterDetails").dictionary.at(
	    kIOPMPSAdapterDetailsWattsKey) == 18);
	assert(prop(ps, "AdapterDetails").dictionary.at(
	    kIOPMPSAdapterDetailsVoltage) == 9000);
	assert(prop(ps, "AdapterDetails").dictionary.at(
	    kIOPMPSAdapterDetailsAmperageKey) == 2000);
	assert(count_logs("GTA4L-BATT service registered") == 1);
	assert(count_logs("GTA4L-BATT service published") == 1);

	/* Unplug: notification loses kIOPMSetValue; empty adapter dictionary. */
	s.external = 0;
	s.full = 0;
	s.percent = 49;
	s.adapter_kind = 0;
	s.adapter_watts = 0;
	s.adapter_voltage_mv = 0;
	s.adapter_current_ma = 0;
	gta4l_battery_report(&s);
	assert(ps->updateStatusCount == 3);
	assert(domain.notificationCount == 2);
	assert(domain.lastNotification == kIOPMSetACAdaptorConnected);
	assert(!ps->external && !ps->externalCapable && !ps->charging);
	assert(!prop(ps, "AppleRawExternalConnected").boolean);
	assert(prop(ps, "AdapterDetails").dictionary.empty());

	/* Remove battery: current capacity is reported as zero. */
	s.present = 0;
	s.percent = 60;
	gta4l_battery_report(&s);
	assert(ps->updateStatusCount == 4);
	assert(!ps->installed && ps->currentCapacity == 0);

	/* Invalid sample after start is ignored. */
	s.valid = 0;
	gta4l_battery_report(&s);
	assert(ps->updateStatusCount == 4);

	/* Stop releases the service symbols without crashing. */
	ps->stop(&domain);
	assert(count_logs("GTA4L-BATT service registered") == 1);

	std::printf("PASS gta4l battery service host\n");
	return 0;
}
