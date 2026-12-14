/*
 * hub.c - see hub.h for the frame format.
 *
 * How it works: every input (the PC link and each of the 6 buses) has its
 * own small parser. A parser collects bytes until it holds one complete
 * packet, then hands it on. A byte that cannot be part of a packet is thrown
 * away and counted, so the hub finds the start of the next packet by itself
 * after noise or a half packet.
 */
#include "hub.h"
#include "hub_port.h"
#include "motion.h"
#include "pose_table.h"
#include "store.h"

#include <string.h>

#define HDR_LEN        7u                       /* FF FF FD 00 ID LEN_L LEN_H */
#define MIN_LEN_FIELD  3u                       /* instruction + CRC          */
#define MAX_LEN_FIELD  (HUB_MAX_PACKET - HDR_LEN)
#define BYTES_PER_POLL 64u                      /* per input, per hub_poll()  */

typedef struct {
    uint8_t  buf[1u + HUB_MAX_PACKET];  /* [CH] + packet (CH only on the PC link) */
    uint16_t n;                         /* bytes held                             */
    uint8_t  has_ch;                    /* 1 = first byte is a board number       */
    uint32_t t_last;                    /* time of the newest byte                */
} parser_t;

static parser_t    s_pc;
static parser_t    s_bus[HUB_NUM_BUS];
static hub_stats_t s_stats;

static void count(uint16_t *counter, uint16_t add)
{
    uint32_t v = (uint32_t)*counter + add;
    *counter = (v > 0x7FFFu) ? 0x7FFFu : (uint16_t)v;
}

uint16_t hub_crc16(const uint8_t *data, uint16_t n)
{
    uint16_t crc = 0;
    uint16_t i;
    uint8_t  bit;

    for (i = 0; i < n; i++) {
        crc ^= (uint16_t)((uint16_t)data[i] << 8);
        for (bit = 0; bit < 8u; bit++) {
            crc = (crc & 0x8000u) ? (uint16_t)((crc << 1) ^ 0x8005u)
                                  : (uint16_t)(crc << 1);
        }
    }
    return crc;
}

static int crc_ok(const uint8_t *pkt, uint16_t total)
{
    uint16_t crc = hub_crc16(pkt, (uint16_t)(total - 2u));
    return pkt[total - 2u] == (uint8_t)(crc & 0xFFu) &&
           pkt[total - 1u] == (uint8_t)(crc >> 8);
}

/* Can the bytes held so far still be the start of a frame? */
static int prefix_ok(const parser_t *p)
{
    static const uint8_t magic[4] = { 0xFFu, 0xFFu, 0xFDu, 0x00u };
    uint16_t o = p->has_ch;
    uint16_t i;

    if (p->has_ch && p->n >= 1u) {
        if (p->buf[0] >= HUB_NUM_BUS && p->buf[0] != HUB_CH_SELF) {
            return 0;
        }
    }
    for (i = 0; i < 4u && (uint16_t)(o + i) < p->n; i++) {
        if (p->buf[o + i] != magic[i]) {
            return 0;
        }
    }
    if (p->n >= (uint16_t)(o + HDR_LEN)) {
        uint16_t len = (uint16_t)(p->buf[o + 5u] | ((uint16_t)p->buf[o + 6u] << 8));
        if (len < MIN_LEN_FIELD || len > MAX_LEN_FIELD) {
            return 0;
        }
    }
    return 1;
}

/*
 * Add one byte. Returns the size of the complete packet now sitting at
 * p->buf[p->has_ch], or 0 when the packet is not complete yet. Bytes that
 * cannot start a frame are dropped; *junk says how many.
 * After a non-zero return the caller uses the packet, then sets p->n = 0.
 */
