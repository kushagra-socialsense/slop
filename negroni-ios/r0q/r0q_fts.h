/*
 * Galaxy S22 (r0q, SM-S901E) touch: STM FTS2BA61Y on SPI, bit-banged on the TLMM pins of QUPv3 wrapper 1 SE0
 * (mode 0, about 400 kHz). Selected by boot-arg negronitouch=2 (1 = the OnePlus 10 Pro S3908 driver, 0 = off).
 *
 * Facts (r0q live DT, touchscreen@0 "stm,stm_ts_spi" under spi@a80000):
 *   MISO GPIO28, MOSI GPIO29, CLK GPIO30 (spi_*_tsp_active), CS GPIO31 (sec,gpio_spi_cs), ATTN GPIO46 (sec,irq_gpio,
 *   level low), supplies tsp_io = pm8350c_l8 1.8 V ("ldoc8"), tsp_avdd = pm8350c_l11 3.0 V ("ldoc11"),
 *   sec,max_coords 4096x4096, panel 1080x2340.
 * Protocol (Samsung sec_input stm_spi: stm_spi.c framing, stm_fn.c reset/ready/scan mode, stm_core.c events):
 *   write    CS low, [0xC0] cmd data..., CS high; commands A0 A2 A4 FA FB are sent without the 0xC0 prefix
 *   read     [0xC0 reg] write, then CS low, D1 00 00 <dummy>, data..., CS high; event read 87 <dummy> data...
 *   events   16 bytes; byte0 bits 0-1 = event id (0 coordinate, 1 status), coordinate: tid = bits 2-5,
 *            action = bits 6-7 (1 press, 2 move, 3 release), x = b1<<4 | b3>>4, y = b2<<4 | b3&15
 * Only volatile IC commands are sent: system reset, read ID and events, touch type, clear events, scan mode.
 * No calibration, no flash or firmware access.
 *
 * Boot-args: negronitouchlog=1 (log events), negronitouch_maxx / _maxy (coordinate range, default 4096),
 * negronitouch_flip (bit 0 mirror x, bit 1 mirror y, bit 2 swap x/y, applied on the raw values).
 */
#ifndef NEGRONI_R0Q_FTS_H
#define NEGRONI_R0Q_FTS_H

#define R0Q_MISO        28
#define R0Q_MOSI        29
#define R0Q_CLK         30
#define R0Q_CS          31
#define R0Q_ATTN        46
#define R0Q_PINS_PA     (TLMM_BASE + TLMM_CTL(R0Q_MISO))
#define R0Q_PINS_LEN    ((uint32_t)(R0Q_ATTN - R0Q_MISO + 1) * 0x1000u)
#define R0Q_P(n)        ((unsigned)((n) - R0Q_MISO))
#define R0Q_PANEL_W     1080
#define R0Q_PANEL_H     2340
/* NegroniHID maps y as a 1080x2412 panel centered in 2436 rows (offset 12); the framebuffer centers the
 * 2340-row panel (offset 48): shift by the difference so a touch lands on the pixel under the finger.
 * With negronifb_fit=1 the framebuffer scales the 1125x2436 display onto the whole panel and the touch is
 * reported in display coordinates (NegroniHID takes them as they are). */
#define R0Q_HID_DY      36
#define R0Q_LOGICAL_W   1125
#define R0Q_LOGICAL_H   2436
#define R0Q_FINGERS     10

extern int negroni_rpmh_r0q_touch_rails(void);  /* negroni_rpmh.c: ldoc8 1.8 V + ldoc11 3.0 V votes */

static struct {
	volatile uint8_t *p;
	uint32_t maxx, maxy, flip, fit;
	uint32_t active;
	int x[R0Q_FINGERS], y[R0Q_FINGERS];
} r0q = { NULL, 4096, 4096, 0, 0, 0, { 0 }, { 0 } };

static uint8_t
r0q_byte(uint8_t out)
{
	uint8_t in = 0;
	for (int b = 7; b >= 0; b--) {
		tlmm_out(r0q.p, R0Q_P(R0Q_MOSI), (out >> b) & 1);
		delay(1);
		tlmm_out(r0q.p, R0Q_P(R0Q_CLK), 1);
		delay(1);
		in = (uint8_t)((in << 1) | (tlmm_in(r0q.p, R0Q_P(R0Q_MISO)) ? 1 : 0));
		tlmm_out(r0q.p, R0Q_P(R0Q_CLK), 0);
	}
	return in;
}

static void
r0q_cs(int high)
{
	tlmm_out(r0q.p, R0Q_P(R0Q_CS), high);
	delay(high ? 10 : 2);
}

static bool
r0q_raw_cmd(uint8_t c)
{
	return c == 0xA0 || c == 0xA2 || c == 0xA4 || c == 0xFA || c == 0xFB;
}

static void
r0q_write(const uint8_t *cmd, unsigned n)
{
	r0q_cs(0);
	if (!r0q_raw_cmd(cmd[0])) {
		(void)r0q_byte(0xC0);
	}
	for (unsigned i = 0; i < n; i++) {
		(void)r0q_byte(cmd[i]);
	}
	r0q_cs(1);
}

