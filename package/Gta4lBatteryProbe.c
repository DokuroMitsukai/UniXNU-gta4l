// SPDX-License-Identifier: BSD-2-Clause-Patent
/*
 * gta4l read-only battery/charger and USB-handoff probe.
 *
 * Inert unless gta4l-batt-probe=1. A background thread logs one line per
 * poll pass to gta4l-log: PMI632 (SPMI USID 2) charger, QGauge and ADC
 * registers through the SPMI v5 observer, and once at start the USB handoff
 * state left by UEFI. The only write in this file is the SPMI observer
 * command word; every PMIC, GCC, PHY, DWC3 and SMMU access is a read.
 *
 * Read errors are logged as negative numbers: -1 no APID mapped, -2 poll
 * timeout, -3 failed, -4 denied, -5 dropped.
 */
#include <sys/types.h>
#include <pexpert/pexpert.h>
#include <machine/machine_routines.h>
#include <kern/thread.h>
#include <kern/debug.h>

extern vm_offset_t ml_io_map(vm_offset_t, vm_size_t);
extern void IODelay(unsigned int microseconds);
extern void IOSleep(unsigned int milliseconds);
extern void thread_terminate(thread_t thread);

#define GTA4L_BATT_ARG "gta4l-batt-probe"

/* SPMI PMIC arbiter and observer windows (SM6115). */
#define BATT_SPMI_CORE_BASE 0x01c40000u
#define BATT_SPMI_CORE_SIZE 0x3000u
#define BATT_SPMI_OBS_BASE 0x03e00000u
#define BATT_SPMI_OBS_SIZE 0x100000u
#define BATT_SPMI_VERSION 0x0000u
#define BATT_SPMI_FEATURES 0x0004u
#define BATT_SPMI_MAP_V5 0x0900u
#define BATT_SPMI_MAP_V7 0x2000u
#define BATT_SPMI_MAP_STRIDE 0x0004u
#define BATT_SPMI_APID_MAX 512u
#define BATT_SPMI_APID_INVALID 0xffffu
#define BATT_SPMI_OBS_CMD 0x00u
#define BATT_SPMI_OBS_STATUS 0x08u
#define BATT_SPMI_OBS_RDATA0 0x18u
#define BATT_SPMI_STATUS_DONE (1u << 0)
#define BATT_SPMI_STATUS_FAIL (1u << 1)
#define BATT_SPMI_STATUS_DENIED (1u << 2)
#define BATT_SPMI_STATUS_DROPPED (1u << 3)
#define BATT_SPMI_CMD_READ 15u
#define BATT_SPMI_POLL_LIMIT 10000u

/* PMI632 USID 2: (usid << 16) | (periph << 8) | offset. */
#define BATT_PMI632_USID 2u
#define BATT_PMI632_REVID_OFF 0x00u
#define BATT_SMB5_PERIPH 0x10u
#define BATT_SMB5_STATUS1 0x06u
#define BATT_SMB5_STATUS2 0x07u
#define BATT_BATIF_PERIPH 0x12u
#define BATT_BATIF_STATUS 0x10u
#define BATT_USB_PERIPH 0x13u
#define BATT_USBIN_STATUS 0x10u
#define BATT_TYPEC_PERIPH 0x15u
#define BATT_TYPEC_STATUS 0x06u
#define BATT_QG_PERIPH 0x48u
#define BATT_QG_COUNT 16u
#define BATT_SDAM_PERIPH 0xb1u
#define BATT_SDAM_COUNT 8u
#define BATT_ADC_PERIPH 0x31u
#define BATT_ADC_COUNT 8u

/* GCC USB blocks: page base and offsets within each mapped page. */
#define BATT_GCC_A_BASE 0x0141a000u
#define BATT_GCC_GDSC 0x004u
#define BATT_GCC_MASTER 0x010u
#define BATT_GCC_SLEEP 0x014u
#define BATT_GCC_MOCK_UTMI 0x018u
#define BATT_GCC_PHY_AUX 0x054u
#define BATT_GCC_PHY_PIPE 0x058u
#define BATT_GCC_AGGRE_AXI 0x080u
#define BATT_GCC_CFG_NOC_AXI 0x084u
#define BATT_GCC_PHY_BASE 0x0141d000u
#define BATT_GCC_AHB2PHY 0x008u
#define BATT_GCC_REF_BASE 0x0149f000u
#define BATT_GCC_CLKREF 0x000u
#define BATT_GCC_PAGE_SIZE 0x1000u
#define BATT_GCC_GDSC_PWR_ON (1u << 31)
#define BATT_GCC_CBCR_CLK_OFF (1u << 31)

