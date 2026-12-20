// SPDX-License-Identifier: BSD-2-Clause-Patent
/*
 * gta4l WCN3990 Wi-Fi W1 read-only SMEM/SMMU/TZ-PAS probe.
 *
 * Started once from bsd_init only when the boot argument gta4l-wifi=1 is
 * present (default off). The probe maps SMEM and the apps SMMU window,
 * parses only the SMEM global and APPS<->MODEM partitions, prints the
 * SMP2P inbound item and any pre-existing GLINK items, scans the SMMU
 * SMR/S2CR/CB state for the WLAN stream 0x1a0 and asks TrustZone
 * whether PAS is available and supports pas-id 4.
 *
 * No MMIO store is made, no SMMU/RPM/PON/IMEM/TCSR register is written,
 * no ADSP/SLPI/CDSP SMEM partition is read, no MPSS image is loaded and
 * no reset or boot of the modem is attempted.
 */
#include <sys/types.h>
#include <pexpert/pexpert.h>
#include <machine/machine_routines.h>
#include <kern/thread.h>
#include <kern/debug.h>

#include "Gta4lWifiCore.h"

#define GTA4L_WIFI_ARG "gta4l-wifi"

extern vm_offset_t ml_io_map(vm_offset_t, vm_size_t);
extern void IOSleep(unsigned int milliseconds);
extern void thread_terminate(thread_t thread);
extern void gta4l_log_flush_now(void);

#define GTA4L_WIFI_LOG(fmt, ...) do { \
	kprintf("GTA4L-WIFI " fmt "\n", ##__VA_ARGS__); \
	gta4l_log_flush_now(); \
} while (0)

void gta4l_wifi_probe_start(void);

static int gta4l_wifi_probe_ran;

struct wp_smem_mapping {
	uintptr_t base;
};

struct wp_smc_result {
	int64_t x0;
	uint64_t x1;
	uint64_t x2;
	uint64_t x3;
	uint64_t x6;
};

static inline uint32_t
wp_read32(uintptr_t base, uint32_t offset)
{
	return *(volatile uint32_t *)(base + offset);
}

static inline uint64_t
wp_read64(uintptr_t base, uint32_t offset)
{
	uint64_t low = wp_read32(base, offset);
	uint64_t high = wp_read32(base, offset + 4u);

	return low | (high << 32);
}

/* Strict-alignment-safe SMEM reader: word loads from the mapped window. */
static int
wp_smem_read(void *context, uint32_t offset, void *destination, uint32_t bytes)
{
	const struct wp_smem_mapping *mapping = context;
	uint8_t *out = destination;
	uint32_t i = 0u;

	if (mapping == NULL || mapping->base == 0u || destination == NULL ||
	    offset > GTA4L_WIFI_SMEM_SIZE ||
	    bytes > GTA4L_WIFI_SMEM_SIZE - offset) {
		return -1;
	}
	while (i < bytes) {
		uint32_t at = offset + i;
		uint32_t word = wp_read32(mapping->base, at & ~3u);
		unsigned int lane = at & 3u;

		__asm__ volatile("dmb sy" ::: "memory");
		while (i < bytes && lane < 4u) {
			out[i++] = (uint8_t)(word >> (8u * lane));
			lane++;
		}
	}
	return 0;
}

static struct wp_smc_result
wp_smc_once(uint64_t function, uint64_t a1, uint64_t a2, uint64_t a3,
    uint64_t a4, uint64_t a5, uint64_t a6)
{
	register uint64_t x0 __asm__("x0") = function;
	register uint64_t x1 __asm__("x1") = a1;
	register uint64_t x2 __asm__("x2") = a2;
	register uint64_t x3 __asm__("x3") = a3;
	register uint64_t x4 __asm__("x4") = a4;
	register uint64_t x5 __asm__("x5") = a5;
	register uint64_t x6 __asm__("x6") = a6;
	register uint64_t x7 __asm__("x7") = 0;
	struct wp_smc_result result;

	__asm__ volatile("smc #0"
	    : "+r"(x0), "+r"(x1), "+r"(x2), "+r"(x3), "+r"(x4), "+r"(x5),
	    "+r"(x6), "+r"(x7)
	    :
	    : "x8", "x9", "x10", "x11", "x12", "x13", "x14", "x15", "x16",
	    "x17", "memory");
	result.x0 = (int64_t)x0;
	result.x1 = x1;
	result.x2 = x2;
	result.x3 = x3;
	result.x6 = x6;
	return result;
}

