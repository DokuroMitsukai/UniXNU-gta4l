// SPDX-License-Identifier: BSD-2-Clause-Patent
//
// Host harness for the Himax HX83102E protocol. It models the SPI bus
// registers, the AHB register file, the SRAM windows, the hardware CRC and
// the touch report FIFO, then runs the real protocol code from package/.
// Scenarios cover framing, identification, blob parsing, the upload with
// good and bad CRCs, and event decoding. No device is touched.

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "../../package/HimaxTddiTouch.h"

#define CHECK(condition) do { \
	if (!(condition)) { \
		printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #condition); \
		return 1; \
	} \
} while (0)

#define MAIN_SRAM 0x20000000u
#define MAIN_SIZE 0x10000u
#define CFG_SRAM 0x10007000u
#define CFG_SIZE 0x8000u

struct chip {
	uint8_t main[MAIN_SIZE];
	uint8_t cfg[CFG_SIZE];
	uint8_t id[4];
	uint8_t state;
	uint8_t reset_event_hi;
	uint8_t reset_event_lo;
	uint8_t psw_lb;
	uint8_t psw_ub;
	uint8_t conti;
	uint8_t incr4;
	uint8_t ctrl_fw;
	uint32_t ahb_addr;
	uint32_t reload_from;
	uint32_t reload_len;
	uint32_t reload_crc;
	uint32_t reload_status;
	uint32_t reload_done;
	uint32_t active_ack;
	uint32_t writes;
	uint32_t main_writes;
	uint32_t cfg_writes;
	uint32_t event_len;
	uint32_t event_pos;
	uint8_t event[256];
	uint32_t bus_bytes;
	uint8_t bus_log[1024];
	int corrupt_cfg;
	int corrupt_main;
	int split_writes;
	int never_safe;
	uint32_t id_reads;
	uint32_t id_bad_reads;
};

static uint32_t delay_calls;
static uint32_t delay_max_us;
static uint32_t delay_total_us;

static void
log_byte(struct chip *chip, uint8_t value)
{
	if (chip->bus_bytes < sizeof(chip->bus_log)) {
		chip->bus_log[chip->bus_bytes] = value;
	}
	chip->bus_bytes++;
}

static int
fake_write_reg(void *ctx, uint8_t reg, const uint8_t *data, uint32_t len)
{
	struct chip *chip = ctx;
	uint32_t index;

	log_byte(chip, HIMAX_SPI_WRITE);
	log_byte(chip, reg);
	chip->writes++;
	if (chip->split_writes) {
		/* The header arrived in its own chip-select window; the payload
		 * that followed after a deassert is not part of this command. */
		return 0;
	}
	for (index = 0; index < len; index++) {
		log_byte(chip, data[index]);
	}
	switch (reg) {
	case HIMAX_REG_AHB_ADDR:
		if (len == 4u) {
			chip->ahb_addr = (uint32_t)data[0] |
			    ((uint32_t)data[1] << 8) |
			    ((uint32_t)data[2] << 16) |
			    ((uint32_t)data[3] << 24);
		}
		break;
	case HIMAX_REG_CONTI:
		chip->conti = data[0];
		break;
	case HIMAX_REG_INCR4:
		chip->incr4 = data[0];
		break;
	case HIMAX_REG_PSW_LB:
		chip->psw_lb = data[0];
		if (!chip->never_safe && (chip->psw_lb == HIMAX_PSW_LB_SAFE) &&
		    (chip->psw_ub == HIMAX_PSW_UB_SAFE)) {
			chip->state = HIMAX_STATE_SAFE_MODE;
		}
		if (chip->psw_lb == 0u) {
			chip->reset_event_hi = 0x02;
			chip->reset_event_lo = 0x00;
		}
		break;
	case HIMAX_REG_PSW_UB:
		chip->psw_ub = data[0];
		if (!chip->never_safe && (chip->psw_lb == HIMAX_PSW_LB_SAFE) &&
		    (chip->psw_ub == HIMAX_PSW_UB_SAFE)) {
			chip->state = HIMAX_STATE_SAFE_MODE;
		}
		break;
	default:
		break;
	}
	return 0;
}

static uint32_t
crc_of(const uint8_t *data, uint32_t len)
{
	return himax_crc32c(data, len);
}