/* QUSB2 PHY and DWC3, read only when the clock/power gates show on. */
#define BATT_QUSB2_BASE 0x01613000u
#define BATT_QUSB2_SIZE 0x1000u
#define BATT_QUSB2_REGS 8u
static const uint32_t batt_qusb2_offsets[BATT_QUSB2_REGS] = {
	0x04u, 0x08u, 0x18u, 0x80u, 0x84u, 0x88u, 0x8cu, 0x9cu
};
#define BATT_DWC3_CORE_BASE 0x04e0c000u
#define BATT_DWC3_SIZE 0x1000u
#define BATT_DWC3_GSNPSID 0x120u
#define BATT_DWC3_QSCRATCH_BASE 0x04ef8000u
#define BATT_DWC3_QSCRATCH_UTMI 0x808u

/* apps_smmu GR0 (MMU-500 register layout used by Gta4lEmmcBlock.h). */
#define BATT_SMMU_BASE 0x0c600000u
#define BATT_SMMU_SIZE 0x1000u
#define BATT_SMMU_SCR0 0x0000u
#define BATT_SMMU_ID0 0x0020u
#define BATT_SMMU_ID1 0x0024u
#define BATT_SMMU_ID2 0x0028u
#define BATT_SMMU_SMR(i) (0x0800u + ((i) << 2))
#define BATT_SMMU_S2CR(i) (0x0c00u + ((i) << 2))
#define BATT_SMMU_SMR_VALID (1u << 31)
#define BATT_SMMU_SMR_ID_MASK 0xffffu
#define BATT_SMMU_SMR_MASK_SHIFT 16
#define BATT_SMMU_MAX_STREAMS 128u
#define BATT_USB_STREAM 0x0120u

#define BATT_PASSES_FAST 20u
#define BATT_FAST_MS 30000u
#define BATT_SLOW_MS 300000u

struct batt_spmi {
	uintptr_t core;
	uintptr_t obs;
	uint32_t version;
	uint32_t count;
	uint32_t map_offset;
	uint32_t apid_stride;
};

static struct batt_spmi batt_spmi_ctx;
static uint16_t batt_apid_map[4096];
static int batt_spmi_ready;
static int batt_probe_started;

void gta4l_battery_probe_start(void);
static void batt_probe_thread(void *, wait_result_t) __attribute__((noreturn));

static inline uint32_t
batt_read32(uintptr_t base, uint32_t offset)
{
	return *(volatile uint32_t *)(base + offset);
}

static inline void
batt_write32(uintptr_t base, uint32_t offset, uint32_t value)
{
	*(volatile uint32_t *)(base + offset) = value;
}

static int
batt_spmi_open(void)
{
	uintptr_t core;
	uintptr_t obs;
	uint32_t apid;
	uint32_t i;

	if (batt_spmi_ready) {
		return 1;
	}
	core = ml_io_map(BATT_SPMI_CORE_BASE, BATT_SPMI_CORE_SIZE);
	obs = ml_io_map(BATT_SPMI_OBS_BASE, BATT_SPMI_OBS_SIZE);
	if (core == 0 || obs == 0) {
		return 0;
	}
	batt_spmi_ctx.core = (uintptr_t)core;
	batt_spmi_ctx.obs = (uintptr_t)obs;
	batt_spmi_ctx.version = batt_read32(batt_spmi_ctx.core,
	    BATT_SPMI_VERSION);
	if (batt_spmi_ctx.version >= 0x50000000u &&
	    batt_spmi_ctx.version < 0x70000000u) {
		batt_spmi_ctx.map_offset = BATT_SPMI_MAP_V5;
		batt_spmi_ctx.apid_stride = 0x80u;
	} else if (batt_spmi_ctx.version >= 0x70000000u &&
	    batt_spmi_ctx.version < 0x80000000u) {
		batt_spmi_ctx.map_offset = BATT_SPMI_MAP_V7;
		batt_spmi_ctx.apid_stride = 0x20u;
	} else {
		return 0;
	}
	batt_spmi_ctx.count = batt_read32(batt_spmi_ctx.core,
	    BATT_SPMI_FEATURES) & 0x7ffu;
	if (batt_spmi_ctx.count > BATT_SPMI_APID_MAX) {
		batt_spmi_ctx.count = BATT_SPMI_APID_MAX;
	}
	for (i = 0; i < 4096u; i++) {
		batt_apid_map[i] = BATT_SPMI_APID_INVALID;
	}
	for (apid = 0; apid < batt_spmi_ctx.count; apid++) {
		uint32_t value = batt_read32(batt_spmi_ctx.core,
		    batt_spmi_ctx.map_offset + BATT_SPMI_MAP_STRIDE * apid);
		uint32_t ppid;

		if (value == 0u) {
			continue;
		}
		ppid = (value >> 8) & 0xfffu;
		if (batt_apid_map[ppid] == BATT_SPMI_APID_INVALID) {
			batt_apid_map[ppid] = (uint16_t)apid;
		}
	}
	batt_spmi_ready = 1;
	return 1;
}

