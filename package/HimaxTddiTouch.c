// SPDX-License-Identifier: BSD-2-Clause-Patent
//
// Himax HX83102E in-cell TDDI protocol. See HimaxTddiTouch.h and
// docs/himax-hx83102e-protocol.md. No GPL code is copied; the vendor driver
// 2.0.0.57 (LineageOS android_kernel_samsung_sm6115, lineage-23.0) and the
// pinned Arch port are behavioural references only.

#include "HimaxTddiTouch.h"

#include <string.h>

#define HIMAX_DESCRIPTOR_BYTES 0x400u
#define HIMAX_DESCRIPTOR_ENTRY 16u
#define HIMAX_DESCRIPTOR_MAGIC_BYTE 0x0Eu
#define HIMAX_DESCRIPTOR_MAGIC 0x87u
#define HIMAX_MAP_TP_CONFIG 0x00000A00u
#define HIMAX_MAP_FW_CID 0x10000000u
#define HIMAX_MAP_FW_VER 0x10000100u
#define HIMAX_MAP_CFG_VER 0x10000600u

static uint16_t
himax_be16(const uint8_t *data)
{
	return (uint16_t)(((uint16_t)data[0] << 8) | data[1]);
}

static uint32_t
himax_le32(const uint8_t *data)
{
	return (uint32_t)data[0] | ((uint32_t)data[1] << 8) |
	    ((uint32_t)data[2] << 16) | ((uint32_t)data[3] << 24);
}

static void
himax_store_le32(uint8_t *data, uint32_t value)
{
	data[0] = (uint8_t)value;
	data[1] = (uint8_t)(value >> 8);
	data[2] = (uint8_t)(value >> 16);
	data[3] = (uint8_t)(value >> 24);
}

void
himax_bus_init(struct himax_bus *bus, const struct himax_io *io)
{
	memset(bus, 0, sizeof(*bus));
	bus->io = *io;
	bus->burst = 0u;
}

int
himax_bus_write(struct himax_bus *bus, uint8_t reg, const uint8_t *data,
    uint32_t len)
{
	int result;

	if ((bus == NULL) || (bus->io.write_reg == NULL) ||
	    ((len != 0u) && (data == NULL)) || (len > HIMAX_MAX_WRITE)) {
		return HIMAX_ERR_PARAM;
	}
	result = bus->io.write_reg(bus->io.ctx, reg, data, len);
	bus->bus_writes++;
	if (result != 0) {
		bus->bus_errors++;
		return HIMAX_ERR_IO;
	}
	return HIMAX_OK;
}

int
himax_bus_read(struct himax_bus *bus, uint8_t reg, uint8_t *data,
    uint32_t len)
{
	uint8_t header[3];
	int result;

	if ((bus == NULL) || (bus->io.write_read == NULL) || (data == NULL) ||
	    (len == 0u) || (len > HIMAX_MAX_READ)) {
		return HIMAX_ERR_PARAM;
	}
	header[0] = HIMAX_SPI_READ;
	header[1] = reg;
	header[2] = 0u;
	result = bus->io.write_read(bus->io.ctx, header, sizeof(header),
	    data, len);
	bus->bus_reads++;
	if (result != 0) {
		bus->bus_errors++;
		return HIMAX_ERR_IO;
	}
	return HIMAX_OK;
}

/* The vendor burst enable writes CONTI then INCR4; it does not verify the
 * write on the SPI path. */
static int
himax_burst(struct himax_bus *bus, int auto_increment)
{
	uint8_t value;
	int result;

	value = HIMAX_CONTI_EN;
	result = himax_bus_write(bus, HIMAX_REG_CONTI, &value, 1);
	if (result != HIMAX_OK) {
		return result;
	}
	value = (uint8_t)(HIMAX_INCR4_EN |
	    (auto_increment ? HIMAX_INCR4_AUTO : 0u));
	result = himax_bus_write(bus, HIMAX_REG_INCR4, &value, 1);
	if (result != HIMAX_OK) {
		return result;
	}
	bus->burst = auto_increment ? 1u : 0u;
	return HIMAX_OK;
}

