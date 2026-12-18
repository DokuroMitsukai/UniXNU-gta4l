// SPDX-License-Identifier: BSD-2-Clause-Patent
/*
 * gta4l Rung R1.0 read-only reboot/PON/IMEM probe.
 *
 * Runs once from bsd_init when gta4l-reboot-probe is nonzero and logs the
 * handoff state needed to plan reboot-to-recovery (Rung R1): PSCI version
 * and SYSTEM_RESET feature bits (bit 1), PM6125 PON PPID 0x008 ownership,
 * spare/reset registers and the S1/S2 button reset timers (bit 2), and the
 * IMEM restart/dload cookies (bit 4). It performs no PMIC write and no
 * reboot; the only MMIO store is the SPMI observer read command word.
 *
 * TCSR boot-misc (0x003d3000) is deliberately not read: LineageOS reaches
 * it only through scm_io_write, i.e. it is TZ-protected, and a direct
 * read reset the tablet in Gen 82. apps_smmu is left to the USB rungs.
 */
#include <sys/types.h>
#include <pexpert/pexpert.h>
#include <machine/machine_routines.h>
#include <kern/debug.h>
#include <kern/thread.h>

#define GTA4L_RP_ARG "gta4l-reboot-probe"

#define GTA4L_RP_PSCI_VERSION 0x84000000ull
#define GTA4L_RP_PSCI_FEATURES 0x8400000aull
#define GTA4L_RP_PSCI_SYSTEM_OFF 0x84000008ull
#define GTA4L_RP_PSCI_SYSTEM_RESET 0x84000009ull
#define GTA4L_RP_PSCI_SYSTEM_RESET2 0x84000012ull
#define GTA4L_RP_PSCI_SYSTEM_RESET2_64 0xc4000012ull

#define GTA4L_RP_SPMI_CORE 0x01c40000u
#define GTA4L_RP_SPMI_CORE_SIZE 0x3000u
#define GTA4L_RP_SPMI_CNFG 0x01c0a000u
#define GTA4L_RP_SPMI_CNFG_SIZE 0x1000u
#define GTA4L_RP_SPMI_OBS 0x03e00000u
#define GTA4L_RP_SPMI_OBS_SIZE 0x100000u
#define GTA4L_RP_SPMI_VERSION 0x0000u
#define GTA4L_RP_SPMI_FEATURES 0x0004u
#define GTA4L_RP_SPMI_MAP_V5 0x0900u
#define GTA4L_RP_SPMI_MAP_V7 0x2000u
#define GTA4L_RP_SPMI_APID_MAX 512u
#define GTA4L_RP_SPMI_OWNERSHIP 0x0700u
#define GTA4L_RP_SPMI_OBS_CMD 0x00u
#define GTA4L_RP_SPMI_OBS_STATUS 0x08u
#define GTA4L_RP_SPMI_OBS_RDATA0 0x18u
#define GTA4L_RP_SPMI_STATUS_DONE (1u << 0)
#define GTA4L_RP_SPMI_STATUS_ERRORS 0x0eu
#define GTA4L_RP_SPMI_CMD_READ 15u
#define GTA4L_RP_SPMI_POLL 10000u

#define GTA4L_RP_PON_PPID 0x008u
#define GTA4L_RP_PON_SUBTYPE 0x05u
#define GTA4L_RP_PON_SPARE 0x8fu
#define GTA4L_RP_PON_PS_HOLD_CTL 0x5au
#define GTA4L_RP_PON_PS_HOLD_CTL2 0x5bu
/* qpnp-power-on.h / qpnp-power-on.c offsets from the PON base (0x0800). */
#define GTA4L_RP_PON_KPDPWR_S1_TIMER 0x40u
#define GTA4L_RP_PON_KPDPWR_S2_TIMER 0x41u
#define GTA4L_RP_PON_KPDPWR_S2_CNTL 0x42u
#define GTA4L_RP_PON_KPDPWR_S2_CNTL2 0x43u
#define GTA4L_RP_PON_RESIN_S1_TIMER 0x44u
#define GTA4L_RP_PON_RESIN_S2_TIMER 0x45u
#define GTA4L_RP_PON_RESIN_S2_CNTL 0x46u
#define GTA4L_RP_PON_RESIN_S2_CNTL2 0x47u
#define GTA4L_RP_PON_CHORD_S1_TIMER 0x48u
#define GTA4L_RP_PON_CHORD_S2_TIMER 0x49u
#define GTA4L_RP_PON_CHORD_S2_CNTL 0x4au
#define GTA4L_RP_PON_CHORD_S2_CNTL2 0x4bu

