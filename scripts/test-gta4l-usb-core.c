/* SPDX-License-Identifier: BSD-2-Clause-Patent */
/* Host unit test for the pure-C gta4l USB helpers and the U2a DWC3 EP0
 * CDC-ACM enumeration state machine against a fake DWC3 model. */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "Gta4lUsbCore.h"

#define FAKE_MAX_CMDS 256

struct fake_cmd {
	uint32_t ep;
	uint32_t cmd;
	uint32_t p0;
	uint32_t p1;
	uint32_t p2;
	uint32_t cmdword;
};

struct fake {
	uint8_t *evbuf;
	uint32_t evsize;
	uint32_t wpos;
	uint32_t gevntcount;
	uint32_t dcfg;
	uint32_t devten;
	uint32_t dalepena;
	uint32_t par2[32];
	uint32_t par1[32];
	uint32_t par0[32];
	uint32_t cmdval[32];
	struct fake_cmd cmds[FAKE_MAX_CMDS];
	uint32_t ncmds;
	uint32_t stalls;
	uint32_t last_start_ep;
	uint32_t last_start_p0;
	uint32_t last_start_p1;
};

static uint32_t
get_le32(const uint8_t *p)
{
	return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
	    ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static void
put_le32(uint8_t *p, uint32_t v)
{
	p[0] = (uint8_t)(v & 0xffu);
	p[1] = (uint8_t)((v >> 8) & 0xffu);
	p[2] = (uint8_t)((v >> 16) & 0xffu);
	p[3] = (uint8_t)((v >> 24) & 0xffu);
}

static uint32_t
fake_read32(void *ctx, uint32_t off)
{
	struct fake *f = ctx;

	if (off == 0xc40cu) {
		return f->gevntcount;
	}
	if (off == 0xc700u) {
		return f->dcfg;
	}
	if (off == 0xc708u) {
		return f->devten;
	}
	if (off == 0xc720u) {
		return f->dalepena;
	}
	if (off >= 0xc800u && off < 0xca00u) {
		uint32_t ep = (off - 0xc800u) / 0x10u;
		uint32_t reg = (off - 0xc800u) % 0x10u;

		if (reg == 0x0u) {
			return f->par2[ep];
		}
		if (reg == 0x4u) {
			return f->par1[ep];
		}
		if (reg == 0x8u) {
			return f->par0[ep];
		}
		if (reg == 0xcu) {
			/* Status 0, CmdAct clear: command complete. */
			return f->cmdval[ep] & ~0x400u;
		}
	}
	return 0;
}

static void
fake_write32(void *ctx, uint32_t off, uint32_t v)
{
	struct fake *f = ctx;

	if (off == 0xc40cu) {
		assert((v & 3u) == 0u);
		assert(v <= f->gevntcount);
		f->gevntcount -= v;
		return;
	}
	if (off == 0xc700u) {
		f->dcfg = v;
		return;
	}
	if (off == 0xc708u) {
		f->devten = v;
		return;
	}
	if (off == 0xc720u) {
		f->dalepena = v;
		return;
	}
	if (off >= 0xc800u && off < 0xca00u) {
		uint32_t ep = (off - 0xc800u) / 0x10u;
		uint32_t reg = (off - 0xc800u) % 0x10u;

		if (reg == 0x0u) {
			f->par2[ep] = v;
		} else if (reg == 0x4u) {
			f->par1[ep] = v;
		} else if (reg == 0x8u) {
			f->par0[ep] = v;
		} else if (reg == 0xcu) {
			struct fake_cmd *c;

			assert(v & (1u << 10));
			f->cmdval[ep] = v;
			assert(f->ncmds < FAKE_MAX_CMDS);
			c = &f->cmds[f->ncmds++];
			c->ep = ep;
			c->cmd = v & 0x0fu;
			c->p0 = f->par0[ep];
			c->p1 = f->par1[ep];
			c->p2 = f->par2[ep];
			c->cmdword = v;
			if (c->cmd == 0x04u) {
				f->stalls++;
			}
			if (c->cmd == 0x06u) {
				f->last_start_ep = ep;
				f->last_start_p0 = f->par0[ep];
				f->last_start_p1 = f->par1[ep];
				/* Return XferRscIdx in DEPCMD[22:16]. */
				f->cmdval[ep] = v | ((ep & 0x7fu) << 16);
			}
		}
		return;
	}
	assert(!"unexpected fake register write");
}

static const struct gta4l_usb_bus fake_bus = {
	.read32 = fake_read32,
	.write32 = fake_write32,
	.flush = 0,
	.delay = 0,
	.log = 0,
};

static void
fake_event(struct fake *f, uint32_t raw)
{
	assert((f->wpos & 3u) == 0u);
	put_le32(f->evbuf + f->wpos, raw);
	f->wpos += 4u;
	if (f->wpos >= f->evsize) {
		f->wpos = 0;
	}
	f->gevntcount += 4u;
}

static uint32_t
ep_event(uint32_t ep, uint32_t ev, uint32_t status)
{
	/* Endpoint events have bit 0 clear. */
	return ((ep & 0x1fu) << 1) | ((ev & 0x0fu) << 6) |
	    ((status & 0x0fu) << 12);
}

static uint32_t
dev_event(uint32_t type, uint32_t info)
{
	/* Device events have bit 0 set and device_event bits 1:7 zero. */
	return 1u | ((type & 0x0fu) << 8) | ((info & 0x1ffu) << 16);
}

static uint32_t
trb_at_get32(const uint8_t *p, uint32_t off)
{
	return get_le32(p + off);
}

static uint32_t
trb_ctrl(const struct gta4l_usb_gadget *g, uint32_t idx)
{
	return get_le32(g->trb + idx * GTA4L_USB_TRB_STRIDE + 12);
}

static uint32_t
trb_size(const struct gta4l_usb_gadget *g, uint32_t idx)
{
	return get_le32(g->trb + idx * GTA4L_USB_TRB_STRIDE + 8);
}

static uint32_t
trb_bpl(const struct gta4l_usb_gadget *g, uint32_t idx)
{
	return get_le32(g->trb + idx * GTA4L_USB_TRB_STRIDE + 0);
}

static uint32_t
trb_bph(const struct gta4l_usb_gadget *g, uint32_t idx)
{
	return get_le32(g->trb + idx * GTA4L_USB_TRB_STRIDE + 4);
}

static void
poll_event(struct fake *f, struct gta4l_usb_gadget *g, uint32_t raw)
{
	assert(gta4l_usb_gadget_poll(g) == 0);
	fake_event(f, raw);
	assert(gta4l_usb_gadget_poll(g) == 4);
}

static void
bulk_out_write(struct fake *f, struct gta4l_usb_gadget *g,
    const void *data, uint32_t length)
{
	assert(g->bulk_armed == 1u);
	assert(length <= GTA4L_USB_CTRL_BUF_SIZE);
	memcpy(g->data, data, length);
	/* Hardware updates the OUT TRB with the residual size. */
	put_le32(g->data + 1024u + 8u, 512u - length);
	poll_event(f, g, ep_event(2u, 1u, 0u));
	assert(g->bulk_armed == 1u);
	assert(get_le32(g->data + 1024u + 8u) == 512u);
}

static void
bulk_in_read(struct fake *f, struct gta4l_usb_gadget *g)
{
	assert(g->bulk_in_busy == 1u);
	poll_event(f, g, ep_event(3u, 1u, 0u));
	assert(g->bulk_in_busy == 0u);
}

static void
host_setup(struct fake *f, struct gta4l_usb_gadget *g, uint8_t bm,
    uint8_t req, uint16_t wValue, uint16_t wIndex, uint16_t wLength)
{
	assert(g->state == GTA4L_USB_STATE_SETUP);
	/* The setup packet is DMA-written into the control buffer. */
	g->ctrl[0] = bm;
	g->ctrl[1] = req;
	g->ctrl[2] = (uint8_t)(wValue & 0xffu);
	g->ctrl[3] = (uint8_t)(wValue >> 8);
	g->ctrl[4] = (uint8_t)(wIndex & 0xffu);
	g->ctrl[5] = (uint8_t)(wIndex >> 8);
	g->ctrl[6] = (uint8_t)(wLength & 0xffu);
	g->ctrl[7] = (uint8_t)(wLength >> 8);
	poll_event(f, g, ep_event(0, 1, 0));
}

static void
host_status_in(struct fake *f, struct gta4l_usb_gadget *g, uint32_t three)
{
	assert(g->state == GTA4L_USB_STATE_WAIT_STATUS);
	fake_event(f, ep_event(1, 3, 2)); /* XferNotReady STATUS on ep1 */
	assert(gta4l_usb_gadget_poll(g) == 4);
	assert(f->last_start_ep == 1);
	assert(trb_size(g, 0) == 0);
	assert(trb_ctrl(g, 0) == (0x0c03u | ((three ? 4u : 3u) << 4)));
	poll_event(f, g, ep_event(1, 1, 0));
	assert(g->state == GTA4L_USB_STATE_SETUP);
	assert(trb_ctrl(g, 0) == 0x0c23u);
}

static uint32_t
host_control_in(struct fake *f, struct gta4l_usb_gadget *g, uint8_t bm,
    uint8_t req, uint16_t wValue, uint16_t wIndex, uint16_t wLength)
{
	uint32_t len;

	assert(trb_ctrl(g, 0) == 0x0c23u);
	host_setup(f, g, bm, req, wValue, wIndex, wLength);
	assert(g->state == GTA4L_USB_STATE_DATA_IN);
	assert(f->last_start_ep == 1);
	assert(f->last_start_p0 == (uint32_t)(g->trb_phys >> 32));
	assert(f->last_start_p1 == (uint32_t)g->trb_phys);
	len = trb_size(g, 0) & 0x00ffffffu;
	assert(trb_ctrl(g, 0) == 0x0c53u); /* DATA single TRB */
	assert(len <= wLength);
	assert(trb_bpl(g, 0) == (uint32_t)g->ctrl_phys);
	assert(trb_bph(g, 0) == (uint32_t)(g->ctrl_phys >> 32));
	poll_event(f, g, ep_event(1, 1, 0)); /* data IN complete */
	assert(g->state == GTA4L_USB_STATE_WAIT_STATUS);
	fake_event(f, ep_event(0, 3, 2)); /* STATUS OUT on ep0 */
	assert(gta4l_usb_gadget_poll(g) == 4);
	assert(f->last_start_ep == 0);
	assert(trb_size(g, 0) == 0);
	assert(trb_ctrl(g, 0) == 0x0c43u); /* STATUS3 (three stage) */
	poll_event(f, g, ep_event(0, 1, 0));
	assert(g->state == GTA4L_USB_STATE_SETUP);
	assert(trb_ctrl(g, 0) == 0x0c23u);
	return len;
}

static void
host_control_out(struct fake *f, struct gta4l_usb_gadget *g, uint8_t bm,
    uint8_t req, uint16_t wValue, uint16_t wIndex, uint16_t wLength)
{
	assert(g->state == GTA4L_USB_STATE_SETUP);
	host_setup(f, g, bm, req, wValue, wIndex, wLength);
	assert(g->state == GTA4L_USB_STATE_DATA_OUT);
	assert(f->last_start_ep == 0);
	assert((trb_size(g, 0) & 0x00ffffffu) == wLength);
	if ((wLength % 64u) != 0u) {
		/* chained real TRB + padding TRB */
		assert(trb_ctrl(g, 0) == 0x0455u);
		assert(trb_bpl(g, 0) == (uint32_t)g->ctrl_phys);
		assert((trb_size(g, 1) & 0x00ffffffu) == 64u - (wLength % 64u));
		assert(trb_ctrl(g, 1) == 0x0c53u);
		assert(trb_bpl(g, 1) ==
		    (uint32_t)(g->ctrl_phys + 256u));
	} else {
		assert(trb_ctrl(g, 0) == 0x0c53u);
	}
	poll_event(f, g, ep_event(0, 1, 0)); /* data OUT complete */
	assert(g->state == GTA4L_USB_STATE_WAIT_STATUS);
	host_status_in(f, g, 1u);
}

int
main(void)
{
	uint8_t evbuf[GTA4L_USB_EVENT_SIZE];
	uint8_t ctrl[GTA4L_USB_CTRL_BUF_SIZE];
	uint8_t trb[GTA4L_USB_TRB_NUM * GTA4L_USB_TRB_STRIDE];
	uint8_t data[GTA4L_USB_DATA_SIZE];
	struct gta4l_usb_gadget g;
	struct fake f;
	struct gta4l_usb_bus bus = fake_bus;
	const uint64_t evphys = 0x10000000u;
	const uint64_t ctrl_phys = 0x20000000u;
	const uint64_t trb_phys = 0x30000000u;
	const uint64_t data_phys = 0x40000000u;
	uint32_t len;
	uint32_t i;

	/* TUNE2: bits 28:25, low nibble preserved, correction -8. */
	assert(gta4l_usb_qusb2_tune2(0u, -8, 0x30) == 0x30);
	assert(gta4l_usb_qusb2_tune2(8u << 25, -8, 0x30) == 0x30);
	assert(gta4l_usb_qusb2_tune2(9u << 25, -8, 0x30) == 0x10);
	assert(gta4l_usb_qusb2_tune2(3u << 25, -8, 0x30) == 0xb0);
	assert(gta4l_usb_qusb2_tune2(0xfu << 25, -8, 0x3a) == 0x7a);
	assert(gta4l_usb_qusb2_tune2(0xfu << 25, 0, 0x30) == 0xf0);
	assert(gta4l_usb_qusb2_tune2(0xfu << 25, -8, 0x35) == 0x75);
	/* Out-of-range correction keeps the raw nibble. */
	assert(gta4l_usb_qusb2_tune2(0xfu << 25, 6, 0x30) == 0xf0);
	assert(gta4l_usb_qusb2_tune2(0xfu << 25, -11, 0x30) == 0xf0);

	assert(gta4l_usb_gdsc_on(0xf8222000u) == 1);
	assert(gta4l_usb_gdsc_on(0x00000000u) == 0);
	assert(gta4l_usb_clk_enabled(0x00000009u) == 1);
	assert(gta4l_usb_clk_enabled(0x80000009u) == 0);
	assert(gta4l_usb_clk_enabled(0x00000008u) == 0);

	assert(gta4l_usb_dsts_speed(0x00000000u) == 0);
	assert(gta4l_usb_dsts_link(0x00000000u) == 0);
	assert(gta4l_usb_dsts_is_hs(0x00000000u) == 1);
	assert(gta4l_usb_dsts_is_hs(0x00000001u) == 0);
	assert(gta4l_usb_dsts_is_hs(0x00140000u) == 0);
	assert(gta4l_usb_dsts_speed(0x00000005u) == 5);
	assert(gta4l_usb_dsts_link(0x000c0000u) == 3);

	/* --- U2a EP0 CDC-ACM enumeration on a fake DWC3 --- */
	memset(&f, 0, sizeof(f));
	memset(evbuf, 0, sizeof(evbuf));
	memset(ctrl, 0, sizeof(ctrl));
	memset(trb, 0, sizeof(trb));
	memset(data, 0, sizeof(data));
	f.evbuf = evbuf;
	f.evsize = sizeof(evbuf);
	bus.ctx = &f;
	gta4l_usb_gadget_init(&g, &bus, evbuf, evphys, sizeof(evbuf),
	    ctrl, ctrl_phys, trb, trb_phys, data, data_phys);
	assert(g.state == GTA4L_USB_STATE_OFF);
	assert(gta4l_usb_gadget_start(&g) == 0);
	assert(g.state == GTA4L_USB_STATE_SETUP);
	assert(f.devten == 0x00000e0fu);
	assert(f.dalepena == 0x03u);
	assert((f.dcfg & (0x7fu << 3)) == 0u);

	/* Command sequence: DEPSTARTCFG ep0, 32 x SETTRANSFRESOURCE,
	 * SETEPCONFIG ep0/ep1, STARTTRANSFER ep0 setup TRB. Bulk endpoints
	 * are configured later at SET_CONFIGURATION. */
	assert(f.ncmds == 36u);
	assert(f.cmds[0].ep == 0 && f.cmds[0].cmd == 0x09u);
	for (i = 0; i < 32u; i++) {
		assert(f.cmds[1u + i].ep == i);
		assert(f.cmds[1u + i].cmd == 0x02u);
		assert(f.cmds[1u + i].p0 == 1u);
	}
	assert(f.cmds[33].ep == 0 && f.cmds[33].cmd == 0x01u);
	assert(f.cmds[33].p0 == 0x200u); /* control, maxpacket 64 */
	assert(f.cmds[33].p1 == 0x00000500u);
	assert(f.cmds[34].ep == 1 && f.cmds[34].cmd == 0x01u);
	assert(f.cmds[34].p0 == 0x200u);
	assert(f.cmds[34].p1 == 0x02000500u);
	assert(f.cmds[35].ep == 0 && f.cmds[35].cmd == 0x06u);
	assert(f.cmds[35].p0 == (uint32_t)(trb_phys >> 32));
	assert(f.cmds[35].p1 == (uint32_t)trb_phys);
	assert(trb_size(&g, 0) == 8u);
	assert(trb_bpl(&g, 0) == (uint32_t)ctrl_phys);
	assert(trb_bph(&g, 0) == (uint32_t)(ctrl_phys >> 32));
	assert(trb_ctrl(&g, 0) == 0x0c23u);

	/* Values seen on hardware in Gen 90: bit 0 set means a device
	 * event; 0x0301 is link status change and 0x0101 is USB reset. */
	assert(dev_event(3, 0) == 0x00000301u);
	assert(dev_event(1, 0) == 0x00000101u);
	fake_event(&f, 0x00000301u);
	fake_event(&f, 0x00000101u);
	assert(gta4l_usb_gadget_poll(&g) == 8);
	assert(g.state == GTA4L_USB_STATE_SETUP);
	assert((f.dcfg & (0x7fu << 3)) == 0u);
	assert(trb_ctrl(&g, 0) == 0x0c23u);
	/* Connect done before setup. */
	poll_event(&f, &g, dev_event(2, 0));
	assert(g.state == GTA4L_USB_STATE_SETUP);

	/* GET_DESCRIPTOR device. */
	len = host_control_in(&f, &g, 0x80, 0x06, 0x0100, 0, 64);
	assert(len == 18u);
	assert(ctrl[0] == 18 && ctrl[1] == 1);
	assert(ctrl[7] == 64);
	assert(ctrl[8] == 0x09 && ctrl[9] == 0x12); /* 0x1209 */
	assert(ctrl[10] == 0x01 && ctrl[11] == 0x00); /* 0x0001 */
	assert(ctrl[14] == 1 && ctrl[15] == 2 && ctrl[16] == 3);

	/* GET_DESCRIPTOR config: 9 bytes then full 67. */
	len = host_control_in(&f, &g, 0x80, 0x06, 0x0200, 0, 9);
	assert(len == 9u);
	assert(ctrl[2] == 67 && ctrl[3] == 0 && ctrl[4] == 2);
	len = host_control_in(&f, &g, 0x80, 0x06, 0x0200, 0, 67);
	assert(len == 67u);
	assert(ctrl[4] == 2 && ctrl[5] == 1);
	/* interface 0 comm class + CDC functional descriptors */
	assert(ctrl[13] == 0x01 && ctrl[14] == 0x02 && ctrl[15] == 0x02 &&
	    ctrl[16] == 0x01);
	assert(ctrl[19] == 0x24 && ctrl[25] == 0x01 && ctrl[30] == 0x02);
	/* data interface 1 and bulk endpoints */
	assert(ctrl[45] == 0x04 && ctrl[46] == 1 && ctrl[49] == 0x0a);
	assert(ctrl[55] == 0x01 && ctrl[62] == 0x81);

	/* Strings: langid, maker, product, serial. */
	len = host_control_in(&f, &g, 0x80, 0x06, 0x0300, 0, 64);
	assert(len == 4u && ctrl[2] == 0x09 && ctrl[3] == 0x04);
	len = host_control_in(&f, &g, 0x80, 0x06, 0x0301, 0, 64);
	assert(len == 12u && ctrl[0] == 12 && ctrl[2] == 'g' && ctrl[4] == 't');
	len = host_control_in(&f, &g, 0x80, 0x06, 0x0302, 0, 64);
	assert(len == 28u && ctrl[2] == 'g' && ctrl[22] == 'A' &&
	    ctrl[23] == 0);
	len = host_control_in(&f, &g, 0x80, 0x06, 0x0303, 0, 64);
	assert(len == 18u && ctrl[0] == 18 && ctrl[2] == 'g' &&
	    ctrl[14] == 'u' && ctrl[16] == '2' && ctrl[17] == 0);

	/* SET_ADDRESS 5: no data stage, status IN on ep1, DCFG updated. */
	host_setup(&f, &g, 0x00, 0x05, 5, 0, 0);
	assert(g.state == GTA4L_USB_STATE_WAIT_STATUS);
	assert(g.devaddr == 5u);
	assert(((f.dcfg >> 3) & 0x7fu) == 5u);
	host_status_in(&f, &g, 0u);

	/* GET_DESCRIPTOR device after address change still works. */
	len = host_control_in(&f, &g, 0x80, 0x06, 0x0100, 0, 18);
	assert(len == 18u);

	/* SET_CONFIGURATION 1, then GET_CONFIGURATION returns 1. */
	len = f.ncmds;
	host_setup(&f, &g, 0x00, 0x09, 1, 0, 0);
	assert(g.state == GTA4L_USB_STATE_WAIT_STATUS);
	/* SET_CONFIGURATION reconfigures ep2/ep3/ep5, enables them in
	 * DALEPENA and arms the bulk OUT TRB on physical ep2. */
	assert(f.dalepena == 0x2fu);
	assert(f.ncmds == len + 4u);
	assert(f.cmds[len + 0].ep == 2 && f.cmds[len + 0].cmd == 0x01u);
	assert(f.cmds[len + 0].p0 == 0x1004u); /* bulk OUT, maxpacket 512 */
	assert(f.cmds[len + 0].p1 == 0x04000700u); /* + XFER_NOT_READY_EN */
	assert(f.cmds[len + 1].ep == 3 && f.cmds[len + 1].cmd == 0x01u);
	assert(f.cmds[len + 1].p0 == 0x21004u); /* bulk IN, fifo 1 */
	assert(f.cmds[len + 1].p1 == 0x06000300u);
	assert(f.cmds[len + 2].ep == 5 && f.cmds[len + 2].cmd == 0x01u);
	assert(f.cmds[len + 2].p0 == 0x40086u); /* intr IN 16, fifo 2 */
	assert(f.cmds[len + 2].p1 == 0x0a0d0300u);
	assert(f.cmds[len + 3].ep == 2 && f.cmds[len + 3].cmd == 0x06u);
	assert(g.bulk_armed == 1u);
	assert(f.last_start_ep == 2u);
	assert(trb_at_get32(g.data, 1024u + 8u) == 512u);
	assert(trb_at_get32(g.data, 1024u + 12u) == 0x0813u);
	assert(trb_at_get32(g.data, 1024u + 0u) ==
	    (uint32_t)data_phys);
	assert(trb_at_get32(g.data, 1024u + 4u) ==
	    (uint32_t)(data_phys >> 32));
	assert(g.out_rsc == 2u);
	host_status_in(&f, &g, 0u);
	assert(g.config == 1u);
	len = host_control_in(&f, &g, 0x80, 0x08, 0, 0, 1);
	assert(len == 1u && ctrl[0] == 1);

	/* GET_STATUS device (two zero bytes). */
	len = host_control_in(&f, &g, 0x80, 0x00, 0, 0, 2);
	assert(len == 2u && ctrl[0] == 0 && ctrl[1] == 0);

	/* CDC GET_LINE_CODING default 115200 8N1. */
	len = host_control_in(&f, &g, 0xa1, 0x21, 0, 0, 7);
	assert(len == 7u);
	assert(ctrl[0] == 0x00 && ctrl[1] == 0xc2 && ctrl[2] == 0x01 &&
	    ctrl[3] == 0x00 && ctrl[4] == 0 && ctrl[5] == 0 &&
	    ctrl[6] == 8);

	/* CDC SET_LINE_CODING: 7-byte OUT data stage on ep0 (chained). */
	host_control_out(&f, &g, 0x21, 0x20, 0, 0, 7);
	assert(g.state == GTA4L_USB_STATE_SETUP);

	/* CDC SET_CONTROL_LINE_STATE (no data). */
	host_setup(&f, &g, 0x21, 0x22, 3, 0, 0);
	assert(g.state == GTA4L_USB_STATE_WAIT_STATUS);
	host_status_in(&f, &g, 0u);

	/* Bulk OUT ping: re-arms RX and queues "pong\n" on bulk IN (ep3). */
	bulk_out_write(&f, &g, "ping\n", 5);
	assert(g.rx_packets == 1u && g.rx_bytes == 5u);
	assert(g.reboot_requested == 0u);
	assert(g.bulk_in_busy == 1u && g.in_rsc == 3u);
	assert(g.bulk_armed == 1u && g.out_rsc == 2u);
	assert(g.tx_done == 0u);
	assert(memcmp(g.data + 512u, "pong\n", 5) == 0);
	assert(trb_at_get32(g.data, 1088u + 8u) == 5u);
	assert(trb_at_get32(g.data, 1088u + 12u) == 0x0813u);
	assert(trb_at_get32(g.data, 1088u + 0u) ==
	    (uint32_t)(data_phys + 512u));
	bulk_in_read(&f, &g);
	assert(g.tx_done == 1u && g.in_rsc == 0u);

	/* Unknown line replies "unknown\n". */
	bulk_out_write(&f, &g, "hello\n", 6);
	assert(g.reboot_requested == 0u);
	assert(g.bulk_in_busy == 1u);
	assert(memcmp(g.data + 512u, "unknown\n", 8) == 0);
	assert(trb_at_get32(g.data, 1088u + 8u) == 8u);
	bulk_in_read(&f, &g);
	assert(g.tx_done == 2u);

	/* A line split across two bulk packets accumulates. */
	bulk_out_write(&f, &g, "reb", 3);
	assert(g.line_len == 3u && g.reboot_requested == 0u);
	bulk_out_write(&f, &g, "oot.recovery\n", 13);
	assert(g.reboot_requested == 1u);
	assert(g.rx_packets == 4u && g.rx_bytes == 27u);
	assert(g.bulk_in_busy == 0u);
	g.reboot_requested = 0u;
	/* CR is ignored and an overlong line does not match. */
	{
		uint8_t longline[32];

		memset(longline, 'a', sizeof(longline));
		bulk_out_write(&f, &g, longline, sizeof(longline));
		bulk_out_write(&f, &g, "\n", 1);
		assert(g.reboot_requested == 0u);
		assert(g.line_len == 0u);
		bulk_in_read(&f, &g);
		assert(g.tx_done == 3u);
	}

	/* GET_INTERFACE / SET_INTERFACE. */
	len = host_control_in(&f, &g, 0x81, 0x0a, 0, 1, 1);
	assert(len == 1u && ctrl[0] == 0);
	host_setup(&f, &g, 0x01, 0x0b, 0, 1, 0);
	assert(g.state == GTA4L_USB_STATE_WAIT_STATUS);
	host_status_in(&f, &g, 0u);

	/* Unsupported string index stalls, then the next SETUP works. */
	host_setup(&f, &g, 0x80, 0x06, 0x0309, 0, 64);
	assert(f.stalls == 1u);
	assert(g.state == GTA4L_USB_STATE_SETUP);
	assert(trb_ctrl(&g, 0) == 0x0c23u);
	/* Unsupported descriptor type (device qualifier) stalls. */
	host_setup(&f, &g, 0x80, 0x06, 0x0600, 0, 10);
	assert(f.stalls == 2u);
	/* Vendor request stalls. */
	host_setup(&f, &g, 0x40, 0x01, 0, 0, 0);
	assert(f.stalls == 3u);
	assert(g.state == GTA4L_USB_STATE_SETUP);
	len = host_control_in(&f, &g, 0x80, 0x06, 0x0100, 0, 18);
	assert(len == 18u);

	/* SETUP pending status on a data completion falls back to setup. */
	host_setup(&f, &g, 0x80, 0x06, 0x0100, 0, 18);
	assert(g.state == GTA4L_USB_STATE_DATA_IN);
	/* Mark the pending data TRB size with TRBSTS=SETUP_PENDING (2). */
	put_le32(g.trb + 8, (2u << 28));
	/* Host aborts with a new SETUP written to the buffer. */
	g.ctrl[0] = 0x80;
	g.ctrl[1] = 0x06;
	g.ctrl[2] = 0x00;
	g.ctrl[3] = 0x01;
	g.ctrl[4] = 0;
	g.ctrl[5] = 0;
	g.ctrl[6] = 18;
	g.ctrl[7] = 0;
	poll_event(&f, &g, ep_event(1, 1, 0));
	assert(g.state == GTA4L_USB_STATE_DATA_IN);
	assert(trb_size(&g, 0) == 18u);
	poll_event(&f, &g, ep_event(1, 1, 0));
	assert(g.state == GTA4L_USB_STATE_WAIT_STATUS);
	host_status_in(&f, &g, 1u);

	/* Bulk XFER_NOT_READY events are logged and capped, never acted on. */
	assert(g.state == GTA4L_USB_STATE_SETUP);
	poll_event(&f, &g, ep_event(2u, 3u, 0u));
	assert(g.state == GTA4L_USB_STATE_SETUP);
	assert(g.bulk_armed == 1u && g.bulk_logs == 1u);

	/* SET_CONFIGURATION 0 ends the active bulk OUT transfer (releasing
	 * its XferRscIdx), then disables the bulk endpoints in DALEPENA. */
	assert(g.out_rsc == 2u);
	len = f.ncmds;
	host_setup(&f, &g, 0x00, 0x09, 0, 0, 0);
	assert(f.cmds[len].ep == 2u && f.cmds[len].cmd == 0x08u);
	assert(f.cmds[len].cmdword == 0x00020d08u); /* ENDTRANSFER|IOC|ForceRM|rsc2 */
	host_status_in(&f, &g, 0u);
	assert(g.config == 0u && f.dalepena == 0x03u);
	assert(g.bulk_armed == 0u && g.out_rsc == 0u);

	/* USB reset also clears configuration/bulk state and DALEPENA;
	 * SET_CONFIGURATION 1 reconfigures and re-arms the bulk OUT TRB. */
	host_setup(&f, &g, 0x00, 0x09, 1, 0, 0);
	host_status_in(&f, &g, 0u);
	assert(f.dalepena == 0x2fu && g.bulk_armed == 1u);
	assert(g.out_rsc == 2u);
	len = f.ncmds;
	poll_event(&f, &g, dev_event(1, 0));
	assert(g.state == GTA4L_USB_STATE_SETUP);
	assert(g.config == 0u && g.bulk_armed == 0u && g.line_len == 0u);
	assert(g.out_rsc == 0u && g.in_rsc == 0u);
	assert(f.dalepena == 0x03u);
	assert(f.cmds[len].ep == 2u && f.cmds[len].cmd == 0x08u);
	assert(f.cmds[len].cmdword == 0x00020d08u);
	host_setup(&f, &g, 0x00, 0x09, 1, 0, 0);
	assert(g.config == 1u && g.bulk_armed == 1u && f.dalepena == 0x2fu);
	host_status_in(&f, &g, 0u);
	/* Bulk RX still works after the reset/reconfigure cycle. */
	bulk_out_write(&f, &g, "ping\n", 5);
	assert(g.bulk_in_busy == 1u && g.in_rsc == 3u);
	assert(g.out_rsc == 2u);
	/* Reset while "pong" is queued ends the IN transfer too. */
	len = f.ncmds;
	poll_event(&f, &g, dev_event(1, 0));
	assert(g.in_rsc == 0u && g.bulk_in_busy == 0u && g.out_rsc == 0u);
	assert(f.cmds[len].ep == 2u && f.cmds[len].cmd == 0x08u);
	assert(f.cmds[len].cmdword == 0x00020d08u);
	assert(f.cmds[len + 1u].ep == 3u && f.cmds[len + 1u].cmd == 0x08u);
	assert(f.cmds[len + 1u].cmdword == 0x00030d08u);

	/* Event ring wrap-around: 4 bytes at 4092 then 4 bytes at 0. */
	f.wpos = GTA4L_USB_EVENT_SIZE - 4u;
	g.lpos = GTA4L_USB_EVENT_SIZE - 4u;
	fake_event(&f, dev_event(3, 0));
	fake_event(&f, dev_event(2, 0));
	assert(gta4l_usb_gadget_poll(&g) == 8);
	assert(g.lpos == 4u);
	assert(g.events > 0u);

	printf("PASS gta4l usb core\n");
	return 0;
}
