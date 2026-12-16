// SPDX-License-Identifier: BSD-2-Clause-Patent
//
// gta4l panel backlight service. The DCS 0x51 path is already proven by the
// diagnostic image: this class only publishes the OS-facing brightness
// interface and forwards requests to gta4l_dsi_set_brightness().
//
// The class cannot be named AppleARMBacklight: AppleARMPlatform already owns
// that class. Like the sheng reference, it copies its vtable and answers the
// getMetaClass slot with the AppleARMBacklight metaclass, so CoreBrightness
// and the sandbox treat it as the built-in display's backlight.
#include <IOKit/IOService.h>
#include <IOKit/IOLib.h>
#include <IOKit/IOPlatformExpert.h>
#include <libkern/c++/OSNumber.h>
#include <libkern/c++/OSDictionary.h>
#include <libkern/c++/OSData.h>
#include <pexpert/pexpert.h>
#include <libkern/libkern.h>

extern "C" int gta4l_dsi_set_brightness(uint32_t dbv);
extern "C" int gta4l_dsi_panel_sleep(void);
extern "C" int gta4l_dsi_panel_wake(void);
extern "C" int gta4l_dsi_panel_is_asleep(void);
extern "C" volatile uint32_t gta4l_panel_power_state[7];
extern "C" volatile uint32_t gta4l_backlight_sleep[4];
extern "C" volatile uint32_t gta4l_dsi_bright_state[8];
extern "C" volatile uint32_t gta4l_backlight_state[8];

namespace {
constexpr uint32_t kMinLevel = 0x2d;
constexpr uint32_t kMaxLevel = 0xfff;
constexpr uint32_t kBootLevel = 0x7ff;
}

class Gta4lBacklight : public IOService {
	OSDeclareDefaultStructors(Gta4lBacklight)
public:
	bool startBacklight();
	IOReturn setProperties(OSObject *properties) override;
	void free() override;
private:
	uint32_t target = kBootLevel;
	uint32_t requests = 0;
	uint32_t lastDone = 0;
	static const OSMetaClass *gAppleClass;

	static const OSMetaClass *appleMetaClass(const OSMetaClassBase *)
	{
		return gAppleClass;
	}
	bool impersonate()
	{
		enum { kSlots = 320, kGetMetaClass = 7 };
		const OSSymbol *name = OSSymbol::withCString("AppleARMBacklight");
		gAppleClass = name ?
		    OSMetaClass::getMetaClassWithName(name) : nullptr;
		OSSafeReleaseNULL(name);
		if (!gAppleClass) {
			return false;
		}
		uintptr_t *copy = static_cast<uintptr_t *>(
		    IOMalloc(kSlots * sizeof(uintptr_t)));
		if (!copy) {
			return false;
		}
		memcpy(copy, *reinterpret_cast<uintptr_t **>(this),
		    kSlots * sizeof(uintptr_t));
		copy[kGetMetaClass] = reinterpret_cast<uintptr_t>(&appleMetaClass);
		__asm__ volatile("dmb ish" ::: "memory");
		*reinterpret_cast<uintptr_t **>(this) = copy;
		return true;
	}
	void publishCalibration()
	{
		/* 22H390 CoreBrightness display init requires these properties; the
		 * values are the panel calibration from DeviceTree.j171ap.adt, in
		 * 16.16 fixed point (nits or mA). */
		static const uint32_t marketing[17] = {
			0x00020000, 0x000663be, 0x000e2287, 0x001a85fe, 0x002c64f8,
			0x004375f1, 0x005dbee3, 0x0077835a, 0x008c0000, 0x00a3f7bb,
			0x00bfec4f, 0x00e0a43c, 0x010705e8, 0x01343788, 0x0169947b,
			0x01a8d448, 0x01f40000,
		};
		OSDictionary *calibration = OSDictionary::withCapacity(10);
		if (!calibration) {
			return;
		}
		static const struct {
			const char *key;
			uint32_t value;
		} numbers[] = {
			{ "current-for-max-backlight", 1291059u },
			{ "current-for-mid-backlight", 361759u },
			{ "hardware-max-current-limit", 1638400u },
			{ "lMaxProduct", 32768000u },
			{ "lMidProduct", 9175040u },
			{ "lMinProduct", 131072u },
			{ "lMaxPanel", 32768000u },
			{ "lMidPanel", 9175040u },
			{ "lMinPanel", 131072u },
		};
		for (unsigned i = 0; i < sizeof(numbers) / sizeof(numbers[0]); i++) {
			OSNumber *number = OSNumber::withNumber(
			    (unsigned long long)numbers[i].value, 32);
			if (number) {
				calibration->setObject(numbers[i].key, number);
				OSSafeReleaseNULL(number);
			}
		}
		setProperty("backlight-calibration-parameters", calibration);
		OSSafeReleaseNULL(calibration);
		OSData *table = OSData::withBytes(marketing, sizeof(marketing));
		if (table) {
			setProperty("backlight-marketing-table", table);
			OSSafeReleaseNULL(table);
		}
	}

	void publish(uint32_t value)
	{
		OSDictionary *brightness = OSDictionary::withCapacity(3);
		OSDictionary *parameters = OSDictionary::withCapacity(1);
		OSNumber *min = OSNumber::withNumber((unsigned long long)kMinLevel, 32);
		OSNumber *max = OSNumber::withNumber((unsigned long long)kMaxLevel, 32);
		OSNumber *current = OSNumber::withNumber((unsigned long long)value, 32);
		if (brightness && parameters && min && max && current) {
			brightness->setObject("min", min);
			brightness->setObject("max", max);
			brightness->setObject("value", current);
			parameters->setObject("brightness", brightness);
			setProperty("IODisplayParameters", parameters);
		}
		OSSafeReleaseNULL(min);
		OSSafeReleaseNULL(max);
		OSSafeReleaseNULL(current);
		OSSafeReleaseNULL(brightness);
		OSSafeReleaseNULL(parameters);
	}
};

