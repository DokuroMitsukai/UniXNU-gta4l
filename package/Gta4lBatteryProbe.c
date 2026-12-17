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

/* QUPv3 wrap0 SE2 clocks (gcc-sm6115): vote page 0x01479000 and halt page
 * 0x0141f000. Only the wrap0/SE2 vote bits and GPLL0 enable are set. */
#define BATT_GCC_QUP_VOTE_BASE 0x01479000u
#define BATT_GCC_QUP_HALT_BASE 0x0141f000u
#define BATT_GCC_QUP_PAGE_SIZE 0x1000u
#define BATT_GCC_QUP_VOTE_OFF 0x00cu
#define BATT_GCC_QUP_GPLL0_OFF 0x000u
#define BATT_GCC_QUP_HALT_M_AHB 0x004u
#define BATT_GCC_QUP_HALT_S_AHB 0x008u
#define BATT_GCC_QUP_HALT_CORE 0x00cu
#define BATT_GCC_QUP_HALT_CORE_2X 0x014u
#define BATT_GCC_QUP_HALT_SE2 0x3a4u
#define BATT_GCC_QUP_VOTE_M_AHB (1u << 6)
#define BATT_GCC_QUP_VOTE_S_AHB (1u << 7)
#define BATT_GCC_QUP_VOTE_CORE (1u << 8)
#define BATT_GCC_QUP_VOTE_CORE_2X (1u << 9)
#define BATT_GCC_QUP_VOTE_SE2 (1u << 12)
#define BATT_GCC_CBCR_NOC_FSM_MASK (7u << 28)
#define BATT_GCC_CBCR_FSM_ON (1u << 29)
#define BATT_GCC_CBCR_HWCG (1u << 1)

/* TLMM west GPIO 6 (SDA) and 7 (SCL): mux function qup2 (index 1 at bit 2,
 * drive 2 mA, bias-disable). */
#define BATT_TLMM_WEST_BASE 0x00500000u
#define BATT_TLMM_WEST_SIZE 0x00060000u
#define BATT_TLMM_CTL(pin) (0x1000u * (pin))
#define BATT_TLMM_IO(pin) ((0x1000u * (pin)) + 0x4u)
#define BATT_TLMM_MUX_QUP2 0x004u

/* QUPv3 wrap0 and SE2 (qupv3_se2_i2c at 0x04a88000). */
#define BATT_QUP_WRAP_BASE 0x04ac0000u
#define BATT_QUP_WRAP_SIZE 0x2000u
#define BATT_QUP_WRAP_HW_VER 0x4u
#define BATT_SE2_BASE 0x04a88000u
#define BATT_SE2_SIZE 0x4000u
#define BATT_SE_FORCE_DEFAULT 0x20u
#define BATT_SE_OUTPUT_CTRL 0x24u
#define BATT_SE_CGC_CTRL 0x28u
#define BATT_SE_STATUS 0x40u
#define BATT_SE_M_CLK_CFG 0x48u
#define BATT_SE_CLK_CTRL_RO 0x60u
#define BATT_SE_IF_DISABLE_RO 0x64u
#define BATT_SE_FW_REVISION_RO 0x68u
#define BATT_SE_CLK_SEL 0x7cu
#define BATT_SE_BYTE_GRAN 0x254u
#define BATT_SE_DMA_MODE_EN 0x258u
#define BATT_SE_TX_PACK0 0x260u
#define BATT_SE_TX_PACK1 0x264u
#define BATT_SE_I2C_TX_LEN 0x26cu
#define BATT_SE_I2C_RX_LEN 0x270u
#define BATT_SE_I2C_SCL 0x278u
#define BATT_SE_RX_PACK0 0x284u
#define BATT_SE_RX_PACK1 0x288u
#define BATT_SE_M_CMD0 0x600u
#define BATT_SE_M_CMD_CTRL 0x604u
#define BATT_SE_M_IRQ_STATUS 0x610u
#define BATT_SE_M_IRQ_EN 0x614u
#define BATT_SE_M_IRQ_CLEAR 0x618u
#define BATT_SE_S_IRQ_CLEAR 0x648u
#define BATT_SE_TX_FIFO0 0x700u
#define BATT_SE_RX_FIFO0 0x780u
#define BATT_SE_RX_FIFO_STATUS 0x804u
#define BATT_SE_TX_WATERMARK 0x80cu
#define BATT_SE_RX_WATERMARK 0x810u
#define BATT_SE_RX_RFR_WATERMARK 0x814u
#define BATT_SE_M_GP_LENGTH 0x910u
#define BATT_SE_GSI_EVENT_EN 0xe18u
#define BATT_SE_IRQ_EN 0xe1cu
#define BATT_SE_HW_PARAM0 0xe24u
#define BATT_SE_DMA_GENERAL_CFG 0xe30u

