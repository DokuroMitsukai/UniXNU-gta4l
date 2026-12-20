/* SPDX-License-Identifier: BSD-2-Clause-Patent */
/* Host unit tests for the portable gta4l WCN3990 control-plane core. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "Gta4lWifiCore.h"

/* Wire-size invariants checked at compile time. */
_Static_assert(sizeof(struct gta4l_wifi_smem_partition) == 24u,
    "SMEM partition state size");
_Static_assert(GTA4L_WIFI_GLINK_HEADER_SIZE == 8u, "GLINK header");
_Static_assert(GTA4L_WIFI_QRTR_HEADER_SIZE == 32u, "QRTR header");
_Static_assert(GTA4L_WIFI_QMI_HEADER_SIZE == 7u, "QMI header");
_Static_assert(GTA4L_WIFI_SMMU_L3_PAGES == 4u, "SMMU L3 pages");

#define CHECK(x) do { \
	if (!(x)) { \
		fprintf(stderr, "%s:%d: %s\n", __FILE__, __LINE__, #x); \
		exit(1); \
	} \
} while (0)

static unsigned checks;

static void
check_equals(const void *left, const void *right, size_t length, int line)
{
	if (memcmp(left, right, length) != 0) {
		fprintf(stderr, "line %d: byte comparison failed\n", line);
		exit(1);
	}
	checks++;
}

#define CHECK_BYTES(a, b, n) check_equals((a), (b), (n), __LINE__)
#define CHECK_EQ(a, b) do { \
	if ((a) != (b)) { \
		fprintf(stderr, "%s:%d: %s != %s\n", __FILE__, __LINE__, \
		    #a, #b); \
		exit(1); \
	} \
	checks++; \
} while (0)

static void
put16(uint8_t *p, uint16_t value)
{
	p[0] = (uint8_t)value;
	p[1] = (uint8_t)(value >> 8);
}

static void
put32(uint8_t *p, uint32_t value)
{
	p[0] = (uint8_t)value;
	p[1] = (uint8_t)(value >> 8);
	p[2] = (uint8_t)(value >> 16);
	p[3] = (uint8_t)(value >> 24);
}

static void
put64(uint8_t *p, uint64_t value)
{
	put32(p, (uint32_t)value);
	put32(p + 4, (uint32_t)(value >> 32));
}