OSDefineMetaClassAndStructors(Gta4lBacklight, IOService)
const OSMetaClass *Gta4lBacklight::gAppleClass = nullptr;
extern "C" volatile uint32_t gta4l_backlight_state[8] = {0};
extern "C" volatile uint32_t gta4l_backlight_sleep[4] = {0};

extern "C" int
gta4l_backlight_report(char *out, size_t size)
{
	if (!out || !size) {
		return 0;
	}
	return snprintf(out, size,
	    "\ngta4l bl: st=%u req=%u lvl=%03x done=%u set=%u "
	    "dsi=%u/%08x/%08x slp=%u/%u/%u/%u "
	    "pp=%u/%u/%u/%u/%u/%u",
	    gta4l_backlight_state[0], gta4l_backlight_state[1],
	    gta4l_backlight_state[2], gta4l_backlight_state[3],
	    gta4l_backlight_state[4], gta4l_backlight_state[5],
	    gta4l_backlight_state[6], gta4l_backlight_state[7],
	    gta4l_backlight_sleep[0], gta4l_backlight_sleep[1],
	    gta4l_backlight_sleep[2], gta4l_backlight_sleep[3],
	    gta4l_panel_power_state[0], gta4l_panel_power_state[1],
	    gta4l_panel_power_state[3], gta4l_panel_power_state[4],
	    gta4l_panel_power_state[5], gta4l_panel_power_state[6]);
}

bool
Gta4lBacklight::startBacklight()
{
	publish(kBootLevel);
	publishCalibration();
	gta4l_backlight_state[0] = 1;
	const bool impersonated = impersonate();
	gta4l_backlight_state[0] = impersonated ? 2 : 1;
	OSNumber *stage = OSNumber::withNumber(impersonated ? 2ULL : 1ULL, 32);
	setProperty("gta4l-backlight-stage", stage);
	OSSafeReleaseNULL(stage);
	if (impersonated) {
		setProperty("NativeSandboxGrantProcess", "backboardd");
		setProperty("backlight-control", kOSBooleanTrue);
	}
	registerService();
	gta4l_backlight_state[0] = 3;
	IOLog("gta4l backlight: started stage=%u\n",
	    (unsigned)(impersonated ? 2u : 1u));
	return true;
}

IOReturn
Gta4lBacklight::setProperties(OSObject *properties)
{
	OSDictionary *dictionary = OSDynamicCast(OSDictionary, properties);
	if (!dictionary) {
		return kIOReturnBadArgument;
	}
	OSNumber *brightness = OSDynamicCast(OSNumber,
	    dictionary->getObject("brightness"));
	if (!brightness) {
		return kIOReturnSuccess;
	}
	uint32_t raw = brightness->unsigned32BitValue();
	requests++;
	gta4l_backlight_state[1] = requests;

	if (raw == 0) {
		gta4l_backlight_sleep[0] = gta4l_backlight_sleep[0] + 1;
		gta4l_backlight_sleep[2] =
		    (uint32_t)gta4l_dsi_panel_sleep();
		gta4l_backlight_state[2] = 0;
		gta4l_backlight_state[3] = gta4l_backlight_sleep[2];
		IOLog("gta4l backlight: off req=%u sleep=%u\n",
		    requests, gta4l_backlight_sleep[2]);
		publish(0);
		return kIOReturnSuccess;
	}

	/*
	 * The panel may have been put to sleep by the framebuffer's selector-12
	 * RequestPowerChange hook rather than by brightness 0. The shared state
	 * makes this wake idempotent.
	 */
	if (gta4l_dsi_panel_is_asleep()) {
		gta4l_backlight_sleep[1] = gta4l_backlight_sleep[1] + 1;
		gta4l_backlight_sleep[3] =
		    (uint32_t)gta4l_dsi_panel_wake();
	}

	uint32_t value = raw;
	if (value < kMinLevel) {
		value = kMinLevel;
	}
	if (value > kMaxLevel) {
		value = kMaxLevel;
	}
	target = value;
	gta4l_backlight_state[2] = target;
	lastDone = (uint32_t)gta4l_dsi_set_brightness(target);
	gta4l_backlight_state[3] = lastDone;
	gta4l_backlight_state[4] = gta4l_backlight_state[4] + 1;
	gta4l_backlight_state[5] = gta4l_dsi_bright_state[0];
	gta4l_backlight_state[6] = gta4l_dsi_bright_state[1];
	gta4l_backlight_state[7] = gta4l_dsi_bright_state[2];
	{
		static unsigned logs;
		if (logs < 4u || lastDone == 0u) {
			logs++;
			IOLog("gta4l backlight: req=%u raw=%u value=%u done=%u\n",
			    requests, raw, target, lastDone);
		}
	}
	publish(target);
	return kIOReturnSuccess;
}

void
Gta4lBacklight::free()
{
	IOService::free();
}

extern "C" void
gta4l_backlight_start(void)
{
	Gta4lBacklight *backlight = OSTypeAlloc(Gta4lBacklight);
	if (!backlight || !backlight->init() ||
	    !backlight->attach(IOService::getPlatform()) ||
	    !backlight->startBacklight()) {
		if (backlight) {
			backlight->release();
		}
		return;
	}
	backlight->release();
}
