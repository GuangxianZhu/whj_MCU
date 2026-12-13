/*
 * motion.h - canned hand motions played by the M55M1 itself (phase 2).
 *
 * The PC works out, once, where every motor has to be for each pose (it has
 * the calibration) and downloads that table. After that a button press on
 * the board, or a one-line command from the PC, plays a pose: the M55M1
 * reads where the motors are, then walks them to the pose in small steps
 * (one Sync Write per board every MOTION_STEP_MS).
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
#define MOTION_READ_MS      50u     /* give up if a servo does not answer        */

/* Pose numbers. The buttons use the first three. */
#define MOTION_POSE_OPEN    0u
#define MOTION_POSE_GRASP   1u
#define MOTION_POSE_PINCH   2u
#define MOTION_POSE_NEUTRAL 3u
#define MOTION_POSE_NONE    0xFFu

/* Commands from the PC: Dynamixel-style packets sent to board 0xF0. */
#define MOTION_CMD_SET_MOTORS  0xA0u  /* n, then n x [board, id, current_lo, current_hi] */
#define MOTION_CMD_SET_POSE    0xA1u  /* pose, n, then n x int32 position (motor order)  */
#define MOTION_CMD_PLAY        0xA2u  /* pose, duration_lo, duration_hi (ms)             */
#define MOTION_CMD_STOP        0xA3u  /* stop stepping; the servos hold where they are   */
#define MOTION_CMD_TORQUE_OFF  0xA4u  /* torque off on every motor in the table          */
#define MOTION_CMD_BUTTON      0xA5u  /* button number: same as pressing it on the board */

/* What state it is in. */
#define MOTION_IDLE        0u
#define MOTION_WAIT_QUIET  1u   /* waiting for the PC to stop talking to the boards */
#define MOTION_READING     2u   /* asked the servos where they are                  */
#define MOTION_MOVING      3u   /* stepping towards the pose                        */

/* Why the last command or move did not work (0 = it worked). */
#define MOTION_OK            0u
#define MOTION_ERR_NO_TABLE  1u   /* motor table or this pose was never downloaded */
#define MOTION_ERR_PC_BUSY   2u   /* the PC kept talking to the boards             */
#define MOTION_ERR_NO_REPLY  3u   /* a servo did not answer the position read      */
#define MOTION_ERR_BAD_CMD   4u   /* command malformed                             */
#define MOTION_ERR_BUSY      5u   /* a move is already running                     */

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

/* 5 bytes for the status reply: state, last error, poses loaded (bit mask),
 * number of motors, current pose (0xFF = unknown). */
void    motion_status(uint8_t out[5]);

#endif /* MOTION_H */
