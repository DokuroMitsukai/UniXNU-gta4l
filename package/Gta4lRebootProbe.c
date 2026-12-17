// SPDX-License-Identifier: BSD-2-Clause-Patent
/*
 * gta4l Rung R1.0 read-only reboot/PON/IMEM/SMMU probe.
 *
 * Runs once from bsd_init and logs the handoff state needed to plan
 * reboot-to-recovery (Rung R1): PSCI version and SYSTEM_RESET feature
 * bits, PM6125 PON PPID 0x008 ownership and PON registers, IMEM/dload
 * cookies and tcsr boot-mode state, and the apps_smmu stream table plus
 * CB1 context registers. It performs no PMIC write and no reboot; the
 * only MMIO store is the SPMI observer read command word.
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

#define GTA4L_RP_IMEM_BASE 0x0c125000u
#define GTA4L_RP_IMEM_SIZE 0x1000u
#define GTA4L_RP_IMEM_RESTART_OFF 0x65cu
#define GTA4L_RP_IMEM_DLOAD_OFF 0x01cu
#define GTA4L_RP_IMEM_UPLOAD_OFF 0x66cu
#define GTA4L_RP_TCSR_BOOT_MISC 0x003d3000u
#define GTA4L_RP_TCSR_SIZE 0x1000u

#define GTA4L_RP_SMMU_BASE 0x0c600000u
#define GTA4L_RP_SMMU_SIZE 0x80000u
#define GTA4L_RP_SMMU_SCR0 0x0000u
#define GTA4L_RP_SMMU_ID0 0x0020u
#define GTA4L_RP_SMMU_ID1 0x0024u
#define GTA4L_RP_SMMU_ID2 0x0028u
#define GTA4L_RP_SMMU_GFSR 0x0048u
#define GTA4L_RP_SMMU_GFSYNR0 0x0050u
#define GTA4L_RP_SMMU_SMR(n) (0x0800u + 4u * (n))
#define GTA4L_RP_SMMU_S2CR(n) (0x0c00u + 4u * (n))
#define GTA4L_RP_SMMU_MAX_STREAMS 128u
#define GTA4L_RP_SMMU_CB_SCTLR 0x0000u
#define GTA4L_RP_SMMU_CB_TCR2 0x0010u
#define GTA4L_RP_SMMU_CB_TTBR0 0x0020u
#define GTA4L_RP_SMMU_CB_TCR 0x0030u
#define GTA4L_RP_SMMU_CB_MAIR0 0x0038u
#define GTA4L_RP_SMMU_CB_FSR 0x0058u
#define GTA4L_RP_SMMU_CB_FAR 0x0060u
#define GTA4L_RP_SMMU_CB_FSYNR0 0x0068u

extern vm_offset_t ml_io_map(vm_offset_t, vm_size_t);
extern vm_offset_t ml_io_map_unmappable(vm_offset_t, vm_size_t, unsigned int);
extern void IODelay(unsigned int microseconds);
extern void IOSleep(unsigned int milliseconds);
extern void thread_terminate(thread_t thread);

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
}

static void
rp_imem(void)
{
	uintptr_t imem;
	uintptr_t tcsr;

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
	tcsr = ml_io_map_unmappable(GTA4L_RP_TCSR_BOOT_MISC,
	    GTA4L_RP_TCSR_SIZE, 7);
	if (tcsr == 0) {
		kprintf("GTA4L-REBOOT tcsr map-fail\n");
	} else {
		kprintf("GTA4L-REBOOT tcsr=0x%08x\n", rp_read32(tcsr, 0));
	}
}

static void
rp_smmu(void)
{
	uintptr_t base;
	uint32_t scr0;
	uint32_t id0;
	uint32_t id1;
	uint32_t id2;
	uint32_t gfsr;
	uint32_t gfsynr0;
	uint32_t nsmrg;
	uint32_t pgshift;
	uint32_t numpage;
	uint32_t numcb;
	uint32_t gr1;
	uint32_t index;

	base = (uintptr_t)ml_io_map(GTA4L_RP_SMMU_BASE,
	    GTA4L_RP_SMMU_SIZE);
	if (base == 0) {
		kprintf("GTA4L-REBOOT smmu map-fail\n");
		return;
	}
	scr0 = rp_read32(base, GTA4L_RP_SMMU_SCR0);
	id0 = rp_read32(base, GTA4L_RP_SMMU_ID0);
	id1 = rp_read32(base, GTA4L_RP_SMMU_ID1);
	id2 = rp_read32(base, GTA4L_RP_SMMU_ID2);
	gfsr = rp_read32(base, GTA4L_RP_SMMU_GFSR);
	gfsynr0 = rp_read32(base, GTA4L_RP_SMMU_GFSYNR0);
	nsmrg = id0 & 0xffu;
	if (nsmrg > GTA4L_RP_SMMU_MAX_STREAMS) {
		nsmrg = GTA4L_RP_SMMU_MAX_STREAMS;
	}
	kprintf("GTA4L-REBOOT smmu scr0=%08x id0=%08x id1=%08x id2=%08x "
	    "gfsr=%08x gfsynr0=%08x nsmrg=%u\n", scr0, id0, id1, id2,
	    gfsr, gfsynr0, nsmrg);
	for (index = 0; index < nsmrg; index++) {
		uint32_t smr = rp_read32(base, GTA4L_RP_SMMU_SMR(index));
		uint32_t s2cr;
		uint32_t type;
		uint32_t cb;

		if ((smr & 0x80000000u) == 0u) {
			continue;
		}
		s2cr = rp_read32(base, GTA4L_RP_SMMU_S2CR(index));
		type = (s2cr >> 16) & 0x3u;
		cb = s2cr & 0xffu;
		kprintf("GTA4L-REBOOT smr[%u]=%08x s2cr=%08x type=%u cb=%u\n",
		    index, smr, s2cr, type, cb);
	}
	pgshift = ((id1 & 0x80000000u) != 0u) ? 16u : 12u;
	numpage = 1u << (((id1 >> 28) & 0x7u) + 1u);
	numcb = id1 & 0xffu;
	gr1 = 1u << pgshift;
	if (numcb > 1u) {
		uint32_t cbar = rp_read32(base, gr1 + 4u);
		uint32_t cba2r = rp_read32(base, gr1 + 0x800u + 4u);
		uint32_t cb_base = (numpage + 1u) << pgshift;
		uint32_t sctlr = rp_read32(base, cb_base +
		    GTA4L_RP_SMMU_CB_SCTLR);
		uint64_t ttbr0 = (uint64_t)rp_read32(base, cb_base +
		    GTA4L_RP_SMMU_CB_TTBR0) |
		    ((uint64_t)rp_read32(base, cb_base + 4u +
		    GTA4L_RP_SMMU_CB_TTBR0) << 32);

		kprintf("GTA4L-REBOOT cb1 cbar=%08x cba2r=%08x sctlr=%08x "
		    "ttbr0=%016llx tcr=%08x mair0=%08x fsr=%08x far=%08x "
		    "fsynr0=%08x\n", cbar, cba2r, sctlr,
		    (unsigned long long)ttbr0,
		    rp_read32(base, cb_base + GTA4L_RP_SMMU_CB_TCR),
		    rp_read32(base, cb_base + GTA4L_RP_SMMU_CB_MAIR0),
		    rp_read32(base, cb_base + GTA4L_RP_SMMU_CB_FSR),
		    rp_read32(base, cb_base + GTA4L_RP_SMMU_CB_FAR),
		    rp_read32(base, cb_base + GTA4L_RP_SMMU_CB_FSYNR0));
	}
}

static void
rp_thread(void *arg, wait_result_t wait_result)
{
	(void)arg;
	(void)wait_result;
	IOSleep(2000);
	kprintf("GTA4L-REBOOT start\n");
	rp_psci();
	kprintf("GTA4L-REBOOT psci-done\n");
	rp_pon();
	kprintf("GTA4L-REBOOT pon-done\n");
	rp_imem();
	kprintf("GTA4L-REBOOT imem-done\n");
	rp_smmu();
	kprintf("GTA4L-REBOOT done\n");
	thread_terminate(current_thread());
}

void
gta4l_reboot_probe_start(void)
{
	int enabled = 1;
	thread_t thread;

	if (gta4l_reboot_probe_ran) {
		return;
	}
	if (PE_parse_boot_argn(GTA4L_RP_ARG, &enabled, sizeof(enabled)) &&
	    enabled == 0) {
		return;
	}
	gta4l_reboot_probe_ran = 1;
	if (kernel_thread_start(rp_thread, 0, &thread) != KERN_SUCCESS) {
		kprintf("GTA4L-REBOOT thread=0\n");
		return;
	}
	thread_deallocate(thread);
}