#define BATT_GENI_PROTO_I2C 3u
#define BATT_GENI_OPCODE_SHIFT 27
#define BATT_I2C_OP_WRITE 0x1u
#define BATT_I2C_OP_READ 0x2u
#define BATT_GENI_SLV_SHIFT 9
#define BATT_GENI_SLV_MASK (0x7fu << BATT_GENI_SLV_SHIFT)
#define BATT_GENI_I2C_STOP_STRETCH (1u << 2)
#define BATT_SE_M_IRQ_DONE (1u << 0)
#define BATT_SE_M_IRQ_ERRORS ((1u << 1) | (1u << 2) | (1u << 3) | \
	(1u << 9) | (1u << 10) | (1u << 12) | (1u << 13))
#define BATT_SE_M_IRQ_ADDR_NACK (1u << 10)
#define BATT_SE_M_IRQ_RX_WM (1u << 26)
#define BATT_SE_M_IRQ_RX_LAST (1u << 27)
#define BATT_SE_M_IRQ_TX_WM (1u << 30)
#define BATT_SE_M_IRQ_ENABLE ((1u << 0) | (1u << 1) | (1u << 2) | \
	(1u << 3) | (1u << 4) | (1u << 5) | (1u << 6) | (1u << 9) | \
	(1u << 10) | (1u << 12) | (1u << 13) | BATT_SE_M_IRQ_RX_WM | \
	BATT_SE_M_IRQ_RX_LAST | BATT_SE_M_IRQ_TX_WM)
#define BATT_SE_M_CMD_CANCEL (1u << 2)
#define BATT_SE_RX_WC_MASK 0x1ffffffu
/* 8-bit packing, four bytes per 32-bit FIFO word, MSB first (I2C). */
#define BATT_SE_PACK_CFG0 0x0007f8feu
#define BATT_SE_PACK_CFG1 0x000ffefeu
#define BATT_CW2017_ADDR 0x63u
#define BATT_CW2017_REGS 16u
#define BATT_I2C_POLL_US 200000u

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

static inline void
batt_gcc_write32(uintptr_t base, uint32_t offset, uint32_t value)
{
	*(volatile uint32_t *)(base + offset) = value;
}

static inline void
batt_tlmm_write32(uintptr_t base, uint32_t offset, uint32_t value)
{
	*(volatile uint32_t *)(base + offset) = value;
}

static inline void
batt_se_write32(uintptr_t base, uint32_t offset, uint32_t value)
{
	*(volatile uint32_t *)(base + offset) = value;
}

static uint32_t batt_i2c_last_status;
static uint32_t batt_i2c_last_gp;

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

static uint32_t
batt_qup_branch_off(uint32_t value, uint32_t hwcg_aware)
{
	if (hwcg_aware != 0u && (value & BATT_GCC_CBCR_HWCG) != 0u) {
		return 0u;
	}
	if ((value & BATT_GCC_CBCR_CLK_OFF) == 0u) {
		return 0u;
	}
	if ((value & BATT_GCC_CBCR_NOC_FSM_MASK) == BATT_GCC_CBCR_FSM_ON) {
		return 0u;
	}
	return 1u;
}

