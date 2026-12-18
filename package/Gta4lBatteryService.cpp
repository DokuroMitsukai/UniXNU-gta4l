// SPDX-License-Identifier: BSD-2-Clause-Patent
// Read-only iPadOS battery publication: an IOPMPowerSource whose values come
// from the PMI632 QGauge and SMB5 charger reads performed by Gta4lBattery.c.
#include <IOKit/IOService.h>
#include <IOKit/IOLib.h>
#include <IOKit/pwr_mgt/IOPMPowerSource.h>
#include <IOKit/pwr_mgt/IOPM.h>
#include <IOKit/pwr_mgt/IOPMPrivate.h>
#include <IOKit/pwr_mgt/RootDomain.h>
#include <libkern/c++/OSBoolean.h>
#include <libkern/c++/OSDictionary.h>
#include <libkern/c++/OSNumber.h>
#include <libkern/c++/OSSymbol.h>
#include "Gta4lBattery.h"

class Gta4lBattery : public IOPMPowerSource {
	OSDeclareDefaultStructors(Gta4lBattery)
	const OSSymbol *fFullyCharged = nullptr;
	const OSSymbol *fDesignCapacity = nullptr;
	const OSSymbol *fTransport = nullptr;
	const OSSymbol *fType = nullptr;
	const OSSymbol *fRawExternal = nullptr;
	const OSSymbol *fRawCurrent = nullptr;
	const OSSymbol *fRawMax = nullptr;
	const OSSymbol *fNominal = nullptr;
	bool fPublished = false;
	bool fHasExternal = false;
	bool fExternal = false;

	void setNumber(const OSSymbol *key, long long value);
	void setFlag(const OSSymbol *key, bool value);
	void setAdapter(const struct gta4l_battery_sample &s);

public:
	bool start(IOService *provider) override;
	void stop(IOService *provider) override;
	void update(const struct gta4l_battery_sample &s);
};

OSDefineMetaClassAndStructors(Gta4lBattery, IOPMPowerSource)

static Gta4lBattery *gBattery;

void
Gta4lBattery::setNumber(const OSSymbol *key, long long value)
{
	OSNumber *number;

	if (key == nullptr) {
		return;
	}
	number = OSNumber::withNumber((unsigned long long)value, 32);
	if (number == nullptr) {
		return;
	}
	setPSProperty(key, number);
	number->release();
}

void
Gta4lBattery::setFlag(const OSSymbol *key, bool value)
{
	if (key == nullptr) {
		return;
	}
	setPSProperty(key, value ? kOSBooleanTrue : kOSBooleanFalse);
}

void
Gta4lBattery::setAdapter(const struct gta4l_battery_sample &s)
{
	OSDictionary *adapter = OSDictionary::withCapacity(4);
	OSNumber *family;
	OSNumber *watts = nullptr;
	OSNumber *voltage = nullptr;
	OSNumber *current = nullptr;
	const OSSymbol *key;

	if (adapter == nullptr) {
		return;
	}
	family = OSNumber::withNumber((unsigned long long)s.adapter_kind, 32);
	if (family != nullptr) {
		uint32_t code = kIOPSFamilyCodeUSBUnknown;

		if (s.adapter_kind == 1) {
			code = kIOPSFamilyCodeUSBAdapter;
		} else if (s.adapter_kind == 2 || s.adapter_kind == 3) {
			code = kIOPSFamilyCodeUSBCTypeC;
		}
		family->release();
		family = OSNumber::withNumber(code, 32);
	}
	if (family != nullptr) {
		if (s.adapter_kind != 0) {
			adapter->setObject(kIOPMPSAdapterDetailsFamilyKey,
			    family);
		}
		if (s.adapter_kind != 0) {
			watts = OSNumber::withNumber(
			    (unsigned long long)s.adapter_watts, 32);
			voltage = OSNumber::withNumber(
			    (unsigned long long)s.adapter_voltage_mv, 32);
			current = OSNumber::withNumber(
			    (unsigned long long)s.adapter_current_ma, 32);
			if (watts != nullptr) {
				adapter->setObject(kIOPMPSAdapterDetailsWattsKey,
				    watts);
				watts->release();
			}
			if (voltage != nullptr) {
				adapter->setObject(kIOPMPSAdapterDetailsVoltage,
				    voltage);
				voltage->release();
			}
			if (current != nullptr) {
				adapter->setObject(
				    kIOPMPSAdapterDetailsAmperageKey, current);
				current->release();
			}
		}
		family->release();
	}
	key = OSSymbol::withCString(kIOPMPSAdapterDetailsKey);
	if (key != nullptr) {
		setPSProperty(key, adapter);
		key->release();
	}
	adapter->release();
}

