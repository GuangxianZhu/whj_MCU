/*
 * store.h - keeps the pose table in flash so that it is still there after
 * power-off (phase 3: the buttons work with no PC).
 *
 * The PC sends MOTION_CMD_SAVE once, after it has downloaded the table.
 * At power-on store_load() reads the table back. It is used only if every
 * check passes: the marker at the start, the length, the CRC over all of it,
 * and then each motor row and pose through the same checks as a download
 * from the PC. Anything wrong: the M55M1 starts with no table, and the
 * buttons do nothing until the PC downloads one.
 *
 * Reading the table back sends nothing to the boards. A move still starts
 * only from a button or a command, and still does every check of motion.h.
 *
 * No hardware in this file. The flash itself is the two hub_port_store_*
 * functions in hub_port.h.
 */
#ifndef STORE_H
#define STORE_H

#include <stdint.h>

#define STORE_SAVED   0x01u   /* the flash holds a good table                     */
#define STORE_LOADED  0x02u   /* a table was read from flash at this power-on     */

/* Call once at power-on, after motion_init(). */
void    store_load(void);

/* Write the table that is in use now to flash, then read it back and compare.
 * Returns MOTION_OK, or MOTION_ERR_BUSY / MOTION_ERR_NO_TABLE / MOTION_ERR_FLASH. */
uint8_t store_save(void);

/* Erase the table kept in flash. The table in use stays until power-off. */
uint8_t store_forget(void);

/* STORE_SAVED | STORE_LOADED bits, for the status reply. */
uint8_t store_state(void);

#endif /* STORE_H */
