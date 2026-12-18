// SPDX-License-Identifier: BSD-2-Clause-Patent
/* Pure-C helpers for the gta4l U1 USB bring-up; host-tested by
 * scripts/test-gta4l-usb-core.c. */
#include "Gta4lUsbCore.h"

uint8_t
gta4l_usb_qusb2_tune2(uint32_t efuse, int correction, uint8_t current)
{
	uint32_t mask;
	uint32_t value;

	mask = (1u << GTA4L_USB_QUSB2_TUNE2_EFUSE_BITS) - 1u;
	value = (efuse >> GTA4L_USB_QUSB2_TUNE2_EFUSE_BIT_POS) & mask;
	if (value == 0u) {
		return current;
	}
	if (correction > 5 || correction < -10) {
		/* Driver warns and keeps the raw value. */
	} else if (correction != 0) {
		value = ((uint32_t)((int)value + correction)) & mask;
		if (value == 0u) {
			return current;
		}
	}
	return (uint8_t)((current & 0x0fu) | ((value & 0x0fu) << 4));
}

int
gta4l_usb_gdsc_on(uint32_t gdsc)
{
	return (gdsc & (1u << 31)) != 0u;
}

int
gta4l_usb_clk_enabled(uint32_t cbcr)
{
	return (cbcr & 1u) != 0u && (cbcr & (1u << 31)) == 0u;
}

uint32_t
gta4l_usb_dsts_speed(uint32_t dsts)
{
	return dsts & GTA4L_USB_DSTS_SPEED_MASK;
}

uint32_t
gta4l_usb_dsts_link(uint32_t dsts)
{
	return (dsts >> GTA4L_USB_DSTS_LINK_SHIFT) & GTA4L_USB_DSTS_LINK_MASK;
}

int
gta4l_usb_dsts_is_hs(uint32_t dsts)
{
	return gta4l_usb_dsts_speed(dsts) == GTA4L_USB_DSTS_HIGHSPEED &&
	    gta4l_usb_dsts_link(dsts) == GTA4L_USB_DSTS_U0;
}

/* ------------------------------------------------------------------ */
/* U2a DWC3 EP0 CDC-ACM enumeration state machine.                     */

#define USB32_DWC3_GEVNTCOUNT 0xc40cu
#define USB32_DWC3_DCFG 0xc700u
#define USB32_DWC3_DEVTEN 0xc708u
#define USB32_DWC3_DALEPENA 0xc720u
#define USB32_DWC3_DEP(n) (0xc800u + 0x10u * (n))
#define USB32_DWC3_DEPCMD_PAR2 0x00u
#define USB32_DWC3_DEPCMD_PAR1 0x04u
#define USB32_DWC3_DEPCMD_PAR0 0x08u
#define USB32_DWC3_DEPCMD 0x0cu
#define USB32_DWC3_DCFG_DEVADDR_MASK (0x7fu << 3)
#define USB32_DWC3_DEVTEN_VALUE 0x00000e0fu

#define USB32_DEPCMD_CMDACT (1u << 10)
#define USB32_DEPCMD_STARTTRANSFER 0x06u
#define USB32_DEPCMD_ENDTRANSFER 0x08u
#define USB32_DEPCMD_CMDIOC (1u << 8)
#define USB32_DEPCMD_HIPRI_FORCERM (1u << 11)
#define USB32_DEPCMD_RSC_IDX(reg) (((reg) >> 16) & 0x7fu)
#define USB32_DEPCMD_SETSTALL 0x04u
#define USB32_DEPCMD_SETEPCONFIG 0x01u
#define USB32_DEPCMD_SETTRANSFRESOURCE 0x02u
#define USB32_DEPCMD_DEPSTARTCFG 0x09u

#define USB32_DEPCFG_EP_TYPE(n) (((uint32_t)(n) & 0x3u) << 1)
#define USB32_DEPCFG_FIFO_NUMBER(n) (((uint32_t)(n) & 0x1fu) << 17)
#define USB32_DEPCFG_BINTERVAL_M1(n) (((uint32_t)(n) & 0xffu) << 16)
#define USB32_DEPCFG_XFER_IN_PROGRESS_EN (1u << 9)
#define USB32_DEPCFG_BINTERVAL_M1_16 13u

#define USB32_DEPCFG_MAX_PACKET_SIZE(n) (((uint32_t)(n) & 0x7ffu) << 3)
#define USB32_DEPCFG_EP_NUMBER(n) (((uint32_t)(n) & 0x1fu) << 25)
#define USB32_DEPCFG_XFER_COMPLETE_EN (1u << 8)
#define USB32_DEPCFG_XFER_NOT_READY_EN (1u << 10)

#define USB32_TRB_CTRL_HWO (1u << 0)
#define USB32_TRB_CTRL_LST (1u << 1)
#define USB32_TRB_CTRL_CHN (1u << 2)
#define USB32_TRB_CTRL_ISP_IMI (1u << 10)
#define USB32_TRB_CTRL_IOC (1u << 11)
#define USB32_TRB_CTRL_TYPE(n) (((uint32_t)(n) & 0x3fu) << 4)
#define USB32_TRBCTL_NORMAL 1u
#define USB32_TRBCTL_SETUP 2u
#define USB32_TRBCTL_STATUS2 3u
#define USB32_TRBCTL_STATUS3 4u
#define USB32_TRBCTL_DATA 5u
#define USB32_TRB_FLAGS (USB32_TRB_CTRL_HWO | USB32_TRB_CTRL_ISP_IMI | \
	USB32_TRB_CTRL_IOC | USB32_TRB_CTRL_LST)
/* One-shot NORMAL TRBs for a single-TRB driver: LST ends the transfer on
 * completion (XferComplete, XferRscIdx released) and CSP stays off so the
 * TRB never walks to a neighbour. */
