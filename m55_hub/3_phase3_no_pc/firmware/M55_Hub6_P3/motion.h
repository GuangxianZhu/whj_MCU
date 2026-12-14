/*
 * motion.h - canned hand motions played by the M55M1 itself (phase 2).
 *
 * The PC works out, once, where every motor has to be for each pose (it has
 * the calibration) and downloads that table. After that a button press on
 * the board, or a one-line command from the PC, plays a pose: the M55M1
 * reads where the motors are, then walks them to the pose in small steps
 * (one Sync Write per board every MOTION_STEP_MS).
 *
 * Nothing moves unless a move was asked for (button or command), and before
 * a move writes anything it checks, like orca_core does when it connects:
 *   - every servo of the table answers;
 *   - every servo is in the control mode it had when the table was made;
 *   - every servo is inside its calibrated range (after the whole-turn
 *     correction below).
 * If one check fails the move is dropped and nothing is written.
 *
 * Whole-turn correction: a servo counts turns only while it has power. After
 * a power cycle its position can read exactly one turn (4096) higher or lower
 * than when the hand was calibrated. The table therefore carries, for every
 * motor, the two calibrated end positions. Before each move the M55M1
 * compares the position it just read with those ends, by the same rule
 * orca_core uses when it connects, and shifts that motor's targets by one
 * turn if needed. A motor that is still outside its range after that stops
 * the move before anything is written.
 *
 * Phase 3: the PC can tell the M55M1 to keep the table in flash
 * (MOTION_CMD_SAVE). At power-on it is read back (store.c), so the buttons
 * work with no PC. Reading it back sends nothing to the boards.
 *
 * No hardware in this file. It sends through hub_port_bus_write().
 */
#ifndef MOTION_H
#define MOTION_H

#include <stdint.h>

#define MOTION_MAX_MOTORS   17u
#define MOTION_MAX_POSES    8u
#define MOTION_STEP_MS      20u     /* time between two steps of a move          */
#define MOTION_DEFAULT_MS   1000u   /* length of a move started by a button      */
#define MOTION_QUIET_MS     20u     /* PC must be silent this long before a move */
#define MOTION_WAIT_PC_MS   500u    /* give up if the PC never goes silent       */
#define MOTION_READ_MS      50u     /* one try: wait this long for one board's answers */
#define MOTION_READ_TRIES   3u      /* ask a board this many times, then give up  */
#define MOTION_GAP_MS       5u      /* after the last answer of a board, leave the */
                                    /* lines alone this long before the next packet */
#define MOTION_BTN_SAMPLE_MS    10u   /* a button is looked at this often            */
#define MOTION_BTN_PRESS_COUNT  3u    /* pressed this many looks in a row = a press  */
#define MOTION_BTN_IDLE_COUNT   10u   /* must be seen released this many looks in a  */
                                      /* row before its first press counts           */
#define MOTION_BTN_BOOT_MS      1000u /* buttons are ignored this long after power-on */
#define MOTION_TURN         4096    /* position units in one turn of the motor   */
#define MOTION_WRAP_MARGIN  512     /* 1/8 turn: how far outside the calibrated  */
                                    /* range still counts as "inside"            */

/* Pose numbers. The buttons use the first three. */
#define MOTION_POSE_OPEN    0u
#define MOTION_POSE_GRASP   1u
#define MOTION_POSE_PINCH   2u
#define MOTION_POSE_NEUTRAL 3u
#define MOTION_POSE_NONE    0xFFu

/* Commands from the PC: Dynamixel-style packets sent to board 0xF0. */
#define MOTION_CMD_SET_MOTORS  0xA0u  /* n, then n x [board, id, current (2 bytes), mode, */
                                      /*   low end int32, high end int32] = 13 bytes     */
#define MOTION_CMD_SET_POSE    0xA1u  /* pose, n, then n x int32 position (motor order)  */
#define MOTION_CMD_PLAY        0xA2u  /* pose, duration_lo, duration_hi (ms)             */
#define MOTION_CMD_STOP        0xA3u  /* stop stepping; the servos hold where they are   */
#define MOTION_CMD_TORQUE_OFF  0xA4u  /* torque off on every motor in the table          */
#define MOTION_CMD_BUTTON      0xA5u  /* button number: same as pressing it on the board */
#define MOTION_CMD_SAVE        0xA6u  /* phase 3: keep the table in flash over power-off */
#define MOTION_CMD_FORGET      0xA7u  /* phase 3: erase the table kept in flash          */