int
himax_reg_read(struct himax_bus *bus, uint32_t addr, uint8_t *data,
    uint32_t len)
{
	uint8_t address[4];
	uint8_t direction;
	int result;

	if ((bus == NULL) || (data == NULL) || (len == 0u) ||
	    (len > HIMAX_MAX_READ)) {
		return HIMAX_ERR_PARAM;
	}
	result = himax_burst(bus, len > 4u);
	if (result != HIMAX_OK) {
		return result;
	}
	himax_store_le32(address, addr);
	result = himax_bus_write(bus, HIMAX_REG_AHB_ADDR, address,
	    sizeof(address));
	if (result != HIMAX_OK) {
		return result;
	}
	direction = HIMAX_DIR_READ;
	result = himax_bus_write(bus, HIMAX_REG_AHB_DIR, &direction, 1);
	if (result != HIMAX_OK) {
		return result;
	}
	result = himax_bus_read(bus, HIMAX_REG_AHB_RDATA, data, len);
	if (result != HIMAX_OK) {
		return result;
	}
	if (len > 4u) {
		result = himax_burst(bus, 0);
	}
	return result;
}

int
himax_reg_write(struct himax_bus *bus, uint32_t addr, const uint8_t *data,
    uint32_t len)
{
	uint8_t value;
	int result;

	if ((bus == NULL) || (bus->io.write_addr == NULL) ||
	    ((len != 0u) && (data == NULL)) || (len > HIMAX_MAX_WRITE)) {
		return HIMAX_ERR_PARAM;
	}
	/* The vendor enables burst for a multi-byte write and leaves it on. */
	if (len > 4u) {
		value = HIMAX_CONTI_EN;
		result = himax_bus_write(bus, HIMAX_REG_CONTI, &value, 1);
		if (result != HIMAX_OK) {
			return result;
		}
		value = (uint8_t)(HIMAX_INCR4_EN | HIMAX_INCR4_AUTO);
		result = himax_bus_write(bus, HIMAX_REG_INCR4, &value, 1);
		if (result != HIMAX_OK) {
			return result;
		}
		bus->burst = 1u;
	} else {
		result = himax_burst(bus, 0);
		if (result != HIMAX_OK) {
			return result;
		}
	}
	result = bus->io.write_addr(bus->io.ctx, HIMAX_REG_AHB_ADDR, addr,
	    data, len);
	bus->bus_writes++;
	if (result != 0) {
		bus->bus_errors++;
		return HIMAX_ERR_IO;
	}
	return HIMAX_OK;
}

int
himax_reg_read32(struct himax_bus *bus, uint32_t addr, uint32_t *value)
{
	uint8_t data[4];
	int result;

	if (value == NULL) {
		return HIMAX_ERR_PARAM;
	}
	result = himax_reg_read(bus, addr, data, sizeof(data));
	if (result != HIMAX_OK) {
		return result;
	}
	*value = himax_le32(data);
	return HIMAX_OK;
}

int
himax_reg_write32(struct himax_bus *bus, uint32_t addr, uint32_t value)
{
	uint8_t data[4];

	himax_store_le32(data, value);
	return himax_reg_write(bus, addr, data, sizeof(data));
}

