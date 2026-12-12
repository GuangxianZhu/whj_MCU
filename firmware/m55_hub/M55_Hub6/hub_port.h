/*
 * hub_port.h - the hardware functions hub.c needs. Implement them once per
 * board (main.c does it for the NuMaker-M55M1).
 */
#ifndef HUB_PORT_H
#define HUB_PORT_H

#include <stdint.h>

/* Next byte received from the PC, or -1 when there is none. Must not block. */
int hub_port_pc_getc(void);

/* Send n bytes to the PC. Blocking until they are queued is fine. */
void hub_port_pc_write(const uint8_t *data, uint16_t n);

/* Next byte received from bus ch (0..5), or -1 when there is none. */
int hub_port_bus_getc(uint8_t ch);

/* Send n bytes out on bus ch (0..5). Blocking until queued is fine. */
void hub_port_bus_write(uint8_t ch, const uint8_t *data, uint16_t n);

/* Milliseconds since power-on. */
uint32_t hub_port_millis(void);

/* Bytes the hardware lost on a stream so far (receive buffer full or UART
 * overrun). stream 0..5 = bus, 6 = PC link. Return 0 if not counted. */
uint16_t hub_port_rx_lost(uint8_t stream);

#endif /* HUB_PORT_H */
