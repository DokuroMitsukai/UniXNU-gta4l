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
#include <IOKit/IOUserClient.h>
#include <libkern/c++/OSMetaClass.h>
#include <kern/task.h>
#include <kern/thread.h>
#include <sys/proc.h>
#include <pexpert/pexpert.h>
#include <mach/kmod.h>
#include <string.h>

extern "C" void gta4l_legacy_class_init(void)
    __asm__("__GLOBAL__sub_I_LegacyDisplay.cpp");
extern "C" void native_legacy_display_probe(void);
extern "C" void native_legacy_display_late_probe(void);
extern "C" void native_keyevents_probe(void);
extern "C" kmod_info_t g_kernel_kmod_info;
extern "C" void native_legacy_client_enter(task_t, uint32_t);
extern "C" void native_legacy_client_observed(IOReturn, IOUserClient *);

static bool gta4l_gop_range(PE_Video *video);
static IOService *gta4l_pending_display;
static IOService *gta4l_active_display;
static int gta4l_display_stage;

extern "C" IOService *native_legacy_display_allocate(void);

/* User-client observation: copy the client vtable and wrap externalMethod
 * (slot 168) and registerNotificationPort (slot 175), logging each selector
 * and status while forwarding to the original implementation. The display
 * itself is untouched. */
enum { kClients = 8, kSelectors = 96, kOpenSlots = 8, kVtableSlots = 256 };
struct Gta4lOpen {
	void *thread;
	int pid;
	uint32_t type;
	char name[16];
};
struct Gta4lClient {
	IOUserClient *object;
	int pid;
	uint32_t type;
	char name[16];
	uint32_t calls, fails;
	uint32_t selector_calls[kSelectors];
	uint32_t selector_fails[kSelectors];
	uint32_t selector_logs[kSelectors];
	uint32_t failure_logs[kSelectors];
	uint32_t register_logs;
	uintptr_t original_external;
	uintptr_t original_register;
};
static Gta4lOpen gta4lOpens[kOpenSlots];
static Gta4lClient gta4lClients[kClients];
static unsigned gta4lClientCount;
static uint32_t gta4lOpenNext;
static IOLock *gta4lClientLock;

static void
gta4lCopyName(char *destination, const char *source, size_t capacity)
{
	if (!destination || !capacity) return;
	size_t at = 0;
	if (source) {
		while (at + 1 < capacity && source[at]) {
			destination[at] = source[at];
			at++;
		}
	}
	destination[at] = 0;
}

static Gta4lClient *
gta4lClientFor(IOUserClient *client)
{
	unsigned count = __atomic_load_n(&gta4lClientCount, __ATOMIC_ACQUIRE);
	for (unsigned i = 0; i < count; i++) {
		if (gta4lClients[i].object == client) return &gta4lClients[i];
	}
	return nullptr;
}

typedef IOReturn (*Gta4lExternalFn)(IOUserClient *, uint32_t,
    IOExternalMethodArguments *, IOExternalMethodDispatch *, OSObject *,
    void *);
typedef IOReturn (*Gta4lRegisterFn)(IOUserClient *, mach_port_t, UInt32,
    UInt32);

static IOReturn
gta4lWrappedExternal(IOUserClient *client, uint32_t selector,
    IOExternalMethodArguments *args, IOExternalMethodDispatch *dispatch,
    OSObject *target, void *ref)
{
	Gta4lClient *stat = gta4lClientFor(client);
	IOReturn status = stat
	    ? reinterpret_cast<Gta4lExternalFn>(stat->original_external)(client,
	        selector, args, dispatch, target, ref)
	    : kIOReturnNotAttached;
	if (!stat) return status;
	__atomic_fetch_add(&stat->calls, 1, __ATOMIC_RELAXED);
	if (status) __atomic_fetch_add(&stat->fails, 1, __ATOMIC_RELAXED);
	if (selector < kSelectors) {
		uint32_t calls = __atomic_fetch_add(&stat->selector_calls[selector],
		    1, __ATOMIC_RELAXED) + 1;
		if (status) __atomic_fetch_add(&stat->selector_fails[selector], 1,
		    __ATOMIC_RELAXED);
		bool log = false;
		uint32_t logs = __atomic_fetch_add(&stat->selector_logs[selector],
		    1, __ATOMIC_RELAXED);
		if (logs < 4) log = true;
		if (status) {
			uint32_t failures = __atomic_fetch_add(
			    &stat->failure_logs[selector], 1, __ATOMIC_RELAXED);
			if (failures < 4) log = true;
		}
		if (log) {
			uint64_t in[4] = {};
			uint64_t out[2] = {};
			if (args && args->scalarInput) {
				for (unsigned i = 0; i < 4 && i < args->scalarInputCount;
				     i++) in[i] = args->scalarInput[i];
			}
			if (args && args->scalarOutput) {
				for (unsigned i = 0; i < 2 && i < args->scalarOutputCount;
				     i++) out[i] = args->scalarOutput[i];
			}
			IOLog("gta4l client: %s[%d] sel=%u n=%u status=0x%x in=%llu,%llu,%llu,%llu out=%llu,%llu si=%u so=%u\n",
			    stat->name[0] ? stat->name : "?", stat->pid, selector,
			    calls, (unsigned)status, (unsigned long long)in[0],
			    (unsigned long long)in[1], (unsigned long long)in[2],
			    (unsigned long long)in[3], (unsigned long long)out[0],
			    (unsigned long long)out[1],
			    args ? args->structureInputSize : 0,
			    args ? args->structureOutputSize : 0);
		}
	}
	return status;
}

