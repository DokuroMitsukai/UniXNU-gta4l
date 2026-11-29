// SPDX-License-Identifier: BSD-2-Clause-Patent
//
// gta4l Novatek NT36523 touch probe (first stage).
//
// Derived from register facts and the published behaviour of the vendor
// driver and the GPL-2.0-only Arch port (drivers/input/touchscreen/
// novatek-nt36523-spi.c); no GPL code is copied. The probe is opt-in with
// "gta4l-touch-nt=1" and is currently diagnostic only: it brings up the
// shared QUP SE0 SPI block, resets the controller, reads its chip ID and
// validates the embedded firmware image, then panics with one line so the
// result is visible without a serial console. It publishes no contacts.
//
// The bus, pin and clock setup mirrors the Himax glue because both
// controllers sit on the same SE0 block; the duplication is temporary until
// one board touch-bus helper serves both drivers.

#include <sys/types.h>
#include <pexpert/pexpert.h>
#include <kern/debug.h>
#include <machine/machine_routines.h>
#include <string.h>
#include <vm/vm_kern.h>

#include "GeniSpi.h"
#include "Gta4lNovatekPanels.h"

extern vm_offset_t ml_io_map(vm_offset_t phys_addr, vm_size_t size);
extern void IODelay(unsigned int microseconds);

#define NT_ARG "gta4l-touch-nt"
#define NT_PANEL_ARG "gta4l-touch-nt-panel"

#define NT_GCC_VOTE_PHYS 0x01479000u
#define NT_GCC_BRANCH_PHYS 0x0141F000u
#define NT_TLMM_WEST_PHYS 0x00500000u
#define NT_QUP_WRAP_PHYS 0x04AC0000u
#define NT_QUP_SE0_PHYS 0x04A80000u

#define NT_GCC_VOTE_OFF 0x00Cu
#define NT_GCC_GPLL0_OFF 0x000u
#define NT_GCC_HALT_M_AHB 0x004u
#define NT_GCC_HALT_S_AHB 0x008u
#define NT_GCC_HALT_CORE 0x00Cu
#define NT_GCC_HALT_CORE_2X 0x014u
#define NT_GCC_HALT_SE0 0x144u
#define NT_GCC_RCG_CMD 0x148u
#define NT_GCC_RCG_CFG 0x14Cu
#define NT_GCC_CBCR_CLK_OFF (1u << 31)
#define NT_GCC_CBCR_NOC_FSM_MASK (7u << 28)
#define NT_GCC_CBCR_FSM_ON (1u << 29)
#define NT_GCC_CBCR_HWCG (1u << 1)
#define NT_GCC_VOTE_M_AHB (1u << 6)
#define NT_GCC_VOTE_S_AHB (1u << 7)
#define NT_GCC_VOTE_CORE (1u << 8)
#define NT_GCC_VOTE_CORE_2X (1u << 9)
#define NT_GCC_VOTE_SE0 (1u << 10)

#define NT_TLMM_CTL(pin) (0x1000u * (pin))
#define NT_TLMM_CTL_MUX_QUP0 0x004u
#define NT_TLMM_CTL_PULL_UP 0x003u

#define NT_SPI_HZ 10000000u
#define NT_SCLK_HZ 19200000u
#define NT_SPI_MODE 3u
#define NT_IRQ_GPIO 80u

/* NT36523 register facts (vendor and Arch driver). */
#define NT_PAGE_REG 0xffu
#define NT_ENG_RST_ADDR 0x7fff80u
#define NT_CHIP_ID_ADDR 0x3f004u
#define NT_CHIP_ID_LEN 6u
#define NT_SWRST_N8_ADDR 0x3f0feu
#define NT_SPI_RD_FAST_ADDR 0x3f310u
#define NT_BOOT_RDY_ADDR 0x3f10du
#define NT_SECTOR 4096u
#define NT_HEADER_MIN 0x30u

static const uint8_t kChipId[NT_CHIP_ID_LEN] =
    { 0xff, 0xff, 0xff, 0x23, 0x65, 0x03 };
static const uint8_t kChipIdMask[NT_CHIP_ID_LEN] =
    { 0, 0, 0, 1, 1, 1 };

struct nt_state {
	uint32_t stage;
	int32_t error;
	uint32_t id[NT_CHIP_ID_LEN];
	uint32_t id_match;
	uint32_t blob_bytes;
	uint32_t blob_sectors;
	uint32_t blob_ok;
	uint32_t panel_index;
	uint32_t parts;
	uint32_t bytes;
	uint32_t crc_seen;
	uint32_t downloaded;
};

