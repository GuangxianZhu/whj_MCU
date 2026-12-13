/*
 * hub_host_test.c - runs hub.c on the PC, no M55M1 needed.
 *
 * Phase 1 firmware (F = ../../1_phase1_pc_control/firmware/M55_Hub6):
 *   cc -std=c99 -Wall -Wextra -DHUB_BUS_MASK=0x3F -I$F $F/hub.c hub_host_test.c -o hub_host_test
 * Phase 2 firmware (F = ../../2_phase2_buttons/firmware/M55_Hub6_P2):
 *   cc -std=c99 -Wall -Wextra -DHUB_BUS_MASK=0x3F -I$F $F/hub.c $F/motion.c hub_host_test.c -o hub_host_test
 * Phase 3 firmware (F = ../../3_phase3_no_pc/firmware/M55_Hub6_P3):
 *   cc -std=c99 -Wall -Wextra -DHUB_BUS_MASK=0x3F -I$F $F/hub.c $F/motion.c $F/store.c hub_host_test.c -o hub_host_test
 *   (the built-in checks use all 6 boards, so build them with mask 0x3F)
 *   ./hub_host_test            built-in checks, prints PASS/FAIL
 *   ./hub_host_test --script   reads commands on stdin (used by
 *                              test_m55hub.py to compare the C code with
 *                              the Python simulator byte for byte)
 *
 * Script commands, one per line:
 *   P <hex>       bytes arriving from the PC
 *   B <ch> <hex>  bytes arriving on bus ch
 *   T <ms>        let time pass
 *   R             run the hub until its inputs are empty, then print what it sent
 *   S             print the counters
 * Phase 3 only (the pretend flash page keeps its content until the program ends):
 *   Z             power off and on again (the flash page stays as it is)
 *   F <mode>      flash fault: 0 none, 1 writing fails, 2 one bit is written wrong, 3 reading fails
 *   X <at> <xor>  flip bits of one byte of the flash page
 *   D             print the flash page
 */
#include "hub.h"
#include "hub_port.h"
#if HUB_VERSION >= 3u
#include "motion.h"
#endif

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define QSIZE 65536

typedef struct { uint8_t d[QSIZE]; int head, tail; } queue_t;

static queue_t  s_pc_in, s_pc_out, s_bus_in[HUB_NUM_BUS], s_bus_out[HUB_NUM_BUS];
static uint32_t s_now;

static void q_put(queue_t *q, const uint8_t *data, int n)
{
    int i;
    for (i = 0; i < n; i++) {
        if (q->tail >= QSIZE) { fprintf(stderr, "queue full\n"); exit(2); }
        q->d[q->tail++] = data[i];
    }
}
static int  q_get(queue_t *q)   { return (q->head < q->tail) ? q->d[q->head++] : -1; }
static int  q_len(const queue_t *q) { return q->tail - q->head; }
static void q_clear(queue_t *q) { q->head = q->tail = 0; }

int      hub_port_pc_getc(void)                              { return q_get(&s_pc_in); }
void     hub_port_pc_write(const uint8_t *d, uint16_t n)     { q_put(&s_pc_out, d, n); }
int      hub_port_bus_getc(uint8_t ch)                       { return q_get(&s_bus_in[ch]); }
void     hub_port_bus_write(uint8_t ch, const uint8_t *d, uint16_t n) { q_put(&s_bus_out[ch], d, n); }
uint32_t hub_port_millis(void)                               { return s_now; }
uint16_t hub_port_rx_lost(uint8_t stream)                    { (void)stream; return 0; }

#if HUB_VERSION >= 4u
/* The flash page of phase 3, pretended. */
static uint8_t s_flash[HUB_PORT_STORE_SIZE];
static int     s_flash_fault;       /* 0 none, 1 write fails, 2 one bit written wrong, 3 read fails */

int hub_port_store_read(uint16_t offset, uint8_t *out, uint16_t n)
{
    if ((offset & 3u) || (n & 3u) || (uint32_t)offset + n > HUB_PORT_STORE_SIZE || s_flash_fault == 3) {
        return 0;
    }
    memcpy(out, &s_flash[offset], n);
    return 1;
}

int hub_port_store_write(const uint8_t *data, uint16_t n)
{
    if ((n & 3u) || n > HUB_PORT_STORE_SIZE) {
        return 0;
    }
    memset(s_flash, 0xFF, sizeof s_flash);          /* erase */
    if (s_flash_fault == 1) {
        return 0;
    }
    memcpy(s_flash, data, n);
    if (s_flash_fault == 2 && n > 10u) {
        s_flash[10] ^= 0x04u;
    }
    return 1;
}
#endif