#define GTA4L_RP_IMEM_BASE 0x0c125000u
#define GTA4L_RP_IMEM_SIZE 0x1000u
#define GTA4L_RP_IMEM_RESTART_OFF 0x65cu
#define GTA4L_RP_IMEM_DLOAD_OFF 0x01cu
#define GTA4L_RP_IMEM_UPLOAD_OFF 0x66cu

extern vm_offset_t ml_io_map(vm_offset_t, vm_size_t);
extern vm_offset_t ml_io_map_unmappable(vm_offset_t, vm_size_t, unsigned int);
extern void IODelay(unsigned int microseconds);
extern void IOSleep(unsigned int milliseconds);
extern void thread_terminate(thread_t thread);
extern void gta4l_log_flush_now(void);

void gta4l_reboot_probe_start(void);
static int gta4l_reboot_probe_ran;

static inline uint32_t
rp_read32(uintptr_t base, uint32_t offset)
{
	return *(volatile uint32_t *)(base + offset);
}

static uint64_t
rp_smc(uint64_t fn, uint64_t a1, uint64_t a2, uint64_t a3)
{
	register uint64_t x0 __asm__("x0") = fn;
	register uint64_t x1 __asm__("x1") = a1;
	register uint64_t x2 __asm__("x2") = a2;
	register uint64_t x3 __asm__("x3") = a3;

	__asm__ volatile("smc #0"
	    : "+r"(x0), "+r"(x1), "+r"(x2), "+r"(x3)
	    :
	    : "x4", "x5", "x6", "x7", "x8", "x9", "x10", "x11", "x12",
	    "x13", "x14", "x15", "x16", "x17", "memory");
	return x0;
}

static void
rp_psci(void)
{
	uint32_t ver = (uint32_t)rp_smc(GTA4L_RP_PSCI_VERSION, 0, 0, 0);
	uint32_t off = (uint32_t)rp_smc(GTA4L_RP_PSCI_FEATURES,
	    GTA4L_RP_PSCI_SYSTEM_OFF, 0, 0);
	uint32_t reset = (uint32_t)rp_smc(GTA4L_RP_PSCI_FEATURES,
	    GTA4L_RP_PSCI_SYSTEM_RESET, 0, 0);
	uint32_t reset2 = (uint32_t)rp_smc(GTA4L_RP_PSCI_FEATURES,
	    GTA4L_RP_PSCI_SYSTEM_RESET2, 0, 0);
	uint32_t reset2_64 = (uint32_t)rp_smc(GTA4L_RP_PSCI_FEATURES,
	    GTA4L_RP_PSCI_SYSTEM_RESET2_64, 0, 0);

	kprintf("GTA4L-REBOOT psci ver=%08x off=%08x reset=%08x "
	    "reset2=%08x reset2_64=%08x\n", ver, off, reset, reset2,
	    reset2_64);
}

struct rp_spmi {
	uintptr_t core;
	uintptr_t cnfg;
	uintptr_t obs;
	uint32_t map_offset;
	uint32_t stride;
	uint32_t count;
	uint16_t map[4096];
};

static int
rp_spmi_open(struct rp_spmi *s)
{
	uint32_t version;
	uint32_t apid;
	uint32_t i;

	for (i = 0; i < 4096u; i++) {
		s->map[i] = 0xffffu;
	}
	s->core = (uintptr_t)ml_io_map(GTA4L_RP_SPMI_CORE,
	    GTA4L_RP_SPMI_CORE_SIZE);
	s->cnfg = (uintptr_t)ml_io_map(GTA4L_RP_SPMI_CNFG,
	    GTA4L_RP_SPMI_CNFG_SIZE);
	s->obs = (uintptr_t)ml_io_map(GTA4L_RP_SPMI_OBS,
	    GTA4L_RP_SPMI_OBS_SIZE);
	if (s->core == 0 || s->cnfg == 0 || s->obs == 0) {
		return 0;
	}
	version = rp_read32(s->core, GTA4L_RP_SPMI_VERSION);
	if (version >= 0x50000000u && version < 0x70000000u) {
		s->map_offset = GTA4L_RP_SPMI_MAP_V5;
		s->stride = 0x80u;
	} else if (version >= 0x70000000u && version < 0x80000000u) {
		s->map_offset = GTA4L_RP_SPMI_MAP_V7;
		s->stride = 0x20u;
	} else {
		return 0;
	}
	s->count = rp_read32(s->core, GTA4L_RP_SPMI_FEATURES) & 0x7ffu;
	if (s->count > GTA4L_RP_SPMI_APID_MAX) {
		s->count = GTA4L_RP_SPMI_APID_MAX;
	}
	for (apid = 0; apid < s->count; apid++) {
		uint32_t value = rp_read32(s->core,
		    s->map_offset + 4u * apid);
		uint32_t ppid;

		if (value == 0u) {
			continue;
		}
		ppid = (value >> 8) & 0xfffu;
		if (s->map[ppid & 0xfffu] == 0xffffu) {
			s->map[ppid & 0xfffu] = (uint16_t)apid;
		}
	}
	return 1;
}