int
himax_interface_on(struct himax_bus *bus)
{
	uint8_t dummy[4];
	uint8_t conti;
	uint8_t incr4;
	uint32_t retry;
	int result;

	result = himax_bus_read(bus, HIMAX_REG_AHB_RDATA, dummy,
	    sizeof(dummy));
	if (result != HIMAX_OK) {
		return result;
	}
	for (retry = 0; retry < 10u; retry++) {
		result = himax_burst(bus, 1);
		if (result != HIMAX_OK) {
			return result;
		}
		result = himax_bus_read(bus, HIMAX_REG_CONTI, &conti, 1);
		if (result != HIMAX_OK) {
			return result;
		}
		result = himax_bus_read(bus, HIMAX_REG_INCR4, &incr4, 1);
		if (result != HIMAX_OK) {
			return result;
		}
		bus->conti_readback = conti;
		bus->incr4_readback = incr4;
		if ((conti == HIMAX_CONTI_EN) &&
		    (incr4 == (HIMAX_INCR4_EN | HIMAX_INCR4_AUTO))) {
			return HIMAX_OK;
		}
		bus->io.delay_us(bus->io.ctx, 1000u);
	}
	/* The vendor logs and continues when burst mode does not stick. */
	return HIMAX_OK;
}

int
himax_id_read(struct himax_bus *bus, uint8_t id[4])
{
	uint32_t retry;
	int result;

	if ((bus == NULL) || (id == NULL)) {
		return HIMAX_ERR_PARAM;
	}
	/* The vendor and the pinned Arch port read the ID up to five times
	 * right after safe mode; a first read can still be stale. The family
	 * prefix decides whether another read is worth it. */
	for (retry = 0; retry < 5u; retry++) {
		result = himax_reg_read(bus, HIMAX_ADDR_ICID, id, 4u);
		if (result != HIMAX_OK) {
			return result;
		}
		if ((id[3] == 0x83u) && (id[2] == 0x10u)) {
			break;
		}
	}
	return HIMAX_OK;
}

/* The Arch identify path reads one CONTI byte before it stops the firmware.
 * It only wakes the interface; the value is not used. */
static int
himax_conti_wake(struct himax_bus *bus)
{
	uint8_t dummy;

	return himax_bus_read(bus, HIMAX_REG_CONTI, &dummy, 1u);
}

int
himax_safe_mode(struct himax_bus *bus, const struct himax_safe_mode *cfg,
    int allow_pin_reset)
{
	uint32_t state;
	uint32_t retry;
	int result;

	if ((bus == NULL) || (cfg == NULL) || (cfg->tries == 0u)) {
		return HIMAX_ERR_PARAM;
	}
	bus->safe_mode_first = 0u;
	bus->safe_mode_last = 0u;
	bus->safe_mode_tries = 0u;
	result = himax_conti_wake(bus);
	if (result != HIMAX_OK) {
		return result;
	}
	result = himax_reg_write32(bus, HIMAX_ADDR_CTRL_FW,
	    HIMAX_DATA_FW_STOP);
	if (result != HIMAX_OK) {
		return result;
	}
	if (cfg->stop_delay_us != 0u) {
		bus->io.delay_us(bus->io.ctx, cfg->stop_delay_us);
	}
	result = himax_reg_read32(bus, HIMAX_ADDR_CS_STATE, &state);
	if (result != HIMAX_OK) {
		return result;
	}
	bus->safe_mode_first = state;
	if (((state & 0xFFu) == HIMAX_STATE_FW_RUNNING) &&
	    (cfg->running_delay_us != 0u)) {
		bus->io.delay_us(bus->io.ctx, cfg->running_delay_us);
	}
	for (retry = 0; retry < cfg->tries; retry++) {
		uint8_t password;

		password = HIMAX_PSW_LB_SAFE;
		result = himax_bus_write(bus, HIMAX_REG_PSW_LB, &password, 1);
		if (result != HIMAX_OK) {
			return result;
		}
		password = HIMAX_PSW_UB_SAFE;
		result = himax_bus_write(bus, HIMAX_REG_PSW_UB, &password, 1);
		if (result != HIMAX_OK) {
			return result;
		}
		result = himax_reg_read32(bus, HIMAX_ADDR_CS_STATE, &state);
		if (result != HIMAX_OK) {
			return result;
		}
		bus->safe_mode_last = state;
		bus->safe_mode_tries = retry + 1u;
		if ((state & 0xFFu) == HIMAX_STATE_SAFE_MODE) {
			result = himax_reg_write32(bus, HIMAX_ADDR_TCON_RST, 0);
			if (result != HIMAX_OK) {
				return result;
			}
			bus->io.delay_us(bus->io.ctx, 1000u);
			if (cfg->tcon_release != 0u) {
				result = himax_reg_write32(bus,
				    HIMAX_ADDR_TCON_RST, 1);
				if (result != HIMAX_OK) {
					return result;
				}
			}
			if (cfg->adc_reset != 0u) {
				result = himax_reg_write32(bus,
				    0x80020094u, 0);
				if (result != HIMAX_OK) {
					return result;
				}
				bus->io.delay_us(bus->io.ctx, 1000u);
				result = himax_reg_write32(bus,
				    0x80020094u, 1);
				if (result != HIMAX_OK) {
					return result;
				}
			}
			return HIMAX_OK;
		}
		if (cfg->retry_delay_us != 0u) {
			bus->io.delay_us(bus->io.ctx, cfg->retry_delay_us);
		}
		if ((allow_pin_reset != 0) && (bus->io.reset != NULL)) {
			bus->io.reset(bus->io.ctx);
		}
	}
	return HIMAX_ERR_TIMEOUT;
}