#define NT_PANEL_ENTRY(name, blob, size) { name, blob, size },
struct nt_panel {
	const char *token;
	const unsigned char *blob;
	const unsigned int size;
};
static const struct nt_panel nt_panels[] = { GTA4L_NOVATEK_PANELS(NT_PANEL_ENTRY) };
#undef NT_PANEL_ENTRY

static struct nt_state nt;
static vm_offset_t nt_gcc_vote;
static vm_offset_t nt_gcc_branch;
static vm_offset_t nt_tlmm;
static vm_offset_t nt_wrap;
static vm_offset_t nt_se0;
static struct geni_spi nt_spi;

static uint32_t
nt_read32(vm_offset_t base, uint32_t offset)
{
	return *(volatile uint32_t *)(base + offset);
}

static void
nt_write32(vm_offset_t base, uint32_t offset, uint32_t value)
{
	*(volatile uint32_t *)(base + offset) = value;
}

static uint32_t
nt_geni_read(void *ctx, uint32_t offset)
{
	(void)ctx;
	return nt_read32(nt_se0, offset);
}

static void
nt_geni_write(void *ctx, uint32_t offset, uint32_t value)
{
	(void)ctx;
	nt_write32(nt_se0, offset, value);
}

static uint32_t
nt_wrap_read(void *ctx, uint32_t offset)
{
	(void)ctx;
	return nt_read32(nt_wrap, offset);
}

static uint32_t
nt_branch_off(uint32_t value, uint32_t hwcg_aware)
{
	if ((hwcg_aware != 0u) && ((value & NT_GCC_CBCR_HWCG) != 0u)) {
		return 0u;
	}
	if ((value & NT_GCC_CBCR_CLK_OFF) == 0u) {
		return 0u;
	}
	if ((value & NT_GCC_CBCR_NOC_FSM_MASK) == NT_GCC_CBCR_FSM_ON) {
		return 0u;
	}
	return 1u;
}

static int
nt_vote_clocks(void)
{
	uint32_t expected;
	uint32_t halt;
	uint32_t retry;

	expected = nt_read32(nt_gcc_vote, NT_GCC_VOTE_OFF) |
	    NT_GCC_VOTE_M_AHB | NT_GCC_VOTE_S_AHB | NT_GCC_VOTE_CORE |
	    NT_GCC_VOTE_CORE_2X | NT_GCC_VOTE_SE0;
	nt_write32(nt_gcc_vote, NT_GCC_VOTE_OFF, expected);
	nt_write32(nt_gcc_vote, NT_GCC_GPLL0_OFF,
	    nt_read32(nt_gcc_vote, NT_GCC_GPLL0_OFF) | 1u);
	for (retry = 0u; retry < 100u; retry++) {
		halt = 0u;
		if (nt_branch_off(nt_read32(nt_gcc_branch,
		    NT_GCC_HALT_CORE_2X), 0u) != 0u) {
			halt |= 1u;
		}
		if (nt_branch_off(nt_read32(nt_gcc_branch,
		    NT_GCC_HALT_CORE), 0u) != 0u) {
			halt |= 2u;
		}
		if (nt_branch_off(nt_read32(nt_gcc_branch,
		    NT_GCC_HALT_M_AHB), 1u) != 0u) {
			halt |= 4u;
		}
		if (nt_branch_off(nt_read32(nt_gcc_branch,
		    NT_GCC_HALT_S_AHB), 1u) != 0u) {
			halt |= 8u;
		}
		if (nt_branch_off(nt_read32(nt_gcc_branch,
		    NT_GCC_HALT_SE0), 0u) != 0u) {
			halt |= 16u;
		}
		if (halt == 0u) {
			return 0;
		}
		IODelay(100u);
	}
	nt.error = -10 - (int32_t)halt;
	return -1;
}

static void
nt_pins_init(void)
{
	unsigned int pin;

	for (pin = 0u; pin < 4u; pin++) {
		nt_write32(nt_tlmm, NT_TLMM_CTL(pin),
		    NT_TLMM_CTL_MUX_QUP0 | NT_TLMM_CTL_PULL_UP);
	}
	/* Leave GPIO 31 (panel reset) and GPIO 80 (IRQ) untouched. */
}