/* Read-only SCM call with the Arm SMCCC interrupted-session resume and
 * the busy pause. Only information and PAS-supported queries use this. */
static struct wp_smc_result
wp_scm_call(const struct gta4l_wifi_scm_call *call)
{
	struct wp_smc_result result;
	unsigned int busy;
	unsigned int resumes;

	result.x0 = GTA4L_WIFI_SCM_BUSY;
	result.x1 = 0;
	result.x2 = 0;
	result.x3 = 0;
	result.x6 = 0;
	for (busy = 0u; busy < 20u; busy++) {
		uint64_t function = call->function;
		uint64_t session = 0;

		resumes = 0u;
		for (;;) {
			result = wp_smc_once(function, call->arginfo,
			    call->args[0], call->args[1], call->args[2],
			    call->args[3], session);
			if (result.x0 != GTA4L_WIFI_SCM_INTERRUPTED) {
				break;
			}
			resumes++;
			if (resumes > 16u) {
				break;
			}
			function = (uint64_t)GTA4L_WIFI_SCM_INTERRUPTED;
			session = result.x6;
		}
		if (result.x0 != GTA4L_WIFI_SCM_BUSY) {
			break;
		}
		IOSleep(30);
	}
	return result;
}

static void
wp_probe_smem(uintptr_t base)
{
	static const uint16_t glink_ids[3] = {
		GTA4L_WIFI_GLINK_ITEM_DESC, GTA4L_WIFI_GLINK_ITEM_TX,
		GTA4L_WIFI_GLINK_ITEM_RX
	};
	struct wp_smem_mapping mapping;
	struct gta4l_wifi_smem_reader reader;
	struct gta4l_wifi_smem_layout layout;
	struct gta4l_wifi_smem_item item = { 0, 0 };
	struct gta4l_wifi_smp2p_state state;
	struct gta4l_wifi_glink_descriptor descriptor;
	struct gta4l_wifi_smem_item items[3] = { { 0, 0 }, { 0, 0 },
	    { 0, 0 } };
	int gstatus[3];
	const char *where = "none";
	unsigned int i;
	int status;

	mapping.base = base;
	reader.context = &mapping;
	reader.bytes = GTA4L_WIFI_SMEM_SIZE;
	reader.read = wp_smem_read;
	status = gta4l_wifi_smem_parse_layout(&reader, &layout);
	GTA4L_WIFI_LOG("smem status=%d entries=%u", status, layout.count);
	if (status != GTA4L_WIFI_OK) {
		return;
	}
	if (layout.has_global != 0u) {
		GTA4L_WIFI_LOG("smem-global host=%u/%u off=0x%x size=0x%x "
		    "uncached=0x%x cached=0x%x line=%u",
		    layout.global.host0, layout.global.host1,
		    layout.global.offset, layout.global.bytes,
		    layout.global.uncached, layout.global.cached,
		    layout.global.cacheline);
	} else {
		GTA4L_WIFI_LOG("smem-global absent");
	}
	if (layout.has_modem != 0u) {
		GTA4L_WIFI_LOG("smem-modem host=%u/%u off=0x%x size=0x%x "
		    "uncached=0x%x cached=0x%x line=%u",
		    layout.modem.host0, layout.modem.host1,
		    layout.modem.offset, layout.modem.bytes,
		    layout.modem.uncached, layout.modem.cached,
		    layout.modem.cacheline);
	} else {
		GTA4L_WIFI_LOG("smem-modem absent");
	}

	status = GTA4L_WIFI_ABSENT;
	if (layout.has_global != 0u) {
		where = "global";
		status = gta4l_wifi_smem_find_item(&reader, &layout,
		    GTA4L_WIFI_SMEM_HOST_GLOBAL,
		    GTA4L_WIFI_SMEM_HOST_GLOBAL,
		    GTA4L_WIFI_SMP2P_ITEM_IN, &item);
	}
	if (status == GTA4L_WIFI_ABSENT && layout.has_modem != 0u) {
		where = "modem";
		status = gta4l_wifi_smem_find_item(&reader, &layout,
		    GTA4L_WIFI_SMEM_HOST_MODEM,
		    GTA4L_WIFI_SMEM_HOST_APPS,
		    GTA4L_WIFI_SMP2P_ITEM_IN, &item);
	}
	GTA4L_WIFI_LOG("smem-smp2p item=%u where=%s status=%d off=0x%x "
	    "size=0x%x", GTA4L_WIFI_SMP2P_ITEM_IN, where, status,
	    item.offset, item.bytes);
	if (status == GTA4L_WIFI_OK) {
		status = gta4l_wifi_smp2p_parse_inbound(&reader, &item,
		    &state);
		if (status == GTA4L_WIFI_OK) {
			GTA4L_WIFI_LOG("smp2p version=%u features=0x%x "
			    "flags=0x%x entries=%u slave=%u state=0x%x",
			    state.version, state.features, state.flags,
			    state.valid, state.has_slave, state.state);
		} else {
			GTA4L_WIFI_LOG("smp2p status=%d", status);
		}
	}

	for (i = 0u; i < 3u; i++) {
		gstatus[i] = GTA4L_WIFI_ABSENT;
		if (layout.has_modem != 0u) {
			gstatus[i] = gta4l_wifi_smem_find_item(&reader,
			    &layout, GTA4L_WIFI_SMEM_HOST_MODEM,
			    GTA4L_WIFI_SMEM_HOST_APPS, glink_ids[i],
			    &items[i]);
		}
		GTA4L_WIFI_LOG("smem-glink item=%u status=%d off=0x%x "
		    "size=0x%x", glink_ids[i], gstatus[i], items[i].offset,
		    items[i].bytes);
	}
	if (gstatus[0] == GTA4L_WIFI_OK &&
	    items[0].bytes >= GTA4L_WIFI_GLINK_DESC_BYTES) {
		uint8_t raw[GTA4L_WIFI_GLINK_DESC_BYTES];

		if (reader.read(reader.context, items[0].offset, raw,
		    sizeof(raw)) == 0 &&
		    gta4l_wifi_glink_descriptor_parse(raw, sizeof(raw),
		    gstatus[1] == GTA4L_WIFI_OK ? items[1].bytes : 0u,
		    gstatus[2] == GTA4L_WIFI_OK ? items[2].bytes : 0u,
		    &descriptor) == GTA4L_WIFI_OK) {
			GTA4L_WIFI_LOG("glink-desc tx-tail=%u tx-head=%u "
			    "rx-tail=%u rx-head=%u bounded=%u",
			    descriptor.tx_tail, descriptor.tx_head,
			    descriptor.rx_tail, descriptor.rx_head,
			    descriptor.bounded);
		}
	}
}