int
himax_system_reset(struct himax_bus *bus)
{
	uint32_t retry;
	int result;

	result = himax_interface_on(bus);
	if (result != HIMAX_OK) {
		return result;
	}
	result = himax_reg_write32(bus, HIMAX_ADDR_CTRL_FW, 0);
	if (result != HIMAX_OK) {
		return result;
	}
	for (retry = 0; retry < 6u; retry++) {
		uint8_t password;
		uint32_t value;

		password = HIMAX_PSW_LB_SAFE;
		result = himax_bus_write(bus, HIMAX_REG_PSW_LB, &password, 1);
		if (result != HIMAX_OK) {
			return result;
		}
		password = HIMAX_PSW_UB_SAFE;
		result = himax_bus_write(bus, HIMAX_REG_PSW_UB, &password, 1);
		if (result != HIMAX_OK) {
			return result;
		}
		password = 0u;
		result = himax_bus_write(bus, HIMAX_REG_PSW_LB, &password, 1);
		if (result != HIMAX_OK) {
			return result;
		}
		bus->io.delay_us(bus->io.ctx, 10000u);
		result = himax_reg_read32(bus, HIMAX_ADDR_RESET_EVENT, &value);
		if (result != HIMAX_OK) {
			return result;
		}
		if ((value & 0xFFFFu) == HIMAX_RESET_EVENT_DONE) {
			return HIMAX_OK;
		}
	}
	return HIMAX_ERR_TIMEOUT;
}

int
himax_reload_active(struct himax_bus *bus)
{
	uint32_t retry;
	uint32_t value = 0;

	for (retry = 0; retry < 5u; retry++) {
		int result;

		result = himax_reg_write32(bus, HIMAX_ADDR_ACTIVE_RELOAD,
		    HIMAX_DATA_ACTIVE_RELOAD);
		if (result != HIMAX_OK) {
			return result;
		}
		bus->io.delay_us(bus->io.ctx, 1000u);
		result = himax_reg_read32(bus, HIMAX_ADDR_ACTIVE_RELOAD,
		    &value);
		if (result != HIMAX_OK) {
			return result;
		}
		if ((value & 0xFFFFu) == HIMAX_ACTIVE_RELOAD_ACK) {
			return HIMAX_OK;
		}
	}
	return HIMAX_ERR_STATE;
}