static void
r0q_read(uint8_t reg, uint8_t *buf, unsigned n)
{
	if (reg == 0x87) {
		r0q_cs(0);
		(void)r0q_byte(0x87);
	} else {
		r0q_write(&reg, 1);
		r0q_cs(0);
		(void)r0q_byte(0xD1);
		(void)r0q_byte(0x00);
		(void)r0q_byte(0x00);
	}
	(void)r0q_byte(0x00);   /* dummy */
	for (unsigned i = 0; i < n; i++) {
		buf[i] = r0q_byte(0x00);
	}
	r0q_cs(1);
}

static int
r0q_attn(void)
{
	return tlmm_in(r0q.p, R0Q_P(R0Q_ATTN)) ? 0 : 1;     /* active low */
}

/* 0 ready, 1 no ready event (last event in ev), 2 bus reads all 0xff (no chip / no power) */
static int
r0q_wait_ready(uint8_t ev[16], unsigned tries)
{
	for (unsigned i = 0; i < tries; i++) {
		r0q_read(0x87, ev, 16);
		if (ev[0] == 0xff && ev[1] == 0xff && ev[2] == 0xff) {
			return 2;
		}
		/* status event, stype INFO (2), status id READY (0) */
		if ((ev[0] & 3) == 1 && ((ev[0] >> 2) & 0xf) == 2 && ev[1] == 0x00) {
			return 0;
		}
		IOSleep(5);
	}
	return 1;
}

static void
r0q_release_all(void)
{
	for (unsigned id = 0; id < R0Q_FINGERS; id++) {
		if (r0q.active & (1u << id)) {
			negroni_hid_touch((int)id, 0, r0q.x[id], r0q.y[id]);
		}
	}
	r0q.active = 0;
}

static void
r0q_coordinate(const uint8_t *e, int log)
{
	unsigned id = (e[0] >> 2) & 0xf, action = (e[0] >> 6) & 3;
	uint32_t rx = ((uint32_t)e[1] << 4) | (e[3] >> 4), ry = ((uint32_t)e[2] << 4) | (e[3] & 0xf);
	if (id >= R0Q_FINGERS || action == 0) {
		return;
	}
	uint32_t ax = rx, ay = ry, mx = r0q.maxx, my = r0q.maxy;
	if (r0q.flip & 4) {
		ax = ry; ay = rx; mx = r0q.maxy; my = r0q.maxx;
	}
	ax = ax >= mx ? mx - 1 : ax;
	ay = ay >= my ? my - 1 : ay;
	if (r0q.flip & 1) {
		ax = mx - 1 - ax;
	}
	if (r0q.flip & 2) {
		ay = my - 1 - ay;
	}
	int x, y;
	if (r0q.fit) {
		x = (int)((uint64_t)ax * R0Q_LOGICAL_W / mx);
		y = (int)((uint64_t)ay * R0Q_LOGICAL_H / my);
	} else {
		x = (int)((uint64_t)ax * R0Q_PANEL_W / mx);
		y = (int)((uint64_t)ay * R0Q_PANEL_H / my) + R0Q_HID_DY;
	}
	uint32_t bit = 1u << id;
	if (action == 3) {
		if (r0q.active & bit) {
			negroni_hid_touch((int)id, 0, x, y);
		}
		r0q.active &= ~bit;
	} else {
		negroni_hid_touch((int)id, 1, x, y);
		negroni_input_boost();
		negroni_cpuperf_input();
		r0q.active |= bit;
	}
	r0q.x[id] = x;
	r0q.y[id] = y;
	if (log && (action != 2 || log > 1)) {
		printf("NEGRONI TOUCH: r0q finger %u %s raw %u,%u -> %d,%d\n", id,
		    action == 1 ? "down" : action == 2 ? "move" : "up", rx, ry, x, y);
	}
}