static int
batt_spmi_read8(uint32_t usid, uint32_t periph, uint32_t offset)
{
	uint32_t ppid = ((usid & 0xfu) << 8) | (periph & 0xffu);
	uint16_t apid = batt_apid_map[ppid & 0xfffu];
	uintptr_t channel;
	uint32_t command;
	uint32_t status = 0;
	uint32_t i;

	if (!batt_spmi_ready || apid == BATT_SPMI_APID_INVALID) {
		return -1;
	}
	channel = batt_spmi_ctx.obs + batt_spmi_ctx.apid_stride * apid;
	command = (BATT_SPMI_CMD_READ << 27) |
	    ((offset & 0xffu) << 4);
	/* The only store in this file: the observer read command word. */
	batt_write32(channel, BATT_SPMI_OBS_CMD, command);
	__asm__ volatile("dsb sy" ::: "memory");
	for (i = 0; i < BATT_SPMI_POLL_LIMIT; i++) {
		status = batt_read32(channel, BATT_SPMI_OBS_STATUS);
		if (status & BATT_SPMI_STATUS_DONE) {
			break;
		}
		IODelay(1);
	}
	if ((status & BATT_SPMI_STATUS_DONE) == 0u) {
		return -2;
	}
	if (status & BATT_SPMI_STATUS_FAIL) {
		return -3;
	}
	if (status & BATT_SPMI_STATUS_DENIED) {
		return -4;
	}
	if (status & BATT_SPMI_STATUS_DROPPED) {
		return -5;
	}
	__asm__ volatile("dmb sy" ::: "memory");
	return (int)(batt_read32(channel, BATT_SPMI_OBS_RDATA0) & 0xffu);
}

static int
batt_smmu_match(uint32_t stream, uint32_t smr)
{
	uint32_t mask;

	if ((smr & BATT_SMMU_SMR_VALID) == 0u) {
		return 0;
	}
	mask = (smr >> BATT_SMMU_SMR_MASK_SHIFT) & BATT_SMMU_SMR_ID_MASK;
	return (((stream ^ smr) & ~mask & BATT_SMMU_SMR_ID_MASK) == 0u) ? 1 : 0;
}