int
himax_sense_on(struct himax_bus *bus)
{
	int result;

	result = himax_interface_on(bus);
	if (result != HIMAX_OK) {
		return result;
	}
	result = himax_reg_write32(bus, HIMAX_ADDR_CTRL_FW, 0);
	if (result != HIMAX_OK) {
		return result;
	}
	bus->io.delay_us(bus->io.ctx, 10000u);
	result = himax_system_reset(bus);
	if (result != HIMAX_OK) {
		return result;
	}
	return himax_reload_active(bus);
}

uint32_t
himax_crc32c(const uint8_t *data, uint32_t len)
{
	uint32_t crc = 0xFFFFFFFFu;
	uint32_t words = len / 4u;
	uint32_t index;
	uint32_t bit;

	for (index = 0; index < words; index++) {
		uint32_t word = himax_le32(data + (index * 4u));

		crc ^= word;
		for (bit = 0; bit < 32u; bit++) {
			crc = (crc >> 1) ^
			    ((crc & 1u) ? HIMAX_CRC_POLY : 0u);
		}
	}
	return crc;
}

int
himax_hw_crc(struct himax_bus *bus, uint32_t addr, uint32_t len,
    uint32_t *crc)
{
	uint32_t retry;
	int result;

	if ((crc == NULL) || ((len & 3u) != 0u) || (len == 0u)) {
		return HIMAX_ERR_PARAM;
	}
	result = himax_reg_write32(bus, HIMAX_ADDR_RELOAD_FROM, addr);
	if (result != HIMAX_OK) {
		return result;
	}
	result = himax_reg_write32(bus, HIMAX_ADDR_RELOAD_CMD,
	    HIMAX_RELOAD_CMD_CRC | ((len / 4u) & 0xFFFFu));
	if (result != HIMAX_OK) {
		return result;
	}
	for (retry = 0; retry < 100u; retry++) {
		uint32_t value;

		result = himax_reg_read32(bus, HIMAX_ADDR_RELOAD_STATUS,
		    &value);
		if (result != HIMAX_OK) {
			return result;
		}
		if ((value & 1u) == 0u) {
			return himax_reg_read32(bus, HIMAX_ADDR_RELOAD_CRC32,
			    crc);
		}
		bus->io.delay_us(bus->io.ctx, 1000u);
	}
	return HIMAX_ERR_TIMEOUT;
}

int
himax_blob_parse(const uint8_t *data, uint32_t size,
    struct himax_blob *blob)
{
	uint32_t index;
	uint32_t scan;
	uint32_t count;
	uint32_t cfg_base = 0xFFFFFFFFu;
	uint32_t cfg_end = 0u;
	int result;