static uint16_t parser_feed(parser_t *p, uint8_t byte, uint16_t *junk)
{
    uint16_t o = p->has_ch;

    p->buf[p->n++] = byte;
    while (p->n > 0u && !prefix_ok(p)) {
        p->n--;
        memmove(p->buf, p->buf + 1, p->n);
        (*junk)++;
    }
    if (p->n >= (uint16_t)(o + HDR_LEN)) {
        uint16_t len   = (uint16_t)(p->buf[o + 5u] | ((uint16_t)p->buf[o + 6u] << 8));
        uint16_t total = (uint16_t)(HDR_LEN + len);
        if (p->n == (uint16_t)(o + total)) {
            return total;
        }
    }
    return 0;
}

/* Drop a half-received packet when the sender has gone quiet. */
static void parser_age(parser_t *p, uint32_t now, uint16_t *junk)
{
    if (p->n > 0u && (uint32_t)(now - p->t_last) >= HUB_GAP_MS) {
        count(junk, p->n);
        p->n = 0;
    }
}

static void put16(uint8_t *at, uint16_t v)
{
    at[0] = (uint8_t)(v & 0xFFu);
    at[1] = (uint8_t)(v >> 8);
}

/* Remove Dynamixel byte stuffing (FF FF FD FD -> FF FF FD); returns the new length. */
static uint16_t hub_unstuff(uint8_t *data, uint16_t n)
{
    uint16_t in, out = 0;

    for (in = 0; in < n; in++) {
        if (out >= 3u && data[in] == 0xFDu && data[out - 1u] == 0xFDu &&
            data[out - 2u] == 0xFFu && data[out - 3u] == 0xFFu) {
            continue;
        }
        data[out++] = data[in];
    }
    return out;
}

/* The PC sent a packet to board 0xF0, the hub itself.
 *   ping (0x01)          -> version, counters, motion state
 *   motion command 0xA0+ -> a status packet whose error byte is the result */
static void answer_self(const uint8_t *request, uint16_t total, uint32_t now)
{
    /* CH + header 7 + 0x55 + error + params + CRC 2 */
    uint8_t  out[1u + HDR_LEN + 2u + 6u + HUB_NUM_BUS * 10u + 1u + 5u + 2u + 1u + 2u];
    static uint8_t params[HUB_MAX_PACKET];
    uint16_t at = 0;
    uint16_t len_at, crc, n;
    uint8_t  ch, inst = request[7];
    uint8_t  error = 0;

    if (inst != 0x01u) {
        n = (uint16_t)(total - 10u);            /* parameters, still stuffed */
        memcpy(params, &request[8], n);
        n = hub_unstuff(params, n);
        error = motion_command(inst, params, n, now);
    }
    out[at++] = HUB_CH_SELF;
    out[at++] = 0xFFu; out[at++] = 0xFFu; out[at++] = 0xFDu; out[at++] = 0x00u;
    out[at++] = request[4];         /* same ID as asked */
    len_at = at; at += 2u;
    out[at++] = 0x55u;              /* status */
    out[at++] = error;
    if (inst != 0x01u) {
        put16(&out[len_at], 4u);    /* 0x55 + error + CRC */
        crc = hub_crc16(&out[1], (uint16_t)(at - 1u));
        put16(&out[at], crc); at += 2u;
        hub_port_pc_write(out, at);
        return;
    }
    out[at++] = HUB_VERSION;
    out[at++] = HUB_NUM_BUS;
    put16(&out[at], s_stats.pc_junk);    at += 2u;
    put16(&out[at], s_stats.pc_bad_crc); at += 2u;
    for (ch = 0; ch < HUB_NUM_BUS; ch++) {
        uint16_t lost = hub_port_rx_lost(ch);
        put16(&out[at], s_stats.bus[ch].to_bus);  at += 2u;
        put16(&out[at], s_stats.bus[ch].to_pc);   at += 2u;
        put16(&out[at], s_stats.bus[ch].junk);    at += 2u;
        put16(&out[at], s_stats.bus[ch].bad_crc); at += 2u;
        put16(&out[at], (lost > 0x7FFFu) ? 0x7FFFu : lost); at += 2u;
    }
    out[at++] = (uint8_t)HUB_BUS_MASK;   /* which boards are switched on */
    motion_status(&out[at]);             at += 5u;
    put16(&out[at], s_stats.pc_busy);    at += 2u;
    out[at++] = store_state();           /* phase 3: is a table saved in flash */
    put16(&out[len_at], (uint16_t)(at - len_at - 2u + 2u));  /* bytes after LEN, CRC included */
    crc = hub_crc16(&out[1], (uint16_t)(at - 1u));
    put16(&out[at], crc); at += 2u;
    hub_port_pc_write(out, at);
}