/* What state it is in. */
#define MOTION_IDLE        0u
#define MOTION_WAIT_QUIET  1u   /* waiting for the PC to stop talking to the boards */
#define MOTION_READING     2u   /* asked the servos for their mode, then where they are */
#define MOTION_MOVING      3u   /* stepping towards the pose                        */

/* Why the last command or move did not work (0 = it worked). */
#define MOTION_OK            0u
#define MOTION_ERR_NO_TABLE  1u   /* motor table or this pose was never downloaded */
#define MOTION_ERR_PC_BUSY   2u   /* the PC kept talking to the boards             */
#define MOTION_ERR_NO_REPLY  3u   /* (firmware before 2026-12-14: a servo did not answer) */
#define MOTION_ERR_BAD_CMD   4u   /* command malformed                             */
#define MOTION_ERR_BUSY      5u   /* a move is already running                     */
#define MOTION_ERR_RANGE     6u   /* a motor is outside its calibrated range       */
#define MOTION_ERR_MODE      7u   /* a servo is not in the control mode of the table */
#define MOTION_ERR_MODE_READ 0x10u  /* + board number: that board did not answer the control mode read */
#define MOTION_ERR_POS_READ  0x20u  /* + board number: that board did not answer the position read     */
#define MOTION_ERR_FLASH     8u   /* phase 3: the flash could not be written       */

void    motion_init(void);
void    motion_poll(uint32_t now);

/* 1 while a move owns the buses: the hub then drops PC packets for boards. */
int     motion_owns_bus(void);

/* The hub calls this whenever it forwards a PC packet to a board. */
void    motion_note_pc_traffic(uint32_t now);

/* The hub shows every packet received from a board. 1 = motion used it
 * (it must not be forwarded to the PC), 0 = not mine. */
int     motion_on_bus_packet(uint8_t ch, const uint8_t *pkt, uint16_t total);

/* One command from the PC; params already un-stuffed. Returns MOTION_OK or an error. */
uint8_t motion_command(uint8_t inst, const uint8_t *params, uint16_t n, uint32_t now);

uint8_t motion_play(uint8_t pose, uint16_t duration_ms, uint32_t now);

/* Button 0: grasp, press again: open.  Button 1: pinch, press again: open. */
uint8_t motion_button(uint8_t button, uint32_t now);

/* Give this the level of button n (pressed = 1) every loop. Returns 1 once
 * per press. A press counts only when the button was seen released first,
 * and not in the first second after power-on: a pin that is low from the
 * start (held, stuck, not connected the way this code thinks) never starts
 * a move. */
int     motion_button_sample(uint8_t n, uint8_t pressed, uint32_t now);

/* ---- phase 3: the table as one block of bytes, for store.c ------------------ */

/* Longest block motion_export() can produce. */
#define MOTION_EXPORT_MAX  (4u + MOTION_MAX_MOTORS * 13u + MOTION_MAX_POSES * (5u + MOTION_MAX_MOTORS * 4u))

/* Write the table (motors and every loaded pose) to out as the same commands
 * the PC sends: [instruction, length low, length high, parameters] one after
 * the other. Returns the number of bytes, 0 if there is no table. */
uint16_t motion_export(uint8_t *out, uint16_t max);

/* Take a table given as one block of bytes: the same commands the PC sends,
 * [instruction, length low, length high, parameters] one after the other
 * (pose_table.h, or the block kept in flash). Every command in it goes
 * through the same checks as a command from the PC. Returns 1 if the whole
 * block was accepted; otherwise the table is left empty and 0 is returned.
 * Nothing is sent to the boards. */
int     motion_import(const uint8_t *in, uint16_t n);

/* 1 while a move is waiting or running. */
int     motion_busy(void);

/* 5 bytes for the status reply: state, last error, poses loaded (bit mask),
 * number of motors, current pose (0xFF = unknown). */
void    motion_status(uint8_t out[5]);

#endif /* MOTION_H */