static void
batt_log_usb_handoff(void)
{
	uintptr_t a = ml_io_map(BATT_GCC_A_BASE, BATT_GCC_PAGE_SIZE);
	uintptr_t phy = ml_io_map(BATT_GCC_PHY_BASE, BATT_GCC_PAGE_SIZE);
	uintptr_t ref = ml_io_map(BATT_GCC_REF_BASE, BATT_GCC_PAGE_SIZE);
	uintptr_t smmu = ml_io_map(BATT_SMMU_BASE, BATT_SMMU_SIZE);
	uint32_t gdsc = 0;
	uint32_t master = 0;
	uint32_t ahb = 0;

	if (a != 0) {
		gdsc = batt_read32(a, BATT_GCC_GDSC);
		master = batt_read32(a, BATT_GCC_MASTER);
		kprintf("GTA4L-BATT USB gdsc=%08x master=%08x sleep=%08x "
		    "utmi=%08x aux=%08x pipe=%08x aggr=%08x noc=%08x\n",
		    gdsc, master, batt_read32(a, BATT_GCC_SLEEP),
		    batt_read32(a, BATT_GCC_MOCK_UTMI),
		    batt_read32(a, BATT_GCC_PHY_AUX),
		    batt_read32(a, BATT_GCC_PHY_PIPE),
		    batt_read32(a, BATT_GCC_AGGRE_AXI),
		    batt_read32(a, BATT_GCC_CFG_NOC_AXI));
	}
	if (phy != 0) {
		ahb = batt_read32(phy, BATT_GCC_AHB2PHY);
	}
	kprintf("GTA4L-BATT USB phy=%08x ref=%08x\n",
	    ahb, ref != 0 ? batt_read32(ref, BATT_GCC_CLKREF) : 0u);

	if (phy != 0 && (ahb & BATT_GCC_CBCR_CLK_OFF) == 0u) {
		uintptr_t qusb = ml_io_map(BATT_QUSB2_BASE, BATT_QUSB2_SIZE);
		if (qusb != 0) {
			kprintf("GTA4L-BATT QUSB2 on=1 %08x %08x %08x %08x "
			    "%08x %08x %08x %08x\n",
			    batt_read32(qusb, batt_qusb2_offsets[0]),
			    batt_read32(qusb, batt_qusb2_offsets[1]),
			    batt_read32(qusb, batt_qusb2_offsets[2]),
			    batt_read32(qusb, batt_qusb2_offsets[3]),
			    batt_read32(qusb, batt_qusb2_offsets[4]),
			    batt_read32(qusb, batt_qusb2_offsets[5]),
			    batt_read32(qusb, batt_qusb2_offsets[6]),
			    batt_read32(qusb, batt_qusb2_offsets[7]));
		}
	} else {
		kprintf("GTA4L-BATT QUSB2 skipped ahb=%08x\n", ahb);
	}
	if (a != 0 && (gdsc & BATT_GCC_GDSC_PWR_ON) != 0u &&
	    (master & BATT_GCC_CBCR_CLK_OFF) == 0u) {
		uintptr_t dwc3 = ml_io_map(BATT_DWC3_CORE_BASE, BATT_DWC3_SIZE);
		uintptr_t qscratch = ml_io_map(BATT_DWC3_QSCRATCH_BASE,
		    BATT_DWC3_SIZE);
		if (dwc3 != 0 && qscratch != 0) {
			kprintf("GTA4L-BATT DWC3 on=1 gsnpsid=%08x qscratch=%08x\n",
			    batt_read32(dwc3, BATT_DWC3_GSNPSID),
			    batt_read32(qscratch, BATT_DWC3_QSCRATCH_UTMI));
		}
	} else {
		kprintf("GTA4L-BATT DWC3 skipped gdsc=%08x master=%08x\n",
		    gdsc, master);
	}
	if (smmu != 0) {
		uint32_t scr0 = batt_read32(smmu, BATT_SMMU_SCR0);
		uint32_t id0 = batt_read32(smmu, BATT_SMMU_ID0);
		uint32_t id1 = batt_read32(smmu, BATT_SMMU_ID1);
		uint32_t id2 = batt_read32(smmu, BATT_SMMU_ID2);
		uint32_t n = id0 & 0xffu;
		uint32_t i;
		uint32_t matches = 0;

		if (n > BATT_SMMU_MAX_STREAMS) {
			n = BATT_SMMU_MAX_STREAMS;
		}
		kprintf("GTA4L-BATT SMMU scr0=%08x id0=%08x id1=%08x "
		    "id2=%08x n=%u\n", scr0, id0, id1, id2, n);
		for (i = 0; i < n; i++) {
			uint32_t smr = batt_read32(smmu, BATT_SMMU_SMR(i));
			if (batt_smmu_match(BATT_USB_STREAM, smr)) {
				kprintf("GTA4L-BATT SMMU usb i=%u smr=%08x "
				    "s2cr=%08x\n", i, smr,
				    batt_read32(smmu, BATT_SMMU_S2CR(i)));
				matches++;
			}
		}
		kprintf("GTA4L-BATT SMMU usb_matches=%u\n", matches);
	}
}