static void
write_sram(struct chip *chip, uint32_t addr, const uint8_t *data,
    uint32_t len)
{
	if ((addr >= MAIN_SRAM) && (addr + len <= MAIN_SRAM + MAIN_SIZE)) {
		memcpy(chip->main + (addr - MAIN_SRAM), data, len);
		chip->main_writes++;
	} else if ((addr >= CFG_SRAM) &&
	    (addr + len <= CFG_SRAM + CFG_SIZE)) {
		memcpy(chip->cfg + (addr - CFG_SRAM), data, len);
		chip->cfg_writes++;
		if (chip->corrupt_cfg && (len > 0u)) {
			chip->cfg[(addr - CFG_SRAM) + (len / 2u)] ^= 0x01u;
		}
	}
}

static int
fake_write_addr(void *ctx, uint8_t reg, uint32_t addr, const uint8_t *data,
    uint32_t len)
{
	struct chip *chip = ctx;
	uint32_t value = 0;

	log_byte(chip, HIMAX_SPI_WRITE);
	log_byte(chip, reg);
	log_byte(chip, (uint8_t)addr);
	log_byte(chip, (uint8_t)(addr >> 8));
	log_byte(chip, (uint8_t)(addr >> 16));
	log_byte(chip, (uint8_t)(addr >> 24));
	chip->writes++;
	if (chip->split_writes) {
		return 0;
	}
	if ((addr == HIMAX_ADDR_SET_FRAME) ||
	    (addr == HIMAX_ADDR_FLASH_RELOAD) ||
	    (addr == HIMAX_ADDR_RELOAD_DONE)) {
		switch (addr) {
		case HIMAX_ADDR_RELOAD_DONE:
			if (value == 0u) {
				chip->reload_done = 0u;
			}
			break;
		default:
			break;
		}
		return 0;
	}
	if (((addr >= MAIN_SRAM) && (addr < MAIN_SRAM + MAIN_SIZE)) ||
	    ((addr >= CFG_SRAM) && (addr < CFG_SRAM + CFG_SIZE))) {
		uint32_t index;

		for (index = 0; index < len; index++) {
			log_byte(chip, data[index]);
		}
		write_sram(chip, addr, data, len);
		if (chip->corrupt_main && (addr >= MAIN_SRAM) &&
		    (addr < MAIN_SRAM + MAIN_SIZE)) {
			chip->main[(addr - MAIN_SRAM) + (len / 2u)] ^= 0x01u;
		}
		return 0;
	}
	if (len >= 4u) {
		value = (uint32_t)data[0] | ((uint32_t)data[1] << 8) |
		    ((uint32_t)data[2] << 16) | ((uint32_t)data[3] << 24);
	}
	switch (addr) {
	case HIMAX_ADDR_SYSTEM_RESET:
		chip->state = 0x00u;
		chip->ctrl_fw = 0u;
		chip->active_ack = 0u;
		chip->reload_done = 0u;
		break;
	case HIMAX_ADDR_CTRL_FW:
		chip->ctrl_fw = data[0];
		if (data[0] == HIMAX_DATA_FW_STOP) {
			chip->state = HIMAX_STATE_FW_RUNNING;
		}
		break;
	case HIMAX_ADDR_TCON_RST:
		break;
	case HIMAX_ADDR_ACTIVE_RELOAD:
		if (data[0] == HIMAX_DATA_ACTIVE_RELOAD) {
			chip->active_ack = HIMAX_ACTIVE_RELOAD_ACK;
			chip->reload_done = HIMAX_RELOAD_DONE;
		}
		break;
	case HIMAX_ADDR_RELOAD_FROM:
		chip->reload_from = value;
		break;
	case HIMAX_ADDR_RELOAD_CMD:
		chip->reload_len = (value & 0xFFFFu) * 4u;
		if ((chip->reload_from >= MAIN_SRAM) &&
		    (chip->reload_from + chip->reload_len <=
		    MAIN_SRAM + MAIN_SIZE)) {
			chip->reload_crc = crc_of(chip->main +
			    (chip->reload_from - MAIN_SRAM),
			    chip->reload_len);
		} else if ((chip->reload_from >= CFG_SRAM) &&
		    (chip->reload_from + chip->reload_len <=
		    CFG_SRAM + CFG_SIZE)) {
			chip->reload_crc = crc_of(chip->cfg +
			    (chip->reload_from - CFG_SRAM),
			    chip->reload_len);
		} else {
			chip->reload_crc = 0xDEADBEEFu;
		}
		chip->reload_status = 0u;
		break;
	case HIMAX_ADDR_FLASH_RELOAD:
		break;
	case HIMAX_ADDR_RELOAD_DONE:
		if (value == 0u) {
			chip->reload_done = 0u;
		}
		break;
	case HIMAX_ADDR_SET_FRAME:
		break;
	default:
		break;
	}
	return 0;
}