static void
wp_probe_smmu(uintptr_t base)
{
	struct gta4l_wifi_smmu_scan scan;
	uint32_t scr0;
	uint32_t id0;
	uint32_t id1;
	uint32_t id2;
	uint32_t gfsr;
	uint32_t gfsynr0;
	uint32_t i;
	int status;

	scr0 = wp_read32(base, GTA4L_WIFI_SMMU_REG_SCR0);
	id0 = wp_read32(base, GTA4L_WIFI_SMMU_REG_ID0);
	id1 = wp_read32(base, GTA4L_WIFI_SMMU_REG_ID1);
	id2 = wp_read32(base, GTA4L_WIFI_SMMU_REG_ID2);
	gfsr = wp_read32(base, GTA4L_WIFI_SMMU_REG_GFSR);
	gfsynr0 = wp_read32(base, GTA4L_WIFI_SMMU_REG_GFSYNR0);
	GTA4L_WIFI_LOG("smmu-hdr scr0=%08x id0=%08x id1=%08x id2=%08x "
	    "gfsr=%08x gfsynr0=%08x", scr0, id0, id1, id2, gfsr, gfsynr0);
	status = gta4l_wifi_smmu_scan_init(&scan, scr0, id0, id1, id2);
	GTA4L_WIFI_LOG("smmu-layout status=%d valid=%u smr=%u cb=%u "
	    "pgshift=%u numpage=%u gr1=0x%x", status, scan.layout_valid,
	    scan.nsmrg, scan.numcb, scan.pgshift, scan.numpage,
	    scan.gr1_offset);
	if (status != GTA4L_WIFI_OK) {
		return;
	}
	for (i = 0u; i < scan.nsmrg; i++) {
		uint32_t smr = wp_read32(base,
		    GTA4L_WIFI_SMMU_REG_SMR(i));
		uint32_t s2cr = wp_read32(base,
		    GTA4L_WIFI_SMMU_REG_S2CR(i));

		gta4l_wifi_smmu_scan_smr(&scan, i, smr, s2cr);
	}
	if (scan.layout_valid != 0u) {
		for (i = 0u; i < scan.numcb; i++) {
			uint32_t cbar = wp_read32(base,
			    scan.gr1_offset +
			    GTA4L_WIFI_SMMU_GR1_CBAR(i));
			uint32_t cba2r = wp_read32(base,
			    scan.gr1_offset +
			    GTA4L_WIFI_SMMU_GR1_CBA2R(i));
			uint32_t cb_base = gta4l_wifi_smmu_scan_cb_base(
			    &scan, i);
			uint32_t sctlr = wp_read32(base,
			    cb_base + GTA4L_WIFI_SMMU_CB_SCTLR);

			gta4l_wifi_smmu_scan_cb(&scan, i, cbar, cba2r,
			    sctlr);
		}
	}
	gta4l_wifi_smmu_scan_finish(&scan);
	GTA4L_WIFI_LOG("smmu-scan valid=%u matches=%u free-smr=%d "
	    "free-s2cr=0x%x free-cb=%d cbs=%u", scan.valid_smrs,
	    scan.matching_smrs, (int)scan.free_smr, scan.free_smr_s2cr,
	    (int)scan.free_cb, scan.cb_scanned);
	if (scan.matching_smrs != 0u) {
		GTA4L_WIFI_LOG("smmu-match index=%u smr=%08x s2cr=%08x "
		    "type=%u cb=%u", scan.match_index, scan.match_smr,
		    scan.match_s2cr, scan.match_type, scan.match_cb);
		if (scan.layout_valid != 0u &&
		    scan.match_cb < scan.numcb) {
			uint32_t cb = scan.match_cb;
			uint32_t cb_base = gta4l_wifi_smmu_scan_cb_base(
			    &scan, cb);
			uint32_t cbar = wp_read32(base,
			    scan.gr1_offset +
			    GTA4L_WIFI_SMMU_GR1_CBAR(cb));
			uint32_t cba2r = wp_read32(base,
			    scan.gr1_offset +
			    GTA4L_WIFI_SMMU_GR1_CBA2R(cb));
			uint32_t sctlr = wp_read32(base,
			    cb_base + GTA4L_WIFI_SMMU_CB_SCTLR);
			uint32_t tcr2 = wp_read32(base,
			    cb_base + GTA4L_WIFI_SMMU_CB_TCR2);
			uint64_t ttbr0 = wp_read64(base,
			    cb_base + GTA4L_WIFI_SMMU_CB_TTBR0);
			uint32_t tcr = wp_read32(base,
			    cb_base + GTA4L_WIFI_SMMU_CB_TCR);
			uint32_t mair0 = wp_read32(base,
			    cb_base + GTA4L_WIFI_SMMU_CB_MAIR0);
			uint32_t fsr = wp_read32(base,
			    cb_base + GTA4L_WIFI_SMMU_CB_FSR);
			uint64_t far = wp_read64(base,
			    cb_base + GTA4L_WIFI_SMMU_CB_FAR);
			uint32_t fsynr0 = wp_read32(base,
			    cb_base + GTA4L_WIFI_SMMU_CB_FSYNR0);

			GTA4L_WIFI_LOG("smmu-match-cb cb=%u cbar=%08x "
			    "cba2r=%08x sctlr=%08x tcr2=%08x tcr=%08x "
			    "mair0=%08x fsr=%08x fsynr0=%08x "
			    "ttbr0=0x%llx far=0x%llx", cb, cbar, cba2r,
			    sctlr, tcr2, tcr, mair0, fsr, fsynr0,
			    (unsigned long long)ttbr0,
			    (unsigned long long)far);
		}
	}
}