bool
Gta4lBattery::start(IOService *provider)
{
	if (!IOPMPowerSource::start(provider)) {
		return false;
	}
	fFullyCharged = OSSymbol::withCString("FullyCharged");
	fDesignCapacity = OSSymbol::withCString("DesignCapacity");
	fTransport = OSSymbol::withCString("Internal");
	fType = OSSymbol::withCString("InternalBattery");
	fRawExternal = OSSymbol::withCString("AppleRawExternalConnected");
	fRawCurrent = OSSymbol::withCString("AppleRawCurrentCapacity");
	fRawMax = OSSymbol::withCString("AppleRawMaxCapacity");
	fNominal = OSSymbol::withCString("NominalChargeCapacity");
	return fFullyCharged != nullptr && fDesignCapacity != nullptr &&
	    fTransport != nullptr && fType != nullptr && fRawExternal != nullptr &&
	    fRawCurrent != nullptr && fRawMax != nullptr && fNominal != nullptr;
}

void
Gta4lBattery::stop(IOService *provider)
{
	OSSafeReleaseNULL(fFullyCharged);
	OSSafeReleaseNULL(fDesignCapacity);
	OSSafeReleaseNULL(fTransport);
	OSSafeReleaseNULL(fType);
	OSSafeReleaseNULL(fRawExternal);
	OSSafeReleaseNULL(fRawCurrent);
	OSSafeReleaseNULL(fRawMax);
	OSSafeReleaseNULL(fNominal);
	IOPMPowerSource::stop(provider);
}

void
Gta4lBattery::update(const struct gta4l_battery_sample &s)
{
	setBatteryInstalled(s.present != 0);
	setExternalConnected(s.external != 0);
	setExternalChargeCapable(s.external != 0);
	setIsCharging(s.charging != 0);
	setCurrentCapacity((unsigned int)(s.present ? s.percent : 0));
	setMaxCapacity(100);
	setVoltage((unsigned int)(s.voltage_mv > 0 ? s.voltage_mv : 0));
	setAmperage(s.current_ma);
	setAtWarnLevel(s.percent <= 20);
	setAtCriticalLevel(s.percent <= 5);
	setTimeRemaining(s.time_remaining_min);
	setFlag(fFullyCharged, s.full != 0);
	setNumber(fDesignCapacity, s.design_mah);
	if (s.raw_mah > 0) {
		setNumber(fRawCurrent, s.raw_mah);
	}
	if (s.full_mah > 0) {
		setNumber(fRawMax, s.full_mah);
		setNumber(fNominal, s.full_mah);
	}
	setPSProperty(fTransport, const_cast<OSSymbol *>(fTransport));
	setPSProperty(fType, const_cast<OSSymbol *>(fType));
	/* iOS powerd reads the raw plug flag for its battery state and gates
	 * the percentage increase on it; without it a charging rise is ignored. */
	setFlag(fRawExternal, s.external != 0);
	setAdapter(s);
	updateStatus();
	if (!fPublished) {
		fPublished = true;
		IOLog("GTA4L-BATT service published %d%% %dmV %dmA stage=%d "
		    "ext=%d charging=%d full=%d\n", s.percent, s.voltage_mv,
		    s.current_ma, s.stage, s.external, s.charging, s.full);
	}
	if (!fHasExternal || fExternal != (s.external != 0)) {
		IOPMrootDomain *domain = IOService::getPMRootDomain();

		if (domain != nullptr) {
			domain->receivePowerNotification(
			    kIOPMSetACAdaptorConnected |
			    (s.external != 0 ? kIOPMSetValue : 0));
		}
		fHasExternal = true;
		fExternal = (s.external != 0);
	}
}

extern "C" void
gta4l_battery_report(const struct gta4l_battery_sample *sample)
{
	if (sample == nullptr || !sample->valid) {
		return;
	}
	if (gBattery == nullptr) {
		Gta4lBattery *battery = new Gta4lBattery;
		IOService *domain;

		if (battery == nullptr || !battery->init()) {
			if (battery != nullptr) {
				battery->release();
			}
			return;
		}
		domain = IOService::getPMRootDomain();
		if (domain == nullptr || !battery->attach(domain) ||
		    !battery->start(domain)) {
			battery->release();
			return;
		}
		battery->setName("Gta4lBattery");
		battery->update(*sample);
		battery->registerService(kIOServiceSynchronous);
		battery->retain();
		gBattery = battery;
		IOLog("GTA4L-BATT service registered\n");
		return;
	}
	gBattery->update(*sample);
}
