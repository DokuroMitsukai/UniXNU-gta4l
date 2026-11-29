// SPDX-License-Identifier: BSD-2-Clause-Patent
//
// Himax HX83102E in-cell TDDI protocol.
//
// This is the controller-family layer: SPI framing, AHB register access, chip
// identification, safe mode, the zero-flash upload, the hardware CRC and the
// touch report. It has no board addresses, clocks, pins or firmware image;
// the board glue supplies the transport and the blob. The behaviour follows
// docs/himax-hx83102e-protocol.md, which is a transcription of the vendor
// "hxchipset" driver 2.0.0.57 and the pinned Arch port. No GPL code is copied.
//
// Everything here is plain C with no kernel dependency so the host simulator
// can run the same code as the kernel.
#ifndef HIMAX_TDDI_TOUCH_H
#define HIMAX_TDDI_TOUCH_H

#include <stdint.h>
#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

/* SPI function selectors. */
#define HIMAX_SPI_WRITE 0xF2u
#define HIMAX_SPI_READ 0xF3u

/* Bus registers, addressed by the byte after the function selector. */
#define HIMAX_REG_AHB_ADDR 0x00u
#define HIMAX_REG_AHB_RDATA 0x08u
#define HIMAX_REG_AHB_DIR 0x0Cu
#define HIMAX_REG_INCR4 0x0Du
#define HIMAX_REG_AHB_BURST 0x11u
#define HIMAX_REG_CONTI 0x13u
#define HIMAX_REG_EVENT 0x30u
#define HIMAX_REG_PSW_LB 0x31u
#define HIMAX_REG_PSW_UB 0x32u

#define HIMAX_DIR_READ 0x00u
#define HIMAX_CONTI_EN 0x31u
#define HIMAX_INCR4_EN 0x10u
#define HIMAX_INCR4_AUTO 0x01u
#define HIMAX_PSW_LB_SAFE 0x27u
#define HIMAX_PSW_UB_SAFE 0x95u

/* AHB registers. */
#define HIMAX_ADDR_SYSTEM_RESET 0x90000018u
#define HIMAX_ADDR_ACTIVE_RELOAD 0x90000048u
#define HIMAX_ADDR_CTRL_FW 0x9000005Cu
#define HIMAX_ADDR_CS_STATE 0x900000A8u
#define HIMAX_ADDR_ICID 0x900000D0u
#define HIMAX_ADDR_RESET_EVENT 0x900000E4u
#define HIMAX_ADDR_TCON_RST 0x80020020u
#define HIMAX_ADDR_RELOAD_STATUS 0x80050000u
#define HIMAX_ADDR_RELOAD_CRC32 0x80050018u
#define HIMAX_ADDR_RELOAD_FROM 0x80050020u
#define HIMAX_ADDR_RELOAD_CMD 0x80050028u
#define HIMAX_ADDR_FLASH_RELOAD 0x10007F00u
#define HIMAX_ADDR_RELOAD_DONE 0x100072C0u
#define HIMAX_ADDR_SET_FRAME 0x10007294u

#define HIMAX_DATA_SYSTEM_RESET 0x55u
#define HIMAX_DATA_FW_STOP 0xA5u
#define HIMAX_DATA_ACTIVE_RELOAD 0xECu
#define HIMAX_ACTIVE_RELOAD_ACK 0x01ECu
#define HIMAX_DATA_DIS_FLASH_RELOAD 0x9AA9u
#define HIMAX_RELOAD_DONE 0x72C0u
#define HIMAX_RESET_EVENT_DONE 0x0200u
#define HIMAX_RELOAD_CMD_CRC 0x00990000u
#define HIMAX_STATE_FW_RUNNING 0x05u
#define HIMAX_STATE_SAFE_MODE 0x0Cu
#define HIMAX_STATE_FW_IN_SAFEMODE 0x87u

#define HIMAX_MAX_READ 256u
#define HIMAX_MAX_WRITE 0x10000u
#define HIMAX_CRC_POLY 0x82F63B78u

#define HIMAX_MAX_FINGERS 10u
#define HIMAX_COORD_LEN (HIMAX_MAX_FINGERS * 4u)
#define HIMAX_AREA_LEN (((HIMAX_MAX_FINGERS + 3u) / 4u) * 4u)
#define HIMAX_POINT_CNT_POS (HIMAX_COORD_LEN + HIMAX_AREA_LEN)
#define HIMAX_TOUCH_INFO_LEN (HIMAX_POINT_CNT_POS + 4u)

#define HIMAX_MAX_PARTS 12u
#define HIMAX_CFG_MAX 0x8000u

enum himax_status {
	HIMAX_OK = 0,
	HIMAX_ERR_PARAM = -1,
	HIMAX_ERR_IO = -2,
	HIMAX_ERR_ID = -3,
	HIMAX_ERR_BLOB = -4,
	HIMAX_ERR_CRC = -5,
	HIMAX_ERR_TIMEOUT = -6,
	HIMAX_ERR_STATE = -7
};

/* Transport supplied by the board glue. write_reg sends the function
 * selector and one bus register followed by the payload in one chip-select
 * window; write_addr does the same with a 32-bit AHB address between the
 * register and the payload; write_read performs the two-phase read. reset is
 * an optional GPIO pulse used only when the caller explicitly allows it; it
 * may be NULL. */