	if ((data == NULL) || (blob == NULL) ||
	    (size < HIMAX_DESCRIPTOR_BYTES)) {
		return HIMAX_ERR_PARAM;
	}
	memset(blob, 0, sizeof(*blob));
	blob->data = data;
	blob->size = size;
	for (scan = 0; scan < 8u; scan++) {
		if (data[scan] != 0u) {
			return HIMAX_ERR_BLOB;
		}
	}
	if (data[HIMAX_DESCRIPTOR_MAGIC_BYTE] != HIMAX_DESCRIPTOR_MAGIC) {
		return HIMAX_ERR_BLOB;
	}
	result = HIMAX_OK;
	for (index = 0; index < HIMAX_DESCRIPTOR_BYTES;
	    index += HIMAX_DESCRIPTOR_ENTRY) {
		const uint8_t *entry = data + index;
		uint32_t sum = 0;
		uint32_t zero = 1u;
		uint32_t map;
		uint32_t offset;
		uint32_t field;

		for (field = 0; field < HIMAX_DESCRIPTOR_ENTRY; field++) {
			sum += entry[field];
			if (entry[field] != 0u) {
				zero = 0u;
			}
		}
		if (zero != 0u) {
			break;
		}
		if ((sum & 0xFFu) != 0u) {
			return HIMAX_ERR_BLOB;
		}
		map = himax_le32(entry);
		offset = himax_le32(entry + 4);
		switch (map) {
		case HIMAX_MAP_TP_CONFIG:
			blob->table_offset = offset;
			break;
		case HIMAX_MAP_FW_CID:
			blob->cid_offset = offset;
			break;
		case HIMAX_MAP_FW_VER:
			blob->fw_offset = offset;
			break;
		case HIMAX_MAP_CFG_VER:
			break;
		default:
			break;
		}
	}
	if ((blob->table_offset == 0u) || (blob->cid_offset == 0u) ||
	    (blob->fw_offset == 0u) ||
	    ((uint64_t)blob->table_offset + 16u > size)) {
		return HIMAX_ERR_BLOB;
	}
	count = data[blob->table_offset + 12u];
	if ((count == 0u) || (count > HIMAX_MAX_PARTS) ||
	    ((uint64_t)blob->table_offset + ((uint64_t)count * 16u) > size)) {
		return HIMAX_ERR_BLOB;
	}
	blob->parts = count;
	for (index = 0; index < count; index++) {
		const uint8_t *entry = data + blob->table_offset +
		    (index * HIMAX_DESCRIPTOR_ENTRY);

		blob->part[index].sram = himax_le32(entry);
		blob->part[index].len = himax_le32(entry + 4);
		blob->part[index].offset = himax_le32(entry + 8);
		if ((blob->part[index].len == 0u) ||
		    ((uint64_t)blob->part[index].offset +
		    blob->part[index].len > size)) {
			return HIMAX_ERR_BLOB;
		}
		if (index == 0u) {
			continue;
		}
		if (blob->part[index].sram < cfg_base) {
			cfg_base = blob->part[index].sram;
		}
		if (((uint64_t)blob->part[index].sram +
		    blob->part[index].len) > cfg_end) {
			cfg_end = (uint32_t)((uint64_t)blob->part[index].sram +
			    blob->part[index].len);
		}
	}
	if ((count < 2u) || (cfg_end <= cfg_base) ||
	    ((cfg_end - cfg_base) > HIMAX_CFG_MAX)) {
		return HIMAX_ERR_BLOB;
	}
	blob->cfg_base = cfg_base;
	blob->cfg_len = cfg_end - cfg_base;
	if (((uint64_t)blob->cid_offset + 30u > size) ||
	    ((uint64_t)blob->fw_offset + 2u > size)) {
		return HIMAX_ERR_BLOB;
	}
	blob->cid_version = himax_be16(data + blob->cid_offset);
	blob->panel_version = data[blob->cid_offset + 2u];
	blob->fw_version = himax_be16(data + blob->fw_offset);
	memcpy(blob->customer, data + blob->cid_offset + 6u, 12u);
	memcpy(blob->project, data + blob->cid_offset + 18u, 12u);
	blob->customer[11] = 0u;
	blob->project[11] = 0u;
	return result;
}

int
himax_blob_build_cfg(const struct himax_blob *blob, uint8_t *buffer,
    uint32_t size, uint32_t *crc)
{
	uint32_t index;

	if ((blob == NULL) || (buffer == NULL) || (crc == NULL) ||
	    (size < blob->cfg_len)) {
		return HIMAX_ERR_PARAM;
	}
	memset(buffer, 0, blob->cfg_len);
	for (index = 1; index < blob->parts; index++) {
		const struct himax_part *part = &blob->part[index];
		uint32_t offset = part->sram - blob->cfg_base;

		if ((offset > blob->cfg_len) ||
		    (part->len > blob->cfg_len - offset)) {
			return HIMAX_ERR_BLOB;
		}
		memcpy(buffer + offset, blob->data + part->offset, part->len);
	}
	*crc = himax_crc32c(buffer, blob->cfg_len);
	return HIMAX_OK;
}