#define USB32_TRB_BULK_OUT (USB32_TRB_CTRL_TYPE(USB32_TRBCTL_NORMAL) | \
	USB32_TRB_CTRL_LST | USB32_TRB_CTRL_IOC | USB32_TRB_CTRL_HWO)
#define USB32_TRB_BULK_IN (USB32_TRB_CTRL_TYPE(USB32_TRBCTL_NORMAL) | \
	USB32_TRB_CTRL_LST | USB32_TRB_CTRL_IOC | USB32_TRB_CTRL_HWO)
#define USB32_TRB_STATUS_SETUP_PENDING 2u

#define USB32_EP0_MAXPACKET 64u
#define USB32_BOUNCE_OFFSET 256u
#define USB32_EP_BULK_OUT 2u
#define USB32_EP_BULK_IN 3u
#define USB32_EP_INTR_IN 5u
#define USB32_BULK_MAXPACKET 512u
#define USB32_INTR_MAXPACKET 16u
#define USB32_DATA_OUT_OFF 0u
#define USB32_DATA_IN_OFF 512u
#define USB32_DATA_OUT_TRB_OFF 1024u
#define USB32_DATA_IN_TRB_OFF 1088u /* separate 64-byte cache line */
#define USB32_DATA_IN_MAX 64u

#define USB32_EVT_DISCONNECT 0u
#define USB32_EVT_RESET 1u
#define USB32_EVT_CONNECT_DONE 2u
#define USB32_EVT_LINK_CHANGE 3u

#define USB32_DEPEVT_XFERCOMPLETE 1u
#define USB32_DEPEVT_XFERINPROGRESS 2u
#define USB32_DEPEVT_XFERNOTREADY 3u
#define USB32_DEPEVT_EPCMDCMPLT 7u
#define USB32_DEPEVT_STATUS_CONTROL_DATA 1u
#define USB32_DEPEVT_STATUS_CONTROL_STATUS 2u

#define USB32_ACT_STALL 0u
#define USB32_ACT_IN 1u
#define USB32_ACT_OUT 2u
#define USB32_ACT_STATUS 3u

static const uint8_t usb32_device_desc[] = {
	18, 0x01, 0x00, 0x02, 0x02, 0x00, 0x00,
	USB32_EP0_MAXPACKET,
	GTA4L_USB_VENDOR_ID & 0xffu, (GTA4L_USB_VENDOR_ID >> 8) & 0xffu,
	GTA4L_USB_PRODUCT_ID & 0xffu, (GTA4L_USB_PRODUCT_ID >> 8) & 0xffu,
	0x00, 0x01, 1, 2, 3, 1
};

static const uint8_t usb32_config_desc[] = {
	/* configuration */
	9, 0x02, 67, 0, 2, 1, 0, 0x80, 50,
	/* interface 0: CDC communication, interrupt IN */
	9, 0x04, 0, 0, 1, 0x02, 0x02, 0x01, 0,
	/* header functional */
	5, 0x24, 0x00, 0x10, 0x01,
	/* call management functional */
	5, 0x24, 0x01, 0x00, 0x01,
	/* ACM functional */
	4, 0x24, 0x02, 0x02,
	/* union functional */
	5, 0x24, 0x06, 0x00, 0x01,
	/* endpoint 0x82 interrupt IN */
	7, 0x05, 0x82, 0x03, 16, 0, 16,
	/* interface 1: CDC data, bulk OUT + bulk IN */
	9, 0x04, 1, 0, 2, 0x0a, 0x00, 0x00, 0,
	/* endpoint 0x01 bulk OUT */
	7, 0x05, 0x01, 0x02, 0x00, 0x02, 0,
	/* endpoint 0x81 bulk IN */
	7, 0x05, 0x81, 0x02, 0x00, 0x02, 0
};

static const char *const usb32_strings[] = {
	"gta4l",
	"gta4l CDC ACM",
	"gta4l-u2"
};

static const uint8_t usb32_line_coding[7] = {
	0x00, 0xc2, 0x01, 0x00, /* 115200 baud */
	0x00, /* 1 stop bit */
	0x00, /* no parity */
	0x08  /* 8 data bits */
};