static int
batt_se_wait_idle(uintptr_t se)
{
	uint32_t i;

	for (i = 0; i < BATT_I2C_POLL_US; i++) {
		if ((batt_read32(se, BATT_SE_STATUS) & 1u) == 0u) {
			return 0;
		}
		IODelay(1);
	}
	return -10;
}

static void
batt_i2c_cancel(uintptr_t se)
{
	uint32_t i;

	batt_se_write32(se, BATT_SE_M_CMD_CTRL, BATT_SE_M_CMD_CANCEL);
	for (i = 0; i < 10000u; i++) {
		uint32_t st = batt_read32(se, BATT_SE_M_IRQ_STATUS);
		if (st != 0u) {
			batt_se_write32(se, BATT_SE_M_IRQ_CLEAR, st);
		}
		if ((batt_read32(se, BATT_SE_STATUS) & 1u) == 0u) {
			break;
		}
		IODelay(1);
	}
}

static int
batt_i2c_write(uintptr_t se, uint32_t cmd, const uint8_t *tx, uint32_t len)
{
	uint32_t i;
	uint32_t j;
	uint32_t t;

	if (batt_se_wait_idle(se) != 0) {
		return -20;
	}
	batt_se_write32(se, BATT_SE_M_IRQ_CLEAR, 0xffffffffu);
	batt_se_write32(se, BATT_SE_I2C_TX_LEN, len);
	batt_se_write32(se, BATT_SE_M_CMD0, cmd);
	for (i = 0; i < len; i += 4u) {
		uint32_t word = 0u;
		for (j = 0u; j < 4u && i + j < len; j++) {
			word |= (uint32_t)tx[i + j] << (8u * j);
		}
		batt_se_write32(se, BATT_SE_TX_FIFO0, word);
	}
	for (t = 0; t < BATT_I2C_POLL_US; t++) {
		uint32_t st = batt_read32(se, BATT_SE_M_IRQ_STATUS);

		batt_i2c_last_status = st;
		if (st == 0u) {
			IODelay(1);
			continue;
		}
		batt_se_write32(se, BATT_SE_M_IRQ_CLEAR, st);
		if ((st & BATT_SE_M_IRQ_ERRORS) != 0u) {
			batt_i2c_last_gp = batt_read32(se,
			    BATT_SE_M_GP_LENGTH);
			return ((st & BATT_SE_M_IRQ_ADDR_NACK) != 0u) ?
			    -21 : -22;
		}
		if ((st & BATT_SE_M_IRQ_DONE) != 0u) {
			return 0;
		}
		IODelay(1);
	}
	batt_i2c_cancel(se);
	return -23;
}

static void
batt_i2c_drain_rx(uintptr_t se, uint8_t *rx, uint32_t len, uint32_t *got)
{
	uint32_t st = batt_read32(se, BATT_SE_RX_FIFO_STATUS);
	uint32_t words = st & BATT_SE_RX_WC_MASK;

	while (words > 0u) {
		uint32_t word = batt_read32(se, BATT_SE_RX_FIFO0);
		uint32_t j;

		words--;
		for (j = 0u; j < 4u && *got < len; j++) {
			rx[(*got)++] = (uint8_t)(word >> (8u * j));
		}
	}
}