int
himax_upload(struct himax_bus *bus, const struct himax_blob *blob,
    uint8_t *cfg_buffer, uint32_t cfg_size, int allow_pin_reset,
    struct himax_upload_result *result)
{
	static const struct himax_safe_mode e_timing = {
		1000u, 10000u, 6u, 5000u, 0u, 0u
	};
	struct himax_upload_result local;
	uint32_t crc;
	uint32_t retry;
	uint32_t value;
	int status;
	int rc;

	if ((bus == NULL) || (blob == NULL) || (result == NULL) ||
	    (blob->parts == 0u) || (blob->part[0].len == 0u)) {
		return HIMAX_ERR_PARAM;
	}
	memset(&local, 0, sizeof(local));
	local.main_crc = himax_crc32c(blob->data + blob->part[0].offset,
	    blob->part[0].len);
	if (local.main_crc != 0u) {
		*result = local;
		return HIMAX_ERR_CRC;
	}
	rc = himax_blob_build_cfg(blob, cfg_buffer, cfg_size,
	    &local.cfg_crc_sw);
	if (rc != HIMAX_OK) {
		*result = local;
		return rc;
	}
	rc = himax_reg_write32(bus, HIMAX_ADDR_SYSTEM_RESET,
	    HIMAX_DATA_SYSTEM_RESET);
	if (rc != HIMAX_OK) {
		*result = local;
		return rc;
	}
	rc = himax_safe_mode(bus, &e_timing, allow_pin_reset);
	if (rc != HIMAX_OK) {
		*result = local;
		return rc;
	}
	crc = 0xFFFFFFFFu;
	for (retry = 0; retry < 3u; retry++) {
		local.main_tries = retry + 1u;
		rc = himax_reg_write(bus, blob->part[0].sram,
		    blob->data + blob->part[0].offset, blob->part[0].len);
		if (rc != HIMAX_OK) {
			*result = local;
			return rc;
		}
		rc = himax_hw_crc(bus, blob->part[0].sram,
		    blob->part[0].len, &crc);
		if (rc != HIMAX_OK) {
			*result = local;
			return rc;
		}
		if (crc == 0u) {
			break;
		}
	}
	local.main_crc = crc;
	if (crc != 0u) {
		*result = local;
		return HIMAX_ERR_CRC;
	}
	for (retry = 0; retry < 3u; retry++) {
		local.cfg_tries = retry + 1u;
		rc = himax_reg_write(bus, blob->cfg_base, cfg_buffer,
		    blob->cfg_len);
		if (rc != HIMAX_OK) {
			*result = local;
			return rc;
		}
		rc = himax_hw_crc(bus, blob->cfg_base, blob->cfg_len, &crc);
		if (rc != HIMAX_OK) {
			*result = local;
			return rc;
		}
		if (crc == local.cfg_crc_sw) {
			break;
		}
	}
	local.cfg_crc_hw = crc;
	if (crc != local.cfg_crc_sw) {
		*result = local;
		return HIMAX_ERR_CRC;
	}
	/* The vendor enables the flash-reload word (0) before sense-on; the
	 * frame count and reload-done clear belong to the fixed-layout path
	 * and are not written here. */
	rc = himax_reg_write32(bus, HIMAX_ADDR_FLASH_RELOAD, 0);
	if (rc != HIMAX_OK) {
		*result = local;
		return rc;
	}
	rc = himax_sense_on(bus);
	if (rc != HIMAX_OK) {
		*result = local;
		return rc;
	}
	status = HIMAX_ERR_TIMEOUT;
	for (retry = 0; retry < 30u; retry++) {
		rc = himax_reg_read32(bus, HIMAX_ADDR_RELOAD_DONE, &value);
		if (rc != HIMAX_OK) {
			*result = local;
			return rc;
		}
		if (value == HIMAX_RELOAD_DONE) {
			status = HIMAX_OK;
			break;
		}
		bus->io.delay_us(bus->io.ctx, 10000u);
	}
	if (status != HIMAX_OK) {
		*result = local;
		return status;
	}
	/* The version registers live in DSRAM; stop the firmware again so the
	 * board can read them, as the vendor does before fp_read_FW_ver(). */
	rc = himax_safe_mode(bus, &e_timing, allow_pin_reset);
	*result = local;
	return rc;
}