struct himax_io {
	void *ctx;
	int (*write_reg)(void *ctx, uint8_t reg, const uint8_t *data,
	    uint32_t len);
	int (*write_addr)(void *ctx, uint8_t reg, uint32_t addr,
	    const uint8_t *data, uint32_t len);
	int (*write_read)(void *ctx, const uint8_t *tx, uint32_t txlen,
	    uint8_t *rx, uint32_t rxlen);
	void (*delay_us)(void *ctx, uint32_t us);
	void (*reset)(void *ctx);
};

struct himax_bus {
	struct himax_io io;
	uint32_t bus_writes;
	uint32_t bus_reads;
	uint32_t bus_errors;
	uint8_t burst;
	/* Last CONTI/INCR4 readback from himax_interface_on(), even when burst
	 * mode did not stick. */
	uint8_t conti_readback;
	uint8_t incr4_readback;
	/* Safe-mode entry diagnostics: the central state after the firmware
	 * stop, the state from the final password attempt, and how many
	 * attempts ran. Zero when the matching read did not happen. */
	uint32_t safe_mode_first;
	uint32_t safe_mode_last;
	uint32_t safe_mode_tries;
};

/* Board timing for the safe-mode entry. The upload path uses 6 tries 5 ms
 * apart, 1 ms after the stop write and 10 ms while the firmware still runs;
 * detection uses the vendor 16 tries 10 ms apart with both TCON release and
 * ADC reset, 20 ms after the stop. */
struct himax_safe_mode {
	uint32_t stop_delay_us;
	uint32_t running_delay_us;
	uint32_t tries;
	uint32_t retry_delay_us;
	uint8_t tcon_release;
	uint8_t adc_reset;
};

struct himax_part {
	uint32_t sram;
	uint32_t len;
	uint32_t offset;
};

/* Parsed zero-flash image. The descriptor page selects the partition table
 * and the version offsets; the table itself names the main code and the
 * configuration pieces. cfg_len is the span from the lowest to the highest
 * configuration address. */
struct himax_blob {
	const uint8_t *data;
	uint32_t size;
	uint32_t table_offset;
	uint32_t cid_offset;
	uint32_t fw_offset;
	uint32_t parts;
	struct himax_part part[HIMAX_MAX_PARTS];
	uint32_t cfg_base;
	uint32_t cfg_len;
	uint32_t fw_version;
	uint32_t cid_version;
	uint32_t panel_version;
	uint8_t customer[12];
	uint8_t project[12];
};

struct himax_upload_result {
	uint32_t main_crc;
	uint32_t cfg_crc_sw;
	uint32_t cfg_crc_hw;
	uint32_t main_tries;
	uint32_t cfg_tries;
};

struct himax_event {
	uint8_t count;
	uint8_t raw;
	uint8_t slot[HIMAX_MAX_FINGERS];
	uint16_t x[HIMAX_MAX_FINGERS];
	uint16_t y[HIMAX_MAX_FINGERS];
	uint8_t area[HIMAX_MAX_FINGERS];
};

void himax_bus_init(struct himax_bus *bus, const struct himax_io *io);
int himax_bus_read(struct himax_bus *bus, uint8_t reg, uint8_t *data,
    uint32_t len);
int himax_bus_write(struct himax_bus *bus, uint8_t reg, const uint8_t *data,
    uint32_t len);
int himax_reg_read(struct himax_bus *bus, uint32_t addr, uint8_t *data,
    uint32_t len);
int himax_reg_write(struct himax_bus *bus, uint32_t addr, const uint8_t *data,
    uint32_t len);
int himax_reg_read32(struct himax_bus *bus, uint32_t addr, uint32_t *value);
int himax_reg_write32(struct himax_bus *bus, uint32_t addr, uint32_t value);
int himax_interface_on(struct himax_bus *bus);
int himax_id_read(struct himax_bus *bus, uint8_t id[4]);
int himax_safe_mode(struct himax_bus *bus, const struct himax_safe_mode *cfg,
    int allow_pin_reset);
int himax_system_reset(struct himax_bus *bus);
int himax_reload_active(struct himax_bus *bus);
int himax_sense_on(struct himax_bus *bus);
int himax_hw_crc(struct himax_bus *bus, uint32_t addr, uint32_t len,
    uint32_t *crc);
uint32_t himax_crc32c(const uint8_t *data, uint32_t len);
int himax_blob_parse(const uint8_t *data, uint32_t size,
    struct himax_blob *blob);
int himax_blob_build_cfg(const struct himax_blob *blob, uint8_t *buffer,
    uint32_t size, uint32_t *crc);
int himax_upload(struct himax_bus *bus, const struct himax_blob *blob,
    uint8_t *cfg_buffer, uint32_t cfg_size, int allow_pin_reset,
    struct himax_upload_result *result);
int himax_event_read(struct himax_bus *bus, uint8_t *raw, uint32_t len);
int himax_event_decode(const uint8_t *raw, uint32_t len,
    struct himax_event *event);
/* Scan all ten physical slots, keep only coordinates inside the panel, and
 * return a dense list with the original slot numbers. */
int himax_event_scan(const uint8_t *raw, uint32_t len, uint16_t x_max,
    uint16_t y_max, struct himax_event *event);

#ifdef __cplusplus
}
#endif

#endif /* HIMAX_TDDI_TOUCH_H */