static int
batt_i2c_read(uintptr_t se, uint32_t cmd, uint8_t *rx, uint32_t len)
{
	uint32_t got = 0u;
	uint32_t t;

	if (batt_se_wait_idle(se) != 0) {
		return -30;
	}
	batt_se_write32(se, BATT_SE_M_IRQ_CLEAR, 0xffffffffu);
	batt_se_write32(se, BATT_SE_I2C_RX_LEN, len);
	batt_se_write32(se, BATT_SE_M_CMD0, cmd);
	for (t = 0; t < BATT_I2C_POLL_US; t++) {
		uint32_t st = batt_read32(se, BATT_SE_M_IRQ_STATUS);

		batt_i2c_last_status = st;
		if (st == 0u) {
			IODelay(1);
			continue;
		}
		if ((st & BATT_SE_M_IRQ_ERRORS) != 0u) {
			batt_i2c_last_gp = batt_read32(se,
			    BATT_SE_M_GP_LENGTH);
			batt_se_write32(se, BATT_SE_M_IRQ_CLEAR, st);
			return ((st & BATT_SE_M_IRQ_ADDR_NACK) != 0u) ?
			    -31 : -32;
		}
		batt_se_write32(se, BATT_SE_M_IRQ_CLEAR, st);
		if ((st & (BATT_SE_M_IRQ_RX_WM | BATT_SE_M_IRQ_RX_LAST |
		    BATT_SE_M_IRQ_DONE)) != 0u) {
			batt_i2c_drain_rx(se, rx, len, &got);
		}
		if (got >= len) {
			return 0;
		}
		if ((st & BATT_SE_M_IRQ_DONE) != 0u) {
			return -33;
		}
		IODelay(1);
	}
	batt_i2c_cancel(se);
	return -34;
}

static int
batt_cw2017_read_reg(uintptr_t se, uint8_t reg, uint8_t *value)
{
	uint32_t slv = (BATT_CW2017_ADDR << BATT_GENI_SLV_SHIFT) &
	    BATT_GENI_SLV_MASK;
	uint32_t wcmd = (BATT_I2C_OP_WRITE << BATT_GENI_OPCODE_SHIFT) |
	    slv | BATT_GENI_I2C_STOP_STRETCH;
	uint32_t rcmd = (BATT_I2C_OP_READ << BATT_GENI_OPCODE_SHIFT) | slv;
	int rc;

	rc = batt_i2c_write(se, wcmd, &reg, 1u);
	if (rc != 0) {
		return rc;
	}
	return batt_i2c_read(se, rcmd, value, 1u);
}