static int inputs_pending(void)
{
    int ch, n = q_len(&s_pc_in);
    for (ch = 0; ch < (int)HUB_NUM_BUS; ch++) n += q_len(&s_bus_in[ch]);
    return n;
}

static int inputs_pending(void);

static void drop_input_of_boards_that_are_off(void)
{
    int ch;
    for (ch = 0; ch < (int)HUB_NUM_BUS; ch++) {
        if (!((HUB_BUS_MASK >> ch) & 1u)) q_clear(&s_bus_in[ch]);
    }
}

static void run(void)
{
    drop_input_of_boards_that_are_off();
    do { hub_poll(); } while (inputs_pending());
    if (q_len(&s_pc_in) == 0) q_clear(&s_pc_in);
}

static void reset_all(void)
{
    int ch;
    q_clear(&s_pc_in); q_clear(&s_pc_out);
    for (ch = 0; ch < (int)HUB_NUM_BUS; ch++) { q_clear(&s_bus_in[ch]); q_clear(&s_bus_out[ch]); }
    s_now = 0;
    hub_init();
}

/* ---- script mode --------------------------------------------------------- */

static int unhex(const char *s, uint8_t *out)
{
    int n = 0;
    unsigned v;
    while (*s && *s != '\n' && *s != '\r') {
        if (*s == ' ') { s++; continue; }
        if (sscanf(s, "%2x", &v) != 1) break;
        out[n++] = (uint8_t)v;
        s += 2;
    }
    return n;
}

static void print_q(const char *tag, queue_t *q)
{
    int i;
    if (q_len(q) == 0) return;
    printf("%s", tag);
    for (i = q->head; i < q->tail; i++) printf("%02x", q->d[i]);
    printf("\n");
    q_clear(q);
}

static int script(void)
{
    static char    line[200000];
    static uint8_t bytes[100000];
    int ch, n;

    reset_all();
    while (fgets(line, sizeof line, stdin)) {
        switch (line[0]) {
        case 'P':
            n = unhex(line + 2, bytes);
            q_put(&s_pc_in, bytes, n);
            break;
        case 'B':
            ch = line[2] - '0';
            n = unhex(line + 4, bytes);
            q_put(&s_bus_in[ch], bytes, n);
            break;
        case 'T':
            s_now += (uint32_t)atoi(line + 2);
            break;
        case 'R':
            run();
            print_q("p ", &s_pc_out);
            for (ch = 0; ch < (int)HUB_NUM_BUS; ch++) {
                char tag[8];
                sprintf(tag, "b %d ", ch);
                print_q(tag, &s_bus_out[ch]);
                if (q_len(&s_bus_in[ch]) == 0) q_clear(&s_bus_in[ch]);
            }
            printf(".\n");
            fflush(stdout);
            break;
        case 'S': {
            const hub_stats_t *st = hub_stats();
#if HUB_VERSION >= 3u
            printf("s %u %u %u", st->pc_junk, st->pc_bad_crc, st->pc_busy);
#else
            printf("s %u %u", st->pc_junk, st->pc_bad_crc);
#endif
            for (ch = 0; ch < (int)HUB_NUM_BUS; ch++) {
                printf(" %u %u %u %u", st->bus[ch].to_bus, st->bus[ch].to_pc,
                       st->bus[ch].junk, st->bus[ch].bad_crc);
            }
            printf("\n");
            break;
        }
#if HUB_VERSION >= 4u
        case 'Z':
            reset_all();
            break;
        case 'F':
            s_flash_fault = atoi(line + 2);
            break;
        case 'X': {
            int at_byte = 0, mask = 0;
            if (sscanf(line + 2, "%d %d", &at_byte, &mask) == 2 &&
                at_byte >= 0 && at_byte < (int)sizeof s_flash) {
                s_flash[at_byte] ^= (uint8_t)mask;
            }
            break;
        }
        case 'D':
            printf("f ");
            for (n = 0; n < (int)sizeof s_flash; n++) printf("%02x", s_flash[n]);
            printf("\n");
            fflush(stdout);
            break;
#endif
        default:
            break;
        }
    }
    return 0;
}

/* ---- built-in checks ----------------------------------------------------- */

static int s_fail;
#define CHECK(cond) do { if (!(cond)) { printf("FAIL line %d: %s\n", __LINE__, #cond); s_fail++; } } while (0)