static void
r0q_touch_thread(int log, uint32_t dark_ms)
{
	uint8_t ev[16];
	(void)PE_parse_boot_argn("negronitouch_maxx", &r0q.maxx, sizeof(r0q.maxx));
	(void)PE_parse_boot_argn("negronitouch_maxy", &r0q.maxy, sizeof(r0q.maxy));
	(void)PE_parse_boot_argn("negronitouch_flip", &r0q.flip, sizeof(r0q.flip));
	(void)PE_parse_boot_argn("negronifb_fit", &r0q.fit, sizeof(r0q.fit));
	r0q.maxx = r0q.maxx < 16 ? 4096 : r0q.maxx;
	r0q.maxy = r0q.maxy < 16 ? 4096 : r0q.maxy;

	int rails = negroni_rpmh_r0q_touch_rails();
	vm_offset_t va = ml_io_map(R0Q_PINS_PA, R0Q_PINS_LEN);
	if (!va) {
		printf("NEGRONI TOUCH: r0q TLMM mapping failed\n");
		return;
	}
	r0q.p = (volatile uint8_t *)va;
	uint32_t in = TLMM_FUNC(0) | TLMM_DRIVE_MA(2);
	tlmm_out(r0q.p, R0Q_P(R0Q_CS), 1);
	tlmm_out(r0q.p, R0Q_P(R0Q_CLK), 0);
	tlmm_out(r0q.p, R0Q_P(R0Q_MOSI), 0);
	tlmm_cfg(r0q.p, R0Q_P(R0Q_CS), in | TLMM_PULL_NONE | TLMM_OE);
	tlmm_cfg(r0q.p, R0Q_P(R0Q_CLK), TLMM_FUNC(0) | TLMM_DRIVE_MA(6) | TLMM_PULL_NONE | TLMM_OE);
	tlmm_cfg(r0q.p, R0Q_P(R0Q_MOSI), TLMM_FUNC(0) | TLMM_DRIVE_MA(6) | TLMM_PULL_NONE | TLMM_OE);
	tlmm_cfg(r0q.p, R0Q_P(R0Q_MISO), in | TLMM_PULL_DOWN);
	tlmm_cfg(r0q.p, R0Q_P(R0Q_ATTN), in | TLMM_PULL_UP);
	IOSleep(100);   /* rails up (sec_input TOUCH_POWER_ON_DWORK_TIME is 70 ms) */

	int ready = r0q_wait_ready(ev, 20);
	printf("NEGRONI TOUCH: r0q FTS rails-failed-mask=%#x attn=%d ready=%d ev %02x %02x %02x %02x %02x %02x %02x %02x\n",
	    rails, r0q_attn(), ready, ev[0], ev[1], ev[2], ev[3], ev[4], ev[5], ev[6], ev[7]);
	if (ready != 0) {
		static const uint8_t reset[6] = { 0xFA, 0x20, 0x00, 0x00, 0x24, 0x81 };     /* stm_ts_systemreset */
		r0q_write(reset, sizeof(reset));
		IOSleep(30);
		ready = r0q_wait_ready(ev, 40);
		printf("NEGRONI TOUCH: r0q after system reset ready=%d ev %02x %02x %02x %02x %02x %02x %02x %02x\n",
		    ready, ev[0], ev[1], ev[2], ev[3], ev[4], ev[5], ev[6], ev[7]);
	}
	uint8_t id[5] = { 0 };
	r0q_read(0x22, id, sizeof(id));     /* STM_TS_READ_DEVICE_ID: 2 chars + chip id (48 36 ..) */
	printf("NEGRONI TOUCH: r0q device id %02x %02x %02x %02x %02x\n", id[0], id[1], id[2], id[3], id[4]);
	if (ready == 2 && id[2] == 0xff) {
		printf("NEGRONI TOUCH: r0q no answer on SPI (all 0xff); stopping\n");
		return;
	}
	static const uint8_t touchtype[3] = { 0x30, 0x61, 0x00 };   /* touch | palm | wet */
	static const uint8_t clear[1] = { 0x62 };                   /* STM_TS_CMD_CLEAR_ALL_EVENT */
	static const uint8_t scan[3] = { 0xA0, 0x00, 0x01 };        /* scan mode: mutual + self */
	r0q_write(touchtype, sizeof(touchtype));
	IOSleep(10);
	r0q_write(clear, sizeof(clear));
	IOSleep(10);
	r0q_write(scan, sizeof(scan));
	IOSleep(20);
	printf("NEGRONI TOUCH: r0q running, %ux%u -> %s, flip %#x, attn=%d\n", r0q.maxx, r0q.maxy,
	    r0q.fit ? "1125x2436 display (fit)" : "1080x2340 panel (+36 rows)", r0q.flip, r0q_attn());

	unsigned junk = 0;
	for (;;) {
		for (int n = 0; n < 12 && r0q_attn(); n++) {
			r0q_read(0x87, ev, 16);
			uint8_t eid = ev[0] & 3;
			if (ev[0] == 0x00 || (ev[0] == 0xff && ev[1] == 0xff)) {
				if ((junk++ % 200u) == 0) {
					printf("NEGRONI TOUCH: r0q empty event %02x %02x with attn low\n", ev[0], ev[1]);
				}
				break;
			}
			if (eid == 0) {
				r0q_coordinate(ev, log);
			} else if (log) {
				printf("NEGRONI TOUCH: r0q event %02x %02x %02x %02x %02x %02x %02x %02x\n",
				    ev[0], ev[1], ev[2], ev[3], ev[4], ev[5], ev[6], ev[7]);
			}
			if (ev[0] == 0xF3) {        /* error report: drop fingers, the IC recovers on its own */
				r0q_release_all();
			}
		}
		IOSleep(r0q.active == 0 && __atomic_load_n(&negroni_display_asleep, __ATOMIC_ACQUIRE) ? dark_ms : 8);
	}
}

#endif /* NEGRONI_R0Q_FTS_H */