static uint32_t
read_reg32(struct chip *chip, uint32_t addr)
{
	switch (addr) {
	case HIMAX_ADDR_ICID:
		chip->id_reads++;
		if (chip->id_bad_reads != 0u) {
			chip->id_bad_reads--;
			return 0u;
		}
		return (uint32_t)chip->id[0] | ((uint32_t)chip->id[1] << 8) |
		    ((uint32_t)chip->id[2] << 16) |
		    ((uint32_t)chip->id[3] << 24);
	case HIMAX_ADDR_CS_STATE:
		return chip->state;
	case HIMAX_ADDR_RESET_EVENT:
		return (uint32_t)chip->reset_event_lo |
		    ((uint32_t)chip->reset_event_hi << 8);
	case HIMAX_ADDR_ACTIVE_RELOAD:
		return chip->active_ack;
	case HIMAX_ADDR_RELOAD_STATUS:
		return chip->reload_status;
	case HIMAX_ADDR_RELOAD_CRC32:
		return chip->reload_crc;
	case HIMAX_ADDR_RELOAD_DONE:
		return chip->reload_done;
	case CFG_SRAM + 0x00u:
		return (uint32_t)chip->cfg[0] | ((uint32_t)chip->cfg[1] << 8) |
		    ((uint32_t)chip->cfg[2] << 16) |
		    ((uint32_t)chip->cfg[3] << 24);
	case CFG_SRAM + 0x04u:
		return (uint32_t)chip->cfg[4] | ((uint32_t)chip->cfg[5] << 8) |
		    ((uint32_t)chip->cfg[6] << 16) |
		    ((uint32_t)chip->cfg[7] << 24);
	default:
		return 0u;
	}
}

static int
fake_write_read(void *ctx, const uint8_t *tx, uint32_t txlen, uint8_t *rx,
    uint32_t rxlen)
{
	struct chip *chip = ctx;
	uint32_t index;

	for (index = 0; index < txlen; index++) {
		log_byte(chip, tx[index]);
	}
	if ((txlen >= 2u) && (tx[0] == HIMAX_SPI_READ) &&
	    (tx[1] == HIMAX_REG_EVENT)) {
		for (index = 0; index < rxlen; index++) {
			uint32_t position = chip->event_pos + index;

			rx[index] = (position < chip->event_len) ?
			    chip->event[position] : 0u;
		}
		chip->event_pos += rxlen;
		return 0;
	}
	if ((txlen >= 2u) && (tx[0] == HIMAX_SPI_READ) &&
	    (tx[1] == HIMAX_REG_CONTI)) {
		rx[0] = chip->conti;
		return 0;
	}
	if ((txlen >= 2u) && (tx[0] == HIMAX_SPI_READ) &&
	    (tx[1] == HIMAX_REG_INCR4)) {
		rx[0] = chip->incr4;
		return 0;
	}
	if ((txlen >= 2u) && (tx[1] == HIMAX_REG_AHB_RDATA)) {
		uint32_t base = chip->ahb_addr;
		uint32_t value = read_reg32(chip, base);

		for (index = 0; index < rxlen; index++) {
			if ((base == CFG_SRAM + 0x08u) && (index < 12u)) {
				rx[index] = chip->cfg[8u + index];
			} else if ((base == CFG_SRAM + 0x14u) &&
			    (index < 12u)) {
				rx[index] = chip->cfg[0x14u + index];
			} else if (index < 4u) {
				rx[index] = (uint8_t)(value >> (8u * index));
			} else {
				rx[index] = 0u;
			}
		}
		return 0;
	}
	memset(rx, 0, rxlen);
	return 0;
}