static int
rp_spmi_read8(const struct rp_spmi *s, uint32_t ppid, uint32_t off)
{
	uint16_t apid = s->map[ppid & 0xfffu];
	uintptr_t channel;
	uint32_t status = 0;
	uint32_t command;
	uint32_t i;

	if (apid == 0xffffu) {
		return -1;
	}
	channel = s->obs + s->stride * apid;
	command = (GTA4L_RP_SPMI_CMD_READ << 27) | ((off & 0xffu) << 4);
	/* The only store in this file: the observer read command word. */
	*(volatile uint32_t *)(channel + GTA4L_RP_SPMI_OBS_CMD) = command;
	__asm__ volatile("dsb sy" ::: "memory");
	for (i = 0; i < GTA4L_RP_SPMI_POLL; i++) {
		status = rp_read32(channel, GTA4L_RP_SPMI_OBS_STATUS);
		if (status & GTA4L_RP_SPMI_STATUS_DONE) {
			break;
		}
		IODelay(1);
	}
	if ((status & GTA4L_RP_SPMI_STATUS_DONE) == 0u) {
		return -2;
	}
	if (status & GTA4L_RP_SPMI_STATUS_ERRORS) {
		return -3;
	}
	__asm__ volatile("dmb sy" ::: "memory");
	return (int)(rp_read32(channel, GTA4L_RP_SPMI_OBS_RDATA0) & 0xffu);
}

static void rp_pon_timers(const struct rp_spmi *s);

static void
rp_pon(void)
{
	struct rp_spmi s = {0};
	uint32_t apid;
	uint32_t found = 0;
	int subtype;
	int spare;

	if (!rp_spmi_open(&s)) {
		kprintf("GTA4L-REBOOT pon spmi-map-fail\n");
		return;
	}
	for (apid = 0; apid < s.count; apid++) {
		uint32_t value = rp_read32(s.core, s.map_offset + 4u * apid);
		uint32_t owner;

		if (value == 0u || ((value >> 8) & 0xfffu) != GTA4L_RP_PON_PPID) {
			continue;
		}
		owner = rp_read32(s.cnfg, GTA4L_RP_SPMI_OWNERSHIP + 4u * apid) &
		    0x7u;
		kprintf("GTA4L-REBOOT pon own apid=%u ee=%u\n", apid, owner);
		if (owner == 0u) {
			found++;
		}
	}
	if (found == 0u) {
		kprintf("GTA4L-REBOOT pon own ppid=%03x no-ee0\n",
		    GTA4L_RP_PON_PPID);
	}
	subtype = rp_spmi_read8(&s, GTA4L_RP_PON_PPID, GTA4L_RP_PON_SUBTYPE);
	spare = rp_spmi_read8(&s, GTA4L_RP_PON_PPID, GTA4L_RP_PON_SPARE);
	kprintf("GTA4L-REBOOT pon subtype=0x%02x spare=0x%02x ctl=0x%02x/0x%02x\n",
	    subtype, spare,
	    rp_spmi_read8(&s, GTA4L_RP_PON_PPID, GTA4L_RP_PON_PS_HOLD_CTL),
	    rp_spmi_read8(&s, GTA4L_RP_PON_PPID, GTA4L_RP_PON_PS_HOLD_CTL2));
	gta4l_log_flush_now();
	rp_pon_timers(&s);
}

/* S2 timer field i means (2^i - 1) * 10 s; S1 is an index into s1_delay. */
static unsigned
rp_s2_sec(unsigned v)
{
	v &= 0x7u;
	return v == 0u ? 0u : ((1u << v) - 1u) * 10u;
}

