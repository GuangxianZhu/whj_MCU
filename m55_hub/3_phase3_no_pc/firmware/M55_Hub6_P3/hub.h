/*
 * hub.h - 6-way packet hub for the M55M1 ("PC -> M55M1 -> 6 x KM1M7C").
 *
 * Frame format, the same in both directions on the PC link:
 *
 *     [CH] [FF FF FD 00 ID LEN_L LEN_H ... CRC_L CRC_H]
 *      |    `------ one unmodified Dynamixel Protocol 2.0 packet ------'
 *      `-- board number: 0..5 = KM1M7C board, 0xF0 = the hub itself
 *
 * Board 0xF0 understands: instruction 0x01 (ping) -> status with counters,
 * and the motion commands 0xA0..0xA7 of motion.h -> status whose error byte
 * says whether the command was accepted.
 *
 *   PC  -> hub : the hub strips CH and sends the packet out on bus CH.
 *   bus -> hub : the hub puts CH in front of every packet it receives on
 *                bus CH and sends it to the PC.
 *
 * This file is plain C99 with no hardware in it. The hardware side is the
 * five functions in hub_port.h. That is what lets the same code run in the
 * PC test (../test/hub_host_test.c) and on the M55M1 (main.c).
 */
#ifndef HUB_H
#define HUB_H

#include <stdint.h>

#define HUB_VERSION        4u
#define HUB_NUM_BUS        6u      /* boards 0..5                               */

/* Which boards are in use: bit n = board n. A packet for a board that is
 * switched off is dropped, and nothing is read from that board's UART.
 *   0x1F = boards 0..4 (board 5 = wrist is developed separately, off for now)
 *   0x3F = all six                                                         */
#ifndef HUB_BUS_MASK
#define HUB_BUS_MASK       0x1Fu
#endif
#define HUB_CH_SELF        0xF0u   /* board number that means "the hub itself" */
#define HUB_MAX_PACKET     320u    /* longest Dynamixel packet, header to CRC  */
#define HUB_GAP_MS         5u      /* a half-received packet older than this is dropped */

/* Stream numbers used by hub_port_rx_lost(): 0..5 = bus, 6 = PC link. */
#define HUB_STREAM_PC      HUB_NUM_BUS

/* Counters of one bus. They stop at 0x7FFF instead of wrapping. */
typedef struct {
    uint16_t to_bus;     /* packets PC -> this bus                      */
    uint16_t to_pc;      /* packets this bus -> PC                      */
    uint16_t junk;       /* bytes from this bus that were not a packet  */
    uint16_t bad_crc;    /* packets from this bus with a wrong CRC (still forwarded) */
} hub_bus_stats_t;

typedef struct {
    hub_bus_stats_t bus[HUB_NUM_BUS];
    uint16_t pc_junk;    /* bytes from the PC that were not a frame     */
    uint16_t pc_bad_crc; /* frames from the PC with a wrong CRC (dropped) */
    uint16_t pc_busy;    /* frames from the PC dropped because a motion owned the buses */
} hub_stats_t;

void hub_init(void);

/* Call this over and over from while(1). It never blocks on input. */
void hub_poll(void);

const hub_stats_t *hub_stats(void);

/* CRC-16 of Dynamixel Protocol 2.0 (same result as dxl_crc16 in ../dxl). */
uint16_t hub_crc16(const uint8_t *data, uint16_t n);

#endif /* HUB_H */