static void
batt_probe_se2(void)
{
	uintptr_t vote = ml_io_map(BATT_GCC_QUP_VOTE_BASE,
	    BATT_GCC_QUP_PAGE_SIZE);
	uintptr_t halt = ml_io_map(BATT_GCC_QUP_HALT_BASE,
	    BATT_GCC_QUP_PAGE_SIZE);
	uintptr_t wrap;
	uintptr_t se;
	uintptr_t tlmm;
	uint32_t vote_before;
	uint32_t vote_after;
	uint32_t halts = 0u;
	uint32_t fw;
	uint32_t proto;
	uint32_t ifd;
	uint32_t status;
	uint32_t mclk;
	uint32_t clksel;
	uint32_t scl;
	uint32_t clkro;
	uint32_t hwver;
	uint32_t hwparam;
	uint32_t depth;
	uint32_t major;
	uint32_t minor;
	uint32_t mask;
	uint32_t pin6;
	uint32_t io6;
	uint32_t pin7;
	uint32_t io7;
	int ready;
	int ok = 0;
	uint32_t retry;
	uint8_t regs[BATT_CW2017_REGS];
	int nread;
	uint32_t i;
	int rc = 0;

	if (vote == 0u || halt == 0u) {
		kprintf("GTA4L-BATT SE2 map unavailable\n");
		return;
	}
	vote_before = batt_read32(vote, BATT_GCC_QUP_VOTE_OFF);
	vote_after = vote_before | BATT_GCC_QUP_VOTE_M_AHB |
	    BATT_GCC_QUP_VOTE_S_AHB | BATT_GCC_QUP_VOTE_CORE |
	    BATT_GCC_QUP_VOTE_CORE_2X | BATT_GCC_QUP_VOTE_SE2;
	batt_gcc_write32(vote, BATT_GCC_QUP_VOTE_OFF, vote_after);
	batt_gcc_write32(vote, BATT_GCC_QUP_GPLL0_OFF,
	    batt_read32(vote, BATT_GCC_QUP_GPLL0_OFF) | 1u);
	for (retry = 0u; retry < 100u; retry++) {
		halts = 0u;
		if (batt_qup_branch_off(batt_read32(halt,
		    BATT_GCC_QUP_HALT_CORE_2X), 0u) != 0u) {
			halts |= 1u;
		}
		if (batt_qup_branch_off(batt_read32(halt,
		    BATT_GCC_QUP_HALT_CORE), 0u) != 0u) {
			halts |= 2u;
		}
		if (batt_qup_branch_off(batt_read32(halt,
		    BATT_GCC_QUP_HALT_M_AHB), 1u) != 0u) {
			halts |= 4u;
		}
		if (batt_qup_branch_off(batt_read32(halt,
		    BATT_GCC_QUP_HALT_S_AHB), 1u) != 0u) {
			halts |= 8u;
		}
		if (batt_qup_branch_off(batt_read32(halt,
		    BATT_GCC_QUP_HALT_SE2), 0u) != 0u) {
			halts |= 16u;
		}
		if (halts == 0u) {
			ok = 1;
			break;
		}
		IODelay(100);
	}
	kprintf("GTA4L-BATT SE2 clk vote=%08x->%08x gpll0=%08x "
	    "halt=%02x ok=%d\n", vote_before, vote_after,
	    batt_read32(vote, BATT_GCC_QUP_GPLL0_OFF), halts, ok);

	wrap = ml_io_map(BATT_QUP_WRAP_BASE, BATT_QUP_WRAP_SIZE);
	se = ml_io_map(BATT_SE2_BASE, BATT_SE2_SIZE);
	tlmm = ml_io_map(BATT_TLMM_WEST_BASE, BATT_TLMM_WEST_SIZE);
	if (wrap == 0u || se == 0u || tlmm == 0u) {
		kprintf("GTA4L-BATT SE2 map=%d/%d/%d\n", wrap != 0u,
		    se != 0u, tlmm != 0u);
		return;
	}
	fw = batt_read32(se, BATT_SE_FW_REVISION_RO);
	proto = (fw >> 8) & 0xffu;
	ifd = batt_read32(se, BATT_SE_IF_DISABLE_RO);
	status = batt_read32(se, BATT_SE_STATUS);
	mclk = batt_read32(se, BATT_SE_M_CLK_CFG);
	clksel = batt_read32(se, BATT_SE_CLK_SEL);
	scl = batt_read32(se, BATT_SE_I2C_SCL);
	clkro = batt_read32(se, BATT_SE_CLK_CTRL_RO);
	hwparam = batt_read32(se, BATT_SE_HW_PARAM0);
	hwver = batt_read32(wrap, BATT_QUP_WRAP_HW_VER);
	major = hwver >> 28;
	minor = (hwver >> 16) & 0xfffu;
	mask = ((major == 3u && minor >= 10u) || major > 3u) ?
	    0xff0000u : 0x3f0000u;
	depth = (hwparam & mask) >> 16;
	pin6 = batt_read32(tlmm, BATT_TLMM_CTL(6));
	io6 = batt_read32(tlmm, BATT_TLMM_IO(6));
	pin7 = batt_read32(tlmm, BATT_TLMM_CTL(7));
	io7 = batt_read32(tlmm, BATT_TLMM_IO(7));
	kprintf("GTA4L-BATT SE2 fw=%08x proto=%u ifd=%08x status=%08x "
	    "mclk=%08x clksel=%08x scl=%08x clkro=%08x hwparam=%08x "
	    "wrap=%08x depth=%u pins=%08x/%08x,%08x/%08x\n",
	    fw, proto, ifd, status, mclk, clksel, scl, clkro, hwparam,
	    hwver, depth, pin6, io6, pin7, io7);
	ready = (proto == BATT_GENI_PROTO_I2C) && ((ifd & 1u) == 0u) &&
	    (depth >= 1u) && ((mclk & 1u) != 0u) && (scl != 0u);
	kprintf("GTA4L-BATT CW2017 ready=%d proto=%u fifo_off=%u "
	    "mclk_en=%u scl_nonzero=%u\n", ready, proto, ifd & 1u,
	    mclk & 1u, scl != 0u);
	if (!ready) {
		return;
	}
	batt_tlmm_write32(tlmm, BATT_TLMM_CTL(6), BATT_TLMM_MUX_QUP2);
	batt_tlmm_write32(tlmm, BATT_TLMM_CTL(7), BATT_TLMM_MUX_QUP2);
	kprintf("GTA4L-BATT SE2 pins now=%08x,%08x\n",
	    batt_read32(tlmm, BATT_TLMM_CTL(6)),
	    batt_read32(tlmm, BATT_TLMM_CTL(7)));

	batt_se_write32(se, BATT_SE_IRQ_EN, 0u);
	batt_se_write32(se, BATT_SE_GSI_EVENT_EN, 0u);
	batt_se_write32(se, BATT_SE_FORCE_DEFAULT, 1u);
	batt_se_write32(se, BATT_SE_OUTPUT_CTRL, 0x7fu);
	batt_se_write32(se, BATT_SE_CGC_CTRL,
	    batt_read32(se, BATT_SE_CGC_CTRL) | 0x7fu);
	batt_se_write32(se, BATT_SE_DMA_GENERAL_CFG,
	    batt_read32(se, BATT_SE_DMA_GENERAL_CFG) | 0xfu);
	batt_se_write32(se, BATT_SE_DMA_MODE_EN,
	    batt_read32(se, BATT_SE_DMA_MODE_EN) & ~1u);
	batt_se_write32(se, BATT_SE_M_IRQ_CLEAR, 0xffffffffu);
	batt_se_write32(se, BATT_SE_S_IRQ_CLEAR, 0xffffffffu);
	batt_se_write32(se, BATT_SE_TX_WATERMARK, 0u);
	batt_se_write32(se, BATT_SE_RX_WATERMARK,
	    depth > 1u ? depth - 1u : 0u);
	batt_se_write32(se, BATT_SE_RX_RFR_WATERMARK, depth);
	batt_se_write32(se, BATT_SE_TX_PACK0, BATT_SE_PACK_CFG0);
	batt_se_write32(se, BATT_SE_TX_PACK1, BATT_SE_PACK_CFG1);
	batt_se_write32(se, BATT_SE_RX_PACK0, BATT_SE_PACK_CFG0);
	batt_se_write32(se, BATT_SE_RX_PACK1, BATT_SE_PACK_CFG1);
	batt_se_write32(se, BATT_SE_BYTE_GRAN, 0u);
	batt_se_write32(se, BATT_SE_M_IRQ_EN, BATT_SE_M_IRQ_ENABLE);

	nread = 0;
	for (i = 0; i < BATT_CW2017_REGS; i++) {
		uint8_t value = 0;

		rc = batt_cw2017_read_reg(se, (uint8_t)i, &value);
		if (rc != 0) {
			break;
		}
		regs[i] = value;
		nread++;
	}
	kprintf("GTA4L-BATT CW2017 n=%d rc=%d st=%08x gp=%08x\n",
	    nread, rc, batt_i2c_last_status, batt_i2c_last_gp);
	if (nread > 0) {
		kprintf("GTA4L-BATT CW2017 r00..07=%d %d %d %d %d %d %d %d\n",
		    regs[0], regs[1], regs[2], regs[3], regs[4], regs[5],
		    regs[6], regs[7]);
	}
	if (nread > 8) {
		kprintf("GTA4L-BATT CW2017 r08..0f=%d %d %d %d %d %d %d %d\n",
		    regs[8], regs[9], regs[10], regs[11], regs[12],
		    regs[13], regs[14], regs[15]);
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
	batt_probe_se2();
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