static uint32_t
get32(const uint8_t *p)
{
	return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
	    ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static uint16_t
get16(const uint8_t *p)
{
	return (uint16_t)(p[0] | ((uint16_t)p[1] << 8));
}

/* ---- SMEM fixture ---------------------------------------------------- */
#define SMEM_BYTES (2u * 1024u * 1024u)
#define SMEM_GLOBAL_OFF 0x1000u
#define SMEM_MODEM_OFF 0x4000u
#define SMEM_PROTECTED_OFF 0x8000u
#define SMEM_GLOBAL_BYTES 0x1000u
#define SMEM_MODEM_BYTES 0x2000u

struct smem_buffer {
	uint8_t *data;
	uint32_t bytes;
	uint32_t reads;
	uint32_t fail_offset;
	uint32_t fail_length;
	int fail_all;
	const uint32_t *allowed_start;
	const uint32_t *allowed_end;
};

static int
smem_read_callback(void *context, uint32_t offset, void *destination,
    uint32_t bytes)
{
	struct smem_buffer *buffer = context;

	buffer->reads++;
	if (buffer->fail_all) {
		return 1;
	}
	if (buffer->fail_length != 0u && offset == buffer->fail_offset &&
	    bytes == buffer->fail_length) {
		return 1;
	}
	if (offset > buffer->bytes || bytes > buffer->bytes - offset) {
		return 1;
	}
	memcpy(destination, buffer->data + offset, bytes);
	return 0;
}

static void
smem_partition(uint8_t *smem, uint32_t offset, uint32_t bytes, uint16_t host0,
    uint16_t host1, uint32_t uncached, uint32_t cached,
    uint32_t cacheline)
{
	put32(smem + offset + 0, 0x54525024u);
	put16(smem + offset + 4, host0);
	put16(smem + offset + 6, host1);
	put32(smem + offset + 8, bytes);
	put32(smem + offset + 12, uncached);
	put32(smem + offset + 16, cached);
	put32(smem + offset + 20, cacheline);
}

static void
smem_toc_entry(uint8_t *entry, uint32_t offset, uint32_t bytes,
    uint16_t host0, uint16_t host1, uint32_t cacheline)
{
	memset(entry, 0, 48u);
	put32(entry + 0, offset);
	put32(entry + 4, bytes);
	put16(entry + 12, host0);
	put16(entry + 14, host1);
	put32(entry + 16, cacheline);
}

static void
smem_item_header(uint8_t *p, uint16_t item, uint32_t bytes, uint16_t pad,
    uint16_t gap)
{
	put16(p + 0, 0xa5a5u);
	put16(p + 2, item);
	put32(p + 4, bytes);
	put16(p + 8, pad);
	put16(p + 10, gap);
	put32(p + 12, 0u);
}

static void
build_smem(uint8_t *smem)
{
	uint32_t toc = SMEM_BYTES - GTA4L_WIFI_SMEM_TOC_SIZE;
	uint32_t modem = SMEM_MODEM_OFF;
	uint32_t uncached_off = 32u;
	uint32_t item_off = modem + uncached_off + 16u;
	uint32_t cached_off = SMEM_MODEM_BYTES - 64u;
	uint8_t *smp;
	uint8_t *entry;

	memset(smem, 0, SMEM_BYTES);

	/* Corrupt protected partition payload and header: it must not be read. */
	memset(smem + SMEM_PROTECTED_OFF, 0xee, 0x400u);

	smem_partition(smem, SMEM_GLOBAL_OFF, SMEM_GLOBAL_BYTES,
	    GTA4L_WIFI_SMEM_HOST_GLOBAL, GTA4L_WIFI_SMEM_HOST_GLOBAL,
	    32u, SMEM_GLOBAL_BYTES, 32u);
	smem_partition(smem, SMEM_MODEM_OFF, SMEM_MODEM_BYTES,
	    GTA4L_WIFI_SMEM_HOST_MODEM, GTA4L_WIFI_SMEM_HOST_APPS,
	    32u + 16u + 256u, SMEM_MODEM_BYTES - 64u - 128u, 64u);

	/* Ascending item 435: SMP2P inbound state, 256-byte item, 4 pad. */
	smem_item_header(smem + modem + uncached_off, 435u, 256u, 4u, 0u);
	smp = smem + item_off;
	put32(smp + 0, 0x504d5324u);
	smp[4] = 2u;          /* version */
	smp[5] = 3u;          /* features byte 0 */
	smp[6] = 0x12u;
	smp[7] = 0x34u;
	put16(smp + 8, GTA4L_WIFI_SMEM_HOST_MODEM);
	put16(smp + 10, GTA4L_WIFI_SMEM_HOST_APPS);
	put16(smp + 12, 3u);
	put16(smp + 14, 2u);
	put32(smp + 16, 0x0000a5a5u);
	memcpy(smp + 20, "other", 6u);
	put32(smp + 36, 0x10u);
	memcpy(smp + 40, "slave-kernel", 13u);
	put32(smp + 56, 0x86u);

	/* Cached item 478 at the end of the modem partition. */
	smem_item_header(smem + modem + cached_off, 478u, 128u, 8u, 0u);
	memset(smem + modem + cached_off - 128u, 0x3c, 128u);

	/* $TOC with an ignored protected partition first. */
	put32(smem + toc + 0, 0x434f5424u);
	put32(smem + toc + 4, 1u);
	put32(smem + toc + 8, 3u);
	entry = smem + toc + 32u;
	smem_toc_entry(entry + 0, SMEM_PROTECTED_OFF, 0x400u, 3u, 4u, 64u);
	smem_toc_entry(entry + 48, SMEM_GLOBAL_OFF, SMEM_GLOBAL_BYTES,
	    GTA4L_WIFI_SMEM_HOST_GLOBAL, GTA4L_WIFI_SMEM_HOST_GLOBAL, 32u);
	smem_toc_entry(entry + 96, SMEM_MODEM_OFF, SMEM_MODEM_BYTES,
	    GTA4L_WIFI_SMEM_HOST_MODEM, GTA4L_WIFI_SMEM_HOST_APPS, 64u);
}

static void
test_smem(void)
{
	static uint8_t smem[SMEM_BYTES];
	static uint8_t copy[SMEM_BYTES];
	struct smem_buffer buffer;
	struct gta4l_wifi_smem_reader reader;
	struct gta4l_wifi_smem_layout layout;
	struct gta4l_wifi_smem_item item;
	struct gta4l_wifi_smp2p_state state;
	uint32_t reads;

	build_smem(smem);
	memset(&buffer, 0, sizeof(buffer));
	buffer.data = smem;
	buffer.bytes = SMEM_BYTES;
	reader.context = &buffer;
	reader.bytes = SMEM_BYTES;
	reader.read = smem_read_callback;
	CHECK_EQ(gta4l_wifi_smem_parse_layout(&reader, &layout), GTA4L_WIFI_OK);
	CHECK_EQ(layout.count, 3u);
	CHECK(layout.has_global && layout.has_modem);
	CHECK_EQ(layout.global.offset, SMEM_GLOBAL_OFF);
	CHECK_EQ(layout.global.uncached, 32u);
	CHECK_EQ(layout.modem.offset, SMEM_MODEM_OFF);
	CHECK_EQ(layout.modem.cacheline, 64u);
	CHECK_EQ(layout.modem.host0, GTA4L_WIFI_SMEM_HOST_MODEM);
	CHECK_EQ(layout.modem.host1, GTA4L_WIFI_SMEM_HOST_APPS);

	CHECK_EQ(gta4l_wifi_smem_find_item(&reader, &layout,
	    GTA4L_WIFI_SMEM_HOST_MODEM, GTA4L_WIFI_SMEM_HOST_APPS, 435u,
	    &item), GTA4L_WIFI_OK);
	CHECK_EQ(item.offset, SMEM_MODEM_OFF + 32u + 16u);
	CHECK_EQ(item.bytes, 252u);
	CHECK_EQ(gta4l_wifi_smp2p_parse_inbound(&reader, &item, &state),
	    GTA4L_WIFI_OK);
	CHECK_EQ(state.version, 2u);
	CHECK_EQ(state.features, 0x00341203u);
	CHECK_EQ(state.flags, 0x0000a5a5u);
	CHECK_EQ(state.valid, 2u);
	CHECK_EQ(state.has_slave, 1u);
	CHECK_EQ(state.state, 0x86u);

	/* The host order is symmetric for the APPS<->MODEM pair. */
	CHECK_EQ(gta4l_wifi_smem_find_item(&reader, &layout,
	    GTA4L_WIFI_SMEM_HOST_APPS, GTA4L_WIFI_SMEM_HOST_MODEM, 478u,
	    &item), GTA4L_WIFI_OK);
	CHECK_EQ(item.offset, SMEM_MODEM_OFF + (SMEM_MODEM_BYTES - 64u) - 128u);
	CHECK_EQ(item.bytes, 120u);

	/* No reads are performed for a protected host pair. */
	reads = buffer.reads;
	CHECK_EQ(gta4l_wifi_smem_find_item(&reader, &layout, 3u, 4u, 435u,
	    &item), GTA4L_WIFI_UNSUPPORTED);
	CHECK_EQ(buffer.reads, reads);
	CHECK_EQ(gta4l_wifi_smem_find_item(&reader, &layout,
	    GTA4L_WIFI_SMEM_HOST_GLOBAL, GTA4L_WIFI_SMEM_HOST_MODEM, 435u,
	    &item), GTA4L_WIFI_UNSUPPORTED);
	CHECK_EQ(buffer.reads, reads);

	/* Missing item in a valid partition is ABSENT. */
	CHECK_EQ(gta4l_wifi_smem_find_item(&reader, &layout,
	    GTA4L_WIFI_SMEM_HOST_GLOBAL, GTA4L_WIFI_SMEM_HOST_GLOBAL, 1u,
	    &item), GTA4L_WIFI_ABSENT);

	/* IO error propagation. */
	buffer.fail_all = 1;
	CHECK_EQ(gta4l_wifi_smem_parse_layout(&reader, &layout),
	    GTA4L_WIFI_IO);
	buffer.fail_all = 0;

	/* Invalid TOC and malformed entries. */
	memcpy(copy, smem, SMEM_BYTES);
	{
		struct smem_buffer bad;
		struct gta4l_wifi_smem_reader bad_reader;
		uint32_t toc = SMEM_BYTES - GTA4L_WIFI_SMEM_TOC_SIZE;

		memset(&bad, 0, sizeof(bad));
		bad.data = copy;
		bad.bytes = SMEM_BYTES;
		bad_reader.context = &bad;
		bad_reader.bytes = SMEM_BYTES;
		bad_reader.read = smem_read_callback;
		put32(copy + toc, 0xdeadbeefu);
		CHECK_EQ(gta4l_wifi_smem_parse_layout(&bad_reader, &layout),
		    GTA4L_WIFI_UNSUPPORTED);
		put32(copy + toc, 0x434f5424u);
		put32(copy + toc + 8, 1000u);
		CHECK_EQ(gta4l_wifi_smem_parse_layout(&bad_reader, &layout),
		    GTA4L_WIFI_FORMAT);
		put32(copy + toc + 8, 3u);
		/* bad cacheline in modem entry */
		put32(copy + toc + 32u + 96u + 16u, 48u);
		CHECK_EQ(gta4l_wifi_smem_parse_layout(&bad_reader, &layout),
		    GTA4L_WIFI_FORMAT);
		put32(copy + toc + 32u + 96u + 16u, 64u);
		/* truncated reader span */
		bad_reader.bytes = 100u;
		CHECK_EQ(gta4l_wifi_smem_parse_layout(&bad_reader, &layout),
		    GTA4L_WIFI_BOUNDS);
	}
	/* SMP2P parser rejects short items and a corrupt host header. */
	CHECK_EQ(gta4l_wifi_smp2p_parse_inbound(&reader, &item, &state),
	    GTA4L_WIFI_FORMAT);
	{
		struct gta4l_wifi_smem_item smp_item = {
			SMEM_MODEM_OFF + 32u + 16u, 252u
		};
		uint32_t saved = get32(copy + SMEM_MODEM_OFF + 32u + 16u + 8u);

		/* Restore a valid header from the original fixture then swap hosts. */
		memcpy(copy, smem, SMEM_BYTES);
		buffer.data = copy;
		put16(copy + SMEM_MODEM_OFF + 32u + 16u + 8u, 0u);
		buffer.reads = 0;
		CHECK_EQ(gta4l_wifi_smp2p_parse_inbound(&reader, &smp_item,
		    &state), GTA4L_WIFI_FORMAT);
		put16(copy + SMEM_MODEM_OFF + 32u + 16u + 8u,
		    GTA4L_WIFI_SMEM_HOST_MODEM);
		buffer.data = smem;
		(void)saved;
		CHECK_EQ(gta4l_wifi_smp2p_parse_inbound(&reader, &smp_item,
		    &state), GTA4L_WIFI_OK);
	}
}

/* ---- RPM / GLINK / QRTR / QMI / WLFW tests --------------------------- */
static void
test_rpm(void)
{
	struct gta4l_wifi_rpm_value values[8];
	uint8_t packet[256];
	static const uint8_t expected_prefix[] = {
		0x72, 0x65, 0x71, 0x00, 0x38, 0x00, 0x00, 0x00,
		0x07, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
		0x6c, 0x64, 0x6f, 0x61, 0x08, 0x00, 0x00, 0x00,
		0x24, 0x00, 0x00, 0x00
	};
	size_t length;
	size_t i;

	values[0].key = GTA4L_WIFI_RPM_KEY_SWEN;
	values[0].value = 1u;
	values[1].key = GTA4L_WIFI_RPM_KEY_UV;
	values[1].value = 640000u;
	values[2].key = GTA4L_WIFI_RPM_KEY_MA;
	values[2].value = 100u;
	length = gta4l_wifi_rpm_build(packet, sizeof(packet), 7u,
	    GTA4L_WIFI_RPM_STATE_ACTIVE, GTA4L_WIFI_RPM_RES_LDOA,
	    GTA4L_WIFI_RPM_LDO_L8, values, 3u);
	CHECK_EQ(length, 8u + 20u + 3u * 12u);
	CHECK_BYTES(packet, expected_prefix, sizeof(expected_prefix));
	CHECK_EQ(get32(packet + 28), GTA4L_WIFI_RPM_KEY_SWEN);
	CHECK_EQ(get32(packet + 32), 4u);
	CHECK_EQ(get32(packet + 36), 1u);
	CHECK_EQ(get32(packet + 40), GTA4L_WIFI_RPM_KEY_UV);
	CHECK_EQ(get32(packet + 48), 640000u);
	CHECK_EQ(get32(packet + 52), GTA4L_WIFI_RPM_KEY_MA);
	CHECK_EQ(get32(packet + 60), 100u);
	CHECK_EQ(gta4l_wifi_rpm_build(packet, length - 1u, 7u, 0u,
	    GTA4L_WIFI_RPM_RES_LDOA, GTA4L_WIFI_RPM_LDO_L8, values, 3u),
	    0u);
	CHECK_EQ(gta4l_wifi_rpm_build(packet, sizeof(packet), 7u, 0u,
	    GTA4L_WIFI_RPM_RES_LDOA, GTA4L_WIFI_RPM_LDO_L8, values, 0u),
	    0u);
	CHECK_EQ(gta4l_wifi_rpm_build(packet, sizeof(packet), 7u, 0u,
	    GTA4L_WIFI_RPM_RES_LDOA, GTA4L_WIFI_RPM_LDO_L8, NULL, 1u),
	    0u);
	/* Eight values fit; the max count is enforced before any write. */
	for (i = 0; i < 8u; i++) {
		values[i].key = (uint32_t)i;
		values[i].value = (uint32_t)i;
	}
	CHECK_EQ(gta4l_wifi_rpm_build(packet, sizeof(packet), 1u, 0u,
	    GTA4L_WIFI_RPM_RES_LDOA, 8u, values, 8u), 28u + 96u);
}

static void
test_glink_qrtr(void)
{
	struct gta4l_wifi_glink_header header = { 0, 1, 0x12345678u };
	struct gta4l_wifi_glink_header parsed;
	const uint8_t *payload = NULL;
	size_t payload_length = 0;
	uint8_t out[128];
	uint8_t expected[8] = { 0, 0, 1, 0, 0x78, 0x56, 0x34, 0x12 };
	size_t length;
	struct gta4l_wifi_qrtr_header qh = {
		.type = GTA4L_WIFI_QRTR_TYPE_NEW_SERVER,
		.src_node = 1u,
		.src_port = GTA4L_WIFI_QRTR_PORT_CTRL,
		.confirm_rx = 0u,
		.size = GTA4L_WIFI_QRTR_CTRL_SIZE,
		.dst_node = GTA4L_WIFI_QRTR_NODE_BCAST,
		.dst_port = GTA4L_WIFI_QRTR_PORT_CTRL
	};
	struct gta4l_wifi_qrtr_header qparsed;
	uint8_t ctrl[GTA4L_WIFI_QRTR_CTRL_SIZE];
	uint32_t service = 0;
	uint32_t version = 0;
	uint32_t instance = 0;
	uint32_t node = 0;
	uint32_t port = 0;
	int up = 0;

	CHECK_EQ(gta4l_wifi_glink_build(out, 7u, &header), 0u);
	CHECK_EQ(gta4l_wifi_glink_build(out, sizeof(out), &header), 8u);
	CHECK_BYTES(out, expected, sizeof(expected));
	CHECK_EQ(gta4l_wifi_glink_parse(out, 8u, &parsed, &payload,
	    &payload_length), GTA4L_WIFI_OK);
	CHECK_EQ(parsed.cmd, 0u);
	CHECK_EQ(parsed.param1, 1u);
	CHECK_EQ(parsed.param2, 0x12345678u);
	CHECK_EQ(payload_length, 0u);
	CHECK_EQ(gta4l_wifi_glink_parse(out, 7u, &parsed, &payload,
	    &payload_length), GTA4L_WIFI_FORMAT);

	put32(ctrl + 0, GTA4L_WIFI_QRTR_TYPE_NEW_SERVER);
	put32(ctrl + 4, GTA4L_WIFI_WLFW_SERVICE);
	put32(ctrl + 8, 0x1201u); /* version 1, instance 0x12 */
	put32(ctrl + 12, 0u);
	put32(ctrl + 16, 0x40u);
	length = gta4l_wifi_qrtr_build(out, sizeof(out), &qh, ctrl,
	    sizeof(ctrl));
	CHECK_EQ(length, 32u + 20u);
	CHECK_EQ(get32(out + 0), 1u);
	CHECK_EQ(get32(out + 4), GTA4L_WIFI_QRTR_TYPE_NEW_SERVER);
	CHECK_EQ(get32(out + 8), 1u);
	CHECK_EQ(get32(out + 12), GTA4L_WIFI_QRTR_PORT_CTRL);
	CHECK_EQ(get32(out + 16), 0u);
	CHECK_EQ(get32(out + 20), 20u);
	CHECK_EQ(get32(out + 24), GTA4L_WIFI_QRTR_NODE_BCAST);
	CHECK_EQ(get32(out + 28), GTA4L_WIFI_QRTR_PORT_CTRL);
	CHECK_EQ(gta4l_wifi_qrtr_parse(out, length, &qparsed, &payload,
	    &payload_length), GTA4L_WIFI_OK);
	CHECK_EQ(qparsed.type, GTA4L_WIFI_QRTR_TYPE_NEW_SERVER);
	CHECK_EQ(qparsed.dst_node, GTA4L_WIFI_QRTR_NODE_BCAST);
	CHECK_EQ(payload_length, 20u);
	CHECK_BYTES(payload, ctrl, sizeof(ctrl));
	CHECK_EQ(gta4l_wifi_qrtr_parse_server(out, length, &service, &version,
	    &instance, &node, &port, &up), GTA4L_WIFI_OK);
	CHECK_EQ(service, GTA4L_WIFI_WLFW_SERVICE);
	CHECK_EQ(version, 1u);
	CHECK_EQ(instance, 0x12u);
	CHECK_EQ(node, 0u);
	CHECK_EQ(port, 0x40u);
	CHECK_EQ(up, 1);

	/* DEL_SERVER maps to up=0. */
	qh.type = GTA4L_WIFI_QRTR_TYPE_DEL_SERVER;
	put32(ctrl + 0, GTA4L_WIFI_QRTR_TYPE_DEL_SERVER);
	CHECK_EQ(gta4l_wifi_qrtr_build(out, sizeof(out), &qh, ctrl,
	    sizeof(ctrl)), 52u);
	CHECK_EQ(gta4l_wifi_qrtr_parse_server(out, 52u, &service, &version,
	    &instance, &node, &port, &up), GTA4L_WIFI_OK);
	CHECK_EQ(up, 0);
	CHECK_EQ(gta4l_wifi_qrtr_parse_server(out, 51u, &service, &version,
	    &instance, &node, &port, &up), GTA4L_WIFI_FORMAT);
	put32(out + 20, 21u);
	CHECK_EQ(gta4l_wifi_qrtr_parse(out, 52u, &qparsed, &payload,
	    &payload_length), GTA4L_WIFI_FORMAT);

	/* Data payload is zero-padded to four bytes. */
	{
		uint8_t data[5] = { 1, 2, 3, 4, 5 };
		struct gta4l_wifi_qrtr_header dh = qh;

		dh.type = GTA4L_WIFI_QRTR_TYPE_DATA;
		dh.size = sizeof(data);
		dh.dst_node = 1u;
		dh.dst_port = 7u;
		length = gta4l_wifi_qrtr_build(out, sizeof(out), &dh, data,
		    sizeof(data));
		CHECK_EQ(length, 40u);
		CHECK_EQ(out[37], 0u);
		CHECK_EQ(out[38], 0u);
		CHECK_EQ(out[39], 0u);
		CHECK_EQ(gta4l_wifi_qrtr_parse(out, length, &qparsed, &payload,
		    &payload_length), GTA4L_WIFI_OK);
		CHECK_EQ(payload_length, 5u);
		CHECK_BYTES(payload, data, sizeof(data));
		CHECK_EQ(gta4l_wifi_qrtr_build(out, 39u, &dh, data,
		    sizeof(data)), 0u);
	}
}

static void
test_qmi_wlfw(void)
{
	uint8_t out[512];
	uint8_t expected_msa_info[25];
	struct gta4l_wifi_qmi_message message;
	struct gta4l_wifi_qmi_builder builder;
	const uint8_t *tlv = NULL;
	uint16_t tlv_length = 0;
	uint16_t remote_error = 0;
	size_t length;

	/* Exact MSA-info request TLV bytes. */
	length = gta4l_wifi_wlfw_msa_info(out, sizeof(out), 0x1234u,
	    GTA4L_WIFI_MSA_BASE, GTA4L_WIFI_MSA_SIZE);
	CHECK_EQ(length, sizeof(expected_msa_info));
	memset(expected_msa_info, 0, sizeof(expected_msa_info));
	expected_msa_info[0] = GTA4L_WIFI_QMI_REQUEST;
	expected_msa_info[1] = 0x34u;
	expected_msa_info[2] = 0x12u;
	expected_msa_info[3] = 0x2du;
	expected_msa_info[4] = 0x00u;
	expected_msa_info[5] = 18u;
	expected_msa_info[6] = 0x00u;
	expected_msa_info[7] = 0x01u;
	expected_msa_info[8] = 8u;
	expected_msa_info[9] = 0x00u;
	put64(expected_msa_info + 10, GTA4L_WIFI_MSA_BASE);
	expected_msa_info[18] = 0x02u;
	expected_msa_info[19] = 4u;
	expected_msa_info[20] = 0x00u;
	put32(expected_msa_info + 21, GTA4L_WIFI_MSA_SIZE);
	CHECK_BYTES(out, expected_msa_info, sizeof(expected_msa_info));
	CHECK_EQ(gta4l_wifi_qmi_parse(out, length, &message), GTA4L_WIFI_OK);
	CHECK_EQ(message.type, GTA4L_WIFI_QMI_REQUEST);
	CHECK_EQ(message.transaction, 0x1234u);
	CHECK_EQ(message.message_id, GTA4L_WIFI_WLFW_MSA_INFO_REQ);
	CHECK_EQ(gta4l_wifi_qmi_tlv(&message, 0x01u, &tlv, &tlv_length),
	    GTA4L_WIFI_OK);
	CHECK_EQ(tlv_length, 8u);
	CHECK_EQ(gta4l_wifi_qmi_tlv(&message, 0x02u, &tlv, &tlv_length),
	    GTA4L_WIFI_OK);
	CHECK_EQ(tlv_length, 4u);
	CHECK_EQ(get32(tlv), GTA4L_WIFI_MSA_SIZE);
	CHECK_EQ(gta4l_wifi_wlfw_msa_info(out, sizeof(out), 1u, 0u,
	    GTA4L_WIFI_MSA_SIZE), 0u);
	CHECK_EQ(gta4l_wifi_wlfw_msa_info(out, sizeof(out), 1u,
	    GTA4L_WIFI_MSA_BASE, 0x200000u), 0u);
	CHECK_EQ(gta4l_wifi_wlfw_msa_ready(out, sizeof(out), 9u), 7u);
	CHECK_EQ(out[3], GTA4L_WIFI_WLFW_MSA_READY_REQ);
	CHECK_EQ(get16(out + 5), 0u);

	/* Indication register: selected optional TLVs plus client id. */
	length = gta4l_wifi_wlfw_ind_register(out, sizeof(out), 1u,
	    GTA4L_WIFI_WLFW_CLIENT_ID, 1, 1, 0);
	CHECK_EQ(length, 7u + 4u + 4u + 7u);
	CHECK_EQ(gta4l_wifi_qmi_parse(out, length, &message), GTA4L_WIFI_OK);
	CHECK_EQ(gta4l_wifi_qmi_tlv(&message, 0x10u, &tlv, &tlv_length),
	    GTA4L_WIFI_OK);
	CHECK_EQ(tlv_length, 1u);
	CHECK_EQ(tlv[0], 1u);
	CHECK_EQ(gta4l_wifi_qmi_tlv(&message, 0x13u, &tlv, &tlv_length),
	    GTA4L_WIFI_OK);
	CHECK_EQ(gta4l_wifi_qmi_tlv(&message, 0x14u, &tlv, &tlv_length),
	    GTA4L_WIFI_ABSENT);
	CHECK_EQ(gta4l_wifi_qmi_tlv(&message, 0x15u, &tlv, &tlv_length),
	    GTA4L_WIFI_OK);
	CHECK_EQ(get32(tlv), GTA4L_WIFI_WLFW_CLIENT_ID);

	/* Host cap is a single u32 TLV 0x10. */
	length = gta4l_wifi_wlfw_host_cap(out, sizeof(out), 2u, 0u);
	CHECK_EQ(length, 7u + 7u);
	CHECK_EQ(gta4l_wifi_qmi_parse(out, length, &message), GTA4L_WIFI_OK);
	CHECK_EQ(message.message_id, GTA4L_WIFI_WLFW_HOST_CAP_REQ);
	CHECK_EQ(gta4l_wifi_qmi_tlv(&message, 0x10u, &tlv, &tlv_length),
	    GTA4L_WIFI_OK);
	CHECK_EQ(tlv_length, 4u);
	CHECK_EQ(get32(tlv), 0u);

	/* WLAN mode mandatory TLV 0x01 + optional 0x10. */
	length = gta4l_wifi_wlfw_wlan_mode(out, sizeof(out), 3u,
	    GTA4L_WIFI_WLFW_MODE_MISSION, 0, 0u);
	CHECK_EQ(length, 7u + 7u);
	CHECK_EQ(gta4l_wifi_qmi_parse(out, length, &message), GTA4L_WIFI_OK);
	CHECK_EQ(gta4l_wifi_qmi_tlv(&message, 0x01u, &tlv, &tlv_length),
	    GTA4L_WIFI_OK);
	CHECK_EQ(tlv_length, 4u);
	CHECK_EQ(get32(tlv), GTA4L_WIFI_WLFW_MODE_MISSION);
	length = gta4l_wifi_wlfw_wlan_mode(out, sizeof(out), 3u,
	    GTA4L_WIFI_WLFW_MODE_OFF, 1, 7u);
	CHECK_EQ(length, 7u + 7u + 4u);
	CHECK_EQ(gta4l_wifi_qmi_parse(out, length, &message), GTA4L_WIFI_OK);
	CHECK_EQ(gta4l_wifi_qmi_tlv(&message, 0x10u, &tlv, &tlv_length),
	    GTA4L_WIFI_OK);
	CHECK_EQ(tlv_length, 1u);
	CHECK_EQ(tlv[0], 7u);

	/* BDF download chunk: data TLV has a u16 length prefix. */
	{
		uint8_t data[4] = { 0xde, 0xad, 0xbe, 0xef };

		length = gta4l_wifi_wlfw_bdf_download(out, sizeof(out), 4u,
		    0x12345678u, 2u, data, sizeof(data), 0);
		CHECK(length != 0u);
		CHECK_EQ(gta4l_wifi_qmi_parse(out, length, &message),
		    GTA4L_WIFI_OK);
		CHECK_EQ(message.message_id,
		    GTA4L_WIFI_WLFW_BDF_DOWNLOAD_REQ);
		CHECK_EQ(gta4l_wifi_qmi_tlv(&message, 0x01u, &tlv,
		    &tlv_length), GTA4L_WIFI_OK);
		CHECK_EQ(tlv[0], 1u);
		CHECK_EQ(gta4l_wifi_qmi_tlv(&message, 0x10u, &tlv,
		    &tlv_length), GTA4L_WIFI_OK);
		CHECK_EQ(tlv_length, 4u);
		CHECK_EQ(gta4l_wifi_qmi_tlv(&message, 0x11u, &tlv,
		    &tlv_length), GTA4L_WIFI_OK);
		CHECK_EQ(get32(tlv), 0x12345678u);
		CHECK_EQ(gta4l_wifi_qmi_tlv(&message, 0x12u, &tlv,
		    &tlv_length), GTA4L_WIFI_OK);
		CHECK_EQ(get32(tlv), 2u);
		CHECK_EQ(gta4l_wifi_qmi_tlv(&message, 0x13u, &tlv,
		    &tlv_length), GTA4L_WIFI_OK);
		CHECK_EQ(tlv_length, 2u + sizeof(data));
		CHECK_EQ(get16(tlv), sizeof(data));
		CHECK_BYTES(tlv + 2, data, sizeof(data));
		CHECK_EQ(gta4l_wifi_qmi_tlv(&message, 0x14u, &tlv,
		    &tlv_length), GTA4L_WIFI_OK);
		CHECK_EQ(tlv_length, 1u);
		CHECK_EQ(tlv[0], 0u);
		CHECK_EQ(gta4l_wifi_wlfw_bdf_download(out, sizeof(out), 4u,
		    4u, 0u, data, 4u, 1), length);
		CHECK_EQ(gta4l_wifi_wlfw_bdf_download(out, sizeof(out), 4u,
		    4u, 0u, data, 4u + 6144u, 1), 0u);
	}

	/* WLAN config arrays: 1-byte counts followed by packed LE structs. */
	{
		struct gta4l_wifi_ce_tgt_cfg tgt[2] = {
			{ 0, 0, 1, 2, 3 },
			{ 4, 5, 6, 7, 8 }
		};
		struct gta4l_wifi_ce_svc_cfg svc[1] = { { 9, 10, 11 } };
		struct gta4l_wifi_shadow_reg shadow[1] = { { 0x1234, 0x5678 } };
		uint32_t shadow_v2[1] = { 0x9abcdef0u };
		struct gta4l_wifi_wlan_cfg config;

		memset(&config, 0, sizeof(config));
		config.tgt = tgt;
		config.tgt_count = 2u;
		config.svc = svc;
		config.svc_count = 1u;
		config.shadow = shadow;
		config.shadow_count = 1u;
		config.shadow_v2 = shadow_v2;
		config.shadow_v2_count = 1u;
		length = gta4l_wifi_wlfw_wlan_cfg(out, sizeof(out), 5u,
		    &config);
		CHECK(length != 0u);
		CHECK_EQ(gta4l_wifi_qmi_parse(out, length, &message),
		    GTA4L_WIFI_OK);
		CHECK_EQ(message.message_id, GTA4L_WIFI_WLFW_WLAN_CFG_REQ);
		CHECK_EQ(gta4l_wifi_qmi_tlv(&message, 0x11u, &tlv,
		    &tlv_length), GTA4L_WIFI_OK);
		CHECK_EQ(tlv_length, 1u + 2u * 20u);
		CHECK_EQ(tlv[0], 2u);
		CHECK_EQ(get32(tlv + 1), 0u);
		CHECK_EQ(get32(tlv + 1 + 16), 3u);
		CHECK_EQ(get32(tlv + 1 + 20 + 12), 7u);
		CHECK_EQ(gta4l_wifi_qmi_tlv(&message, 0x12u, &tlv,
		    &tlv_length), GTA4L_WIFI_OK);
		CHECK_EQ(tlv_length, 1u + 12u);
		CHECK_EQ(get32(tlv + 1), 9u);
		CHECK_EQ(get32(tlv + 1 + 8), 11u);
		CHECK_EQ(gta4l_wifi_qmi_tlv(&message, 0x13u, &tlv,
		    &tlv_length), GTA4L_WIFI_OK);
		CHECK_EQ(tlv_length, 1u + 4u);
		CHECK_EQ(get16(tlv + 1), 0x1234u);
		CHECK_EQ(get16(tlv + 3), 0x5678u);
		CHECK_EQ(gta4l_wifi_qmi_tlv(&message, 0x14u, &tlv,
		    &tlv_length), GTA4L_WIFI_OK);
		CHECK_EQ(tlv_length, 1u + 4u);
		CHECK_EQ(get32(tlv + 1), 0x9abcdef0u);
		config.tgt_count = GTA4L_WIFI_WLFW_MAX_CE + 1u;
		CHECK_EQ(gta4l_wifi_wlfw_wlan_cfg(out, sizeof(out), 5u,
		    &config), 0u);
	}

	/* Capability response parser. */
	{
		struct gta4l_wifi_capability cap;
		uint8_t timestamp[] = "2026-12-20T00:00:00Z";
		uint8_t build_id[] = "WCN3990-test";

		gta4l_wifi_qmi_begin(&builder, out, sizeof(out),
		    GTA4L_WIFI_QMI_RESPONSE, 0x22u,
		    GTA4L_WIFI_WLFW_CAP_REQ);
		{
			uint8_t zero[4] = { 0, 0, 0, 0 };
			uint8_t chip[8];
			uint8_t fwver[4 + 1 + sizeof(timestamp) - 1u];

			gta4l_wifi_qmi_add_tlv(&builder, 0x02u, zero, 4u);
			put32(chip, 0x320u);
			put32(chip + 4, 0x67u);
			gta4l_wifi_qmi_add_tlv(&builder, 0x10u, chip, 8u);
			put32(chip, 0x42u);
			gta4l_wifi_qmi_add_tlv(&builder, 0x11u, chip, 4u);
			put32(chip, 0x123u);
			gta4l_wifi_qmi_add_tlv(&builder, 0x12u, chip, 4u);
			put32(fwver, 0x01020304u);
			fwver[4] = (uint8_t)(sizeof(timestamp) - 1u);
			memcpy(fwver + 5, timestamp, sizeof(timestamp) - 1u);
			gta4l_wifi_qmi_add_tlv(&builder, 0x13u, fwver,
			    sizeof(fwver));
			gta4l_wifi_qmi_add_tlv(&builder, 0x14u, build_id,
			    sizeof(build_id) - 1u);
			gta4l_wifi_qmi_add_u8(&builder, 0x15u, 2u);
		}
		length = gta4l_wifi_qmi_finish(&builder);
		CHECK(length != 0u);
		CHECK_EQ(gta4l_wifi_qmi_parse(out, length, &message),
		    GTA4L_WIFI_OK);
		CHECK_EQ(gta4l_wifi_wlfw_parse_cap(&message, &cap),
		    GTA4L_WIFI_OK);
		CHECK(cap.chip_info_valid && cap.board_info_valid &&
		    cap.soc_info_valid && cap.fw_version_valid &&
		    cap.fw_build_id_valid && cap.num_macs_valid);
		CHECK_EQ(cap.chip_id, 0x320u);
		CHECK_EQ(cap.chip_family, 0x67u);
		CHECK_EQ(cap.board_id, 0x42u);
		CHECK_EQ(cap.soc_id, 0x123u);
		CHECK_EQ(cap.fw_version, 0x01020304u);
		CHECK_EQ(strcmp(cap.fw_build_timestamp, "2026-12-20T00:00:00Z"),
		    0);
		CHECK_EQ(strcmp(cap.fw_build_id, "WCN3990-test"), 0);
		CHECK_EQ(cap.num_macs, 2u);
		CHECK_EQ(gta4l_wifi_qmi_response(&message, 0x22u,
		    GTA4L_WIFI_WLFW_CAP_REQ, &remote_error), GTA4L_WIFI_OK);
		CHECK_EQ(remote_error, 0u);
		CHECK_EQ(gta4l_wifi_qmi_response(&message, 0x23u,
		    GTA4L_WIFI_WLFW_CAP_REQ, &remote_error),
		    GTA4L_WIFI_FORMAT);
	}

	/* QMI response errors map to REMOTE and malformed results fail. */
	{
		uint8_t response[4] = { 1, 0, 9, 0 };

		gta4l_wifi_qmi_begin(&builder, out, sizeof(out),
		    GTA4L_WIFI_QMI_RESPONSE, 0x33u, 0x20u);
		gta4l_wifi_qmi_add_tlv(&builder, 0x02u, response, 4u);
		gta4l_wifi_qmi_add_tlv(&builder, 0x10u, (const uint8_t *)"x",
		    1u);
		length = gta4l_wifi_qmi_finish(&builder);
		CHECK_EQ(gta4l_wifi_qmi_parse(out, length, &message),
		    GTA4L_WIFI_OK);
		CHECK_EQ(gta4l_wifi_qmi_response(&message, 0x33u, 0x20u,
		    &remote_error), GTA4L_WIFI_REMOTE);
		CHECK_EQ(remote_error, 9u);
		out[0] = 7u;
		CHECK_EQ(gta4l_wifi_qmi_parse(out, length, &message),
		    GTA4L_WIFI_FORMAT);
	}
}

static void
test_wlfw_state(void)
{
	struct gta4l_wifi_wlfw_state state;
	uint8_t out[64];

	gta4l_wifi_wlfw_state_init(&state);
	CHECK_EQ(gta4l_wifi_wlfw_next_request(&state), 0u);
	CHECK_EQ(gta4l_wifi_wlfw_event(&state,
	    GTA4L_WIFI_WLFW_EV_SERVER_ARRIVE), GTA4L_WIFI_OK);
	CHECK_EQ(gta4l_wifi_wlfw_next_request(&state),
	    GTA4L_WIFI_WLFW_IND_REGISTER_REQ);
	CHECK_EQ(gta4l_wifi_wlfw_event(&state,
	    GTA4L_WIFI_WLFW_EV_REGISTER_DONE), GTA4L_WIFI_OK);
	CHECK_EQ(gta4l_wifi_wlfw_next_request(&state),
	    GTA4L_WIFI_WLFW_HOST_CAP_REQ);
	CHECK_EQ(gta4l_wifi_wlfw_event(&state,
	    GTA4L_WIFI_WLFW_EV_HOST_CAP_DONE), GTA4L_WIFI_OK);
	CHECK_EQ(gta4l_wifi_wlfw_next_request(&state),
	    GTA4L_WIFI_WLFW_MSA_INFO_REQ);
	CHECK_EQ(gta4l_wifi_wlfw_event(&state,
	    GTA4L_WIFI_WLFW_EV_MSA_INFO_DONE), GTA4L_WIFI_OK);
	CHECK_EQ(gta4l_wifi_wlfw_next_request(&state),
	    GTA4L_WIFI_WLFW_MSA_READY_REQ);
	CHECK_EQ(gta4l_wifi_wlfw_event(&state,
	    GTA4L_WIFI_WLFW_EV_MSA_READY_DONE), GTA4L_WIFI_OK);
	CHECK_EQ(gta4l_wifi_wlfw_next_request(&state),
	    GTA4L_WIFI_WLFW_CAP_REQ);
	CHECK_EQ(gta4l_wifi_wlfw_event(&state,
	    GTA4L_WIFI_WLFW_EV_CAP_DONE), GTA4L_WIFI_OK);
	CHECK_EQ(gta4l_wifi_wlfw_next_request(&state), 0u);
	CHECK_EQ(gta4l_wifi_wlfw_event(&state,
	    GTA4L_WIFI_WLFW_EV_MSA_READY_IND), GTA4L_WIFI_OK);
	CHECK_EQ(gta4l_wifi_wlfw_next_request(&state),
	    GTA4L_WIFI_WLFW_BDF_DOWNLOAD_REQ);
	CHECK_EQ(gta4l_wifi_wlfw_event(&state,
	    GTA4L_WIFI_WLFW_EV_BDF_DONE), GTA4L_WIFI_OK);
	CHECK_EQ(gta4l_wifi_wlfw_next_request(&state),
	    GTA4L_WIFI_WLFW_CAL_REPORT_REQ);
	CHECK_EQ(gta4l_wifi_wlfw_event(&state,
	    GTA4L_WIFI_WLFW_EV_CAL_DONE), GTA4L_WIFI_OK);
	CHECK_EQ(gta4l_wifi_wlfw_next_request(&state), 0u);
	CHECK_EQ(gta4l_wifi_wlfw_event(&state,
	    GTA4L_WIFI_WLFW_EV_FW_READY_IND), GTA4L_WIFI_OK);
	CHECK_EQ(gta4l_wifi_wlfw_next_request(&state),
	    GTA4L_WIFI_WLFW_WLAN_CFG_REQ);
	CHECK_EQ(gta4l_wifi_wlfw_event(&state,
	    GTA4L_WIFI_WLFW_EV_WLAN_CFG_DONE), GTA4L_WIFI_OK);
	CHECK_EQ(gta4l_wifi_wlfw_next_request(&state),
	    GTA4L_WIFI_WLFW_WLAN_MODE_REQ);
	CHECK_EQ(gta4l_wifi_wlfw_event(&state,
	    GTA4L_WIFI_WLFW_EV_WLAN_MODE_DONE), GTA4L_WIFI_OK);
	CHECK_EQ(state.phase, GTA4L_WIFI_WLFW_PHASE_READY);
	CHECK_EQ(gta4l_wifi_wlfw_next_request(&state), 0u);

	/* Optional host-cap skip and out-of-order failure. */
	gta4l_wifi_wlfw_state_init(&state);
	CHECK_EQ(gta4l_wifi_wlfw_event(&state,
	    GTA4L_WIFI_WLFW_EV_SERVER_ARRIVE), GTA4L_WIFI_OK);
	CHECK_EQ(gta4l_wifi_wlfw_event(&state,
	    GTA4L_WIFI_WLFW_EV_REGISTER_DONE), GTA4L_WIFI_OK);
	CHECK_EQ(gta4l_wifi_wlfw_event(&state,
	    GTA4L_WIFI_WLFW_EV_SKIP_HOST_CAP), GTA4L_WIFI_OK);
	CHECK_EQ(gta4l_wifi_wlfw_next_request(&state),
	    GTA4L_WIFI_WLFW_MSA_INFO_REQ);
	CHECK_EQ(gta4l_wifi_wlfw_event(&state,
	    GTA4L_WIFI_WLFW_EV_FW_READY_IND), GTA4L_WIFI_FORMAT);
	CHECK_EQ(state.failed, 1u);
	CHECK_EQ(gta4l_wifi_wlfw_next_request(&state), 0u);
	CHECK_EQ(gta4l_wifi_wlfw_event(&state,
	    GTA4L_WIFI_WLFW_EV_REGISTER_DONE), GTA4L_WIFI_FORMAT);
	CHECK_EQ(gta4l_wifi_wlfw_wlan_mode(out, sizeof(out), 0u, 0u, 0, 0u),
	    7u + 7u);
}

static void
test_smmu(void)
{
	struct gta4l_wifi_smmu_tables tables;
	uint64_t l3_pa[GTA4L_WIFI_SMMU_L3_PAGES] = {
		0x102000u, 0x103000u, 0x104000u, 0x105000u
	};
	uint64_t pa = 0;
	uint64_t pte;

	CHECK_EQ(gta4l_wifi_smmu_init(&tables, 0x100000u, 0x101000u,
	    l3_pa), GTA4L_WIFI_OK);
	CHECK_EQ(gta4l_wifi_smmu_translate(&tables, 0xa0000000u, &pa),
	    GTA4L_WIFI_ABSENT);
	CHECK_EQ(gta4l_wifi_smmu_map(&tables, 0xa0000000u, 0x20000000u,
	    0x2000u, GTA4L_WIFI_SMMU_DEFAULT_ATTR), GTA4L_WIFI_OK);
	CHECK_EQ(tables.l1[2u],
	    0x101000u | GTA4L_WIFI_SMMU_TABLE_DESCRIPTOR);
	CHECK_EQ(tables.l2[0x100u],
	    0x102000u | GTA4L_WIFI_SMMU_TABLE_DESCRIPTOR);
	pte = tables.l3[0][0];
	CHECK_EQ(pte & GTA4L_WIFI_SMMU_PTE_ADDR_MASK, 0x20000000u);
	CHECK((pte & GTA4L_WIFI_SMMU_PTE_VALID) != 0u);
	CHECK((pte & GTA4L_WIFI_SMMU_PTE_TABLE_OR_PAGE) != 0u);
	CHECK((pte & GTA4L_WIFI_SMMU_PTE_AF) != 0u);
	CHECK((pte & GTA4L_WIFI_SMMU_PTE_SH_INNER) ==
	    GTA4L_WIFI_SMMU_PTE_SH_INNER);
	CHECK((pte & GTA4L_WIFI_SMMU_PTE_PXN) != 0u);
	CHECK((pte & GTA4L_WIFI_SMMU_PTE_UXN) != 0u);
	CHECK_EQ(pte & (0x7ull << 2), 0u);
	CHECK_EQ(tables.l3[0][1] & GTA4L_WIFI_SMMU_PTE_ADDR_MASK,
	    0x20001000u);
	CHECK_EQ(gta4l_wifi_smmu_translate(&tables, 0xa0000000u, &pa),
	    GTA4L_WIFI_OK);
	CHECK_EQ(pa, 0x20000000u);
	CHECK_EQ(gta4l_wifi_smmu_translate(&tables, 0xa0001abc, &pa),
	    GTA4L_WIFI_OK);
	CHECK_EQ(pa, 0x20001abcu);
	CHECK_EQ(gta4l_wifi_smmu_translate(&tables, 0xa0002000u, &pa),
	    GTA4L_WIFI_ABSENT);

	/* Cross a 2 MiB boundary and use the last L3 page. */
	CHECK_EQ(gta4l_wifi_smmu_map(&tables, 0xa01ff000u, 0x30000000u,
	    0x2000u, 2u), GTA4L_WIFI_OK);
	CHECK_EQ(gta4l_wifi_smmu_translate(&tables, 0xa01ff000u, &pa),
	    GTA4L_WIFI_OK);
	CHECK_EQ(pa, 0x30000000u);
	CHECK_EQ(gta4l_wifi_smmu_translate(&tables, 0xa0200000u, &pa),
	    GTA4L_WIFI_OK);
	CHECK_EQ(pa, 0x30001000u);
	CHECK_EQ(tables.l2[0x100u],
	    0x102000u | GTA4L_WIFI_SMMU_TABLE_DESCRIPTOR);
	CHECK_EQ(tables.l2[0x101u],
	    0x103000u | GTA4L_WIFI_SMMU_TABLE_DESCRIPTOR);
	CHECK_EQ(tables.l3[0][0x1ff], 0x30000000u |
	    (GTA4L_WIFI_SMMU_PTE_VALID | GTA4L_WIFI_SMMU_PTE_TABLE_OR_PAGE |
	    GTA4L_WIFI_SMMU_PTE_AF | GTA4L_WIFI_SMMU_PTE_SH_INNER |
	    GTA4L_WIFI_SMMU_PTE_PXN | GTA4L_WIFI_SMMU_PTE_UXN |
	    (2ull << 2)));
	CHECK_EQ(tables.l3[1][0] & GTA4L_WIFI_SMMU_PTE_ADDR_MASK,
	    0x30001000u);
	CHECK_EQ(gta4l_wifi_smmu_map(&tables, 0xa07ff000u, 0x40000000u,
	    0x1000u, 0u), GTA4L_WIFI_OK);
	CHECK_EQ(gta4l_wifi_smmu_translate(&tables, 0xa07ff000u, &pa),
	    GTA4L_WIFI_OK);
	CHECK_EQ(pa, 0x40000000u);

	/* Parameter validation. */
	CHECK_EQ(gta4l_wifi_smmu_map(&tables, 0x9ff00000u, 0x20000000u,
	    0x1000u, 0u), GTA4L_WIFI_FORMAT);
	CHECK_EQ(gta4l_wifi_smmu_map(&tables, 0xa0000000u, 0x20000000u,
	    0u, 0u), GTA4L_WIFI_FORMAT);
	CHECK_EQ(gta4l_wifi_smmu_map(&tables, 0xa0000000u, 0x20000000u,
	    0x1001u, 0u), GTA4L_WIFI_FORMAT);
	CHECK_EQ(gta4l_wifi_smmu_map(&tables, 0xa0000000u, 0x20000001u,
	    0x1000u, 0u), GTA4L_WIFI_FORMAT);
	CHECK_EQ(gta4l_wifi_smmu_map(&tables, 0xa0000000u, 0x20000000u,
	    0x1000u, 8u), GTA4L_WIFI_FORMAT);
	CHECK_EQ(gta4l_wifi_smmu_map(&tables, 0xa0000000u, 0x20000000u,
	    0x00801000u, 0u), GTA4L_WIFI_FORMAT);
	CHECK_EQ(gta4l_wifi_smmu_map(&tables, 0xa07ff000u, 0x20000000u,
	    0x2000u, 0u), GTA4L_WIFI_FORMAT);
	CHECK_EQ(gta4l_wifi_smmu_map(&tables, 0xa0000000u,
	    0x0001000000000000ull, 0x1000u, 0u), GTA4L_WIFI_FORMAT);
	CHECK_EQ(gta4l_wifi_smmu_translate(&tables, 0x9ffff000u, &pa),
	    GTA4L_WIFI_BOUNDS);
	CHECK_EQ(gta4l_wifi_smmu_init(&tables, 0x100000u, 0x100000u, l3_pa),
	    GTA4L_WIFI_FORMAT);
	CHECK_EQ(gta4l_wifi_smmu_init(&tables, 0x100001u, 0x101000u, l3_pa),
	    GTA4L_WIFI_FORMAT);
	CHECK_EQ(gta4l_wifi_smmu_init(&tables, 0u, 0x101000u, l3_pa),
	    GTA4L_WIFI_FORMAT);
}

static void
test_sha_and_pins(void)
{
	static const uint8_t empty_digest[32] = {
		0xe3, 0xb0, 0xc4, 0x42, 0x98, 0xfc, 0x1c, 0x14,
		0x9a, 0xfb, 0xf4, 0xc8, 0x99, 0x6f, 0xb9, 0x24,
		0x27, 0xae, 0x41, 0xe4, 0x64, 0x9b, 0x93, 0x4c,
		0xa4, 0x95, 0x99, 0x1b, 0x78, 0x52, 0xb8, 0x55
	};
	static const uint8_t abc_digest[32] = {
		0xba, 0x78, 0x16, 0xbf, 0x8f, 0x01, 0xcf, 0xea,
		0x41, 0x41, 0x40, 0xde, 0x5d, 0xae, 0x22, 0x23,
		0xb0, 0x03, 0x61, 0xa3, 0x96, 0x17, 0x7a, 0x9c,
		0xb4, 0x10, 0xff, 0x61, 0xf2, 0x00, 0x15, 0xad
	};
	uint8_t digest[32];
	uint8_t small[130];
	struct gta4l_wifi_sha256_ctx ctx;
	struct gta4l_wifi_firmware_pin pin;
	const struct gta4l_wifi_firmware_pin *found;
	unsigned int i;

	gta4l_wifi_sha256(NULL, 0u, digest);
	CHECK_BYTES(digest, empty_digest, 32u);
	gta4l_wifi_sha256((const uint8_t *)"abc", 3u, digest);
	CHECK_BYTES(digest, abc_digest, 32u);

	/* Incremental one-byte updates across block boundaries. */
	for (i = 0; i < sizeof(small); i++) {
		small[i] = (uint8_t)(i * 37u + 11u);
	}
	gta4l_wifi_sha256_init(&ctx);
	for (i = 0; i < sizeof(small); i++) {
		gta4l_wifi_sha256_update(&ctx, &small[i], 1u);
	}
	gta4l_wifi_sha256_final(&ctx, digest);
	{
		uint8_t reference[32];

		gta4l_wifi_sha256(small, sizeof(small), reference);
		CHECK_BYTES(digest, reference, 32u);
	}

	CHECK_EQ(gta4l_wifi_firmware_pin_count, 3u);
	CHECK(gta4l_wifi_firmware_pin_find("WLANMDSP.MBN") != NULL);
	CHECK(gta4l_wifi_firmware_pin_find("Bdwlan.Bin") != NULL);
	CHECK(gta4l_wifi_firmware_pin_find("modemuw.jsn") != NULL);
	CHECK(gta4l_wifi_firmware_pin_find("modemuw.jsn2") == NULL);
	CHECK(gta4l_wifi_firmware_pin_find(NULL) == NULL);
	found = gta4l_wifi_firmware_pin_find("wlanmdsp.mbn");
	CHECK(found != NULL);
	CHECK_EQ(found->bytes, 3834560u);
	CHECK_EQ(found->sha256[0], 0xaau);
	CHECK_EQ(found->sha256[31], 0x9du);

	/* Synthetic pin verification path. */
	memset(&pin, 0, sizeof(pin));
	pin.name = "synthetic";
	pin.bytes = 3u;
	gta4l_wifi_sha256((const uint8_t *)"abc", 3u, pin.sha256);
	CHECK_EQ(gta4l_wifi_firmware_verify((const uint8_t *)"abc", 3u, &pin),
	    GTA4L_WIFI_OK);
	CHECK_EQ(gta4l_wifi_firmware_verify((const uint8_t *)"abd", 3u, &pin),
	    GTA4L_WIFI_MISMATCH);
	CHECK_EQ(gta4l_wifi_firmware_verify((const uint8_t *)"ab", 2u, &pin),
	    GTA4L_WIFI_MISMATCH);
	CHECK_EQ(gta4l_wifi_firmware_verify(NULL, 0u, &pin),
	    GTA4L_WIFI_MISMATCH);
	CHECK_EQ(gta4l_wifi_firmware_verify((const uint8_t *)"abc", 3u, NULL),
	    GTA4L_WIFI_FORMAT);
}

/* ---- W1 probe helpers ------------------------------------------------- */
static void
test_scm_pas(void)
{
	struct gta4l_wifi_scm_call call;

	CHECK_EQ(gta4l_wifi_scm_function(GTA4L_WIFI_SCM_OWNER_SIP,
	    GTA4L_WIFI_SCM_SVC_INFO, GTA4L_WIFI_SCM_INFO_IS_CALL_AVAIL, 1),
	    0xc2000601ull);
	CHECK_EQ(gta4l_wifi_scm_function(GTA4L_WIFI_SCM_OWNER_SIP,
	    GTA4L_WIFI_SCM_SVC_PIL, GTA4L_WIFI_SCM_PAS_IS_SUPPORTED, 0),
	    0x42000207ull);
	CHECK_EQ(gta4l_wifi_scm_function(GTA4L_WIFI_SCM_OWNER_SIP,
	    GTA4L_WIFI_SCM_SVC_PIL, GTA4L_WIFI_SCM_PAS_AUTH_AND_RESET, 0),
	    0x42000205ull);
	CHECK_EQ(gta4l_wifi_scm_function(GTA4L_WIFI_SCM_OWNER_SIP,
	    GTA4L_WIFI_SCM_SVC_MP, GTA4L_WIFI_SCM_MP_SHM_BRIDGE_ENABLE, 0),
	    0x42000c1cull);
	CHECK_EQ(gta4l_wifi_scm_function(0x3fu, 0x1ffu, 0x1ffu, 0),
	    0x7f00ffffull);

	memset(&call, 0xaa, sizeof(call));
	gta4l_wifi_scm_is_call_available(GTA4L_WIFI_SCM_SVC_PIL,
	    GTA4L_WIFI_SCM_PAS_IS_SUPPORTED, &call);
	CHECK_EQ(call.function, 0xc2000601ull);
	CHECK_EQ(call.arginfo, 1u);
	CHECK_EQ(call.args[0], 0x02000207ull);
	CHECK_EQ(call.args[1], 0u);
	CHECK_EQ(call.args[2], 0u);
	CHECK_EQ(call.args[3], 0u);

	memset(&call, 0xaa, sizeof(call));
	gta4l_wifi_scm_pas_supported(GTA4L_WIFI_MPSS_PAS_ID, &call);
	CHECK_EQ(call.function, 0x42000207ull);
	CHECK_EQ(call.arginfo, 1u);
	CHECK_EQ(call.args[0], 4u);
	CHECK_EQ(call.args[1], 0u);
	CHECK_EQ(call.args[2], 0u);
	CHECK_EQ(call.args[3], 0u);

	CHECK_EQ(gta4l_wifi_scm_result_supported(0, 1u), 1);
	CHECK_EQ(gta4l_wifi_scm_result_supported(0, 0u), 0);
	CHECK_EQ(gta4l_wifi_scm_result_supported(GTA4L_WIFI_SCM_BUSY, 1u), 0);
	CHECK_EQ(gta4l_wifi_scm_result_supported(
	    GTA4L_WIFI_SCM_INTERRUPTED, 1u), 0);
	gta4l_wifi_scm_is_call_available(0u, 0u, NULL);
	gta4l_wifi_scm_pas_supported(0u, NULL);
}

static void
test_glink_descriptor(void)
{
	uint8_t raw[16];
	struct gta4l_wifi_glink_descriptor descriptor;

	put32(raw + 0, 0x10u);
	put32(raw + 4, 0x20u);
	put32(raw + 8, 0x30u);
	put32(raw + 12, 0x40u);
	CHECK_EQ(gta4l_wifi_glink_descriptor_parse(raw, sizeof(raw),
	    0x100u, 0x200u, &descriptor), GTA4L_WIFI_OK);
	CHECK_EQ(descriptor.tx_tail, 0x10u);
	CHECK_EQ(descriptor.tx_head, 0x20u);
	CHECK_EQ(descriptor.rx_tail, 0x30u);
	CHECK_EQ(descriptor.rx_head, 0x40u);
	CHECK_EQ(descriptor.bounded, 1u);
	CHECK_EQ(gta4l_wifi_glink_descriptor_parse(raw, sizeof(raw),
	    0x10u, 0x200u, &descriptor), GTA4L_WIFI_OK);
	CHECK_EQ(descriptor.bounded, 0u);
	CHECK_EQ(gta4l_wifi_glink_descriptor_parse(raw, sizeof(raw),
	    0u, 0x200u, &descriptor), GTA4L_WIFI_OK);
	CHECK_EQ(descriptor.bounded, 0u);
	CHECK_EQ(gta4l_wifi_glink_descriptor_parse(raw, 15u,
	    0x100u, 0x200u, &descriptor), GTA4L_WIFI_FORMAT);
	CHECK_EQ(gta4l_wifi_glink_descriptor_parse(NULL, sizeof(raw),
	    0x100u, 0x200u, &descriptor), GTA4L_WIFI_FORMAT);
	CHECK_EQ(gta4l_wifi_glink_descriptor_parse(raw, sizeof(raw),
	    0x100u, 0x200u, NULL), GTA4L_WIFI_FORMAT);
	/* Reset with zero descriptor is readable but not bounded. */
	memset(raw, 0, sizeof(raw));
	CHECK_EQ(gta4l_wifi_glink_descriptor_parse(raw, sizeof(raw),
	    0x100u, 0x200u, &descriptor), GTA4L_WIFI_OK);
	CHECK_EQ(descriptor.bounded, 1u);
}

static void
test_smmu_scan(void)
{
	uint32_t smr[50];
	uint32_t s2cr[50];
	struct gta4l_wifi_smmu_scan scan;
	uint32_t i;

	/* SM-T505N apps_smmu header captured by the USB audit. */
	CHECK_EQ(gta4l_wifi_smmu_scan_init(&scan, 0x00250406u, 0x4c017e32u,
	    0x50000030u, 0x00005111u), GTA4L_WIFI_OK);
	CHECK_EQ(scan.nsmrg, 50u);
	CHECK_EQ(scan.numcb, 48u);
	CHECK_EQ(scan.pgshift, 12u);
	CHECK_EQ(scan.numpage, 64u);
	CHECK_EQ(scan.gr1_offset, 0x1000u);
	CHECK_EQ(scan.layout_valid, 1u);
	CHECK_EQ(gta4l_wifi_smmu_scan_cb_base(&scan, 1u), 0x41000u);
	CHECK_EQ(gta4l_wifi_smmu_scan_cb_base(&scan, 47u), 0x6f000u);
	CHECK_EQ(gta4l_wifi_smmu_scan_cb_base(&scan, 48u), 0u);

	CHECK_EQ(gta4l_wifi_smmu_smr_matches(0x80000120u, 0x0120u), 1);
	CHECK_EQ(gta4l_wifi_smmu_smr_matches(0x80000120u, 0x0121u), 0);
	CHECK_EQ(gta4l_wifi_smmu_smr_matches(0x800101a0u, 0x01a0u), 1);
	CHECK_EQ(gta4l_wifi_smmu_smr_matches(0x800101a0u, 0x01a1u), 1);
	CHECK_EQ(gta4l_wifi_smmu_smr_matches(0x800101a0u, 0x01a2u), 0);
	CHECK_EQ(gta4l_wifi_smmu_smr_matches(0x000001a0u, 0x01a0u), 0);

	for (i = 0; i < 50u; i++) {
		smr[i] = 0u;
		s2cr[i] = 0u;
	}
	smr[0] = 0x80000120u; /* pre-existing USB stream -> CB1 */
	s2cr[0] = 0x00000001u;
	smr[1] = 0x80000240u;
	s2cr[1] = 0x00000002u;
	smr[2] = 0x800101a0u; /* pre-existing WLAN SID/mask -> CB5 bypass */
	s2cr[2] = 0x00010005u;
	for (i = 0; i < 50u; i++) {
		gta4l_wifi_smmu_scan_smr(&scan, i, smr[i], s2cr[i]);
	}
	gta4l_wifi_smmu_scan_cb(&scan, 0u, 0x00010000u, 0u,
	    GTA4L_WIFI_SMMU_SCTLR_M);
	gta4l_wifi_smmu_scan_cb(&scan, 2u, 0x00000000u, 0u, 0u);
	gta4l_wifi_smmu_scan_cb(&scan, 3u, 0x00010000u, 0u, 0u);
	gta4l_wifi_smmu_scan_cb(&scan, 4u, 0x00000000u, 0u,
	    GTA4L_WIFI_SMMU_SCTLR_M);
	gta4l_wifi_smmu_scan_finish(&scan);
	CHECK_EQ(scan.valid_smrs, 3u);
	CHECK_EQ(scan.matching_smrs, 1u);
	CHECK_EQ(scan.match_index, 2u);
	CHECK_EQ(scan.match_smr, 0x800101a0u);
	CHECK_EQ(scan.match_s2cr, 0x00010005u);
	CHECK_EQ(scan.match_type, GTA4L_WIFI_SMMU_TYPE_BYPASS);
	CHECK_EQ(scan.match_cb, 5u);
	CHECK_EQ(scan.free_smr, 3);
	CHECK_EQ(scan.free_smr_s2cr, 0u);
	CHECK(scan.cb_used[0] & (1u << 1));
	CHECK(scan.cb_used[0] & (1u << 2));
	CHECK(!(scan.cb_used[0] & (1u << 0)));
	CHECK(scan.cb_busy[0] & (1u << 0));
	CHECK(scan.cb_busy[0] & (1u << 3));
	CHECK(scan.cb_busy[0] & (1u << 4));
	CHECK(!(scan.cb_busy[0] & (1u << 2)));
	/* CB0 busy, CB1 used, CB2 used, CB3 busy, CB4 busy -> CB5 free
	 * (the matching S2CR is bypass so it does not reserve CB5). */
	CHECK_EQ(scan.free_cb, 5);
	CHECK_EQ(scan.cb_scanned, 4u);

	/* No existing match: CB0 free, first unused SMR is index 0. */
	CHECK_EQ(gta4l_wifi_smmu_scan_init(&scan, 0u, 0x00000002u, 0x50000002u,
	    0u), GTA4L_WIFI_OK);
	CHECK_EQ(scan.nsmrg, 2u);
	CHECK_EQ(scan.numcb, 2u);
	gta4l_wifi_smmu_scan_smr(&scan, 0u, 0u, 0u);
	gta4l_wifi_smmu_scan_smr(&scan, 1u, 0x80000120u, 0x00010000u);
	gta4l_wifi_smmu_scan_cb(&scan, 0u, 0u, 0u, 0u);
	gta4l_wifi_smmu_scan_cb(&scan, 1u, 0u, 0u,
	    GTA4L_WIFI_SMMU_SCTLR_M);
	gta4l_wifi_smmu_scan_finish(&scan);
	CHECK_EQ(scan.valid_smrs, 1u);
	CHECK_EQ(scan.matching_smrs, 0u);
	CHECK_EQ(scan.free_smr, 0);
	CHECK_EQ(scan.free_cb, 0);

	/* All SMRs valid and all CBs busy leaves no free slot. */
	CHECK_EQ(gta4l_wifi_smmu_scan_init(&scan, 0u, 0x00000001u, 0x50000001u,
	    0u), GTA4L_WIFI_OK);
	gta4l_wifi_smmu_scan_smr(&scan, 0u, 0x80000120u, 0u);
	gta4l_wifi_smmu_scan_cb(&scan, 0u, 0x00010000u, 0u, 0u);
	gta4l_wifi_smmu_scan_finish(&scan);
	CHECK_EQ(scan.free_smr, -1);
	CHECK_EQ(scan.free_cb, -1);

	/* Out-of-range numcb or context-bank layout is rejected. */
	CHECK_EQ(gta4l_wifi_smmu_scan_init(&scan, 0u, 0x4c017e32u, 0x500000ffu,
	    0u), GTA4L_WIFI_OK);
	CHECK_EQ(scan.layout_valid, 0u);
	CHECK_EQ(scan.free_cb, -1);
	CHECK_EQ(gta4l_wifi_smmu_scan_init(&scan, 0u, 0x4c017e32u, 0x50000030u,
	    0u), GTA4L_WIFI_OK);
	CHECK_EQ(scan.layout_valid, 1u);
	CHECK_EQ(gta4l_wifi_smmu_scan_init(&scan, 0u, 0x4c017e32u, 0x70000030u,
	    0u), GTA4L_WIFI_OK);
	CHECK_EQ(scan.layout_valid, 0u);
	CHECK_EQ(gta4l_wifi_smmu_scan_init(&scan, 0u, 0x4c017e32u, 0x80000030u,
	    0u), GTA4L_WIFI_OK);
	CHECK_EQ(scan.pgshift, 16u);
	CHECK_EQ(scan.layout_valid, 0u);
	CHECK_EQ(gta4l_wifi_smmu_scan_init(NULL, 0u, 0u, 0u, 0u),
	    GTA4L_WIFI_FORMAT);
	/* Index bounds and null scans do not write. */
	CHECK_EQ(gta4l_wifi_smmu_scan_init(&scan, 0u, 1u, 0x50000001u, 0u),
	    GTA4L_WIFI_OK);
	gta4l_wifi_smmu_scan_smr(&scan, 1u, 0x80000120u, 0u);
	gta4l_wifi_smmu_scan_cb(&scan, 1u, 0u, 0u, 0u);
	CHECK_EQ(scan.valid_smrs, 0u);
	CHECK_EQ(scan.cb_scanned, 0u);
	gta4l_wifi_smmu_scan_smr(NULL, 0u, 0u, 0u);
	gta4l_wifi_smmu_scan_cb(NULL, 0u, 0u, 0u, 0u);
	gta4l_wifi_smmu_scan_finish(NULL);
	CHECK_EQ(gta4l_wifi_smmu_scan_cb_base(NULL, 0u), 0u);
}

static uint32_t
fuzz_next(uint32_t *state)
{
	uint32_t value = *state;

	value ^= value << 13;
	value ^= value >> 17;
	value ^= value << 5;
	*state = value;
	return value;
}

/* Deterministic malformed-input sweep under ASan/UBSan. */
static void
test_fuzz(void)
{
	uint32_t rng = 0x13579bdfu;
	uint8_t data[256];
	struct gta4l_wifi_glink_header glink;
	const uint8_t *payload = NULL;
	size_t payload_length = 0;
	struct gta4l_wifi_qrtr_header qrtr;
	struct gta4l_wifi_qmi_message qmi;
	struct gta4l_wifi_smem_layout layout;
	struct gta4l_wifi_smem_item item;
	struct gta4l_wifi_smp2p_state smp;
	struct smem_buffer buffer;
	struct gta4l_wifi_smem_reader reader;
	unsigned int iteration;

	for (iteration = 0; iteration < 2000u; iteration++) {
		size_t length = fuzz_next(&rng) % sizeof(data);
		size_t i;
		int status;

		for (i = 0; i < length; i++) {
			data[i] = (uint8_t)fuzz_next(&rng);
		}
		status = gta4l_wifi_glink_parse(data, length, &glink,
		    &payload, &payload_length);
		if (status == GTA4L_WIFI_OK) {
			CHECK(length >= GTA4L_WIFI_GLINK_HEADER_SIZE);
			CHECK(payload_length == length -
			    GTA4L_WIFI_GLINK_HEADER_SIZE);
		}
		status = gta4l_wifi_qrtr_parse(data, length, &qrtr,
		    &payload, &payload_length);
		if (status == GTA4L_WIFI_OK) {
			CHECK(length >= GTA4L_WIFI_QRTR_HEADER_SIZE);
			CHECK(payload_length <=
			    length - GTA4L_WIFI_QRTR_HEADER_SIZE);
		}
		status = gta4l_wifi_qmi_parse(data, length, &qmi);
		if (status == GTA4L_WIFI_OK) {
			CHECK(length >= GTA4L_WIFI_QMI_HEADER_SIZE);
			CHECK(qmi.length == length -
			    GTA4L_WIFI_QMI_HEADER_SIZE);
		}
		/* Random QMI TLV lookup and capability parses. */
		if (gta4l_wifi_qmi_parse(data, length, &qmi) ==
		    GTA4L_WIFI_OK) {
			uint16_t remote_error = 0;
			uint16_t tlv_length = 0;
			struct gta4l_wifi_capability cap;

			(void)gta4l_wifi_qmi_tlv(&qmi, 0x10u, &payload,
			    &tlv_length);
			(void)gta4l_wifi_qmi_response(&qmi, qmi.transaction,
			    qmi.message_id, &remote_error);
			(void)gta4l_wifi_wlfw_parse_cap(&qmi, &cap);
		}
		/* Random bytes in the SMEM item parser. */
		memset(&buffer, 0, sizeof(buffer));
		buffer.data = data;
		buffer.bytes = (uint32_t)length;
		reader.context = &buffer;
		reader.bytes = (uint32_t)length;
		reader.read = smem_read_callback;
		if (length >= GTA4L_WIFI_SMEM_TOC_SIZE) {
			(void)gta4l_wifi_smem_parse_layout(&reader,
			    &layout);
		}
		item.offset = 0u;
		item.bytes = (uint32_t)length;
		(void)gta4l_wifi_smp2p_parse_inbound(&reader, &item,
		    &smp);
	}
	(void)smp;
	(void)layout;
}

static void
print_pin_manifest(void)
{
	size_t i;
	size_t j;

	for (i = 0; i < gta4l_wifi_firmware_pin_count; i++) {
		printf("%s %u ", gta4l_wifi_firmware_pins[i].name,
		    gta4l_wifi_firmware_pins[i].bytes);
		for (j = 0; j < 32u; j++) {
			printf("%02x", gta4l_wifi_firmware_pins[i].sha256[j]);
		}
		printf("\n");
	}
}

int
main(int argc, char **argv)
{
	if (argc > 1 && strcmp(argv[1], "--pin-hex") == 0) {
		print_pin_manifest();
		return 0;
	}
	test_smem();
	test_rpm();
	test_glink_qrtr();
	test_qmi_wlfw();
	test_wlfw_state();
	test_smmu();
	test_scm_pas();
	test_glink_descriptor();
	test_smmu_scan();
	test_sha_and_pins();
	test_fuzz();
	printf("PASS gta4l wifi core (%u checks)\n", checks);
	return 0;
}