static IOReturn
gta4lWrappedRegister(IOUserClient *client, mach_port_t port, UInt32 type,
    UInt32 refCon)
{
	Gta4lClient *stat = gta4lClientFor(client);
	IOReturn status = stat
	    ? reinterpret_cast<Gta4lRegisterFn>(stat->original_register)(client,
	        port, type, refCon)
	    : kIOReturnNotAttached;
	if (stat) {
		uint32_t logs = __atomic_fetch_add(&stat->register_logs, 1,
		    __ATOMIC_RELAXED);
		if (logs < 4) {
			IOLog("gta4l client: %s[%d] register type=%u ref=%u status=0x%x\n",
			    stat->name[0] ? stat->name : "?", stat->pid,
			    (unsigned)type, (unsigned)refCon, (unsigned)status);
		}
	}
	return status;
}

static void
gta4lInterpose(IOUserClient *client, int pid, uint32_t type, const char *name)
{
	if (!client) return;
	if (!gta4lClientLock) gta4lClientLock = IOLockAlloc();
	if (!gta4lClientLock) return;
	uintptr_t *vtable = *reinterpret_cast<uintptr_t **>(client);
	if (!vtable || !vtable[168] || !vtable[175]) return;
	uintptr_t *copy = static_cast<uintptr_t *>(
	    IOMalloc(kVtableSlots * sizeof(uintptr_t)));
	if (!copy) return;
	uintptr_t originalExternal = vtable[168];
	uintptr_t originalRegister = vtable[175];
	memcpy(copy, vtable, kVtableSlots * sizeof(uintptr_t));
	copy[168] = reinterpret_cast<uintptr_t>(&gta4lWrappedExternal);
	copy[175] = reinterpret_cast<uintptr_t>(&gta4lWrappedRegister);
	IOLockLock(gta4lClientLock);
	unsigned count = gta4lClientCount;
	unsigned index = count;
	for (unsigned i = 0; i < count; i++) {
		if (gta4lClients[i].object == client) {
			/* User-client objects are freed and reallocated at the same
			 * address across opens; refresh the entry for the new instance
			 * instead of treating it as already wrapped. */
			index = i;
			break;
		}
	}
	if (index >= kClients) {
		IOLockUnlock(gta4lClientLock);
		IOFree(copy, kVtableSlots * sizeof(uintptr_t));
		return;
	}
	Gta4lClient &stat = gta4lClients[index];
	memset(&stat, 0, sizeof(stat));
	stat.object = client;
	stat.pid = pid;
	stat.type = type;
	if (name) gta4lCopyName(stat.name, name, sizeof(stat.name));
	stat.original_external = originalExternal;
	stat.original_register = originalRegister;
	__atomic_store_n(&gta4lClientCount, count + (index == count ? 1 : 0),
	    __ATOMIC_RELEASE);
	*reinterpret_cast<uintptr_t **>(client) = copy;
	IOLockUnlock(gta4lClientLock);
}

extern "C" void
native_legacy_client_enter(task_t task, uint32_t type)
{
	proc_t proc = task ? (proc_t)get_bsdtask_info(task) : nullptr;
	int pid = proc ? proc_pid(proc) : 0;
	const char *name = proc ? proc_best_name(proc) : nullptr;
	Gta4lOpen &pending = gta4lOpens[gta4lOpenNext++ % kOpenSlots];
	pending.thread = current_thread();
	pending.pid = pid;
	pending.type = type;
	gta4lCopyName(pending.name, name ? name : "?", sizeof(pending.name));
}

extern "C" void
native_legacy_client_observed(IOReturn status, IOUserClient *client)
{
	void *thread = current_thread();
	Gta4lOpen *pending = nullptr;
	for (unsigned i = 0; i < kOpenSlots; i++) {
		if (gta4lOpens[i].thread == thread) {
			pending = &gta4lOpens[i];
			break;
		}
	}
	int pid = pending ? pending->pid : 0;
	uint32_t type = pending ? pending->type : 0;
	char name[24] = "?";
	if (pending) gta4lCopyName(name, pending->name, sizeof(name));
	if (pending) pending->thread = nullptr;
	const char *className = "none";
	if (client) {
		const OSMetaClass *meta = client->getMetaClass();
		if (meta && meta->getClassName()) className = meta->getClassName();
	}
	IOLog("gta4l client: open %s[%d] type=%u status=0x%x client=%p class=%s\n",
	    name, pid, (unsigned)type, (unsigned)status, client, className);
	if (status == kIOReturnSuccess && client) gta4lInterpose(client, pid, type, name);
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
	native_keyevents_probe();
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