static uint32_t
usb32_get_le32(const uint8_t *p)
{
	return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
	    ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static void
usb32_put_le32(uint8_t *p, uint32_t v)
{
	p[0] = (uint8_t)(v & 0xffu);
	p[1] = (uint8_t)((v >> 8) & 0xffu);
	p[2] = (uint8_t)((v >> 16) & 0xffu);
	p[3] = (uint8_t)((v >> 24) & 0xffu);
}

static void
usb32_flush(struct gta4l_usb_gadget *g, void *addr, uint32_t length)
{
	if (g->bus->flush != 0) {
		g->bus->flush(g->bus->ctx, addr, length);
	}
}

static void
usb32_log(struct gta4l_usb_gadget *g, const char *msg, uint32_t a,
    uint32_t b)
{
	if (g->bus->log != 0) {
		g->bus->log(g->bus->ctx, msg, a, b);
	}
}

static int
usb32_dep_cmd(struct gta4l_usb_gadget *g, uint32_t ep, uint32_t cmd,
    uint32_t p0, uint32_t p1, uint32_t p2, uint32_t *out)
{
	uint32_t base = USB32_DWC3_DEP(ep);
	uint32_t reg;
	uint32_t i;

	g->bus->write32(g->bus->ctx, base + USB32_DWC3_DEPCMD_PAR2, p2);
	g->bus->write32(g->bus->ctx, base + USB32_DWC3_DEPCMD_PAR1, p1);
	g->bus->write32(g->bus->ctx, base + USB32_DWC3_DEPCMD_PAR0, p0);
	g->bus->write32(g->bus->ctx, base + USB32_DWC3_DEPCMD,
	    cmd | USB32_DEPCMD_CMDACT);
	for (i = 0; i < 100000u; i++) {
		reg = g->bus->read32(g->bus->ctx, base + USB32_DWC3_DEPCMD);
		if ((reg & USB32_DEPCMD_CMDACT) == 0u) {
			if (((reg >> 12) & 0x0fu) != 0u) {
				usb32_log(g, "ep cmd status",
				    (cmd & 0x0fu) | (((reg >> 12) & 0x0fu) << 8),
				    ep);
				return -1;
			}
			if (out != 0) {
				*out = reg;
			}
			return 0;
		}
		if (g->bus->delay != 0 && (i & 0xffu) == 0xffu) {
			g->bus->delay(g->bus->ctx);
		}
	}
	usb32_log(g, "ep cmd timeout", cmd & 0x0fu, ep);
	return -1;
}

static void
usb32_write_trb(struct gta4l_usb_gadget *g, uint32_t index,
    uint64_t buf_phys, uint32_t length, uint32_t ctrl)
{
	uint8_t *p = g->trb + index * GTA4L_USB_TRB_STRIDE;

	usb32_put_le32(p + 0, (uint32_t)(buf_phys & 0xffffffffu));
	usb32_put_le32(p + 4, (uint32_t)(buf_phys >> 32));
	usb32_put_le32(p + 8, length & 0x00ffffffu);
	usb32_put_le32(p + 12, ctrl);
}

static uint32_t usb32_trb_ctrl(uint32_t type, int chain);

static void
usb32_write_trb_at(uint8_t *p, uint64_t buf_phys, uint32_t length,
    uint32_t ctrl)
{
	usb32_put_le32(p + 0, (uint32_t)(buf_phys & 0xffffffffu));
	usb32_put_le32(p + 4, (uint32_t)(buf_phys >> 32));
	usb32_put_le32(p + 8, length & 0x00ffffffu);
	usb32_put_le32(p + 12, ctrl);
}

static int
usb32_send_bulk_in(struct gta4l_usb_gadget *g, const char *text,
    uint32_t length)
{
	uint8_t *inbuf = g->data + USB32_DATA_IN_OFF;
	uint8_t *in_trb = g->data + USB32_DATA_IN_TRB_OFF;
	uint64_t in_phys = g->data_phys + USB32_DATA_IN_OFF;
	uint64_t trb_phys = g->data_phys + USB32_DATA_IN_TRB_OFF;
	uint32_t i;
	uint32_t reg;

	if (g->bulk_in_busy) {
		return -1;
	}
	if (length > USB32_DATA_IN_MAX) {
		length = USB32_DATA_IN_MAX;
	}
	for (i = 0; i < length; i++) {
		inbuf[i] = (uint8_t)text[i];
	}
	usb32_flush(g, inbuf, USB32_DATA_IN_MAX);
	usb32_write_trb_at(in_trb, in_phys, length, USB32_TRB_BULK_IN);
	usb32_flush(g, in_trb, GTA4L_USB_TRB_STRIDE);
	if (usb32_dep_cmd(g, USB32_EP_BULK_IN, USB32_DEPCMD_STARTTRANSFER,
	    (uint32_t)(trb_phys >> 32), (uint32_t)trb_phys, 0, &reg) < 0) {
		return -1;
	}
	g->in_rsc = USB32_DEPCMD_RSC_IDX(reg);
	g->bulk_in_busy = 1;
	return 0;
}

static void
usb32_command(struct gta4l_usb_gadget *g)
{
	uint32_t n = g->line_len;
	const char *cmd = (const char *)g->line;

	if (n == 0u) {
		return;
	}
	if (n == 15u && cmd[0] == 'r' && cmd[1] == 'e' && cmd[2] == 'b' &&
	    cmd[3] == 'o' && cmd[4] == 'o' && cmd[5] == 't' &&
	    cmd[6] == '.' && cmd[7] == 'r' && cmd[8] == 'e' &&
	    cmd[9] == 'c' && cmd[10] == 'o' && cmd[11] == 'v' &&
	    cmd[12] == 'e' && cmd[13] == 'r' && cmd[14] == 'y') {
		g->reboot_requested = 1u;
		usb32_log(g, "command reboot.recovery", n, 0);
		return;
	}
	if (n == 4u && cmd[0] == 'p' && cmd[1] == 'i' && cmd[2] == 'n' &&
	    cmd[3] == 'g') {
		usb32_log(g, "command ping", n, 0);
		(void)usb32_send_bulk_in(g, "pong\n", 5u);
		return;
	}
	usb32_log(g, "command unknown", n, 0);
	(void)usb32_send_bulk_in(g, "unknown\n", 8u);
}

static void
usb32_feed_line(struct gta4l_usb_gadget *g, const uint8_t *data,
    uint32_t length)
{
	uint32_t i;

	for (i = 0; i < length; i++) {
		uint8_t c = data[i];

		if (c == '\r') {
			continue;
		}
		if (c == '\n') {
			usb32_command(g);
			g->line_len = 0;
		} else if (g->line_len < GTA4L_USB_LINE_MAX - 1u) {
			g->line[g->line_len++] = c;
		}
	}
}

static int
usb32_arm_bulk_out(struct gta4l_usb_gadget *g)
{
	uint8_t *outbuf = g->data + USB32_DATA_OUT_OFF;
	uint8_t *out_trb = g->data + USB32_DATA_OUT_TRB_OFF;
	uint64_t out_phys = g->data_phys + USB32_DATA_OUT_OFF;
	uint64_t trb_phys = g->data_phys + USB32_DATA_OUT_TRB_OFF;
	uint32_t reg;

	g->bulk_armed = 0;
	usb32_flush(g, outbuf, USB32_BULK_MAXPACKET);
	usb32_write_trb_at(out_trb, out_phys, USB32_BULK_MAXPACKET,
	    USB32_TRB_BULK_OUT);
	usb32_flush(g, out_trb, GTA4L_USB_TRB_STRIDE);
	if (usb32_dep_cmd(g, USB32_EP_BULK_OUT, USB32_DEPCMD_STARTTRANSFER,
	    (uint32_t)(trb_phys >> 32), (uint32_t)trb_phys, 0, &reg) < 0) {
		usb32_log(g, "bulk out arm failed", 0, 0);
		return -1;
	}
	g->out_rsc = USB32_DEPCMD_RSC_IDX(reg);
	g->bulk_armed = 1;
	usb32_log(g, "bulk out armed", USB32_EP_BULK_OUT,
	    (uint32_t)out_phys);
	return 0;
}

static uint32_t
usb32_bulk_mask(void)
{
	return (1u << USB32_EP_BULK_OUT) | (1u << USB32_EP_BULK_IN) |
	    (1u << USB32_EP_INTR_IN);
}

/* Linux dwc3 configures the non-control endpoints at SET_CONFIGURATION
 * and disables them on USB reset, so repeat DEPCFG here rather than
 * relying on the start-up configuration surviving the reset. */
static int
usb32_bulk_on(struct gta4l_usb_gadget *g)
{
	uint32_t p0;
	uint32_t reg;
	uint32_t next;

	p0 = USB32_DEPCFG_EP_TYPE(2) |
	    USB32_DEPCFG_MAX_PACKET_SIZE(USB32_BULK_MAXPACKET);
	if (usb32_dep_cmd(g, USB32_EP_BULK_OUT, USB32_DEPCMD_SETEPCONFIG,
	    p0, USB32_DEPCFG_XFER_COMPLETE_EN |
	    USB32_DEPCFG_XFER_NOT_READY_EN |
	    USB32_DEPCFG_XFER_IN_PROGRESS_EN |
	    USB32_DEPCFG_EP_NUMBER(USB32_EP_BULK_OUT), 0, 0) < 0) {
		return -1;
	}
	p0 |= USB32_DEPCFG_FIFO_NUMBER(USB32_EP_BULK_IN >> 1);
	if (usb32_dep_cmd(g, USB32_EP_BULK_IN, USB32_DEPCMD_SETEPCONFIG,
	    p0, USB32_DEPCFG_XFER_COMPLETE_EN |
	    USB32_DEPCFG_XFER_IN_PROGRESS_EN |
	    USB32_DEPCFG_EP_NUMBER(USB32_EP_BULK_IN), 0, 0) < 0) {
		return -1;
	}
	p0 = USB32_DEPCFG_EP_TYPE(3) |
	    USB32_DEPCFG_MAX_PACKET_SIZE(USB32_INTR_MAXPACKET) |
	    USB32_DEPCFG_FIFO_NUMBER(USB32_EP_INTR_IN >> 1);
	if (usb32_dep_cmd(g, USB32_EP_INTR_IN, USB32_DEPCMD_SETEPCONFIG,
	    p0, USB32_DEPCFG_XFER_COMPLETE_EN |
	    USB32_DEPCFG_XFER_IN_PROGRESS_EN |
	    USB32_DEPCFG_BINTERVAL_M1(USB32_DEPCFG_BINTERVAL_M1_16) |
	    USB32_DEPCFG_EP_NUMBER(USB32_EP_INTR_IN), 0, 0) < 0) {
		return -1;
	}
	reg = g->bus->read32(g->bus->ctx, USB32_DWC3_DALEPENA);
	next = reg | usb32_bulk_mask();
	g->bus->write32(g->bus->ctx, USB32_DWC3_DALEPENA, next);
	usb32_log(g, "bulk on", reg, next);
	return 0;
}

/* End a started bulk transfer and release its XferRscIdx, as Linux dwc3
 * does before disabling an endpoint on reset or deconfiguration. */
static void
usb32_end_transfer(struct gta4l_usb_gadget *g, uint32_t ep, uint32_t *rsc,
    const char *msg)
{
	uint32_t cmd;

	if (*rsc == 0u) {
		return;
	}
	usb32_log(g, msg, ep, *rsc);
	cmd = USB32_DEPCMD_ENDTRANSFER | USB32_DEPCMD_CMDIOC |
	    USB32_DEPCMD_HIPRI_FORCERM | (*rsc << 16);
	(void)usb32_dep_cmd(g, ep, cmd, 0, 0, 0, 0);
	*rsc = 0;
}

static void
usb32_end_bulk(struct gta4l_usb_gadget *g)
{
	usb32_end_transfer(g, USB32_EP_BULK_OUT, &g->out_rsc, "end bulk out");
	usb32_end_transfer(g, USB32_EP_BULK_IN, &g->in_rsc, "end bulk in");
}

static void
usb32_bulk_off(struct gta4l_usb_gadget *g, const char *msg)
{
	uint32_t reg = g->bus->read32(g->bus->ctx, USB32_DWC3_DALEPENA);
	uint32_t next = reg & ~usb32_bulk_mask();

	if (next != reg) {
		g->bus->write32(g->bus->ctx, USB32_DWC3_DALEPENA, next);
	}
	usb32_log(g, msg, reg, next);
}

static uint32_t
usb32_trb_status(struct gta4l_usb_gadget *g)
{
	return (usb32_get_le32(g->trb + 8) >> 28) & 0x0fu;
}

static uint32_t
usb32_trb_ctrl(uint32_t type, int chain)
{
	uint32_t ctrl = USB32_TRB_CTRL_TYPE(type) | USB32_TRB_CTRL_ISP_IMI |
	    USB32_TRB_CTRL_HWO;

	if (chain) {
		ctrl |= USB32_TRB_CTRL_CHN;
	} else {
		ctrl |= USB32_TRB_CTRL_IOC | USB32_TRB_CTRL_LST;
	}
	return ctrl;
}

static int
usb32_arm_setup(struct gta4l_usb_gadget *g)
{
	g->state = GTA4L_USB_STATE_SETUP;
	usb32_flush(g, g->ctrl, GTA4L_USB_CTRL_BUF_SIZE);
	usb32_write_trb(g, 0, g->ctrl_phys, 8,
	    usb32_trb_ctrl(USB32_TRBCTL_SETUP, 0));
	usb32_flush(g, g->trb, GTA4L_USB_TRB_STRIDE);
	return usb32_dep_cmd(g, 0, USB32_DEPCMD_STARTTRANSFER,
	    (uint32_t)(g->trb_phys >> 32), (uint32_t)g->trb_phys, 0, 0);
}

static int
usb32_arm_data_in(struct gta4l_usb_gadget *g, uint32_t length)
{
	usb32_flush(g, g->ctrl, GTA4L_USB_CTRL_BUF_SIZE);
	usb32_write_trb(g, 0, g->ctrl_phys, length,
	    usb32_trb_ctrl(USB32_TRBCTL_DATA, 0));
	usb32_flush(g, g->trb, GTA4L_USB_TRB_STRIDE);
	return usb32_dep_cmd(g, 1, USB32_DEPCMD_STARTTRANSFER,
	    (uint32_t)(g->trb_phys >> 32), (uint32_t)g->trb_phys, 0, 0);
}

static int
usb32_arm_data_out(struct gta4l_usb_gadget *g, uint32_t length)
{
	usb32_flush(g, g->ctrl, GTA4L_USB_CTRL_BUF_SIZE);
	if (length != 0u && (length % USB32_EP0_MAXPACKET) != 0u) {
		/* DWC3 needs an aligned OUT length: chain the real buffer
		 * with a padding TRB that absorbs the rest of the packet. */
		usb32_write_trb(g, 0, g->ctrl_phys, length,
		    usb32_trb_ctrl(USB32_TRBCTL_DATA, 1));
		usb32_write_trb(g, 1, g->ctrl_phys + USB32_BOUNCE_OFFSET,
		    USB32_EP0_MAXPACKET -
		    (length % USB32_EP0_MAXPACKET),
		    usb32_trb_ctrl(USB32_TRBCTL_DATA, 0));
		usb32_flush(g, g->trb, 2u * GTA4L_USB_TRB_STRIDE);
	} else {
		usb32_write_trb(g, 0, g->ctrl_phys, length,
		    usb32_trb_ctrl(USB32_TRBCTL_DATA, 0));
		usb32_flush(g, g->trb, GTA4L_USB_TRB_STRIDE);
	}
	return usb32_dep_cmd(g, 0, USB32_DEPCMD_STARTTRANSFER,
	    (uint32_t)(g->trb_phys >> 32), (uint32_t)g->trb_phys, 0, 0);
}

static int
usb32_arm_status(struct gta4l_usb_gadget *g, uint32_t ep, uint32_t type)
{
	usb32_write_trb(g, 0, g->ctrl_phys, 0, usb32_trb_ctrl(type, 0));
	usb32_flush(g, g->trb, GTA4L_USB_TRB_STRIDE);
	return usb32_dep_cmd(g, ep, USB32_DEPCMD_STARTTRANSFER,
	    (uint32_t)(g->trb_phys >> 32), (uint32_t)g->trb_phys, 0, 0);
}

static void
usb32_stall_restart(struct gta4l_usb_gadget *g)
{
	g->stalls++;
	usb32_log(g, "ep0 stall", ((uint32_t)g->setups << 16) | g->state, 0);
	(void)usb32_dep_cmd(g, 0, USB32_DEPCMD_SETSTALL, 0, 0, 0, 0);
	g->three_stage = 0;
	g->expect_in = 0;
	(void)usb32_arm_setup(g);
}

static uint32_t
usb32_copy_desc(struct gta4l_usb_gadget *g, const uint8_t *src,
    uint32_t total, uint32_t wLength)
{
	uint32_t len = total;
	uint32_t i;

	if (len > wLength) {
		len = wLength;
	}
	if (len > GTA4L_USB_CTRL_BUF_SIZE) {
		len = GTA4L_USB_CTRL_BUF_SIZE;
	}
	for (i = 0; i < len; i++) {
		g->ctrl[i] = src[i];
	}
	return len;
}

static uint32_t
usb32_string_desc(struct gta4l_usb_gadget *g, uint32_t index,
    uint32_t wLength)
{
	const char *s;
	uint32_t slen;
	uint32_t dlen;
	uint32_t i;
	uint32_t len;

	if (index == 0u) {
		static const uint8_t langid[] = { 4, 3, 0x09, 0x04 };
		return usb32_copy_desc(g, langid, sizeof(langid), wLength);
	}
	if (index > 3u) {
		return 0xffffffffu;
	}
	s = usb32_strings[index - 1u];
	slen = 0;
	while (s[slen] != '\0') {
		slen++;
	}
	if (slen > 60u) {
		slen = 60u;
	}
	dlen = 2u + 2u * slen;
	if (dlen > wLength) {
		dlen = wLength;
	}
	if (dlen > GTA4L_USB_CTRL_BUF_SIZE) {
		dlen = GTA4L_USB_CTRL_BUF_SIZE;
	}
	if (dlen > 0u) {
		g->ctrl[0] = (uint8_t)(2u + 2u * slen);
	}
	if (dlen > 1u) {
		g->ctrl[1] = 3;
	}
	len = dlen;
	for (i = 2u; i + 1u < dlen; i += 2u) {
		g->ctrl[i] = (uint8_t)s[(i - 2u) / 2u];
		g->ctrl[i + 1u] = 0;
	}
	return len;
}

static uint32_t
usb32_handle_setup(struct gta4l_usb_gadget *g, uint8_t bm, uint8_t req,
    uint16_t wValue, uint16_t wIndex, uint16_t wLength, uint32_t *out_len)
{
	uint32_t type = bm & 0x60u;
	uint32_t recip = bm & 0x1fu;

	*out_len = 0;
	if (type == 0x20u) {
		if (bm == 0xa1u && req == 0x21u) {
			/* CDC GET_LINE_CODING */
			*out_len = usb32_copy_desc(g, usb32_line_coding,
			    sizeof(usb32_line_coding), wLength);
			return USB32_ACT_IN;
		}
		if (bm == 0x21u && req == 0x20u) {
			/* CDC SET_LINE_CODING: 7-byte OUT data stage */
			if (wLength != 7u) {
				return USB32_ACT_STALL;
			}
			*out_len = 7u;
			return USB32_ACT_OUT;
		}
		if (bm == 0x21u && req == 0x22u) {
			/* CDC SET_CONTROL_LINE_STATE */
			uint8_t *out_trb = g->data + USB32_DATA_OUT_TRB_OFF;

			if (wLength != 0u) {
				return USB32_ACT_STALL;
			}
			usb32_flush(g, out_trb, GTA4L_USB_TRB_STRIDE);
			usb32_log(g, "tty line state", wValue,
			    g->bus->read32(g->bus->ctx, USB32_DWC3_DALEPENA));
			usb32_log(g, "tty out trb",
			    usb32_get_le32(out_trb + 12),
			    usb32_get_le32(out_trb + 8));
			return USB32_ACT_STATUS;
		}
		return USB32_ACT_STALL;
	}
	if (type != 0x00u) {
		return USB32_ACT_STALL;
	}
	switch (req) {
	case 0x06: { /* GET_DESCRIPTOR */
		uint32_t dtype = (uint32_t)(wValue >> 8);
		uint32_t index = wValue & 0xffu;

		if (dtype == 1u && index == 0u) {
			*out_len = usb32_copy_desc(g, usb32_device_desc,
			    sizeof(usb32_device_desc), wLength);
			return USB32_ACT_IN;
		}
		if (dtype == 2u && index == 0u) {
			*out_len = usb32_copy_desc(g, usb32_config_desc,
			    sizeof(usb32_config_desc), wLength);
			return USB32_ACT_IN;
		}
		if (dtype == 3u) {
			*out_len = usb32_string_desc(g, index, wLength);
			if (*out_len == 0xffffffffu) {
				return USB32_ACT_STALL;
			}
			return USB32_ACT_IN;
		}
		return USB32_ACT_STALL;
	}
	case 0x05: { /* SET_ADDRESS */
		uint32_t reg;

		if (wLength != 0u || wValue > 127u) {
			return USB32_ACT_STALL;
		}
		g->devaddr = wValue;
		reg = g->bus->read32(g->bus->ctx, USB32_DWC3_DCFG);
		reg &= ~USB32_DWC3_DCFG_DEVADDR_MASK;
		reg |= ((uint32_t)wValue << 3) &
		    USB32_DWC3_DCFG_DEVADDR_MASK;
		g->bus->write32(g->bus->ctx, USB32_DWC3_DCFG, reg);
		usb32_log(g, "set address", wValue, 0);
		return USB32_ACT_STATUS;
	}
	case 0x08: /* GET_CONFIGURATION */
		g->ctrl[0] = (uint8_t)g->config;
		*out_len = (wLength > 1u) ? 1u : wLength;
		return USB32_ACT_IN;
	case 0x09: { /* SET_CONFIGURATION */
		uint32_t cfg = wValue & 0xffu;

		if (wLength != 0u || cfg > 1u) {
			return USB32_ACT_STALL;
		}
		g->config = cfg;
		usb32_log(g, "set configuration", cfg, 0);
		if (cfg == 1u) {
			usb32_end_bulk(g);
			g->bulk_armed = 0;
			g->bulk_in_busy = 0;
			g->line_len = 0;
			if (usb32_bulk_on(g) < 0) {
				usb32_log(g, "bulk on failed", 0, 0);
			} else {
				(void)usb32_arm_bulk_out(g);
			}
		} else {
			usb32_end_bulk(g);
			g->bulk_armed = 0;
			g->bulk_in_busy = 0;
			g->line_len = 0;
			usb32_bulk_off(g, "bulk off");
		}
		return USB32_ACT_STATUS;
	}
	case 0x00: /* GET_STATUS */
		g->ctrl[0] = 0;
		g->ctrl[1] = 0;
		*out_len = (wLength > 2u) ? 2u : wLength;
		return USB32_ACT_IN;
	case 0x0a: /* GET_INTERFACE */
		if (wIndex > 1u) {
			return USB32_ACT_STALL;
		}
		g->ctrl[0] = 0;
		*out_len = (wLength > 1u) ? 1u : wLength;
		return USB32_ACT_IN;
	case 0x0b: /* SET_INTERFACE */
		if (wLength != 0u || wIndex > 1u || wValue != 0u) {
			return USB32_ACT_STALL;
		}
		return USB32_ACT_STATUS;
	case 0x01: /* CLEAR_FEATURE */
	case 0x03: /* SET_FEATURE */
		if (wLength != 0u) {
			return USB32_ACT_STALL;
		}
		(void)recip;
		return USB32_ACT_STATUS;
	default:
		return USB32_ACT_STALL;
	}
}

static void
usb32_inspect_setup(struct gta4l_usb_gadget *g)
{
	uint8_t setup[8];
	uint32_t i;
	uint32_t action;
	uint32_t len = 0;
	uint16_t wValue;
	uint16_t wIndex;
	uint16_t wLength;

	usb32_flush(g, g->ctrl, 8);
	for (i = 0; i < 8u; i++) {
		setup[i] = g->ctrl[i];
	}
	g->setups++;
	wValue = (uint16_t)(setup[2] | ((uint16_t)setup[3] << 8));
	wIndex = (uint16_t)(setup[4] | ((uint16_t)setup[5] << 8));
	wLength = (uint16_t)(setup[6] | ((uint16_t)setup[7] << 8));
	usb32_log(g, "setup",
	    ((uint32_t)setup[0] << 24) | ((uint32_t)setup[1] << 16) | wValue,
	    ((uint32_t)wIndex << 16) | wLength);
	action = usb32_handle_setup(g, setup[0], setup[1], wValue, wIndex,
	    wLength, &len);
	if (action == USB32_ACT_STALL) {
		usb32_stall_restart(g);
		return;
	}
	if (action == USB32_ACT_STATUS) {
		g->three_stage = 0;
		g->expect_in = 0;
		g->state = GTA4L_USB_STATE_WAIT_STATUS;
		return;
	}
	if (len == 0u) {
		g->three_stage = 0;
		g->expect_in = 0;
		g->state = GTA4L_USB_STATE_WAIT_STATUS;
		return;
	}
	g->three_stage = 1;
	g->ctrl_len = len;
	if (action == USB32_ACT_IN) {
		g->expect_in = 1;
		g->state = GTA4L_USB_STATE_DATA_IN;
		if (usb32_arm_data_in(g, len) < 0) {
			usb32_stall_restart(g);
		}
	} else {
		g->expect_in = 0;
		g->state = GTA4L_USB_STATE_DATA_OUT;
		if (usb32_arm_data_out(g, len) < 0) {
			usb32_stall_restart(g);
		}
	}
}

static void
usb32_endpoint_event(struct gta4l_usb_gadget *g, uint32_t raw)
{
	uint32_t ep = (raw >> 1) & 0x1fu;
	uint32_t ev = (raw >> 6) & 0x0fu;
	uint32_t st = (raw >> 12) & 0x0fu;

	if (ev == USB32_DEPEVT_XFERCOMPLETE &&
	    ep == USB32_EP_BULK_OUT && g->bulk_armed) {
		uint8_t *out_trb = g->data + USB32_DATA_OUT_TRB_OFF;
		uint32_t size;
		uint32_t residual;
		uint32_t received;
		uint32_t sts;

		usb32_flush(g, out_trb, GTA4L_USB_TRB_STRIDE);
		size = usb32_get_le32(out_trb + 8);
		sts = (size >> 28) & 0x0fu;
		residual = size & 0x00ffffffu;
		if (residual > USB32_BULK_MAXPACKET) {
			residual = USB32_BULK_MAXPACKET;
		}
		received = USB32_BULK_MAXPACKET - residual;
		usb32_flush(g, g->data + USB32_DATA_OUT_OFF,
		    USB32_BULK_MAXPACKET);
		g->bulk_armed = 0;
		g->out_rsc = 0;
		if (sts == 0u && received != 0u) {
			g->rx_packets++;
			g->rx_bytes += received;
			usb32_feed_line(g, g->data + USB32_DATA_OUT_OFF,
			    received);
		} else {
			usb32_log(g, "bulk out status", sts, size);
		}
		(void)usb32_arm_bulk_out(g);
		return;
	}
	if (ev == USB32_DEPEVT_XFERCOMPLETE &&
	    ep == USB32_EP_BULK_IN && g->bulk_in_busy) {
		g->bulk_in_busy = 0;
		g->in_rsc = 0;
		g->tx_done++;
		usb32_log(g, "bulk in done", g->tx_done, 0);
		return;
	}
	if (ep >= 2u) {
		/* Cap bulk diagnostics so an idle host cannot flood the log. */
		if (g->bulk_logs < 16u) {
			g->bulk_logs++;
			usb32_log(g, "ep event",
			    (ep << 8) | (ev << 4) | st,
			    (raw >> 16) & 0xffffu);
		}
		return;
	}
	switch (ev) {
	case USB32_DEPEVT_XFERCOMPLETE:
		if (g->state == GTA4L_USB_STATE_SETUP ||
		    usb32_trb_status(g) == USB32_TRB_STATUS_SETUP_PENDING) {
			usb32_inspect_setup(g);
		} else if (g->state == GTA4L_USB_STATE_DATA_IN ||
		    g->state == GTA4L_USB_STATE_DATA_OUT) {
			g->state = GTA4L_USB_STATE_WAIT_STATUS;
		} else if (g->state == GTA4L_USB_STATE_WAIT_STATUS) {
			if (usb32_arm_setup(g) < 0) {
				usb32_log(g, "ep0 rearm failed", ep, 0);
			}
		}
		break;
	case USB32_DEPEVT_XFERNOTREADY:
		if (st == USB32_DEPEVT_STATUS_CONTROL_STATUS &&
		    g->state == GTA4L_USB_STATE_WAIT_STATUS) {
			uint32_t type = g->three_stage ?
			    USB32_TRBCTL_STATUS3 : USB32_TRBCTL_STATUS2;

			if (usb32_arm_status(g, ep, type) < 0) {
				usb32_stall_restart(g);
			}
		}
		break;
	default:
		break;
	}
}

static void
usb32_device_event(struct gta4l_usb_gadget *g, uint32_t raw)
{
	uint32_t type = (raw >> 8) & 0x0fu;
	uint32_t info = (raw >> 16) & 0x1ffu;

	usb32_log(g, "device event", type, info);
	switch (type) {
	case USB32_EVT_DISCONNECT:
		g->state = GTA4L_USB_STATE_OFF;
		break;
	case USB32_EVT_RESET: {
		uint32_t reg;

		usb32_end_bulk(g);
		g->devaddr = 0;
		g->config = 0;
		g->bulk_armed = 0;
		g->bulk_in_busy = 0;
		g->line_len = 0;
		usb32_bulk_off(g, "reset bulk off");
		reg = g->bus->read32(g->bus->ctx, USB32_DWC3_DCFG);
		reg &= ~USB32_DWC3_DCFG_DEVADDR_MASK;
		g->bus->write32(g->bus->ctx, USB32_DWC3_DCFG, reg);
		if (g->state != GTA4L_USB_STATE_SETUP) {
			usb32_stall_restart(g);
		}
		break;
	}
	case USB32_EVT_CONNECT_DONE:
		/* High speed: EP0 max packet 64 is already configured. */
		break;
	case USB32_EVT_LINK_CHANGE:
		break;
	default:
		break;
	}
}

static void
usb32_event_word(struct gta4l_usb_gadget *g, uint32_t raw)
{
	/* DWC3 event bit 0: set on device events, clear on endpoint events. */
	if ((raw & 1u) == 0u) {
		usb32_endpoint_event(g, raw);
	} else {
		usb32_device_event(g, raw);
	}
}

void
gta4l_usb_gadget_init(struct gta4l_usb_gadget *g,
    const struct gta4l_usb_bus *bus, void *evbuf, uint64_t evphys,
    uint32_t evsize, void *ctrl, uint64_t ctrl_phys, void *trb,
    uint64_t trb_phys, void *data, uint64_t data_phys)
{
	g->bus = bus;
	g->evbuf = (uint8_t *)evbuf;
	g->evphys = evphys;
	g->evsize = evsize;
	g->lpos = 0;
	g->ctrl = (uint8_t *)ctrl;
	g->ctrl_phys = ctrl_phys;
	g->trb = (uint8_t *)trb;
	g->trb_phys = trb_phys;
	g->data = (uint8_t *)data;
	g->data_phys = data_phys;
	g->state = GTA4L_USB_STATE_OFF;
	g->devaddr = 0;
	g->config = 0;
	g->three_stage = 0;
	g->expect_in = 0;
	g->ctrl_len = 0;
	g->events = 0;
	g->setups = 0;
	g->stalls = 0;
	g->line_len = 0;
	g->reboot_requested = 0;
	g->rx_packets = 0;
	g->rx_bytes = 0;
	g->tx_done = 0;
	g->bulk_armed = 0;
	g->bulk_in_busy = 0;
	g->bulk_logs = 0;
	g->out_rsc = 0;
	g->in_rsc = 0;
}

int
gta4l_usb_gadget_start(struct gta4l_usb_gadget *g)
{
	uint32_t p0;
	uint32_t reg;
	uint32_t i;

	g->lpos = 0;
	g->events = 0;
	g->setups = 0;
	g->stalls = 0;
	g->devaddr = 0;
	g->config = 0;
	g->three_stage = 0;
	g->expect_in = 0;
	g->line_len = 0;
	g->reboot_requested = 0;
	g->rx_packets = 0;
	g->rx_bytes = 0;
	g->tx_done = 0;
	g->bulk_armed = 0;
	g->bulk_in_busy = 0;
	g->bulk_logs = 0;
	g->out_rsc = 0;
	g->in_rsc = 0;
	reg = g->bus->read32(g->bus->ctx, USB32_DWC3_DCFG);
	reg &= ~USB32_DWC3_DCFG_DEVADDR_MASK;
	g->bus->write32(g->bus->ctx, USB32_DWC3_DCFG, reg);
	if (usb32_dep_cmd(g, 0, USB32_DEPCMD_DEPSTARTCFG, 0, 0, 0, 0) < 0) {
		return -1;
	}
	for (i = 0; i < 32u; i++) {
		if (usb32_dep_cmd(g, i, USB32_DEPCMD_SETTRANSFRESOURCE, 1, 0,
		    0, 0) < 0) {
			return -1;
		}
	}
	p0 = USB32_DEPCFG_MAX_PACKET_SIZE(USB32_EP0_MAXPACKET);
	if (usb32_dep_cmd(g, 0, USB32_DEPCMD_SETEPCONFIG, p0,
	    USB32_DEPCFG_XFER_COMPLETE_EN | USB32_DEPCFG_XFER_NOT_READY_EN |
	    USB32_DEPCFG_EP_NUMBER(0), 0, 0) < 0) {
		return -1;
	}
	if (usb32_dep_cmd(g, 1, USB32_DEPCMD_SETEPCONFIG, p0,
	    USB32_DEPCFG_XFER_COMPLETE_EN | USB32_DEPCFG_XFER_NOT_READY_EN |
	    USB32_DEPCFG_EP_NUMBER(1), 0, 0) < 0) {
		return -1;
	}
	/* Bulk OUT 0x01 (physical 2), bulk IN 0x81 (3), interrupt IN 0x82 (5)
	 * are configured at SET_CONFIGURATION, like Linux dwc3. */
	reg = g->bus->read32(g->bus->ctx, USB32_DWC3_DALEPENA);
	g->bus->write32(g->bus->ctx, USB32_DWC3_DALEPENA,
	    reg | (1u << 0) | (1u << 1));
	g->bus->write32(g->bus->ctx, USB32_DWC3_DEVTEN,
	    USB32_DWC3_DEVTEN_VALUE);
	if (usb32_arm_setup(g) < 0) {
		g->state = GTA4L_USB_STATE_OFF;
		return -1;
	}
	usb32_log(g, "enum start", 0, 0);
	return 0;
}

int
gta4l_usb_gadget_poll(struct gta4l_usb_gadget *g)
{
	uint32_t count;
	uint32_t i;
	uint32_t off;
	uint32_t done = 0;

	count = g->bus->read32(g->bus->ctx, USB32_DWC3_GEVNTCOUNT) &
	    0xfffcu;
	if (count == 0u) {
		return 0;
	}
	if (count > g->evsize) {
		count = g->evsize;
	}
	usb32_flush(g, g->evbuf, g->evsize);
	off = g->lpos;
	for (i = 0; i + 3u < count; i += 4u) {
		uint32_t raw = usb32_get_le32(g->evbuf + off);

		off += 4u;
		if (off >= g->evsize) {
			off = 0;
		}
		g->events++;
		done += 4u;
		usb32_event_word(g, raw);
	}
	g->lpos = off;
	if (done != 0u) {
		g->bus->write32(g->bus->ctx, USB32_DWC3_GEVNTCOUNT, done);
	}
	return (int)done;
}