static void
wp_probe_scm(void)
{
	struct gta4l_wifi_scm_call call;
	struct wp_smc_result result;
	uint32_t supported;

	gta4l_wifi_scm_is_call_available(GTA4L_WIFI_SCM_SVC_PIL,
	    GTA4L_WIFI_SCM_PAS_IS_SUPPORTED, &call);
	result = wp_scm_call(&call);
	GTA4L_WIFI_LOG("tz info-pil-supported fn=0x%llx arg=0x%llx "
	    "status=%d result=0x%llx avail=%u",
	    (unsigned long long)call.function,
	    (unsigned long long)call.args[0], (int)result.x0,
	    (unsigned long long)result.x1,
	    (unsigned int)gta4l_wifi_scm_result_supported(result.x0,
	    result.x1));

	gta4l_wifi_scm_is_call_available(GTA4L_WIFI_SCM_SVC_PIL,
	    GTA4L_WIFI_SCM_PAS_AUTH_AND_RESET, &call);
	result = wp_scm_call(&call);
	GTA4L_WIFI_LOG("tz info-pil-auth fn=0x%llx arg=0x%llx "
	    "status=%d result=0x%llx avail=%u",
	    (unsigned long long)call.function,
	    (unsigned long long)call.args[0], (int)result.x0,
	    (unsigned long long)result.x1,
	    (unsigned int)gta4l_wifi_scm_result_supported(result.x0,
	    result.x1));

	gta4l_wifi_scm_is_call_available(GTA4L_WIFI_SCM_SVC_MP,
	    GTA4L_WIFI_SCM_MP_SHM_BRIDGE_ENABLE, &call);
	result = wp_scm_call(&call);
	GTA4L_WIFI_LOG("tz info-shmbridge-enable fn=0x%llx arg=0x%llx "
	    "status=%d result=0x%llx avail=%u",
	    (unsigned long long)call.function,
	    (unsigned long long)call.args[0], (int)result.x0,
	    (unsigned long long)result.x1,
	    (unsigned int)gta4l_wifi_scm_result_supported(result.x0,
	    result.x1));

	gta4l_wifi_scm_is_call_available(GTA4L_WIFI_SCM_SVC_PIL,
	    GTA4L_WIFI_SCM_PAS_IS_SUPPORTED, &call);
	result = wp_scm_call(&call);
	if (gta4l_wifi_scm_result_supported(result.x0, result.x1) == 0) {
		GTA4L_WIFI_LOG("tz pas-supported id=%u skipped=info-unavailable",
		    GTA4L_WIFI_MPSS_PAS_ID);
		return;
	}
	gta4l_wifi_scm_pas_supported(GTA4L_WIFI_MPSS_PAS_ID, &call);
	result = wp_scm_call(&call);
	supported = (uint32_t)gta4l_wifi_scm_result_supported(result.x0,
	    result.x1);
	GTA4L_WIFI_LOG("tz pas-supported id=%u fn=0x%llx status=%d "
	    "result=0x%llx supported=%u", GTA4L_WIFI_MPSS_PAS_ID,
	    (unsigned long long)call.function, (int)result.x0,
	    (unsigned long long)result.x1, supported);
}

