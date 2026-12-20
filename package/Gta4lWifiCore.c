/* SPDX-License-Identifier: BSD-2-Clause-Patent */
/*
 * Portable gta4l WCN3990 control-plane core.
 *
 * Wire layouts are verified from the pinned SM6115 source references in
 * docs/wifi-w0-audit.md. This file has no kernel headers, no allocation and
 * no hardware access.
 */
#include "Gta4lWifiCore.h"

#include <string.h>

#define WIFI_U32_MAX 0xffffffffu
#define WIFI_ALIGN4(value) (((value) + 3u) & ~3u)

static uint16_t
wifi_get16(const uint8_t *p)
{
	return (uint16_t)(p[0] | ((uint16_t)p[1] << 8));
}

static uint32_t
wifi_get32(const uint8_t *p)
{
	return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
	    ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static void
wifi_put16(uint8_t *p, uint16_t value)
{
	p[0] = (uint8_t)value;
	p[1] = (uint8_t)(value >> 8);
}

static void
wifi_put32(uint8_t *p, uint32_t value)
{
	p[0] = (uint8_t)value;
	p[1] = (uint8_t)(value >> 8);
	p[2] = (uint8_t)(value >> 16);
	p[3] = (uint8_t)(value >> 24);
}

static void
wifi_put64(uint8_t *p, uint64_t value)
{
	wifi_put32(p, (uint32_t)value);
	wifi_put32(p + 4, (uint32_t)(value >> 32));
}

static int
wifi_span(uint32_t limit, uint32_t offset, uint32_t length)
{
	return offset <= limit && length <= limit - offset;
}

/* ---- SMEM v12 restricted parser --------------------------------------- */
static int
wifi_smem_read(const struct gta4l_wifi_smem_reader *reader, uint32_t offset,
    void *destination, uint32_t length)
{
	if (reader == NULL || reader->read == NULL || destination == NULL ||
	    !wifi_span(reader->bytes, offset, length)) {
		return GTA4L_WIFI_BOUNDS;
	}
	return reader->read(reader->context, offset, destination, length) ?
	    GTA4L_WIFI_IO : GTA4L_WIFI_OK;
}

int
gta4l_wifi_smem_parse_layout(const struct gta4l_wifi_smem_reader *reader,
    struct gta4l_wifi_smem_layout *layout)
{
	uint8_t toc_header[32];
	uint8_t entry[48];
	uint8_t part[20];
	uint32_t toc;
	uint32_t count;
	uint32_t i;
	int status;

	if (reader == NULL || layout == NULL || reader->bytes < 4096u) {
		return GTA4L_WIFI_BOUNDS;
	}
	memset(layout, 0, sizeof(*layout));
	toc = reader->bytes - GTA4L_WIFI_SMEM_TOC_SIZE;
	status = wifi_smem_read(reader, toc, toc_header, sizeof(toc_header));
	if (status != GTA4L_WIFI_OK) {
		return status;
	}
	if (wifi_get32(toc_header) != 0x434f5424u ||
	    wifi_get32(toc_header + 4) != 1u) {
		return GTA4L_WIFI_UNSUPPORTED;
	}
	count = wifi_get32(toc_header + 8);
	if (count > (GTA4L_WIFI_SMEM_TOC_SIZE - 32u) / 48u) {
		return GTA4L_WIFI_FORMAT;
	}
	layout->count = count;
	for (i = 0; i < count; i++) {
		uint16_t host0;
		uint16_t host1;
		uint32_t offset;
		uint32_t bytes;
		uint32_t cacheline;
		int global;
		int modem;
		struct gta4l_wifi_smem_partition partition;

		status = wifi_smem_read(reader, toc + 32u + i * 48u, entry,
		    sizeof(entry));
		if (status != GTA4L_WIFI_OK) {
			return status;
		}
		host0 = wifi_get16(entry + 12);
		host1 = wifi_get16(entry + 14);
		global = host0 == GTA4L_WIFI_SMEM_HOST_GLOBAL &&
		    host1 == GTA4L_WIFI_SMEM_HOST_GLOBAL;
		modem = (host0 == GTA4L_WIFI_SMEM_HOST_APPS &&
		    host1 == GTA4L_WIFI_SMEM_HOST_MODEM) ||
		    (host1 == GTA4L_WIFI_SMEM_HOST_APPS &&
		    host0 == GTA4L_WIFI_SMEM_HOST_MODEM);
		if (!global && !modem) {
			continue;
		}
		offset = wifi_get32(entry);
		bytes = wifi_get32(entry + 4);
		cacheline = wifi_get32(entry + 16);
		if (offset == 0u && bytes == 0u) {
			continue;
		}
		if (offset == 0u || bytes < 32u || (offset & 3u) != 0u ||
		    (bytes & 3u) != 0u || !wifi_span(toc, offset, bytes) ||
		    cacheline < 4u || cacheline > 4096u ||
		    (cacheline & (cacheline - 1u)) != 0u) {
			return GTA4L_WIFI_FORMAT;
		}
		status = wifi_smem_read(reader, offset, part, sizeof(part));
		if (status != GTA4L_WIFI_OK) {
			return status;
		}
		if (wifi_get32(part) != 0x54525024u ||
		    wifi_get16(part + 4) != host0 ||
		    wifi_get16(part + 6) != host1 ||
		    wifi_get32(part + 8) != bytes) {
			return GTA4L_WIFI_FORMAT;
		}
		memset(&partition, 0, sizeof(partition));
		partition.offset = offset;
		partition.bytes = bytes;
		partition.uncached = wifi_get32(part + 12);
		partition.cached = wifi_get32(part + 16);
		partition.cacheline = cacheline;
		partition.host0 = host0;
		partition.host1 = host1;
		if (partition.uncached < 32u ||
		    partition.uncached > partition.cached ||
		    partition.cached > partition.bytes) {
			return GTA4L_WIFI_FORMAT;
		}
		if (global) {
			if (layout->has_global) {
				return GTA4L_WIFI_FORMAT;
			}
			layout->global = partition;
			layout->has_global = 1u;
		} else {
			if (layout->has_modem) {
				return GTA4L_WIFI_FORMAT;
			}
			layout->modem = partition;
			layout->has_modem = 1u;
		}
	}
	if (layout->has_global && layout->has_modem) {
		uint32_t global_end = layout->global.offset + layout->global.bytes;
		uint32_t modem_end = layout->modem.offset + layout->modem.bytes;

		if (layout->global.offset < modem_end &&
		    layout->modem.offset < global_end) {
			return GTA4L_WIFI_FORMAT;
		}
	}
	return GTA4L_WIFI_OK;
}

static int
wifi_smem_select_partition(const struct gta4l_wifi_smem_layout *layout,
    uint16_t host0, uint16_t host1,
    const struct gta4l_wifi_smem_partition **partition)
{
	int global = host0 == GTA4L_WIFI_SMEM_HOST_GLOBAL &&
	    host1 == GTA4L_WIFI_SMEM_HOST_GLOBAL;
	int modem = (host0 == GTA4L_WIFI_SMEM_HOST_APPS &&
	    host1 == GTA4L_WIFI_SMEM_HOST_MODEM) ||
	    (host1 == GTA4L_WIFI_SMEM_HOST_APPS &&
	    host0 == GTA4L_WIFI_SMEM_HOST_MODEM);

	if (global) {
		if (!layout->has_global) {
			return GTA4L_WIFI_ABSENT;
		}
		*partition = &layout->global;
		return GTA4L_WIFI_OK;
	}
	if (modem) {
		if (!layout->has_modem) {
			return GTA4L_WIFI_ABSENT;
		}
		*partition = &layout->modem;
		return GTA4L_WIFI_OK;
	}
	return GTA4L_WIFI_UNSUPPORTED;
}

int
gta4l_wifi_smem_find_item(const struct gta4l_wifi_smem_reader *reader,
    const struct gta4l_wifi_smem_layout *layout, uint16_t host0,
    uint16_t host1, uint16_t item, struct gta4l_wifi_smem_item *found)
{
	const struct gta4l_wifi_smem_partition *partition;
	uint8_t header[16];
	uint32_t cacheline;
	uint32_t stride;
	uint32_t offset;
	int status;

	if (reader == NULL || layout == NULL || found == NULL) {
		return GTA4L_WIFI_FORMAT;
	}
	memset(found, 0, sizeof(*found));
	status = wifi_smem_select_partition(layout, host0, host1, &partition);
	if (status != GTA4L_WIFI_OK) {
		return status;
	}
	if (partition->cacheline < 4u || partition->cacheline > 4096u ||
	    (partition->cacheline & (partition->cacheline - 1u)) != 0u ||
	    partition->uncached < 32u ||
	    partition->uncached > partition->cached ||
	    partition->cached > partition->bytes ||
	    !wifi_span(reader->bytes, partition->offset, partition->bytes)) {
		return GTA4L_WIFI_FORMAT;
	}
	/* Ascending private entries live before the uncached boundary. */
	for (offset = 32u; offset < partition->uncached;) {
		uint32_t bytes;
		uint16_t pad;
		uint16_t gap;

		if (!wifi_span(partition->uncached, offset, sizeof(header))) {
			return GTA4L_WIFI_FORMAT;
		}
		status = wifi_smem_read(reader, partition->offset + offset,
		    header, sizeof(header));
		if (status != GTA4L_WIFI_OK) {
			return status;
		}
		bytes = wifi_get32(header + 4);
		pad = wifi_get16(header + 8);
		gap = wifi_get16(header + 10);
		if (wifi_get16(header) != 0xa5a5u || pad > bytes ||
		    bytes > WIFI_U32_MAX - offset ||
		    !wifi_span(partition->uncached, offset + 16u, gap) ||
		    !wifi_span(partition->uncached, offset + 16u + gap, bytes)) {
			return GTA4L_WIFI_FORMAT;
		}
		if (wifi_get16(header + 2) == item) {
			found->offset = partition->offset + offset + 16u + gap;
			found->bytes = bytes - pad;
			return GTA4L_WIFI_OK;
		}
		offset += 16u + gap + bytes;
	}
	/* Cached entries are packed downward from the end of the partition. */
	cacheline = partition->cacheline;
	stride = (16u + cacheline - 1u) & ~(cacheline - 1u);
	if (stride == 0u || stride > partition->bytes) {
		return GTA4L_WIFI_FORMAT;
	}
	if (partition->bytes >= stride) {
		offset = partition->bytes - stride;
		while (offset > partition->cached) {
			uint32_t bytes;
			uint16_t pad;

			if (!wifi_span(partition->bytes, offset, stride)) {
				return GTA4L_WIFI_FORMAT;
			}
			status = wifi_smem_read(reader,
			    partition->offset + offset, header,
			    sizeof(header));
			if (status != GTA4L_WIFI_OK) {
				return status;
			}
			bytes = wifi_get32(header + 4);
			pad = wifi_get16(header + 8);
			if (wifi_get16(header) != 0xa5a5u || pad > bytes ||
			    bytes > offset || offset - bytes < partition->cached) {
				return GTA4L_WIFI_FORMAT;
			}
			if (wifi_get16(header + 2) == item) {
				found->offset = partition->offset + offset - bytes;
				found->bytes = bytes - pad;
				return GTA4L_WIFI_OK;
			}
			if (bytes + stride > offset) {
				break;
			}
			offset -= bytes + stride;
		}
	}
	return GTA4L_WIFI_ABSENT;
}

int
gta4l_wifi_smp2p_parse_inbound(const struct gta4l_wifi_smem_reader *reader,
    const struct gta4l_wifi_smem_item *item,
    struct gta4l_wifi_smp2p_state *state)
{
	uint8_t header[20];
	uint8_t entry[20];
	static const char slave_name[] = "slave-kernel";
	uint16_t total;
	uint16_t valid;
	uint16_t i;
	int status;

	if (reader == NULL || item == NULL || state == NULL ||
	    item->bytes < sizeof(header)) {
		return GTA4L_WIFI_FORMAT;
	}
	memset(state, 0, sizeof(*state));
	status = wifi_smem_read(reader, item->offset, header, sizeof(header));
	if (status != GTA4L_WIFI_OK) {
		return status;
	}
	if (wifi_get32(header) != 0x504d5324u || header[4] < 1u ||
	    header[4] > 2u ||
	    wifi_get16(header + 8) != GTA4L_WIFI_SMEM_HOST_MODEM ||
	    wifi_get16(header + 10) != GTA4L_WIFI_SMEM_HOST_APPS) {
		return GTA4L_WIFI_FORMAT;
	}
	total = wifi_get16(header + 12);
	valid = wifi_get16(header + 14);
	if (total > 16u || valid > total ||
	    item->bytes < 20u + 20u * (uint32_t)valid) {
		return GTA4L_WIFI_FORMAT;
	}
	state->version = header[4];
	state->features = wifi_get32(header + 4) >> 8;
	state->valid = valid;
	state->flags = wifi_get32(header + 16);
	for (i = 0; i < valid; i++) {
		size_t j;

		status = wifi_smem_read(reader,
		    item->offset + 20u + 20u * (uint32_t)i, entry,
		    sizeof(entry));
		if (status != GTA4L_WIFI_OK) {
			return status;
		}
		for (j = 0; j < sizeof(slave_name); j++) {
			if (entry[j] != (uint8_t)slave_name[j]) {
				break;
			}
		}
		if (j == sizeof(slave_name)) {
			state->has_slave = 1u;
			state->state = wifi_get32(entry + 16);
		}
	}
	return GTA4L_WIFI_OK;
}

/* ---- RPM-GLINK request serialization ---------------------------------- */
size_t
gta4l_wifi_rpm_build(uint8_t *out, size_t capacity, uint32_t msg_id,
    uint32_t state_flags, uint32_t resource_type, uint32_t resource_id,
    const struct gta4l_wifi_rpm_value *values, size_t count)
{
	size_t payload;
	size_t total;
	size_t i;

	if (out == NULL || values == NULL || count == 0u ||
	    count > GTA4L_WIFI_RPM_MAX_VALUES) {
		return 0u;
	}
	payload = count * 12u;
	total = 8u + 20u + payload;
	if (total >= GTA4L_WIFI_RPM_MAX_PACKET || total > capacity) {
		return 0u;
	}
	wifi_put32(out + 0, GTA4L_WIFI_RPM_SERVICE_REQUEST);
	wifi_put32(out + 4, (uint32_t)(20u + payload));
	wifi_put32(out + 8, msg_id);
	wifi_put32(out + 12, state_flags);
	wifi_put32(out + 16, resource_type);
	wifi_put32(out + 20, resource_id);
	wifi_put32(out + 24, (uint32_t)payload);
	for (i = 0; i < count; i++) {
		uint8_t *entry = out + 28u + i * 12u;

		wifi_put32(entry + 0, values[i].key);
		wifi_put32(entry + 4, 4u);
		wifi_put32(entry + 8, values[i].value);
	}
	return total;
}

/* ---- GLINK / QRTR / QMI framing --------------------------------------- */
size_t
gta4l_wifi_glink_build(uint8_t *out, size_t capacity,
    const struct gta4l_wifi_glink_header *header)
{
	if (out == NULL || header == NULL ||
	    capacity < GTA4L_WIFI_GLINK_HEADER_SIZE) {
		return 0u;
	}
	wifi_put16(out + 0, header->cmd);
	wifi_put16(out + 2, header->param1);
	wifi_put32(out + 4, header->param2);
	return GTA4L_WIFI_GLINK_HEADER_SIZE;
}

int
gta4l_wifi_glink_parse(const uint8_t *data, size_t length,
    struct gta4l_wifi_glink_header *header, const uint8_t **payload,
    size_t *payload_length)
{
	if (data == NULL || header == NULL || payload == NULL ||
	    payload_length == NULL || length < GTA4L_WIFI_GLINK_HEADER_SIZE) {
		return GTA4L_WIFI_FORMAT;
	}
	header->cmd = wifi_get16(data + 0);
	header->param1 = wifi_get16(data + 2);
	header->param2 = wifi_get32(data + 4);
	*payload = data + GTA4L_WIFI_GLINK_HEADER_SIZE;
	*payload_length = length - GTA4L_WIFI_GLINK_HEADER_SIZE;
	return GTA4L_WIFI_OK;
}

size_t
gta4l_wifi_qrtr_build(uint8_t *out, size_t capacity,
    const struct gta4l_wifi_qrtr_header *header, const uint8_t *payload,
    size_t payload_length)
{
	size_t padded;
	size_t total;

	if (out == NULL || header == NULL ||
	    (payload == NULL && payload_length != 0u) ||
	    payload_length > WIFI_U32_MAX ||
	    header->size != payload_length) {
		return 0u;
	}
	if (payload_length > SIZE_MAX - 3u) {
		return 0u;
	}
	padded = WIFI_ALIGN4(payload_length);
	if (padded > SIZE_MAX - GTA4L_WIFI_QRTR_HEADER_SIZE) {
		return 0u;
	}
	total = GTA4L_WIFI_QRTR_HEADER_SIZE + padded;
	if (total > capacity) {
		return 0u;
	}
	wifi_put32(out + 0, GTA4L_WIFI_QRTR_VERSION);
	wifi_put32(out + 4, header->type);
	wifi_put32(out + 8, header->src_node);
	wifi_put32(out + 12, header->src_port);
	wifi_put32(out + 16, header->confirm_rx);
	wifi_put32(out + 20, header->size);
	wifi_put32(out + 24, header->dst_node);
	wifi_put32(out + 28, header->dst_port);
	if (payload_length != 0u) {
		memcpy(out + GTA4L_WIFI_QRTR_HEADER_SIZE, payload,
		    payload_length);
	}
	if (padded != payload_length) {
		memset(out + GTA4L_WIFI_QRTR_HEADER_SIZE + payload_length, 0,
		    padded - payload_length);
	}
	return total;
}

int
gta4l_wifi_qrtr_parse(const uint8_t *data, size_t length,
    struct gta4l_wifi_qrtr_header *header, const uint8_t **payload,
    size_t *payload_length)
{
	uint32_t size;
	size_t padded;

	if (data == NULL || header == NULL || payload == NULL ||
	    payload_length == NULL ||
	    length < GTA4L_WIFI_QRTR_HEADER_SIZE) {
		return GTA4L_WIFI_FORMAT;
	}
	if (wifi_get32(data + 0) != GTA4L_WIFI_QRTR_VERSION) {
		return GTA4L_WIFI_FORMAT;
	}
	size = wifi_get32(data + 20);
	if (size > WIFI_U32_MAX - 3u) {
		return GTA4L_WIFI_FORMAT;
	}
	padded = WIFI_ALIGN4((size_t)size);
	if (padded > SIZE_MAX - GTA4L_WIFI_QRTR_HEADER_SIZE ||
	    length != GTA4L_WIFI_QRTR_HEADER_SIZE + padded) {
		return GTA4L_WIFI_FORMAT;
	}
	header->type = wifi_get32(data + 4);
	if (header->type < GTA4L_WIFI_QRTR_TYPE_DATA ||
	    header->type > GTA4L_WIFI_QRTR_TYPE_DEL_LOOKUP) {
		return GTA4L_WIFI_FORMAT;
	}
	header->src_node = wifi_get32(data + 8);
	header->src_port = wifi_get32(data + 12);
	header->confirm_rx = wifi_get32(data + 16);
	header->size = size;
	header->dst_node = wifi_get32(data + 24);
	header->dst_port = wifi_get32(data + 28);
	*payload = data + GTA4L_WIFI_QRTR_HEADER_SIZE;
	*payload_length = (size_t)size;
	return GTA4L_WIFI_OK;
}

int
gta4l_wifi_qrtr_parse_server(const uint8_t *data, size_t length,
    uint32_t *service, uint32_t *version, uint32_t *instance, uint32_t *node,
    uint32_t *port, int *up)
{
	struct gta4l_wifi_qrtr_header header;
	const uint8_t *payload = NULL;
	size_t payload_length = 0;
	int status;

	if (service == NULL || version == NULL || instance == NULL ||
	    node == NULL || port == NULL || up == NULL) {
		return GTA4L_WIFI_FORMAT;
	}
	status = gta4l_wifi_qrtr_parse(data, length, &header, &payload,
	    &payload_length);
	if (status != GTA4L_WIFI_OK) {
		return status;
	}
	if ((header.type != GTA4L_WIFI_QRTR_TYPE_NEW_SERVER &&
	    header.type != GTA4L_WIFI_QRTR_TYPE_DEL_SERVER) ||
	    payload_length != GTA4L_WIFI_QRTR_CTRL_SIZE ||
	    wifi_get32(payload) != header.type) {
		return GTA4L_WIFI_FORMAT;
	}
	*service = wifi_get32(payload + 4);
	*version = wifi_get32(payload + 8) & 0xffu;
	*instance = wifi_get32(payload + 8) >> 8;
	*node = wifi_get32(payload + 12);
	*port = wifi_get32(payload + 16);
	*up = header.type == GTA4L_WIFI_QRTR_TYPE_NEW_SERVER;
	return GTA4L_WIFI_OK;
}

void
gta4l_wifi_qmi_begin(struct gta4l_wifi_qmi_builder *builder, uint8_t *data,
    size_t capacity, uint8_t type, uint16_t transaction,
    uint16_t message_id)
{
	if (builder == NULL) {
		return;
	}
	builder->data = data;
	builder->capacity = capacity;
	builder->used = 0u;
	builder->error = 1;
	if (data == NULL || capacity < GTA4L_WIFI_QMI_HEADER_SIZE) {
		return;
	}
	data[0] = type;
	wifi_put16(data + 1, transaction);
	wifi_put16(data + 3, message_id);
	wifi_put16(data + 5, 0u);
	builder->used = GTA4L_WIFI_QMI_HEADER_SIZE;
	builder->error = 0;
}

void
gta4l_wifi_qmi_add_tlv(struct gta4l_wifi_qmi_builder *builder, uint8_t tag,
    const uint8_t *data, uint16_t length)
{
	size_t tlv_bytes;

	if (builder == NULL || builder->error != 0) {
		return;
	}
	if ((length != 0u && data == NULL) ||
	    builder->used > builder->capacity) {
		builder->error = 1;
		return;
	}
	tlv_bytes = 3u + (size_t)length;
	if (tlv_bytes > builder->capacity - builder->used ||
	    builder->used - GTA4L_WIFI_QMI_HEADER_SIZE + tlv_bytes >
	    UINT16_MAX) {
		builder->error = 1;
		return;
	}
	builder->data[builder->used] = tag;
	wifi_put16(builder->data + builder->used + 1, length);
	if (length != 0u) {
		memcpy(builder->data + builder->used + 3u, data, length);
	}
	builder->used += tlv_bytes;
}

void
gta4l_wifi_qmi_add_u8(struct gta4l_wifi_qmi_builder *builder, uint8_t tag,
    uint8_t value)
{
	gta4l_wifi_qmi_add_tlv(builder, tag, &value, 1u);
}

void
gta4l_wifi_qmi_add_u16(struct gta4l_wifi_qmi_builder *builder, uint8_t tag,
    uint16_t value)
{
	uint8_t bytes[2];

	wifi_put16(bytes, value);
	gta4l_wifi_qmi_add_tlv(builder, tag, bytes, sizeof(bytes));
}

void
gta4l_wifi_qmi_add_u32(struct gta4l_wifi_qmi_builder *builder, uint8_t tag,
    uint32_t value)
{
	uint8_t bytes[4];

	wifi_put32(bytes, value);
	gta4l_wifi_qmi_add_tlv(builder, tag, bytes, sizeof(bytes));
}

void
gta4l_wifi_qmi_add_u64(struct gta4l_wifi_qmi_builder *builder, uint8_t tag,
    uint64_t value)
{
	uint8_t bytes[8];

	wifi_put64(bytes, value);
	gta4l_wifi_qmi_add_tlv(builder, tag, bytes, sizeof(bytes));
}

size_t
gta4l_wifi_qmi_finish(struct gta4l_wifi_qmi_builder *builder)
{
	size_t payload;

	if (builder == NULL || builder->error != 0 ||
	    builder->used < GTA4L_WIFI_QMI_HEADER_SIZE ||
	    builder->used - GTA4L_WIFI_QMI_HEADER_SIZE > UINT16_MAX) {
		return 0u;
	}
	payload = builder->used - GTA4L_WIFI_QMI_HEADER_SIZE;
	wifi_put16(builder->data + 5, (uint16_t)payload);
	return builder->used;
}

int
gta4l_wifi_qmi_parse(const uint8_t *data, size_t length,
    struct gta4l_wifi_qmi_message *message)
{
	uint32_t offset;
	uint16_t tlv_length;

	if (data == NULL || message == NULL ||
	    length < GTA4L_WIFI_QMI_HEADER_SIZE ||
	    length - GTA4L_WIFI_QMI_HEADER_SIZE > UINT16_MAX) {
		return GTA4L_WIFI_FORMAT;
	}
	if (data[0] != GTA4L_WIFI_QMI_REQUEST &&
	    data[0] != GTA4L_WIFI_QMI_RESPONSE &&
	    data[0] != GTA4L_WIFI_QMI_INDICATION) {
		return GTA4L_WIFI_FORMAT;
	}
	tlv_length = wifi_get16(data + 5);
	if (length - GTA4L_WIFI_QMI_HEADER_SIZE != tlv_length) {
		return GTA4L_WIFI_FORMAT;
	}
	for (offset = 0; offset < tlv_length;) {
		uint16_t size;

		if (!wifi_span(tlv_length, offset, 3u)) {
			return GTA4L_WIFI_FORMAT;
		}
		size = wifi_get16(data + GTA4L_WIFI_QMI_HEADER_SIZE +
		    offset + 1u);
		if (!wifi_span(tlv_length, offset + 3u, size)) {
			return GTA4L_WIFI_FORMAT;
		}
		offset += 3u + size;
	}
	message->type = data[0];
	message->transaction = wifi_get16(data + 1);
	message->message_id = wifi_get16(data + 3);
	message->length = tlv_length;
	message->tlvs = data + GTA4L_WIFI_QMI_HEADER_SIZE;
	return GTA4L_WIFI_OK;
}

int
gta4l_wifi_qmi_tlv(const struct gta4l_wifi_qmi_message *message, uint8_t tag,
    const uint8_t **data, uint16_t *length)
{
	uint32_t offset;
	int found = 0;

	if (message == NULL || data == NULL || length == NULL ||
	    (message->tlvs == NULL && message->length != 0u)) {
		return GTA4L_WIFI_FORMAT;
	}
	for (offset = 0; offset < message->length;) {
		uint16_t size;

		if (!wifi_span(message->length, offset, 3u)) {
			return GTA4L_WIFI_FORMAT;
		}
		size = wifi_get16(message->tlvs + offset + 1u);
		if (!wifi_span(message->length, offset + 3u, size)) {
			return GTA4L_WIFI_FORMAT;
		}
		if (message->tlvs[offset] == tag) {
			if (found) {
				return GTA4L_WIFI_FORMAT;
			}
			*data = message->tlvs + offset + 3u;
			*length = size;
			found = 1;
		}
		offset += 3u + size;
	}
	return found ? GTA4L_WIFI_OK : GTA4L_WIFI_ABSENT;
}

int
gta4l_wifi_qmi_response(const struct gta4l_wifi_qmi_message *message,
    uint16_t transaction, uint16_t message_id, uint16_t *remote_error)
{
	const uint8_t *data = NULL;
	uint16_t length = 0;
	uint16_t result;
	uint16_t error;
	int status;

	if (message == NULL || remote_error == NULL) {
		return GTA4L_WIFI_FORMAT;
	}
	if (message->type != GTA4L_WIFI_QMI_RESPONSE ||
	    message->transaction != transaction ||
	    message->message_id != message_id) {
		return GTA4L_WIFI_FORMAT;
	}
	status = gta4l_wifi_qmi_tlv(message, 0x02u, &data, &length);
	if (status != GTA4L_WIFI_OK || length != 4u) {
		return GTA4L_WIFI_FORMAT;
	}
	result = wifi_get16(data + 0);
	error = wifi_get16(data + 2);
	if (result > 1u || (result == 0u && error != 0u)) {
		return GTA4L_WIFI_FORMAT;
	}
	*remote_error = error;
	return result != 0u ? GTA4L_WIFI_REMOTE : GTA4L_WIFI_OK;
}

/* ---- WLFW request builders and parsers -------------------------------- */
size_t
gta4l_wifi_wlfw_ind_register(uint8_t *out, size_t capacity,
    uint16_t transaction, uint32_t client_id, int fw_ready_enable,
    int msa_ready_enable, int pin_connect_enable)
{
	struct gta4l_wifi_qmi_builder builder;
	size_t length;

	gta4l_wifi_qmi_begin(&builder, out, capacity,
	    GTA4L_WIFI_QMI_REQUEST, transaction,
	    GTA4L_WIFI_WLFW_IND_REGISTER_REQ);
	if (fw_ready_enable) {
		gta4l_wifi_qmi_add_u8(&builder, 0x10u, 1u);
	}
	if (msa_ready_enable) {
		gta4l_wifi_qmi_add_u8(&builder, 0x13u, 1u);
	}
	if (pin_connect_enable) {
		gta4l_wifi_qmi_add_u8(&builder, 0x14u, 1u);
	}
	gta4l_wifi_qmi_add_u32(&builder, 0x15u, client_id);
	length = gta4l_wifi_qmi_finish(&builder);
	return length;
}

size_t
gta4l_wifi_wlfw_host_cap(uint8_t *out, size_t capacity,
    uint16_t transaction, uint32_t daemon_support)
{
	struct gta4l_wifi_qmi_builder builder;
	size_t length;

	gta4l_wifi_qmi_begin(&builder, out, capacity,
	    GTA4L_WIFI_QMI_REQUEST, transaction,
	    GTA4L_WIFI_WLFW_HOST_CAP_REQ);
	gta4l_wifi_qmi_add_u32(&builder, 0x10u, daemon_support);
	length = gta4l_wifi_qmi_finish(&builder);
	return length;
}

size_t
gta4l_wifi_wlfw_msa_info(uint8_t *out, size_t capacity,
    uint16_t transaction, uint64_t base, uint32_t size)
{
	struct gta4l_wifi_qmi_builder builder;
	size_t length;

	if (base != GTA4L_WIFI_MSA_BASE || size != GTA4L_WIFI_MSA_SIZE) {
		return 0u;
	}
	gta4l_wifi_qmi_begin(&builder, out, capacity,
	    GTA4L_WIFI_QMI_REQUEST, transaction,
	    GTA4L_WIFI_WLFW_MSA_INFO_REQ);
	gta4l_wifi_qmi_add_u64(&builder, 0x01u, base);
	gta4l_wifi_qmi_add_u32(&builder, 0x02u, size);
	length = gta4l_wifi_qmi_finish(&builder);
	return length;
}

size_t
gta4l_wifi_wlfw_msa_ready(uint8_t *out, size_t capacity,
    uint16_t transaction)
{
	struct gta4l_wifi_qmi_builder builder;

	gta4l_wifi_qmi_begin(&builder, out, capacity,
	    GTA4L_WIFI_QMI_REQUEST, transaction,
	    GTA4L_WIFI_WLFW_MSA_READY_REQ);
	return gta4l_wifi_qmi_finish(&builder);
}

static uint8_t *
wifi_qmi_reserve_tlv(struct gta4l_wifi_qmi_builder *builder, uint8_t tag,
    size_t payload_length)
{
	size_t total;

	if (builder == NULL || builder->error != 0 ||
	    payload_length > UINT16_MAX ||
	    builder->used > builder->capacity) {
		if (builder != NULL) {
			builder->error = 1;
		}
		return NULL;
	}
	total = 3u + payload_length;
	if (total > builder->capacity - builder->used ||
	    builder->used - GTA4L_WIFI_QMI_HEADER_SIZE + total >
	    UINT16_MAX) {
		builder->error = 1;
		return NULL;
	}
	builder->data[builder->used] = tag;
	wifi_put16(builder->data + builder->used + 1,
	    (uint16_t)payload_length);
	builder->used += total;
	return builder->data + builder->used - payload_length;
}

size_t
gta4l_wifi_wlfw_bdf_download(uint8_t *out, size_t capacity,
    uint16_t transaction, uint32_t total_size, uint32_t segment_id,
    const uint8_t *data, uint32_t length, int end)
{
	struct gta4l_wifi_qmi_builder builder;
	uint8_t *payload;
	uint8_t header[2];
	size_t result;

	if (length > GTA4L_WIFI_WLFW_MAX_DATA ||
	    (length != 0u && data == NULL) ||
	    total_size < length) {
		return 0u;
	}
	gta4l_wifi_qmi_begin(&builder, out, capacity,
	    GTA4L_WIFI_QMI_REQUEST, transaction,
	    GTA4L_WIFI_WLFW_BDF_DOWNLOAD_REQ);
	gta4l_wifi_qmi_add_u8(&builder, 0x01u, 1u); /* valid */
	gta4l_wifi_qmi_add_u32(&builder, 0x10u, 0u); /* file_id = 0 */
	gta4l_wifi_qmi_add_u32(&builder, 0x11u, total_size);
	gta4l_wifi_qmi_add_u32(&builder, 0x12u, segment_id);
	payload = wifi_qmi_reserve_tlv(&builder, 0x13u, 2u + (size_t)length);
	if (payload != NULL) {
		wifi_put16(header, (uint16_t)length);
		memcpy(payload, header, sizeof(header));
		if (length != 0u) {
			memcpy(payload + sizeof(header), data, length);
		}
	}
	gta4l_wifi_qmi_add_u8(&builder, 0x14u, end ? 1u : 0u);
	result = gta4l_wifi_qmi_finish(&builder);
	return result;
}

size_t
gta4l_wifi_wlfw_wlan_mode(uint8_t *out, size_t capacity,
    uint16_t transaction, uint32_t mode, int have_hw_debug,
    uint8_t hw_debug)
{
	struct gta4l_wifi_qmi_builder builder;
	size_t length;

	gta4l_wifi_qmi_begin(&builder, out, capacity,
	    GTA4L_WIFI_QMI_REQUEST, transaction,
	    GTA4L_WIFI_WLFW_WLAN_MODE_REQ);
	gta4l_wifi_qmi_add_u32(&builder, 0x01u, mode);
	if (have_hw_debug) {
		gta4l_wifi_qmi_add_u8(&builder, 0x10u, hw_debug);
	}
	length = gta4l_wifi_qmi_finish(&builder);
	return length;
}

static uint8_t *
wifi_qmi_array_tlv(struct gta4l_wifi_qmi_builder *builder, uint8_t tag,
    size_t count, size_t element_size)
{
	uint8_t *payload;
	size_t payload_length;

	if (count == 0u || count > 0xffu ||
	    element_size > WIFI_U32_MAX / count) {
		if (builder != NULL) {
			builder->error = 1;
		}
		return NULL;
	}
	payload_length = 1u + count * element_size;
	payload = wifi_qmi_reserve_tlv(builder, tag, payload_length);
	if (payload != NULL) {
		payload[0] = (uint8_t)count;
	}
	return payload == NULL ? NULL : payload + 1u;
}

size_t
gta4l_wifi_wlfw_wlan_cfg(uint8_t *out, size_t capacity,
    uint16_t transaction, const struct gta4l_wifi_wlan_cfg *config)
{
	struct gta4l_wifi_qmi_builder builder;
	uint8_t *array;
	size_t i;
	size_t length;

	if (config == NULL ||
	    config->tgt_count > GTA4L_WIFI_WLFW_MAX_CE ||
	    config->svc_count > GTA4L_WIFI_WLFW_MAX_SVC ||
	    config->shadow_count > GTA4L_WIFI_WLFW_MAX_SHADOW ||
	    config->shadow_v2_count > GTA4L_WIFI_WLFW_MAX_SHADOW_V2 ||
	    (config->tgt_count != 0u && config->tgt == NULL) ||
	    (config->svc_count != 0u && config->svc == NULL) ||
	    (config->shadow_count != 0u && config->shadow == NULL) ||
	    (config->shadow_v2_count != 0u && config->shadow_v2 == NULL)) {
		return 0u;
	}
	gta4l_wifi_qmi_begin(&builder, out, capacity,
	    GTA4L_WIFI_QMI_REQUEST, transaction,
	    GTA4L_WIFI_WLFW_WLAN_CFG_REQ);
	if (config->tgt_count != 0u) {
		array = wifi_qmi_array_tlv(&builder, 0x11u, config->tgt_count,
		    20u);
		if (array != NULL) {
			for (i = 0; i < config->tgt_count; i++) {
				uint8_t *entry = array + i * 20u;

				wifi_put32(entry + 0, config->tgt[i].pipe_num);
				wifi_put32(entry + 4, config->tgt[i].pipe_dir);
				wifi_put32(entry + 8, config->tgt[i].nentries);
				wifi_put32(entry + 12,
				    config->tgt[i].nbytes_max);
				wifi_put32(entry + 16, config->tgt[i].flags);
			}
		}
	}
	if (config->svc_count != 0u) {
		array = wifi_qmi_array_tlv(&builder, 0x12u, config->svc_count,
		    12u);
		if (array != NULL) {
			for (i = 0; i < config->svc_count; i++) {
				uint8_t *entry = array + i * 12u;

				wifi_put32(entry + 0,
				    config->svc[i].service_id);
				wifi_put32(entry + 4, config->svc[i].pipe_dir);
				wifi_put32(entry + 8, config->svc[i].pipe_num);
			}
		}
	}
	if (config->shadow_count != 0u) {
		array = wifi_qmi_array_tlv(&builder, 0x13u,
		    config->shadow_count, 4u);
		if (array != NULL) {
			for (i = 0; i < config->shadow_count; i++) {
				uint8_t *entry = array + i * 4u;

				wifi_put16(entry + 0, config->shadow[i].id);
				wifi_put16(entry + 2, config->shadow[i].offset);
			}
		}
	}
	if (config->shadow_v2_count != 0u) {
		array = wifi_qmi_array_tlv(&builder, 0x14u,
		    config->shadow_v2_count, 4u);
		if (array != NULL) {
			for (i = 0; i < config->shadow_v2_count; i++) {
				wifi_put32(array + i * 4u,
				    config->shadow_v2[i]);
			}
		}
	}
	length = gta4l_wifi_qmi_finish(&builder);
	return length;
}

int
gta4l_wifi_wlfw_parse_cap(const struct gta4l_wifi_qmi_message *message,
    struct gta4l_wifi_capability *capability)
{
	const uint8_t *data = NULL;
	uint16_t length = 0;
	uint16_t remote_error = 0;
	int status;

	if (message == NULL || capability == NULL) {
		return GTA4L_WIFI_FORMAT;
	}
	memset(capability, 0, sizeof(*capability));
	status = gta4l_wifi_qmi_response(message, message->transaction,
	    GTA4L_WIFI_WLFW_CAP_REQ, &remote_error);
	if (status != GTA4L_WIFI_OK) {
		return status;
	}
	status = gta4l_wifi_qmi_tlv(message, 0x10u, &data, &length);
	if (status == GTA4L_WIFI_OK) {
		if (length != 8u) {
			return GTA4L_WIFI_FORMAT;
		}
		capability->chip_info_valid = 1u;
		capability->chip_id = wifi_get32(data + 0);
		capability->chip_family = wifi_get32(data + 4);
	} else if (status != GTA4L_WIFI_ABSENT) {
		return status;
	}
	status = gta4l_wifi_qmi_tlv(message, 0x11u, &data, &length);
	if (status == GTA4L_WIFI_OK) {
		if (length != 4u) {
			return GTA4L_WIFI_FORMAT;
		}
		capability->board_info_valid = 1u;
		capability->board_id = wifi_get32(data);
	} else if (status != GTA4L_WIFI_ABSENT) {
		return status;
	}
	status = gta4l_wifi_qmi_tlv(message, 0x12u, &data, &length);
	if (status == GTA4L_WIFI_OK) {
		if (length != 4u) {
			return GTA4L_WIFI_FORMAT;
		}
		capability->soc_info_valid = 1u;
		capability->soc_id = wifi_get32(data);
	} else if (status != GTA4L_WIFI_ABSENT) {
		return status;
	}
	status = gta4l_wifi_qmi_tlv(message, 0x13u, &data, &length);
	if (status == GTA4L_WIFI_OK) {
		uint8_t string_length;

		if (length < 5u) {
			return GTA4L_WIFI_FORMAT;
		}
		string_length = data[4];
		if (length != 5u + string_length ||
		    string_length >= sizeof(capability->fw_build_timestamp)) {
			return GTA4L_WIFI_FORMAT;
		}
		capability->fw_version_valid = 1u;
		capability->fw_version = wifi_get32(data + 0);
		memcpy(capability->fw_build_timestamp, data + 5,
		    string_length);
		capability->fw_build_timestamp[string_length] = '\0';
	} else if (status != GTA4L_WIFI_ABSENT) {
		return status;
	}
	status = gta4l_wifi_qmi_tlv(message, 0x14u, &data, &length);
	if (status == GTA4L_WIFI_OK) {
		if (length >= sizeof(capability->fw_build_id)) {
			return GTA4L_WIFI_FORMAT;
		}
		capability->fw_build_id_valid = 1u;
		memcpy(capability->fw_build_id, data, length);
		capability->fw_build_id[length] = '\0';
	} else if (status != GTA4L_WIFI_ABSENT) {
		return status;
	}
	status = gta4l_wifi_qmi_tlv(message, 0x15u, &data, &length);
	if (status == GTA4L_WIFI_OK) {
		if (length != 1u) {
			return GTA4L_WIFI_FORMAT;
		}
		capability->num_macs_valid = 1u;
		capability->num_macs = data[0];
	} else if (status != GTA4L_WIFI_ABSENT) {
		return status;
	}
	return GTA4L_WIFI_OK;
}

void
gta4l_wifi_wlfw_state_init(struct gta4l_wifi_wlfw_state *state)
{
	if (state == NULL) {
		return;
	}
	state->phase = GTA4L_WIFI_WLFW_PHASE_IDLE;
	state->failed = 0u;
}

uint16_t
gta4l_wifi_wlfw_next_request(const struct gta4l_wifi_wlfw_state *state)
{
	if (state == NULL || state->failed != 0u) {
		return 0u;
	}
	switch (state->phase) {
	case GTA4L_WIFI_WLFW_PHASE_REGISTER:
		return GTA4L_WIFI_WLFW_IND_REGISTER_REQ;
	case GTA4L_WIFI_WLFW_PHASE_HOST_CAP:
		return GTA4L_WIFI_WLFW_HOST_CAP_REQ;
	case GTA4L_WIFI_WLFW_PHASE_MSA_INFO:
		return GTA4L_WIFI_WLFW_MSA_INFO_REQ;
	case GTA4L_WIFI_WLFW_PHASE_MSA_READY:
		return GTA4L_WIFI_WLFW_MSA_READY_REQ;
	case GTA4L_WIFI_WLFW_PHASE_CAP:
		return GTA4L_WIFI_WLFW_CAP_REQ;
	case GTA4L_WIFI_WLFW_PHASE_BDF:
		return GTA4L_WIFI_WLFW_BDF_DOWNLOAD_REQ;
	case GTA4L_WIFI_WLFW_PHASE_CAL_REPORT:
		return GTA4L_WIFI_WLFW_CAL_REPORT_REQ;
	case GTA4L_WIFI_WLFW_PHASE_WLAN_CFG:
		return GTA4L_WIFI_WLFW_WLAN_CFG_REQ;
	case GTA4L_WIFI_WLFW_PHASE_WLAN_MODE:
		return GTA4L_WIFI_WLFW_WLAN_MODE_REQ;
	default:
		return 0u;
	}
}

static int
wifi_wlfw_advance(struct gta4l_wifi_wlfw_state *state, uint8_t expected,
    uint8_t next)
{
	if (state->phase != expected) {
		state->phase = GTA4L_WIFI_WLFW_PHASE_FAILED;
		state->failed = 1u;
		return GTA4L_WIFI_FORMAT;
	}
	state->phase = next;
	return GTA4L_WIFI_OK;
}

int
gta4l_wifi_wlfw_event(struct gta4l_wifi_wlfw_state *state,
    enum gta4l_wifi_wlfw_event event)
{
	if (state == NULL) {
		return GTA4L_WIFI_FORMAT;
	}
	if (state->failed != 0u ||
	    state->phase == GTA4L_WIFI_WLFW_PHASE_FAILED) {
		return GTA4L_WIFI_FORMAT;
	}
	if (event == GTA4L_WIFI_WLFW_EV_FAILED) {
		state->phase = GTA4L_WIFI_WLFW_PHASE_FAILED;
		state->failed = 1u;
		return GTA4L_WIFI_OK;
	}
	switch (event) {
	case GTA4L_WIFI_WLFW_EV_SERVER_ARRIVE:
		return wifi_wlfw_advance(state, GTA4L_WIFI_WLFW_PHASE_IDLE,
		    GTA4L_WIFI_WLFW_PHASE_REGISTER);
	case GTA4L_WIFI_WLFW_EV_REGISTER_DONE:
		return wifi_wlfw_advance(state,
		    GTA4L_WIFI_WLFW_PHASE_REGISTER,
		    GTA4L_WIFI_WLFW_PHASE_HOST_CAP);
	case GTA4L_WIFI_WLFW_EV_SKIP_HOST_CAP:
	case GTA4L_WIFI_WLFW_EV_HOST_CAP_DONE:
		return wifi_wlfw_advance(state,
		    GTA4L_WIFI_WLFW_PHASE_HOST_CAP,
		    GTA4L_WIFI_WLFW_PHASE_MSA_INFO);
	case GTA4L_WIFI_WLFW_EV_MSA_INFO_DONE:
		return wifi_wlfw_advance(state,
		    GTA4L_WIFI_WLFW_PHASE_MSA_INFO,
		    GTA4L_WIFI_WLFW_PHASE_MSA_READY);
	case GTA4L_WIFI_WLFW_EV_MSA_READY_DONE:
		return wifi_wlfw_advance(state,
		    GTA4L_WIFI_WLFW_PHASE_MSA_READY,
		    GTA4L_WIFI_WLFW_PHASE_CAP);
	case GTA4L_WIFI_WLFW_EV_CAP_DONE:
		return wifi_wlfw_advance(state, GTA4L_WIFI_WLFW_PHASE_CAP,
		    GTA4L_WIFI_WLFW_PHASE_WAIT_MSA_READY_IND);
	case GTA4L_WIFI_WLFW_EV_MSA_READY_IND:
		return wifi_wlfw_advance(state,
		    GTA4L_WIFI_WLFW_PHASE_WAIT_MSA_READY_IND,
		    GTA4L_WIFI_WLFW_PHASE_BDF);
	case GTA4L_WIFI_WLFW_EV_BDF_DONE:
		return wifi_wlfw_advance(state, GTA4L_WIFI_WLFW_PHASE_BDF,
		    GTA4L_WIFI_WLFW_PHASE_CAL_REPORT);
	case GTA4L_WIFI_WLFW_EV_CAL_DONE:
		return wifi_wlfw_advance(state,
		    GTA4L_WIFI_WLFW_PHASE_CAL_REPORT,
		    GTA4L_WIFI_WLFW_PHASE_WAIT_FW_READY_IND);
	case GTA4L_WIFI_WLFW_EV_FW_READY_IND:
		return wifi_wlfw_advance(state,
		    GTA4L_WIFI_WLFW_PHASE_WAIT_FW_READY_IND,
		    GTA4L_WIFI_WLFW_PHASE_WLAN_CFG);
	case GTA4L_WIFI_WLFW_EV_WLAN_CFG_DONE:
		return wifi_wlfw_advance(state,
		    GTA4L_WIFI_WLFW_PHASE_WLAN_CFG,
		    GTA4L_WIFI_WLFW_PHASE_WLAN_MODE);
	case GTA4L_WIFI_WLFW_EV_WLAN_MODE_DONE:
		return wifi_wlfw_advance(state,
		    GTA4L_WIFI_WLFW_PHASE_WLAN_MODE,
		    GTA4L_WIFI_WLFW_PHASE_READY);
	default:
		state->phase = GTA4L_WIFI_WLFW_PHASE_FAILED;
		state->failed = 1u;
		return GTA4L_WIFI_FORMAT;
	}
}

/* ---- qsmmu-v500 stage-1 page table builder ---------------------------- */
int
gta4l_wifi_smmu_init(struct gta4l_wifi_smmu_tables *tables, uint64_t l1_pa,
    uint64_t l2_pa, const uint64_t l3_pa[GTA4L_WIFI_SMMU_L3_PAGES])
{
	uint64_t all[2u + GTA4L_WIFI_SMMU_L3_PAGES];
	size_t total = 2u + GTA4L_WIFI_SMMU_L3_PAGES;
	size_t i;
	size_t j;

	if (tables == NULL || l3_pa == NULL) {
		return GTA4L_WIFI_FORMAT;
	}
	all[0] = l1_pa;
	all[1] = l2_pa;
	for (i = 0; i < GTA4L_WIFI_SMMU_L3_PAGES; i++) {
		all[2u + i] = l3_pa[i];
	}
	for (i = 0; i < total; i++) {
		if (all[i] == 0u ||
		    (all[i] & (GTA4L_WIFI_SMMU_PAGE_SIZE - 1u)) != 0u ||
		    (all[i] & ~GTA4L_WIFI_SMMU_PTE_ADDR_MASK) != 0u) {
			return GTA4L_WIFI_FORMAT;
		}
		for (j = i + 1u; j < total; j++) {
			if (all[i] == all[j]) {
				return GTA4L_WIFI_FORMAT;
			}
		}
	}
	memset(tables, 0, sizeof(*tables));
	tables->l1_pa = l1_pa;
	tables->l2_pa = l2_pa;
	for (i = 0; i < GTA4L_WIFI_SMMU_L3_PAGES; i++) {
		tables->l3_pa[i] = l3_pa[i];
	}
	return GTA4L_WIFI_OK;
}

int
gta4l_wifi_smmu_map(struct gta4l_wifi_smmu_tables *tables, uint32_t iova_base,
    uint64_t pa_base, uint32_t bytes, uint32_t attr_index)
{
	uint64_t iova_end;
	uint64_t pa_end;
	uint32_t offset;
	uint32_t l1_index;

	if (tables == NULL || bytes == 0u ||
	    (bytes & (GTA4L_WIFI_SMMU_PAGE_SIZE - 1u)) != 0u ||
	    bytes > GTA4L_WIFI_SMMU_DMA_MAX_BYTES ||
	    (iova_base & (GTA4L_WIFI_SMMU_PAGE_SIZE - 1u)) != 0u ||
	    (pa_base & (GTA4L_WIFI_SMMU_PAGE_SIZE - 1u)) != 0u ||
	    attr_index > GTA4L_WIFI_SMMU_ATTR_INDEX_MASK ||
	    iova_base < GTA4L_WIFI_SMMU_IOVA_BASE) {
		return GTA4L_WIFI_FORMAT;
	}
	iova_end = (uint64_t)iova_base + bytes;
	if (iova_end > (uint64_t)GTA4L_WIFI_SMMU_IOVA_BASE +
	    GTA4L_WIFI_SMMU_DMA_MAX_BYTES) {
		return GTA4L_WIFI_FORMAT;
	}
	pa_end = pa_base + bytes;
	if (pa_end < pa_base || pa_end > 0x0001000000000000ull ||
	    (pa_base & ~GTA4L_WIFI_SMMU_PTE_ADDR_MASK) != 0u) {
		return GTA4L_WIFI_FORMAT;
	}
	l1_index = (uint32_t)(GTA4L_WIFI_SMMU_IOVA_BASE >> 30);
	if (l1_index >= 512u) {
		return GTA4L_WIFI_FORMAT;
	}
	tables->l1[l1_index] = (tables->l2_pa & GTA4L_WIFI_SMMU_PTE_ADDR_MASK) |
	    GTA4L_WIFI_SMMU_TABLE_DESCRIPTOR;
	for (offset = 0; offset < bytes; offset += GTA4L_WIFI_SMMU_PAGE_SIZE) {
		uint64_t iova = (uint64_t)iova_base + offset;
		uint64_t pa = pa_base + offset;
		uint32_t l2_index = (uint32_t)((iova >> 21) & 0x1ffu);
		uint32_t l3_page = (uint32_t)(
		    (iova - GTA4L_WIFI_SMMU_IOVA_BASE) / 0x00200000ull);
		uint32_t l3_index = (uint32_t)((iova >> 12) & 0x1ffu);
		uint64_t pte;

		if (l3_page >= GTA4L_WIFI_SMMU_L3_PAGES) {
			return GTA4L_WIFI_FORMAT;
		}
		tables->l2[l2_index] =
		    (tables->l3_pa[l3_page] & GTA4L_WIFI_SMMU_PTE_ADDR_MASK) |
		    GTA4L_WIFI_SMMU_TABLE_DESCRIPTOR;
		pte = (pa & GTA4L_WIFI_SMMU_PTE_ADDR_MASK) |
		    GTA4L_WIFI_SMMU_PTE_VALID |
		    GTA4L_WIFI_SMMU_PTE_TABLE_OR_PAGE |
		    GTA4L_WIFI_SMMU_PTE_AF |
		    GTA4L_WIFI_SMMU_PTE_SH_INNER |
		    GTA4L_WIFI_SMMU_PTE_AP_EL1_RW |
		    GTA4L_WIFI_SMMU_PTE_PXN | GTA4L_WIFI_SMMU_PTE_UXN |
		    ((uint64_t)attr_index << 2);
		tables->l3[l3_page][l3_index] = pte;
	}
	return GTA4L_WIFI_OK;
}

int
gta4l_wifi_smmu_translate(const struct gta4l_wifi_smmu_tables *tables,
    uint32_t iova, uint64_t *pa)
{
	uint64_t entry;
	uint64_t iova64 = iova;
	uint32_t l1_index;
	uint32_t l2_index;
	uint32_t l3_page;
	uint32_t l3_index;

	if (tables == NULL || pa == NULL ||
	    iova < GTA4L_WIFI_SMMU_IOVA_BASE ||
	    iova64 >= (uint64_t)GTA4L_WIFI_SMMU_IOVA_BASE +
	    GTA4L_WIFI_SMMU_DMA_MAX_BYTES) {
		return GTA4L_WIFI_BOUNDS;
	}
	l1_index = (uint32_t)(GTA4L_WIFI_SMMU_IOVA_BASE >> 30);
	entry = tables->l1[l1_index];
	if ((entry & GTA4L_WIFI_SMMU_TABLE_DESCRIPTOR) !=
	    GTA4L_WIFI_SMMU_TABLE_DESCRIPTOR ||
	    (entry & GTA4L_WIFI_SMMU_PTE_ADDR_MASK) != tables->l2_pa) {
		return GTA4L_WIFI_ABSENT;
	}
	l2_index = (uint32_t)((iova64 >> 21) & 0x1ffu);
	l3_page = (uint32_t)((iova64 - GTA4L_WIFI_SMMU_IOVA_BASE) /
	    0x00200000ull);
	if (l3_page >= GTA4L_WIFI_SMMU_L3_PAGES) {
		return GTA4L_WIFI_ABSENT;
	}
	entry = tables->l2[l2_index];
	if ((entry & GTA4L_WIFI_SMMU_TABLE_DESCRIPTOR) !=
	    GTA4L_WIFI_SMMU_TABLE_DESCRIPTOR ||
	    (entry & GTA4L_WIFI_SMMU_PTE_ADDR_MASK) !=
	    tables->l3_pa[l3_page]) {
		return GTA4L_WIFI_ABSENT;
	}
	l3_index = (uint32_t)((iova64 >> 12) & 0x1ffu);
	entry = tables->l3[l3_page][l3_index];
	if ((entry & GTA4L_WIFI_SMMU_PTE_VALID) == 0u) {
		return GTA4L_WIFI_ABSENT;
	}
	*pa = (entry & GTA4L_WIFI_SMMU_PTE_ADDR_MASK) | (iova & 0xfffu);
	return GTA4L_WIFI_OK;
}

/* ---- W1 read-only probe helpers --------------------------------------- */
uint64_t
gta4l_wifi_scm_function(uint32_t owner, uint32_t service, uint32_t command,
    int fast)
{
	uint64_t value = GTA4L_WIFI_SCM_SMC64 |
	    ((uint64_t)(owner & 0x3fu) << 24) |
	    ((uint64_t)(service & 0xffu) << 8) | (command & 0xffu);

	if (fast != 0) {
		value |= GTA4L_WIFI_SCM_FAST_CALL;
	}
	return value;
}

void
gta4l_wifi_scm_is_call_available(uint32_t service, uint32_t command,
    struct gta4l_wifi_scm_call *call)
{
	if (call == NULL) {
		return;
	}
	memset(call, 0, sizeof(*call));
	call->function = gta4l_wifi_scm_function(GTA4L_WIFI_SCM_OWNER_SIP,
	    GTA4L_WIFI_SCM_SVC_INFO, GTA4L_WIFI_SCM_INFO_IS_CALL_AVAIL, 1);
	call->arginfo = 1u;
	call->args[0] = ((uint64_t)GTA4L_WIFI_SCM_OWNER_SIP << 24) |
	    ((uint64_t)(service & 0xffu) << 8) | (command & 0xffu);
}

void
gta4l_wifi_scm_pas_supported(uint32_t pas_id,
    struct gta4l_wifi_scm_call *call)
{
	if (call == NULL) {
		return;
	}
	memset(call, 0, sizeof(*call));
	call->function = gta4l_wifi_scm_function(GTA4L_WIFI_SCM_OWNER_SIP,
	    GTA4L_WIFI_SCM_SVC_PIL, GTA4L_WIFI_SCM_PAS_IS_SUPPORTED, 0);
	call->arginfo = 1u;
	call->args[0] = pas_id;
}

int
gta4l_wifi_scm_result_supported(int64_t status, uint64_t result)
{
	return status == 0 && result != 0u;
}

int
gta4l_wifi_glink_descriptor_parse(const uint8_t *data, size_t length,
    uint32_t tx_bytes, uint32_t rx_bytes,
    struct gta4l_wifi_glink_descriptor *descriptor)
{
	if (data == NULL || descriptor == NULL ||
	    length < GTA4L_WIFI_GLINK_DESC_BYTES) {
		return GTA4L_WIFI_FORMAT;
	}
	memset(descriptor, 0, sizeof(*descriptor));
	descriptor->tx_tail = wifi_get32(data + 0);
	descriptor->tx_head = wifi_get32(data + 4);
	descriptor->rx_tail = wifi_get32(data + 8);
	descriptor->rx_head = wifi_get32(data + 12);
	descriptor->bounded = (tx_bytes != 0u && rx_bytes != 0u &&
	    descriptor->tx_tail < tx_bytes &&
	    descriptor->tx_head < tx_bytes &&
	    descriptor->rx_tail < rx_bytes &&
	    descriptor->rx_head < rx_bytes) ? 1u : 0u;
	return GTA4L_WIFI_OK;
}

int
gta4l_wifi_smmu_smr_matches(uint32_t smr, uint16_t sid)
{
	uint32_t mask;

	if ((smr & GTA4L_WIFI_SMMU_SMR_VALID) == 0u) {
		return 0;
	}
	mask = (smr >> GTA4L_WIFI_SMMU_SMR_MASK_SHIFT) &
	    GTA4L_WIFI_SMMU_SMR_ID_MASK;
	return ((((uint32_t)sid ^ smr) & ~mask &
	    GTA4L_WIFI_SMMU_SMR_ID_MASK) == 0u) ? 1 : 0;
}

int
gta4l_wifi_smmu_scan_init(struct gta4l_wifi_smmu_scan *scan,
    uint32_t scr0, uint32_t id0, uint32_t id1, uint32_t id2)
{
	uint32_t nsmrg;
	uint32_t numcb;
	uint32_t numpage;
	uint32_t pgshift;
	uint32_t gr1;
	uint32_t last_base;

	if (scan == NULL) {
		return GTA4L_WIFI_FORMAT;
	}
	memset(scan, 0, sizeof(*scan));
	scan->scr0 = scr0;
	scan->id0 = id0;
	scan->id1 = id1;
	scan->id2 = id2;
	scan->free_smr = -1;
	scan->free_cb = -1;
	scan->match_index = 0xffffffffu;
	nsmrg = id0 & GTA4L_WIFI_SMMU_ID0_NUMSMRG_MASK;
	if (nsmrg > GTA4L_WIFI_SMMU_MAX_STREAMS) {
		nsmrg = GTA4L_WIFI_SMMU_MAX_STREAMS;
	}
	numcb = id1 & GTA4L_WIFI_SMMU_ID1_NUMCB_MASK;
	pgshift = (id1 & GTA4L_WIFI_SMMU_ID1_PAGESIZE) != 0u ? 16u : 12u;
	numpage = 1u << (((id1 >> GTA4L_WIFI_SMMU_ID1_NUMPAGENDXB_SHIFT) &
	    GTA4L_WIFI_SMMU_ID1_NUMPAGENDXB_MASK) + 1u);
	gr1 = 1u << pgshift;
	scan->nsmrg = nsmrg;
	scan->numcb = numcb;
	scan->pgshift = pgshift;
	scan->numpage = numpage;
	scan->gr1_offset = gr1;
	scan->layout_valid = 0u;
	if (numcb == 0u || numcb > GTA4L_WIFI_SMMU_MAX_CB ||
	    nsmrg == 0u) {
		return GTA4L_WIFI_OK;
	}
	last_base = (numpage + numcb - 1u) << pgshift;
	if (last_base < (numpage << pgshift) ||
	    last_base + 0x100u > GTA4L_WIFI_SMMU_SIZE ||
	    gr1 + GTA4L_WIFI_SMMU_GR1_CBA2R(numcb) > GTA4L_WIFI_SMMU_SIZE) {
		return GTA4L_WIFI_OK;
	}
	scan->layout_valid = 1u;
	return GTA4L_WIFI_OK;
}

void
gta4l_wifi_smmu_scan_smr(struct gta4l_wifi_smmu_scan *scan,
    uint32_t index, uint32_t smr, uint32_t s2cr)
{
	uint32_t type;
	uint32_t cb;

	if (scan == NULL || index >= scan->nsmrg) {
		return;
	}
	if ((smr & GTA4L_WIFI_SMMU_SMR_VALID) == 0u) {
		if (scan->free_smr < 0) {
			scan->free_smr = (int32_t)index;
			scan->free_smr_s2cr = s2cr;
		}
		return;
	}
	scan->valid_smrs++;
	if (gta4l_wifi_smmu_smr_matches(smr,
	    (uint16_t)GTA4L_WIFI_SMMU_SID)) {
		if (scan->matching_smrs == 0u) {
			scan->match_index = index;
			scan->match_smr = smr;
			scan->match_s2cr = s2cr;
			scan->match_type = (s2cr >>
			    GTA4L_WIFI_SMMU_S2CR_TYPE_SHIFT) &
			    GTA4L_WIFI_SMMU_S2CR_TYPE_MASK;
			scan->match_cb = s2cr &
			    GTA4L_WIFI_SMMU_S2CR_CBNDX_MASK;
		}
		scan->matching_smrs++;
	}
	type = (s2cr >> GTA4L_WIFI_SMMU_S2CR_TYPE_SHIFT) &
	    GTA4L_WIFI_SMMU_S2CR_TYPE_MASK;
	if (type == GTA4L_WIFI_SMMU_TYPE_TRANSLATE) {
		cb = s2cr & GTA4L_WIFI_SMMU_S2CR_CBNDX_MASK;
		if (cb < GTA4L_WIFI_SMMU_MAX_CB) {
			scan->cb_used[cb >> 5] |= 1u << (cb & 31u);
		}
	}
}

void
gta4l_wifi_smmu_scan_cb(struct gta4l_wifi_smmu_scan *scan,
    uint32_t cb, uint32_t cbar, uint32_t cba2r, uint32_t sctlr)
{
	(void)cba2r;
	if (scan == NULL || cb >= scan->numcb ||
	    cb >= GTA4L_WIFI_SMMU_MAX_CB) {
		return;
	}
	scan->cb_scanned++;
	if (cbar != 0u || (sctlr & GTA4L_WIFI_SMMU_SCTLR_M) != 0u) {
		scan->cb_busy[cb >> 5] |= 1u << (cb & 31u);
	}
}

uint32_t
gta4l_wifi_smmu_scan_cb_base(const struct gta4l_wifi_smmu_scan *scan,
    uint32_t cb)
{
	if (scan == NULL || scan->layout_valid == 0u ||
	    cb >= scan->numcb) {
		return 0u;
	}
	return (scan->numpage + cb) << scan->pgshift;
}

void
gta4l_wifi_smmu_scan_finish(struct gta4l_wifi_smmu_scan *scan)
{
	uint32_t cb;

	if (scan == NULL) {
		return;
	}
	scan->free_cb = -1;
	if (scan->layout_valid == 0u) {
		return;
	}
	for (cb = 0; cb < scan->numcb; cb++) {
		uint32_t word = cb >> 5;
		uint32_t bit = 1u << (cb & 31u);

		if ((scan->cb_used[word] & bit) == 0u &&
		    (scan->cb_busy[word] & bit) == 0u) {
			scan->free_cb = (int32_t)cb;
			return;
		}
	}
}

/* ---- firmware SHA-256 and pinned manifest ----------------------------- */
static const uint32_t wifi_sha256_k[64] = {
	0x428a2f98u, 0x71374491u, 0xb5c0fbcfu, 0xe9b5dba5u,
	0x3956c25bu, 0x59f111f1u, 0x923f82a4u, 0xab1c5ed5u,
	0xd807aa98u, 0x12835b01u, 0x243185beu, 0x550c7dc3u,
	0x72be5d74u, 0x80deb1feu, 0x9bdc06a7u, 0xc19bf174u,
	0xe49b69c1u, 0xefbe4786u, 0x0fc19dc6u, 0x240ca1ccu,
	0x2de92c6fu, 0x4a7484aau, 0x5cb0a9dcu, 0x76f988dau,
	0x983e5152u, 0xa831c66du, 0xb00327c8u, 0xbf597fc7u,
	0xc6e00bf3u, 0xd5a79147u, 0x06ca6351u, 0x14292967u,
	0x27b70a85u, 0x2e1b2138u, 0x4d2c6dfcu, 0x53380d13u,
	0x650a7354u, 0x766a0abbu, 0x81c2c92eu, 0x92722c85u,
	0xa2bfe8a1u, 0xa81a664bu, 0xc24b8b70u, 0xc76c51a3u,
	0xd192e819u, 0xd6990624u, 0xf40e3585u, 0x106aa070u,
	0x19a4c116u, 0x1e376c08u, 0x2748774cu, 0x34b0bcb5u,
	0x391c0cb3u, 0x4ed8aa4au, 0x5b9cca4fu, 0x682e6ff3u,
	0x748f82eeu, 0x78a5636fu, 0x84c87814u, 0x8cc70208u,
	0x90befffau, 0xa4506cebu, 0xbef9a3f7u, 0xc67178f2u
};

static uint32_t
wifi_rotr32(uint32_t value, unsigned int count)
{
	return (value >> count) | (value << (32u - count));
}

static void
wifi_sha256_transform(uint32_t state[8], const uint8_t block[64])
{
	uint32_t w[64];
	uint32_t a;
	uint32_t b;
	uint32_t c;
	uint32_t d;
	uint32_t e;
	uint32_t f;
	uint32_t g;
	uint32_t h;
	unsigned int i;

	for (i = 0; i < 16u; i++) {
		w[i] = ((uint32_t)block[i * 4u] << 24) |
		    ((uint32_t)block[i * 4u + 1u] << 16) |
		    ((uint32_t)block[i * 4u + 2u] << 8) |
		    (uint32_t)block[i * 4u + 3u];
	}
	for (i = 16u; i < 64u; i++) {
		uint32_t s0 = wifi_rotr32(w[i - 15u], 7u) ^
		    wifi_rotr32(w[i - 15u], 18u) ^ (w[i - 15u] >> 3);
		uint32_t s1 = wifi_rotr32(w[i - 2u], 17u) ^
		    wifi_rotr32(w[i - 2u], 19u) ^ (w[i - 2u] >> 10);

		w[i] = w[i - 16u] + s0 + w[i - 7u] + s1;
	}
	a = state[0];
	b = state[1];
	c = state[2];
	d = state[3];
	e = state[4];
	f = state[5];
	g = state[6];
	h = state[7];
	for (i = 0; i < 64u; i++) {
		uint32_t s1 = wifi_rotr32(e, 6u) ^ wifi_rotr32(e, 11u) ^
		    wifi_rotr32(e, 25u);
		uint32_t ch = (e & f) ^ (~e & g);
		uint32_t temp1 = h + s1 + ch + wifi_sha256_k[i] + w[i];
		uint32_t s0 = wifi_rotr32(a, 2u) ^ wifi_rotr32(a, 13u) ^
		    wifi_rotr32(a, 22u);
		uint32_t maj = (a & b) ^ (a & c) ^ (b & c);
		uint32_t temp2 = s0 + maj;

		h = g;
		g = f;
		f = e;
		e = d + temp1;
		d = c;
		c = b;
		b = a;
		a = temp1 + temp2;
	}
	state[0] += a;
	state[1] += b;
	state[2] += c;
	state[3] += d;
	state[4] += e;
	state[5] += f;
	state[6] += g;
	state[7] += h;
}

void
gta4l_wifi_sha256_init(struct gta4l_wifi_sha256_ctx *ctx)
{
	if (ctx == NULL) {
		return;
	}
	ctx->state[0] = 0x6a09e667u;
	ctx->state[1] = 0xbb67ae85u;
	ctx->state[2] = 0x3c6ef372u;
	ctx->state[3] = 0xa54ff53au;
	ctx->state[4] = 0x510e527fu;
	ctx->state[5] = 0x9b05688cu;
	ctx->state[6] = 0x1f83d9abu;
	ctx->state[7] = 0x5be0cd19u;
	ctx->total = 0u;
	ctx->used = 0u;
}

void
gta4l_wifi_sha256_update(struct gta4l_wifi_sha256_ctx *ctx,
    const uint8_t *data, size_t length)
{
	if (ctx == NULL || (data == NULL && length != 0u)) {
		return;
	}
	ctx->total += length;
	while (length != 0u) {
		size_t take = sizeof(ctx->buffer) - ctx->used;

		if (take > length) {
			take = length;
		}
		memcpy(ctx->buffer + ctx->used, data, take);
		ctx->used += (uint32_t)take;
		data += take;
		length -= take;
		if (ctx->used == sizeof(ctx->buffer)) {
			wifi_sha256_transform(ctx->state, ctx->buffer);
			ctx->used = 0u;
		}
	}
}

void
gta4l_wifi_sha256_final(struct gta4l_wifi_sha256_ctx *ctx,
    uint8_t digest[32])
{
	uint64_t bits;
	uint8_t pad[72];
	size_t pad_length;
	unsigned int i;

	if (ctx == NULL || digest == NULL) {
		return;
	}
	bits = ctx->total * 8u;
	pad_length = (ctx->used < 56u) ? (56u - ctx->used) :
	    (120u - ctx->used);
	memset(pad, 0, sizeof(pad));
	pad[0] = 0x80u;
	for (i = 0; i < 8u; i++) {
		pad[pad_length + i] = (uint8_t)(bits >> (56u - 8u * i));
	}
	gta4l_wifi_sha256_update(ctx, pad, pad_length + 8u);
	for (i = 0; i < 8u; i++) {
		digest[i * 4u] = (uint8_t)(ctx->state[i] >> 24);
		digest[i * 4u + 1u] = (uint8_t)(ctx->state[i] >> 16);
		digest[i * 4u + 2u] = (uint8_t)(ctx->state[i] >> 8);
		digest[i * 4u + 3u] = (uint8_t)ctx->state[i];
	}
}

void
gta4l_wifi_sha256(const uint8_t *data, size_t length, uint8_t digest[32])
{
	struct gta4l_wifi_sha256_ctx ctx;

	gta4l_wifi_sha256_init(&ctx);
	gta4l_wifi_sha256_update(&ctx, data, length);
	gta4l_wifi_sha256_final(&ctx, digest);
}

const struct gta4l_wifi_firmware_pin gta4l_wifi_firmware_pins[] = {
	{
		.name = "wlanmdsp.mbn",
		.bytes = 3834560u,
		.sha256 = {
			0xaa, 0x26, 0x2b, 0xdc, 0x48, 0x39, 0x97, 0xa0,
			0x86, 0x50, 0x41, 0xe1, 0x91, 0x22, 0x0e, 0x28,
			0xde, 0x77, 0x0a, 0xe0, 0x7b, 0x9a, 0xf1, 0x5e,
			0x49, 0x14, 0x58, 0xc8, 0xac, 0xc8, 0x64, 0x9d
		}
	},
	{
		.name = "bdwlan.bin",
		.bytes = 26328u,
		.sha256 = {
			0xa1, 0x8a, 0x7f, 0xce, 0x95, 0x4c, 0xa5, 0xb4,
			0xe7, 0x75, 0x8a, 0x48, 0x53, 0x84, 0x4d, 0x1b,
			0xdc, 0x48, 0xe9, 0xdb, 0xec, 0x79, 0x3c, 0x54,
			0x35, 0x6e, 0x46, 0x67, 0xc4, 0x48, 0x34, 0xe8
		}
	},
	{
		.name = "modemuw.jsn",
		.bytes = 713u,
		.sha256 = {
			0xe7, 0x5d, 0x94, 0xb6, 0x1d, 0xf3, 0xe8, 0x6c,
			0x5b, 0x3f, 0x7a, 0x97, 0x6d, 0x93, 0xf7, 0x26,
			0xcb, 0x85, 0xf2, 0xb8, 0x97, 0xa8, 0xea, 0x80,
			0xa0, 0x92, 0x4b, 0x9b, 0xb9, 0xc1, 0xa3, 0xbf
		}
	}
};
const size_t gta4l_wifi_firmware_pin_count =
    sizeof(gta4l_wifi_firmware_pins) / sizeof(gta4l_wifi_firmware_pins[0]);

static char
wifi_ascii_lower(char c)
{
	if (c >= 'A' && c <= 'Z') {
		return (char)(c - 'A' + 'a');
	}
	return c;
}

static int
wifi_name_equal(const char *left, const char *right)
{
	size_t i = 0u;

	if (left == NULL || right == NULL) {
		return 0;
	}
	while (left[i] != '\0' && right[i] != '\0') {
		if (wifi_ascii_lower(left[i]) != wifi_ascii_lower(right[i])) {
			return 0;
		}
		i++;
	}
	return left[i] == '\0' && right[i] == '\0';
}

const struct gta4l_wifi_firmware_pin *
gta4l_wifi_firmware_pin_find(const char *name)
{
	size_t i;

	if (name == NULL) {
		return NULL;
	}
	for (i = 0; i < gta4l_wifi_firmware_pin_count; i++) {
		if (wifi_name_equal(gta4l_wifi_firmware_pins[i].name, name)) {
			return &gta4l_wifi_firmware_pins[i];
		}
	}
	return NULL;
}

int
gta4l_wifi_firmware_verify(const uint8_t *data, size_t length,
    const struct gta4l_wifi_firmware_pin *pin)
{
	uint8_t digest[32];
	uint8_t difference = 0u;
	size_t i;

	if (pin == NULL || (data == NULL && length != 0u)) {
		return GTA4L_WIFI_FORMAT;
	}
	if (length != pin->bytes) {
		return GTA4L_WIFI_MISMATCH;
	}
	gta4l_wifi_sha256(data, length, digest);
	for (i = 0; i < sizeof(digest); i++) {
		difference |= (uint8_t)(digest[i] ^ pin->sha256[i]);
	}
	return difference == 0u ? GTA4L_WIFI_OK : GTA4L_WIFI_MISMATCH;
}