static void
batt_log_pass(uint32_t pass, uint32_t elapsed)
{
	int rev = batt_spmi_read8(BATT_PMI632_USID, 0x01u, 0x00u);
	int st1 = batt_spmi_read8(BATT_PMI632_USID, BATT_SMB5_PERIPH,
	    BATT_SMB5_STATUS1);
	int st2 = batt_spmi_read8(BATT_PMI632_USID, BATT_SMB5_PERIPH,
	    BATT_SMB5_STATUS2);
	int bif = batt_spmi_read8(BATT_PMI632_USID, BATT_BATIF_PERIPH,
	    BATT_BATIF_STATUS);
	int usb = batt_spmi_read8(BATT_PMI632_USID, BATT_USB_PERIPH,
	    BATT_USBIN_STATUS);
	int typec = batt_spmi_read8(BATT_PMI632_USID, BATT_TYPEC_PERIPH,
	    BATT_TYPEC_STATUS);
	int qg[BATT_QG_COUNT];
	int sdam[BATT_SDAM_COUNT];
	int adc[BATT_ADC_COUNT];
	uint32_t i;

	for (i = 0; i < BATT_QG_COUNT; i++) {
		qg[i] = batt_spmi_read8(BATT_PMI632_USID, BATT_QG_PERIPH, i);
	}
	for (i = 0; i < BATT_SDAM_COUNT; i++) {
		sdam[i] = batt_spmi_read8(BATT_PMI632_USID, BATT_SDAM_PERIPH, i);
	}
	for (i = 0; i < BATT_ADC_COUNT; i++) {
		adc[i] = batt_spmi_read8(BATT_PMI632_USID, BATT_ADC_PERIPH, i);
	}
	kprintf("GTA4L-BATT p=%u t=%u rev=%d st1=%d st2=%d bif=%d usb=%d "
	    "typec=%d\n", pass, elapsed, rev, st1, st2, bif, usb, typec);
	kprintf("GTA4L-BATT p=%u t=%u qg=%d %d %d %d %d %d %d %d "
	    "%d %d %d %d %d %d %d %d\n", pass, elapsed,
	    qg[0], qg[1], qg[2], qg[3], qg[4], qg[5], qg[6], qg[7],
	    qg[8], qg[9], qg[10], qg[11], qg[12], qg[13], qg[14], qg[15]);
	kprintf("GTA4L-BATT p=%u t=%u sdam=%d %d %d %d %d %d %d %d "
	    "adc=%d %d %d %d %d %d %d %d\n", pass, elapsed,
	    sdam[0], sdam[1], sdam[2], sdam[3], sdam[4], sdam[5], sdam[6],
	    sdam[7], adc[0], adc[1], adc[2], adc[3], adc[4], adc[5], adc[6],
	    adc[7]);
}

static void __attribute__((noreturn))
batt_probe_thread(void *arg, wait_result_t wait_result)
{
	uint32_t pass = 0;
	uint32_t elapsed = 0;
	int enabled = 0;

	(void)arg;
	(void)wait_result;
	IOSleep(1000);
	kprintf("GTA4L-BATT start arg=%d\n",
	    PE_parse_boot_argn(GTA4L_BATT_ARG, &enabled, sizeof(enabled)) ?
	    enabled : 0);
	if (batt_spmi_open()) {
		kprintf("GTA4L-BATT SPMI v=%08x n=%u map=%08x stride=%08x\n",
		    batt_spmi_ctx.version, batt_spmi_ctx.count,
		    batt_spmi_ctx.map_offset, batt_spmi_ctx.apid_stride);
	} else {
		kprintf("GTA4L-BATT SPMI unavailable\n");
	}
	batt_log_usb_handoff();
	for (;;) {
		if (batt_spmi_ready) {
			batt_log_pass(pass, elapsed);
		}
		if (pass < BATT_PASSES_FAST) {
			IOSleep(BATT_FAST_MS);
			elapsed += BATT_FAST_MS / 1000u;
		} else {
			IOSleep(BATT_SLOW_MS);
			elapsed += BATT_SLOW_MS / 1000u;
		}
		pass++;
	}
}

void
gta4l_battery_probe_start(void)
{
	int enabled = 0;
	thread_t thread;

	if (!PE_parse_boot_argn(GTA4L_BATT_ARG, &enabled,
	    sizeof(enabled)) || enabled != 1) {
		return;
	}
	if (batt_probe_started) {
		return;
	}
	batt_probe_started = 1;
	if (kernel_thread_start(batt_probe_thread, 0, &thread) != KERN_SUCCESS) {
		kprintf("GTA4L-BATT thread=0\n");
		return;
	}
	thread_deallocate(thread);
}