static void
fake_delay(void *ctx, uint32_t us)
{
	(void)ctx;
	delay_calls++;
	if (us > delay_max_us) {
		delay_max_us = us;
	}
	delay_total_us += us;
}

static void
fake_reset(void *ctx)
{
	struct chip *chip = ctx;

	chip->state = 0x00u;
}

static const struct himax_io io = {
	NULL, fake_write_reg, fake_write_addr, fake_write_read, fake_delay,
	fake_reset
};

static uint8_t *
load_blob(const char *path, uint32_t *size)
{
	FILE *file;
	long length;
	uint8_t *data;

	file = fopen(path, "rb");
	if (file == NULL) {
		return NULL;
	}
	if ((fseek(file, 0, SEEK_END) != 0) ||
	    ((length = ftell(file)) <= 0) ||
	    (fseek(file, 0, SEEK_SET) != 0)) {
		fclose(file);
		return NULL;
	}
	data = malloc((size_t)length);
	if (data == NULL) {
		fclose(file);
		return NULL;
	}
	if (fread(data, 1, (size_t)length, file) != (size_t)length) {
		free(data);
		fclose(file);
		return NULL;
	}
	fclose(file);
	*size = (uint32_t)length;
	return data;
}

static void
chip_init(struct chip *chip)
{
	memset(chip, 0, sizeof(*chip));
	chip->id[0] = 0x00u;
	chip->id[1] = 0x2Eu;
	chip->id[2] = 0x10u;
	chip->id[3] = 0x83u;
	chip->state = HIMAX_STATE_FW_RUNNING;
}

static int
prepare(struct chip *chip, struct himax_bus *bus)
{
	chip_init(chip);
	memset(bus, 0, sizeof(*bus));
	bus->io = io;
	bus->io.ctx = chip;
	delay_calls = 0u;
	delay_max_us = 0u;
	delay_total_us = 0u;
	return 0;
}

static int
packet_build(uint8_t *packet, unsigned fingers, uint8_t raw)
{
	unsigned index;

	memset(packet, 0, HIMAX_TOUCH_INFO_LEN);
	for (index = 0; index < fingers; index++) {
		uint16_t x = (uint16_t)(100u + index);
		uint16_t y = (uint16_t)(200u + index);

		packet[index * 4u] = (uint8_t)(x >> 8);
		packet[index * 4u + 1u] = (uint8_t)x;
		packet[index * 4u + 2u] = (uint8_t)(y >> 8);
		packet[index * 4u + 3u] = (uint8_t)y;
		packet[HIMAX_COORD_LEN + index] = (uint8_t)(10u + index);
	}
	packet[HIMAX_POINT_CNT_POS] = (uint8_t)((raw << 4) | fingers);
	{
		unsigned sum = 0;

		for (index = 0; index < HIMAX_TOUCH_INFO_LEN - 1u; index++) {
			sum += packet[index];
		}
		packet[HIMAX_TOUCH_INFO_LEN - 1u] =
		    (uint8_t)(0x100u - (sum & 0xFFu));
	}
	return 0;
}