static const uint8_t PING1[]  = { 0xFF,0xFF,0xFD,0x00,0x01,0x03,0x00,0x01,0x19,0x4E };
static const uint8_t REPLY1[] = { 0xFF,0xFF,0xFD,0x00,0x01,0x07,0x00,0x55,0x00,0xB0,0x04,0x2F,0x00,0x00 };

static int q_is(queue_t *q, const uint8_t *want, int n)
{
    return q_len(q) == n && memcmp(q->d + q->head, want, (size_t)n) == 0;
}

static void pc_frame(uint8_t ch, const uint8_t *pkt, int n)
{
    q_put(&s_pc_in, &ch, 1);
    q_put(&s_pc_in, pkt, n);
}

#if HUB_VERSION >= 3u
/* Look at button n for `ms` milliseconds at one level; returns the presses reported. */
static int hold(uint8_t n, uint8_t pressed, uint32_t ms)
{
    int presses = 0;
    uint32_t end = s_now + ms;

    while (s_now < end) {
        presses += motion_button_sample(n, pressed, s_now);
        s_now++;
    }
    return presses;
}

static void button_checks(void)
{
    /* Low from power-on (held, stuck, wired differently): never a press. */
    motion_init();
    s_now = 0;
    CHECK(hold(0, 1, 60000) == 0);
    /* Let go, press again: now it is a press, exactly one. */
    CHECK(hold(0, 0, 150) == 0);
    CHECK(hold(0, 1, 500) == 1);
    CHECK(hold(0, 0, 50) == 0);
    CHECK(hold(0, 1, 500) == 1);

    /* The first second after power-on is ignored even for a clean press. */
    motion_init();
    s_now = 0;
    CHECK(hold(1, 0, 200) == 0);
    CHECK(hold(1, 1, 300) == 0);
    CHECK(hold(1, 0, 600) == 0);
    CHECK(hold(1, 1, 100) == 1);

    /* Shorter than 3 looks in a row is noise, not a press. */
    motion_init();
    s_now = 0;
    CHECK(hold(0, 0, 1200) == 0);
    CHECK(hold(0, 1, 15) == 0);
    CHECK(hold(0, 0, 15) == 0);
    CHECK(hold(0, 1, 15) == 0);
    CHECK(hold(0, 0, 15) == 0);
    CHECK(hold(0, 1, 35) == 1);
    /* The two buttons do not share anything. */
    CHECK(hold(1, 1, 100) == 0);        /* button 1 was never seen released */
    CHECK(motion_button_sample(2, 1, s_now) == 0);

    motion_init();
    s_now = 0;
}
#endif

