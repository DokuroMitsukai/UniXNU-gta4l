// SPDX-License-Identifier: BSD-2-Clause-Patent
// 22H390 Legacy display bring-up probe.
//
// Allocates the generated stand-in for the original abstract
// IOMobileFramebufferLegacy, backs it with the real firmware GOP range and
// publishes it as a display subsystem under /arm-io. Nothing here invents a
// panel timing or a vendor compatible.
#include "OriginalLegacyFramebufferABI.h"
#include <IOKit/IOPlatformExpert.h>
#include <IOKit/IODeviceMemory.h>
#include <IOKit/IODeviceTreeSupport.h>
#include <IOKit/IOLib.h>
#include <libkern/c++/OSMetaClass.h>
#include <pexpert/pexpert.h>
#include <mach/kmod.h>

extern "C" void gta4l_legacy_class_init(void)
    __asm__("__GLOBAL__sub_I_LegacyDisplayStubs.cpp");
extern "C" void native_legacy_display_probe(void);
extern "C" void native_legacy_display_late_probe(void);
extern "C" kmod_info_t g_kernel_kmod_info;

static bool gta4l_gop_range(PE_Video *video);
static IOService *gta4l_pending_display;
static IOService *gta4l_active_display;
static int gta4l_display_stage;

// Slot 296 of the original start path. The firmware GOP window is the only
// resource this board supplies; the check mirrors the 21H461 backend.
bool
Gta4lLegacyDisplay::startHardware()
{
	unsigned enabled = 0;
	PE_parse_boot_argn("offline-legacy-gop", &enabled, sizeof(enabled));
	if (enabled != 1) {
		return false;
	}
	PE_Video video = {};
	IOService *provider = getProvider();
	if (!provider || !gta4l_gop_range(&video)) {
		return false;
	}
	IOMemoryMap *mapping = provider->mapDeviceMemoryWithIndex(0,
	    kIOMapWriteCombineCache);
	if (!mapping) {
		return false;
	}
	bool valid = mapping->getVirtualAddress() &&
	    mapping->getPhysicalAddress() == video.v_baseAddr &&
	    mapping->getLength() == video.v_rowBytes * video.v_height;
	if (valid) {
		*reinterpret_cast<uint32_t *>(reinterpret_cast<char *>(this) + 0x17c8) =
		    (uint32_t)video.v_width;
		*reinterpret_cast<uint32_t *>(reinterpret_cast<char *>(this) + 0x17cc) =
		    (uint32_t)video.v_height;
	}
	OSSafeReleaseNULL(mapping);
	return valid;
}

extern "C" IOService *
native_legacy_display_allocate(void)
{
	return new Gta4lLegacyDisplay;
}

static bool
gta4l_gop_range(PE_Video *video)
{
	if (PE_current_console(video) || !video->v_baseAddr || !video->v_width ||
	    !video->v_height || video->v_depth != 32 || video->v_rotate ||
	    video->v_width > 16384 || video->v_height > 16384 ||
	    video->v_rowBytes < video->v_width * 4 ||
	    video->v_rowBytes > UINT64_MAX / video->v_height) {
		return false;
	}
	return true;
}

extern "C" void
native_legacy_display_probe(void)
{
	if (gta4l_display_stage) {
		return;
	}
	gta4l_display_stage = 1;
	void *handle = OSMetaClass::preModLoad(g_kernel_kmod_info.name);
	if (!handle) {
		return;
	}
	gta4l_legacy_class_init();
	if (OSMetaClass::postModLoad(handle)) {
		return;
	}
	PE_Video video = {};
	if (!gta4l_gop_range(&video)) {
		return;
	}
	IOService *display = native_legacy_display_allocate();
	if (!display || !display->init()) {
		return;
	}
	gta4l_pending_display = display;
	gta4l_display_stage = 2;
	IOLog("gta4l legacy display: instance %p, %u bytes, provider pending\n",
	    display, (unsigned)display->getMetaClass()->getClassSize());
}

extern "C" void
native_legacy_display_late_probe(void)
{
	IOService *display = gta4l_pending_display;
	if (!display) {
		return;
	}
	gta4l_pending_display = nullptr;
	PE_Video video = {};
	if (!gta4l_gop_range(&video)) {
		display->release();
		return;
	}
	IOPlatformDevice *nub = new IOPlatformDevice;
	IODeviceMemory *memory = IODeviceMemory::withRange(video.v_baseAddr,
	    video.v_rowBytes * video.v_height);
	OSArray *ranges = OSArray::withCapacity(1);
	IOService *parent = IOService::getResourceService();
	if (ranges && memory) {
		ranges->setObject(memory);
	}
	if (!nub || !memory || !ranges || !parent || !nub->init()) {
		if (nub) {
			nub->release();
		}
		display->release();
		OSSafeReleaseNULL(memory);
		OSSafeReleaseNULL(ranges);
		return;
	}
	nub->setDeviceMemory(ranges);
	nub->setName("NativeGOPFramebuffer");
	bool attached = nub->attach(parent) && nub->start(parent);
	if (!attached) {
		nub->release();
		display->release();
		return;
	}
	// The original display code enumerates the display subsystem's children,
	// so publish the node under /arm-io before probing the framebuffer.
	IORegistryEntry *armio = IORegistryEntry::fromPath("/arm-io", gIODTPlane);
	const char type[] = "display-subsystem";
	OSData *data = OSData::withBytes(type, sizeof(type));
	if (armio && data && nub->setProperty("device_type", data)) {
		nub->setName("gop-display", gIODTPlane);
		nub->attachToParent(armio, gIODTPlane);
	}
	OSSafeReleaseNULL(data);
	OSSafeReleaseNULL(armio);
	SInt32 score = 0;
	IOService *match = display->probe(nub, &score);
	if (match != display) {
		IOLog("gta4l legacy display: probe returned %p (%d), attaching anyway\n",
		    match, (int)score);
	}
	if (!display->attach(nub)) {
		IOLog("gta4l legacy display: attach failed\n");
		display->release();
		return;
	}
	if (!display->start(nub)) {
		IOLog("gta4l legacy display: start failed; service stays attached\n");
	} else {
		gta4l_active_display = display;
		gta4l_display_stage = 3;
		IOLog("gta4l legacy display: started on %ux%u GOP range\n",
		    (unsigned)video.v_width, (unsigned)video.v_height);
		return;
	}
}