int
main(int argc, char **argv)
{
	struct chip chip;
	struct himax_bus bus;
	struct himax_blob blob;
	struct himax_upload_result upload;
	uint8_t cfg[HIMAX_CFG_MAX];
	uint32_t size = 0;
	uint8_t *data;
	uint8_t id[4];
	uint8_t packet[HIMAX_TOUCH_INFO_LEN];
	struct himax_event event;
	uint32_t value;
	int result;

	if (argc < 2) {
		fprintf(stderr, "usage: %s BLOB [SCENARIO]\n", argv[0]);
		return 2;
	}
	data = load_blob(argv[1], &size);
	if (data == NULL) {
		fprintf(stderr, "cannot read %s\n", argv[1]);
		return 2;
	}

	/* Framing and identification. */
	prepare(&chip, &bus);
	CHECK(himax_interface_on(&bus) == HIMAX_OK);
	CHECK(himax_id_read(&bus, id) == HIMAX_OK);
	CHECK((id[3] == 0x83u) && (id[2] == 0x10u) && (id[1] == 0x2Eu));
	CHECK(chip.bus_log[0] == HIMAX_SPI_READ);
	CHECK(chip.bus_log[1] == HIMAX_REG_AHB_RDATA);
	printf("PASS framing and ID\n");

	/* T1e: detection uses the vendor 16 x 10 ms timing, and a write that
	 * leaves as two chip-select windows loses its payload. The single-window
	 * form is what the board glue now sends for every write. */
	{
		static const struct himax_safe_mode detect = {
			20000u, 0u, 16u, 10000u, 1u, 1u
		};

		prepare(&chip, &bus);
		chip.split_writes = 1;
		CHECK(himax_safe_mode(&bus, &detect, 0) == HIMAX_ERR_TIMEOUT);
		CHECK(chip.state == HIMAX_STATE_FW_RUNNING);
		CHECK(bus.safe_mode_first == 0u);
		CHECK(bus.safe_mode_last == 0u);
		CHECK(bus.safe_mode_tries == 16u);
		printf("PASS split writes lose the payload\n");

		prepare(&chip, &bus);
		chip.never_safe = 1;
		CHECK(himax_safe_mode(&bus, &detect, 0) == HIMAX_ERR_TIMEOUT);
		CHECK(bus.safe_mode_tries == 16u);
		CHECK(delay_max_us == 20000u);
		CHECK(delay_total_us >= 20000u + 16u * 10000u);
		printf("PASS detect timing 16 x 10 ms\n");

		prepare(&chip, &bus);
		CHECK(himax_interface_on(&bus) == HIMAX_OK);
		CHECK(himax_safe_mode(&bus, &detect, 0) == HIMAX_OK);
		CHECK(bus.safe_mode_first == HIMAX_STATE_FW_RUNNING);
		CHECK(bus.safe_mode_last == HIMAX_STATE_SAFE_MODE);
		CHECK(bus.safe_mode_tries == 1u);
		CHECK(bus.conti_readback == HIMAX_CONTI_EN);
		CHECK(bus.incr4_readback ==
		    (HIMAX_INCR4_EN | HIMAX_INCR4_AUTO));
		printf("PASS single-window safe mode and readbacks\n");

		prepare(&chip, &bus);
		chip.id_bad_reads = 2u;
		CHECK(himax_id_read(&bus, id) == HIMAX_OK);
		CHECK(chip.id_reads == 3u);
		CHECK((id[3] == 0x83u) && (id[2] == 0x10u) &&
		    (id[1] == 0x2Eu));
		printf("PASS ID read retried\n");
	}

	/* Blob parse against the real image. */
	result = himax_blob_parse(data, size, &blob);
	CHECK(result == HIMAX_OK);
	CHECK(blob.table_offset == 0x10400u);
	CHECK(blob.cid_offset == 0x11402u);
	CHECK(blob.fw_offset == 0x11405u);
	CHECK(blob.parts == 6u);
	CHECK(blob.part[0].sram == MAIN_SRAM);
	CHECK(blob.part[0].len == MAIN_SIZE);
	CHECK(blob.part[0].offset == 0x400u);
	CHECK(blob.cfg_base == CFG_SRAM);
	CHECK(blob.cfg_len == 0x410u);
	CHECK(blob.fw_version == 0x8403u);
	CHECK(blob.cid_version == 0x3307u);
	CHECK(blob.panel_version == 0x34u);
	CHECK(strcmp((const char *)blob.customer, "DJ-JDI") == 0);
	CHECK(strcmp((const char *)blob.project, "N19") == 0);
	CHECK(himax_crc32c(data + blob.part[0].offset,
	    blob.part[0].len) == 0u);
	CHECK(himax_blob_build_cfg(&blob, cfg, sizeof(cfg), &value) ==
	    HIMAX_OK);
	CHECK(value == 0xEABE6523u);
	data[0x0Fu] ^= 0x01u;
	CHECK(himax_blob_parse(data, size, &blob) == HIMAX_ERR_BLOB);
	data[0x0Fu] ^= 0x01u;
	CHECK(himax_blob_parse(data, size, &blob) == HIMAX_OK);
	printf("PASS blob parse and CRC\n");

	/* Good upload, then the version readback. */
	prepare(&chip, &bus);
	CHECK(himax_id_read(&bus, id) == HIMAX_OK);
	result = himax_upload(&bus, &blob, cfg, sizeof(cfg), 0, &upload);
	if (result != HIMAX_OK) {
		printf("upload rc=%d main_crc=%08x cfg sw=%08x hw=%08x "
		    "tries=%u/%u writes=%u main=%u cfg=%u state=%02x\n",
		    result, upload.main_crc, upload.cfg_crc_sw,
		    upload.cfg_crc_hw, upload.main_tries, upload.cfg_tries,
		    chip.writes, chip.main_writes, chip.cfg_writes,
		    chip.state);
	}
	CHECK(result == HIMAX_OK);
	CHECK(upload.main_crc == 0u);
	CHECK(upload.cfg_crc_sw == 0xEABE6523u);
	CHECK(upload.cfg_crc_hw == 0xEABE6523u);
	CHECK(chip.main_writes == 1u);
	if (chip.cfg_writes != upload.cfg_tries) {
		printf("cfg_writes=%u cfg_tries=%u main_tries=%u writes=%u\n",
		    chip.cfg_writes, upload.cfg_tries, upload.main_tries,
		    chip.writes);
	}
	CHECK(chip.cfg_writes == upload.cfg_tries);
	{
		uint8_t info[4];

		CHECK(himax_reg_read(&bus, CFG_SRAM + 0x04u, info,
		    sizeof(info)) == HIMAX_OK);
		CHECK(info[0] == 0x34u); /* panel */
		CHECK((((uint16_t)info[1] << 8) | info[2]) == 0x8403u);
		CHECK(himax_reg_read(&bus, CFG_SRAM + 0x00u, info,
		    sizeof(info)) == HIMAX_OK);
		CHECK((((uint16_t)info[2] << 8) | info[3]) == 0x3307u);
	}
	printf("PASS upload and version readback\n");

	/* A corrupted main image is refused before any chip write. */
	data[blob.part[0].offset + 0x10u] ^= 0x01u;
	CHECK(himax_blob_parse(data, size, &blob) == HIMAX_OK);
	prepare(&chip, &bus);
	CHECK(himax_upload(&bus, &blob, cfg, sizeof(cfg), 0, &upload) ==
	    HIMAX_ERR_CRC);
	CHECK(chip.writes == 0u);
	data[blob.part[0].offset + 0x10u] ^= 0x01u;
	CHECK(himax_blob_parse(data, size, &blob) == HIMAX_OK);
	printf("PASS bad main CRC refused before writes\n");

	/* A chip that corrupts the config write is caught by the hardware CRC. */
	prepare(&chip, &bus);
	chip.corrupt_cfg = 1;
	CHECK(himax_upload(&bus, &blob, cfg, sizeof(cfg), 0, &upload) ==
	    HIMAX_ERR_CRC);
	CHECK(upload.cfg_crc_hw != upload.cfg_crc_sw);
	printf("PASS bad config CRC rejected\n");

	/* Event decoding. */
	packet_build(packet, 0u, 0u);
	CHECK(himax_event_decode(packet, sizeof(packet), &event) == HIMAX_OK);
	CHECK(event.count == 0u);
	packet_build(packet, 2u, 0x0Fu);
	CHECK(himax_event_decode(packet, sizeof(packet), &event) == HIMAX_OK);
	CHECK(event.count == 2u);
	CHECK((event.x[0] == 100u) && (event.y[0] == 200u) &&
	    (event.area[0] == 10u));
	CHECK((event.x[1] == 101u) && (event.y[1] == 201u) &&
	    (event.area[1] == 11u));
	CHECK(event.raw == 0x0Fu);
	packet[HIMAX_TOUCH_INFO_LEN - 1u] ^= 0x01u;
	CHECK(himax_event_decode(packet, sizeof(packet), &event) ==
	    HIMAX_ERR_CRC);
	printf("PASS event decode\n");

	/* The report FIFO path returns the queued bytes. */
	prepare(&chip, &bus);
	packet_build(chip.event, 1u, 0x00u);
	chip.event_len = HIMAX_TOUCH_INFO_LEN;
	chip.event_pos = 0u;
	CHECK(himax_event_read(&bus, packet, sizeof(packet)) == HIMAX_OK);
	CHECK(memcmp(packet, chip.event, sizeof(packet)) == 0);
	CHECK(himax_event_decode(packet, sizeof(packet), &event) == HIMAX_OK);
	CHECK(event.count == 1u);
	printf("PASS event FIFO\n");

	free(data);
	printf("PASS himax protocol\n");
	return 0;
}