int
himax_event_read(struct himax_bus *bus, uint8_t *raw, uint32_t len)
{
	return himax_bus_read(bus, HIMAX_REG_EVENT, raw, len);
}

int
himax_event_scan(const uint8_t *raw, uint32_t len, uint16_t x_max,
    uint16_t y_max, struct himax_event *event)
{
	uint32_t index;
	uint32_t sum = 0;
	uint32_t nonzero = 0;
	uint8_t count = 0;

	if ((raw == NULL) || (event == NULL) ||
	    (len < HIMAX_TOUCH_INFO_LEN)) {
		return HIMAX_ERR_PARAM;
	}
	memset(event, 0, sizeof(*event));
	for (index = 0; index < HIMAX_TOUCH_INFO_LEN; index++) {
		sum += raw[index];
		if (raw[index] != 0u) {
			nonzero = 1u;
		}
	}
	if (nonzero == 0u) {
		return HIMAX_OK;
	}
	if ((sum & 0xFFu) != 0u) {
		return HIMAX_ERR_CRC;
	}
	event->raw = (uint8_t)(raw[HIMAX_POINT_CNT_POS] >> 4);
	for (index = 0; index < HIMAX_MAX_FINGERS; index++) {
		uint16_t x = (uint16_t)(((uint16_t)raw[index * 4u] << 8) |
		    raw[index * 4u + 1u]);
		uint16_t y = (uint16_t)(((uint16_t)raw[index * 4u + 2u] << 8) |
		    raw[index * 4u + 3u]);

		if ((x >= x_max) || (y >= y_max)) {
			continue;
		}
		event->slot[count] = (uint8_t)index;
		event->x[count] = x;
		event->y[count] = y;
		event->area[count] = raw[HIMAX_COORD_LEN + index];
		count++;
	}
	event->count = count;
	return HIMAX_OK;
}

int
himax_event_decode(const uint8_t *raw, uint32_t len,
    struct himax_event *event)
{
	uint32_t index;
	uint32_t sum = 0;
	uint32_t nonzero = 0;
	uint8_t count;

	if ((raw == NULL) || (event == NULL) ||
	    (len < HIMAX_TOUCH_INFO_LEN)) {
		return HIMAX_ERR_PARAM;
	}
	memset(event, 0, sizeof(*event));
	for (index = 0; index < HIMAX_TOUCH_INFO_LEN; index++) {
		sum += raw[index];
		if (raw[index] != 0u) {
			nonzero = 1u;
		}
	}
	if (nonzero == 0u) {
		return HIMAX_OK;
	}
	if ((sum & 0xFFu) != 0u) {
		return HIMAX_ERR_CRC;
	}
	event->raw = (uint8_t)(raw[HIMAX_POINT_CNT_POS] >> 4);
	if (raw[HIMAX_POINT_CNT_POS] == 0xFFu) {
		count = 0u;
	} else {
		count = (uint8_t)(raw[HIMAX_POINT_CNT_POS] & 0x0Fu);
	}
	if (count > HIMAX_MAX_FINGERS) {
		count = HIMAX_MAX_FINGERS;
	}
	event->count = count;
	for (index = 0; index < count; index++) {
		uint16_t x = (uint16_t)(((uint16_t)raw[index * 4u] << 8) |
		    raw[index * 4u + 1u]);
		uint16_t y = (uint16_t)(((uint16_t)raw[index * 4u + 2u] << 8) |
		    raw[index * 4u + 3u]);

		event->x[index] = x;
		event->y[index] = y;
		event->area[index] = raw[HIMAX_COORD_LEN + index];
	}
	return HIMAX_OK;
}