static void
rp_pon_timers(const struct rp_spmi *s)
{
	static const unsigned short s1_ms[16] = {
		0, 32, 56, 80, 138, 184, 272, 408,
		608, 904, 1352, 2048, 3072, 4480, 6720, 10256
	};

	kprintf("GTA4L-REBOOT pon kpdpwr s1=%u s2=%u ctl=%u en=%u\n",
	    s1_ms[rp_spmi_read8(s, GTA4L_RP_PON_PPID,
	    GTA4L_RP_PON_KPDPWR_S1_TIMER) & 0xfu],
	    rp_s2_sec(rp_spmi_read8(s, GTA4L_RP_PON_PPID,
	    GTA4L_RP_PON_KPDPWR_S2_TIMER)),
	    rp_spmi_read8(s, GTA4L_RP_PON_PPID,
	    GTA4L_RP_PON_KPDPWR_S2_CNTL) & 0xfu,
	    (rp_spmi_read8(s, GTA4L_RP_PON_PPID,
	    GTA4L_RP_PON_KPDPWR_S2_CNTL2) >> 7) & 1u);
	gta4l_log_flush_now();
	kprintf("GTA4L-REBOOT pon resin s1=%u s2=%u ctl=%u en=%u\n",
	    s1_ms[rp_spmi_read8(s, GTA4L_RP_PON_PPID,
	    GTA4L_RP_PON_RESIN_S1_TIMER) & 0xfu],
	    rp_s2_sec(rp_spmi_read8(s, GTA4L_RP_PON_PPID,
	    GTA4L_RP_PON_RESIN_S2_TIMER)),
	    rp_spmi_read8(s, GTA4L_RP_PON_PPID,
	    GTA4L_RP_PON_RESIN_S2_CNTL) & 0xfu,
	    (rp_spmi_read8(s, GTA4L_RP_PON_PPID,
	    GTA4L_RP_PON_RESIN_S2_CNTL2) >> 7) & 1u);
	gta4l_log_flush_now();
	kprintf("GTA4L-REBOOT pon chord s1=%u s2=%u ctl=%u en=%u\n",
	    s1_ms[rp_spmi_read8(s, GTA4L_RP_PON_PPID,
	    GTA4L_RP_PON_CHORD_S1_TIMER) & 0xfu],
	    rp_s2_sec(rp_spmi_read8(s, GTA4L_RP_PON_PPID,
	    GTA4L_RP_PON_CHORD_S2_TIMER)),
	    rp_spmi_read8(s, GTA4L_RP_PON_PPID,
	    GTA4L_RP_PON_CHORD_S2_CNTL) & 0xfu,
	    (rp_spmi_read8(s, GTA4L_RP_PON_PPID,
	    GTA4L_RP_PON_CHORD_S2_CNTL2) >> 7) & 1u);
	gta4l_log_flush_now();
}

static void
rp_imem(void)
{
	uintptr_t imem;

	imem = ml_io_map_unmappable(GTA4L_RP_IMEM_BASE,
	    GTA4L_RP_IMEM_SIZE, 7);
	if (imem == 0) {
		kprintf("GTA4L-REBOOT imem map-fail\n");
	} else {
		kprintf("GTA4L-REBOOT imem restart=0x%08x dload=0x%08x "
		    "upload=0x%08x\n",
		    rp_read32(imem, GTA4L_RP_IMEM_RESTART_OFF),
		    rp_read32(imem, GTA4L_RP_IMEM_DLOAD_OFF),
		    rp_read32(imem, GTA4L_RP_IMEM_UPLOAD_OFF));
	}
}

static void
rp_thread(void *arg, wait_result_t wait_result)
{
	int mask = (int)(uintptr_t)arg;

	(void)wait_result;
	IOSleep(8000);
	kprintf("GTA4L-REBOOT start mask=0x%x\n", mask);
	gta4l_log_flush_now();
	if (mask & 1) {
		rp_psci();
		gta4l_log_flush_now();
		kprintf("GTA4L-REBOOT psci-done\n");
		gta4l_log_flush_now();
		IOSleep(200);
	}
	if (mask & 2) {
		rp_pon();
		kprintf("GTA4L-REBOOT pon-done\n");
		gta4l_log_flush_now();
		IOSleep(200);
	}
	if (mask & 4) {
		rp_imem();
		gta4l_log_flush_now();
		kprintf("GTA4L-REBOOT imem-done\n");
		gta4l_log_flush_now();
		IOSleep(200);
	}
	kprintf("GTA4L-REBOOT done\n");
	gta4l_log_flush_now();
	thread_terminate(current_thread());
}

void
gta4l_reboot_probe_start(void)
{
	int mask = 0;
	thread_t thread;

	if (gta4l_reboot_probe_ran) {
		return;
	}
	/* Opt-in bitmask: 1 PSCI, 2 PON + timers, 4 IMEM. */
	if (!PE_parse_boot_argn(GTA4L_RP_ARG, &mask, sizeof(mask)) ||
	    mask <= 0) {
		return;
	}
	mask &= 7;
	gta4l_reboot_probe_ran = 1;
	if (kernel_thread_start(rp_thread, (void *)(uintptr_t)mask,
	    &thread) != KERN_SUCCESS) {
		kprintf("GTA4L-REBOOT thread=0\n");
		return;
	}
	thread_deallocate(thread);
}