static int builtin(void)
{
    uint8_t reply[sizeof REPLY1];
    uint8_t want[1 + sizeof REPLY1];
    uint16_t crc;
    int ch;

    memcpy(reply, REPLY1, sizeof reply);
    crc = hub_crc16(reply, sizeof reply - 2);
    reply[sizeof reply - 2] = (uint8_t)(crc & 0xFF);
    reply[sizeof reply - 1] = (uint8_t)(crc >> 8);

    /* 1. CRC matches the known ping packet from HANDOFF.md */
    CHECK(hub_crc16(PING1, 8) == 0x4E19);

    /* 2. every board number reaches its own bus and only that one */
    for (ch = 0; ch < (int)HUB_NUM_BUS; ch++) {
        int other;
        reset_all();
        pc_frame((uint8_t)ch, PING1, sizeof PING1);
        run();
        for (other = 0; other < (int)HUB_NUM_BUS; other++) {
            if (other == ch) CHECK(q_is(&s_bus_out[other], PING1, sizeof PING1));
            else             CHECK(q_len(&s_bus_out[other]) == 0);
        }
        CHECK(q_len(&s_pc_out) == 0);

        /* 3. the reply comes back with the board number in front */
        q_put(&s_bus_in[ch], reply, sizeof reply);
        run();
        want[0] = (uint8_t)ch;
        memcpy(want + 1, reply, sizeof reply);
        CHECK(q_is(&s_pc_out, want, sizeof want));
    }

    /* 4. noise before a frame is skipped; a bad board number is skipped */
    reset_all();
    { const uint8_t noise[] = { 0x00, 0x12, 0x09, 0xFF, 0xFF }; q_put(&s_pc_in, noise, sizeof noise); }
    pc_frame(3, PING1, sizeof PING1);
    run();
    CHECK(q_is(&s_bus_out[3], PING1, sizeof PING1));
    CHECK(hub_stats()->pc_junk == 5);

    /* 5. a frame with a wrong CRC from the PC is not forwarded */
    reset_all();
    { uint8_t bad[sizeof PING1]; memcpy(bad, PING1, sizeof bad); bad[9] ^= 0x01; pc_frame(2, bad, sizeof bad); }
    pc_frame(2, PING1, sizeof PING1);
    run();
    CHECK(q_is(&s_bus_out[2], PING1, sizeof PING1));
    CHECK(hub_stats()->pc_bad_crc == 1);

    /* 6. half a frame, then silence: dropped after HUB_GAP_MS, next frame is fine */
    reset_all();
    { uint8_t c = 4; q_put(&s_pc_in, &c, 1); q_put(&s_pc_in, PING1, 6); }
    run();
    s_now += HUB_GAP_MS;
    run();
    pc_frame(4, PING1, sizeof PING1);
    run();
    CHECK(q_is(&s_bus_out[4], PING1, sizeof PING1));
    CHECK(hub_stats()->pc_junk == 7);

    /* 7. the hub answers a ping to board 0xF0 with its version */
    reset_all();
    { uint8_t p[sizeof PING1]; memcpy(p, PING1, sizeof p); p[4] = 0xF0;
      crc = hub_crc16(p, 8); p[8] = (uint8_t)crc; p[9] = (uint8_t)(crc >> 8);
      pc_frame(HUB_CH_SELF, p, sizeof p); }
    run();
#if HUB_VERSION >= 4u   /* phase 3: + is a table saved in flash (1) */
    CHECK(q_len(&s_pc_out) == 1 + 7 + 2 + 6 + 60 + 1 + 5 + 2 + 1 + 2);
    CHECK(s_pc_out.d[q_len(&s_pc_out) - 11] == HUB_BUS_MASK);
    CHECK(s_pc_out.d[q_len(&s_pc_out) - 3] == 0);       /* nothing saved */
#elif HUB_VERSION >= 3u /* phase 2: + motion state (5) + pc_busy (2) */
    CHECK(q_len(&s_pc_out) == 1 + 7 + 2 + 6 + 60 + 1 + 5 + 2 + 2);
    CHECK(s_pc_out.d[q_len(&s_pc_out) - 10] == HUB_BUS_MASK);
#else
    CHECK(q_len(&s_pc_out) == 1 + 7 + 2 + 6 + 60 + 1 + 2);
    CHECK(s_pc_out.d[q_len(&s_pc_out) - 3] == HUB_BUS_MASK);
#endif
    CHECK(s_pc_out.d[0] == HUB_CH_SELF && s_pc_out.d[8] == 0x55 && s_pc_out.d[10] == HUB_VERSION);
    CHECK(hub_crc16(s_pc_out.d + 1, (uint16_t)(q_len(&s_pc_out) - 3)) ==
          (uint16_t)(s_pc_out.d[q_len(&s_pc_out) - 2] | (s_pc_out.d[q_len(&s_pc_out) - 1] << 8)));

    /* 8. two replies glued together on a bus come out as two tagged frames */
    reset_all();
    q_put(&s_bus_in[5], reply, sizeof reply);
    q_put(&s_bus_in[5], reply, sizeof reply);
    run();
    CHECK(q_len(&s_pc_out) == 2 * (int)(1 + sizeof reply));
    CHECK(s_pc_out.d[0] == 5 && s_pc_out.d[1 + sizeof reply] == 5);
    CHECK(hub_stats()->bus[5].to_pc == 2);

    /* 9. a board that is switched off gets nothing and is not listened to */
    for (ch = 0; ch < (int)HUB_NUM_BUS; ch++) {
        if ((HUB_BUS_MASK >> ch) & 1u) continue;
        reset_all();
        pc_frame((uint8_t)ch, PING1, sizeof PING1);
        q_put(&s_bus_in[ch], reply, sizeof reply);
        hub_poll(); hub_poll();
        CHECK(q_len(&s_bus_out[ch]) == 0 && q_len(&s_pc_out) == 0);
    }

#if HUB_VERSION >= 3u
    button_checks();
#endif
    printf(s_fail ? "RESULT: FAIL (%d)\n" : "RESULT: PASS\n", s_fail);
    return s_fail ? 1 : 0;
}

int main(int argc, char **argv)
{
#if HUB_VERSION >= 4u
    memset(s_flash, 0xFF, sizeof s_flash);              /* an erased page */
#endif
    if (argc > 1 && strcmp(argv[1], "--script") == 0) {
        return script();
    }
    return builtin();
}