void hub_init(void)
{
    uint8_t ch;

    memset(&s_pc, 0, sizeof s_pc);
    memset(s_bus, 0, sizeof s_bus);
    memset(&s_stats, 0, sizeof s_stats);
    motion_init();
#if POSE_TABLE_LEN > 0
    /* The pose table built into the firmware (pose_table.h), if there is one.
     * It goes through the same checks as a download; a table that fails them
     * is not used. Nothing is sent to the boards. */
    (void)motion_import(POSE_TABLE, (uint16_t)POSE_TABLE_LEN);
#endif
    store_load();                   /* phase 3: table saved in flash, if there is a good one */
    s_pc.has_ch = 1u;
    for (ch = 0; ch < HUB_NUM_BUS; ch++) {
        s_bus[ch].has_ch = 0u;
    }
}

const hub_stats_t *hub_stats(void)
{
    return &s_stats;
}

static void poll_pc(uint32_t now)
{
    uint16_t i, junk, total;
    int c;

    for (i = 0; i < BYTES_PER_POLL; i++) {
        c = hub_port_pc_getc();
        if (c < 0) {
            break;
        }
        junk = 0;
        total = parser_feed(&s_pc, (uint8_t)c, &junk);
        s_pc.t_last = now;
        count(&s_stats.pc_junk, junk);
        if (total != 0u) {
            uint8_t ch = s_pc.buf[0];
            const uint8_t *pkt = &s_pc.buf[1];
            if (!crc_ok(pkt, total)) {
                count(&s_stats.pc_bad_crc, 1u);
            } else if (ch == HUB_CH_SELF) {
                answer_self(pkt, total, now);
            } else if (motion_owns_bus()) {
                count(&s_stats.pc_busy, 1u);    /* a motion is using the boards */
            } else if ((HUB_BUS_MASK >> ch) & 1u) {
                hub_port_bus_write(ch, pkt, total);
                count(&s_stats.bus[ch].to_bus, 1u);
                motion_note_pc_traffic(now);
            } else {
                /* board switched off in HUB_BUS_MASK: drop */
            }
            s_pc.n = 0;
        }
    }
    parser_age(&s_pc, now, &s_stats.pc_junk);
}

static void poll_bus(uint8_t ch, uint32_t now)
{
    parser_t *p = &s_bus[ch];
    uint16_t i, junk, total;
    int c;

    for (i = 0; i < BYTES_PER_POLL; i++) {
        c = hub_port_bus_getc(ch);
        if (c < 0) {
            break;
        }
        junk = 0;
        total = parser_feed(p, (uint8_t)c, &junk);
        p->t_last = now;
        count(&s_stats.bus[ch].junk, junk);
        if (total != 0u) {
            uint8_t head = ch;
            if (!crc_ok(p->buf, total)) {
                count(&s_stats.bus[ch].bad_crc, 1u);
            }
            if (!motion_on_bus_packet(ch, p->buf, total)) {
                hub_port_pc_write(&head, 1u);
                hub_port_pc_write(p->buf, total);
                count(&s_stats.bus[ch].to_pc, 1u);
            }
            p->n = 0;
        }
    }
    parser_age(p, now, &s_stats.bus[ch].junk);
}

void hub_poll(void)
{
    uint32_t now = hub_port_millis();
    uint8_t  ch;

    poll_pc(now);
    for (ch = 0; ch < HUB_NUM_BUS; ch++) {
        if ((HUB_BUS_MASK >> ch) & 1u) {
            poll_bus(ch, now);
        }
    }
    motion_poll(now);
}