static int
nt_spi_init(void)
{
	int result;

	nt_spi.se.ctx = NULL;
	nt_spi.se.rd = nt_geni_read;
	nt_spi.se.wr = nt_geni_write;
	nt_spi.se.delay_us = IODelay;
	nt_spi.wrapper.ctx = NULL;
	nt_spi.wrapper.rd = nt_wrap_read;
	nt_spi.wrapper.wr = NULL;
	nt_spi.wrapper.delay_us = NULL;
	nt_spi.poll_limit = 100000u;
	nt_spi.poll_only = 1;
	result = geni_spi_read_info(&nt_spi);
	if (result != 0) {
		return result;
	}
	result = geni_spi_init(&nt_spi);
	if (result != 0) {
		nt_spi.allow_fifo_disabled = 1;
		result = geni_spi_init(&nt_spi);
		if (result != 0) {
			return result;
		}
	}
	result = geni_spi_setup(&nt_spi, NT_SPI_MODE, 0);
	if (result != 0) {
		return result;
	}
	return geni_spi_set_clock(&nt_spi, NT_SPI_HZ, NT_SCLK_HZ, 0);
}

/* One NT transfer: function byte with address high/mid/low, then payload. */
static int
nt_addr_xfer(uint32_t addr, uint8_t *data, uint32_t len, int write)
{
	uint8_t frame[4u + 32u];
	uint8_t reply[4u + 32u];
	uint32_t i;

	if (len > 32u) {
		return -1;
	}
	frame[0] = (uint8_t)(((addr >> 15) & 0xffu) |
	    (write ? 0x80u : 0x00u));
	frame[1] = (uint8_t)((addr >> 7) & 0xffu);
	frame[2] = (uint8_t)((addr & 0x7fu) << 1);
	frame[3] = 0u;
	for (i = 0u; i < len; i++) {
		frame[4u + i] = write ? data[i] : 0u;
	}
	if (geni_spi_transfer(&nt_spi, frame, reply, 4u + len, 0) != 0) {
		return -1;
	}
	if (!write) {
		for (i = 0u; i < len; i++) {
			data[i] = reply[4u + i];
		}
	}
	return 0;
}

static int
nt_set_page(uint32_t addr)
{
	uint8_t page[4];

	page[0] = (uint8_t)(addr >> 16);
	page[1] = (uint8_t)(addr >> 24);
	page[2] = 0u;
	page[3] = 0u;
	return nt_addr_xfer(NT_PAGE_REG, page, 4u, 1);
}

static int
nt_read_addr(uint32_t addr, uint8_t *data, uint32_t len)
{
	if (nt_set_page(addr) != 0) {
		return -1;
	}
	return nt_addr_xfer(addr & 0xffffu, data, len, 0);
}

static int
nt_write_addr_u8(uint32_t addr, uint8_t value)
{
	if (nt_set_page(addr) != 0) {
		return -1;
	}
	return nt_addr_xfer(addr & 0xffffu, &value, 1u, 1);
}

static int
nt_eng_reset(void)
{
	return nt_write_addr_u8(NT_ENG_RST_ADDR, 0x5au);
}

static int
nt_identify(void)
{
	uint8_t id[NT_CHIP_ID_LEN];
	uint32_t i;
	uint32_t matched = 1u;
	int result;

	nt.error = -20;
	result = nt_write_addr_u8(NT_SWRST_N8_ADDR, 0x69u);
	if (result != 0) {
		return -1;
	}
	(void)nt_write_addr_u8(NT_SPI_RD_FAST_ADDR, 0x00u);
	nt.error = -21;
	result = nt_read_addr(NT_CHIP_ID_ADDR, id, NT_CHIP_ID_LEN);
	if (result != 0) {
		return -1;
	}
	for (i = 0u; i < NT_CHIP_ID_LEN; i++) {
		nt.id[i] = id[i];
		if ((kChipIdMask[i] != 0u) && (id[i] != kChipId[i])) {
			matched = 0u;
		}
	}
	nt.id_match = matched;
	nt.error = matched ? 0 : -22;
	return matched ? 0 : -1;
}

/* Firmware structure check; the download itself is not implemented yet. */
static int
nt_check_blob(const uint8_t *data, uint32_t size)
{
	uint32_t sectors;
	uint32_t end;
	uint32_t start;

	if ((size == 0u) || ((size % NT_SECTOR) != 0u)) {
		return -1;
	}
	sectors = size / NT_SECTOR;
	while (sectors > 0u) {
		const uint8_t *flag = data + sectors * NT_SECTOR - 3u;
		if (((flag[0] == 'N') && (flag[1] == 'V') && (flag[2] == 'T')) ||
		    ((flag[0] == 'M') && (flag[1] == 'O') && (flag[2] == 'D'))) {
			break;
		}
		sectors--;
	}
	if (sectors == 0u) {
		return -1;
	}
	start = sectors * NT_SECTOR - NT_SECTOR;
	if ((uint8_t)(data[start] + data[start + 1u]) != 0xffu) {
		return -1;
	}
	end = (uint32_t)data[0] | ((uint32_t)data[1] << 8) |
	    ((uint32_t)data[2] << 16) | ((uint32_t)data[3] << 24);
	if ((end < NT_HEADER_MIN) || (end > sectors * NT_SECTOR)) {
		return -1;
	}
	nt.blob_sectors = sectors;
	return 0;
}