static void
wp_thread(void *arg, wait_result_t wait_result)
{
	unsigned int mode = (unsigned int)(uintptr_t)arg;
	uintptr_t smem;
	uintptr_t smmu;

	(void)wait_result;
	IOSleep(8000);
	GTA4L_WIFI_LOG("start mode=%u probe=w1-readonly", mode);
	smem = (uintptr_t)ml_io_map(GTA4L_WIFI_SMEM_BASE,
	    GTA4L_WIFI_SMEM_SIZE);
	if (smem == 0u) {
		GTA4L_WIFI_LOG("smem map=0");
	} else {
		wp_probe_smem(smem);
	}
	smmu = (uintptr_t)ml_io_map(GTA4L_WIFI_SMMU_BASE,
	    GTA4L_WIFI_SMMU_SIZE);
	if (smmu == 0u) {
		GTA4L_WIFI_LOG("smmu map=0");
	} else {
		wp_probe_smmu(smmu);
	}
	wp_probe_scm();
	GTA4L_WIFI_LOG("done smmu-write=0 rpm-write=0 mpss-boot=0");
	thread_terminate(current_thread());
}

void
gta4l_wifi_probe_start(void)
{
	unsigned int mode = 0u;
	thread_t thread;

	if (gta4l_wifi_probe_ran != 0) {
		return;
	}
	if (!PE_parse_boot_argn(GTA4L_WIFI_ARG, &mode, sizeof(mode)) ||
	    mode == 0u) {
		return;
	}
	if (mode != 1u) {
		GTA4L_WIFI_LOG("unsupported mode=%u", mode);
		return;
	}
	gta4l_wifi_probe_ran = 1;
	if (kernel_thread_start(wp_thread, (void *)(uintptr_t)mode,
	    &thread) != KERN_SUCCESS) {
		GTA4L_WIFI_LOG("thread=0");
		return;
	}
	thread_deallocate(thread);
}