static int nt_write_addr(uint32_t addr, const uint8_t *data, uint32_t len);

static uint32_t
nt_le32(const uint8_t *p)
{
	return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
	    ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static int
nt_write_sram(uint32_t sram, uint32_t bin, uint32_t size, const uint8_t *data)
{
	uint32_t offset = 0u;

	while (offset < size) {
		uint32_t chunk = size - offset;
		if (chunk > 16u) {
			chunk = 16u;
		}
		if (nt_set_page(sram + offset) != 0) {
			return -1;
		}
		if (nt_addr_xfer((sram + offset) & 0xffffu,
		    (uint8_t *)(data + bin + offset), chunk, 1) != 0) {
			return -1;
		}
		offset += chunk;
	}
	return 0;
}

static int
nt_crc_bank(uint32_t des, uint32_t len_reg, uint32_t sum_reg,
    uint32_t sram, uint32_t size, uint32_t crc)
{
	uint8_t buf[4];

	buf[0] = (uint8_t)sram;
	buf[1] = (uint8_t)(sram >> 8);
	buf[2] = (uint8_t)(sram >> 16);
	if (nt_write_addr(des, buf, 3u) != 0) {
		return -1;
	}
	buf[0] = (uint8_t)size;
	buf[1] = (uint8_t)(size >> 8);
	buf[2] = (uint8_t)(size >> 16);
	if (nt_write_addr(len_reg, buf, 3u) != 0) {
		return -1;
	}
	buf[0] = (uint8_t)crc;
	buf[1] = (uint8_t)(crc >> 8);
	buf[2] = (uint8_t)(crc >> 16);
	buf[3] = (uint8_t)(crc >> 24);
	return nt_write_addr(sum_reg, buf, 4u);
}

static int
nt_write_addr(uint32_t addr, const uint8_t *data, uint32_t len)
{
	if (nt_set_page(addr) != 0) {
		return -1;
	}
	return nt_addr_xfer(addr & 0xffffu, (uint8_t *)data, len, 1);
}

static int
nt_download(const struct nt_panel *panel)
{
	const uint8_t *data = panel->blob;
	uint32_t size = panel->size;
	uint32_t sectors;
	uint32_t end;
	uint32_t start;
	uint32_t ilm_bin, ilm_sram, ilm_len, ilm_crc;
	uint32_t dlm_bin, dlm_sram, dlm_len, dlm_crc;
	uint8_t flag;

	if (nt_check_blob(data, size) != 0) {
		return -1;
	}
	sectors = nt.blob_sectors;
	start = sectors * NT_SECTOR - NT_SECTOR;
	end = nt_le32(data);
	(void)end;
	ilm_bin = nt_le32(data);
	ilm_sram = nt_le32(data + 4);
	ilm_len = nt_le32(data + 8);
	ilm_crc = nt_le32(data + 0x18);
	dlm_bin = nt_le32(data + 12);
	dlm_sram = nt_le32(data + 16);
	dlm_len = nt_le32(data + 20);
	dlm_crc = nt_le32(data + 0x1c);
	if ((ilm_bin + ilm_len > size) || (dlm_bin + dlm_len > size) ||
	    (ilm_len == 0u) || (dlm_len == 0u) || (start < NT_SECTOR)) {
		return -1;
	}
	nt.parts = 2u;
	nt.bytes = ilm_len + dlm_len;
	if (nt_write_sram(ilm_sram, ilm_bin, ilm_len, data) != 0) {
		return -1;
	}
	if (nt_write_sram(dlm_sram, dlm_bin, dlm_len, data) != 0) {
		return -1;
	}
	nt.parts = 3u;
	if ((nt_crc_bank(0x3f128u, 0x3f118u, 0x3f100u, ilm_sram, ilm_len,
	    ilm_crc) != 0) ||
	    (nt_crc_bank(0x3f12cu, 0x3f130u, 0x3f104u, dlm_sram, dlm_len,
	    dlm_crc) != 0)) {
		return -1;
	}
	nt.parts = 4u;
	if (nt_write_addr_u8(0x3f30eu, 0x01u) != 0) {
		return 0;
	}
	nt.downloaded = 1u;
	(void)nt_read_addr(0x3f133u, &flag, 1u);
	nt.crc_seen = flag;
	return 0;
}

int
gta4l_novatek_probe_line(char *out, unsigned int size)
{
	char panel[24];
	uint32_t enabled = 0u;
	unsigned int used;

	if (PE_parse_boot_argn(NT_ARG, &enabled, sizeof(enabled)) == 0) {
		return 0;
	}
	if (enabled == 0u) {
		return 0;
	}
	nt.panel_index = 0u;
	if (PE_parse_boot_argn(NT_PANEL_ARG, panel, sizeof(panel))) {
		/* Panel selection lands with the download path. */
	}
	nt.stage = 1u;
	nt.error = 0;
	nt_gcc_vote = ml_io_map(NT_GCC_VOTE_PHYS, 0x1000u);
	nt_gcc_branch = ml_io_map(NT_GCC_BRANCH_PHYS, 0x1000u);
	nt_tlmm = ml_io_map(NT_TLMM_WEST_PHYS, 0x60000u);
	if (nt_vote_clocks() != 0) {
		goto report;
	}
	nt.stage = 2u;
	nt_wrap = ml_io_map(NT_QUP_WRAP_PHYS, 0x1000u);
	nt_se0 = ml_io_map(NT_QUP_SE0_PHYS, 0x4000u);
	if ((nt_wrap == 0u) || (nt_se0 == 0u)) {
		nt.error = -30;
		goto report;
	}
	nt_pins_init();
	nt.stage = 3u;
	if (nt_spi_init() != 0) {
		nt.error = -31;
		goto report;
	}
	nt.stage = 4u;
	if (nt_eng_reset() != 0) {
		nt.error = -32;
		goto report;
	}
	nt.stage = 5u;
	(void)nt_identify();
	if (nt.id_match != 0u) {
		uint32_t dl = 0u;
		char panel_name[24];
		const struct nt_panel *panel = &nt_panels[0];
		unsigned int count = (unsigned int)(sizeof(nt_panels) /
		    sizeof(nt_panels[0]));
		unsigned int index;

		if ((count == 0u) || (panel->blob == NULL)) {
			nt.error = -40;
			goto report;
		}
		if (PE_parse_boot_argn(NT_PANEL_ARG, panel_name,
		    sizeof(panel_name))) {
			for (index = 0u; index < count; index++) {
				if (strcmp(panel_name,
				    nt_panels[index].token) == 0) {
					panel = &nt_panels[index];
					break;
				}
			}
		}
		nt.stage = 6u;
		if (nt_check_blob(panel->blob, panel->size) != 0) {
			nt.error = -41;
			goto report;
		}
		if ((PE_parse_boot_argn("gta4l-touch-nt-dl", &dl,
		    sizeof(dl)) != 0) && (dl != 0u)) {
			nt.stage = 7u;
			if (nt_download(panel) != 0) {
				nt.error = -42;
			}
		}
	}

report:
	static const char hex[] = "0123456789abcdef";
	unsigned int i;

	if ((out == NULL) || (size < 40u)) {
		return 1;
	}
	memcpy(out, "gta4l nt: st=0/0 id=", 21);
	used = 21u;
	out[used++] = (char)('0' + (nt.stage % 10u));
	out[used++] = '/';
	out[used++] = (nt.error < 0) ? '-' : '+';
	{
		unsigned int magnitude = (nt.error < 0) ?
		    (unsigned int)(-nt.error) : (unsigned int)nt.error;
		out[used++] = (char)('0' + (magnitude % 10u));
	}
	for (i = 0u; i < NT_CHIP_ID_LEN; i++) {
		out[used++] = hex[(nt.id[i] >> 4) & 0xfu];
		out[used++] = hex[nt.id[i] & 0xfu];
	}
	memcpy(out + used, " match=", 7);
	used += 7u;
	out[used++] = (char)('0' + (nt.id_match & 1u));
	memcpy(out + used, " parts=", 7);
	used += 7u;
	out[used++] = (char)('0' + (nt.parts % 10u));
	memcpy(out + used, " crc=", 5);
	used += 5u;
	out[used++] = hex[(nt.crc_seen >> 4) & 0xfu];
	out[used++] = hex[nt.crc_seen & 0xfu];
	out[used] = 0;
	return 1;
}
