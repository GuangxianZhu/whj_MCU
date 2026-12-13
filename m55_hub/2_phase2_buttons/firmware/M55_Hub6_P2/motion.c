/*
 * motion.c - see motion.h.
 *
 * One move, step by step:
 *   1. WAIT_QUIET  wait until the PC has not used the boards for 20 ms
 *   2. READING     Sync Read "present position" on every board, collect answers
 *   3. MOVING      step -1: Sync Write goal current (the force limit)
 *                  step  0: Sync Write torque on
 *                  step 1..N: Sync Write goal position, a bit closer each time
 * If a servo does not answer in step 2 nothing is moved at all.
 */
#include "motion.h"
#include "hub.h"
#include "hub_port.h"

#include <string.h>

#define ADDR_TORQUE_ENABLE     64u
#define ADDR_GOAL_CURRENT      102u
#define ADDR_GOAL_POSITION     116u
#define ADDR_PRESENT_POSITION  132u
#define INST_SYNC_READ         0x82u
#define INST_SYNC_WRITE        0x83u
#define INST_STATUS            0x55u
#define BROADCAST_ID           0xFEu

typedef struct {
    uint8_t  board;
    uint8_t  id;
    uint16_t current;       /* goal current to write before torque on, 0 = leave alone */
} motor_t;

static motor_t  s_motor[MOTION_MAX_MOTORS];
static uint8_t  s_num;                                  /* motors in the table */
static int32_t  s_pose[MOTION_MAX_POSES][MOTION_MAX_MOTORS];
static uint8_t  s_pose_mask;                            /* bit p = pose p loaded */

static uint8_t  s_state;
static uint8_t  s_error;
static uint8_t  s_current_pose;                         /* where the hand is now  */
static uint8_t  s_target_pose;
static int32_t  s_start[MOTION_MAX_MOTORS];             /* positions read in step 2 */
static uint8_t  s_got[MOTION_MAX_MOTORS];
static int16_t  s_step;                                 /* -1, 0, 1..s_steps */
static int16_t  s_steps;
static uint32_t s_t_state;                              /* when this state began  */
static uint32_t s_t_step;                               /* when the last step went out */
static uint32_t s_t_pc;                                 /* last PC packet to a board */
static uint8_t  s_pc_seen;

/* ---- building Dynamixel packets ------------------------------------------ */

/* body = instruction + parameters. Returns the packet size. */
static uint16_t build_packet(uint8_t *out, uint8_t id, const uint8_t *body, uint16_t n)
{
    uint16_t at = 7u, i, len, crc;

    out[0] = 0xFFu; out[1] = 0xFFu; out[2] = 0xFDu; out[3] = 0x00u;
    out[4] = id;
    for (i = 0; i < n; i++) {
        out[at++] = body[i];
        /* byte stuffing: FF FF FD inside the body gets an extra FD */
        if (at >= 10u && out[at - 3u] == 0xFFu && out[at - 2u] == 0xFFu && out[at - 1u] == 0xFDu) {
            out[at++] = 0xFDu;
        }
    }
    len = (uint16_t)(at - 7u + 2u);
    out[5] = (uint8_t)(len & 0xFFu);
    out[6] = (uint8_t)(len >> 8);
    crc = hub_crc16(out, at);
    out[at++] = (uint8_t)(crc & 0xFFu);
    out[at++] = (uint8_t)(crc >> 8);
    return at;
}

/* Remove byte stuffing in place; returns the new length. */
static uint16_t motion_unstuff(uint8_t *data, uint16_t n)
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

static void put_le(uint8_t *at, uint32_t value, uint8_t size)
{
    uint8_t i;
    for (i = 0; i < size; i++) {
        at[i] = (uint8_t)(value >> (8u * i));
    }
}

/* What to write to motor i in a Sync Write of register addr. */
static uint32_t value_for(uint16_t addr, uint8_t i)
{
    if (addr == ADDR_GOAL_CURRENT) {
        return s_motor[i].current;
    }
    if (addr == ADDR_TORQUE_ENABLE) {
        return (s_step < 0) ? 0u : 1u;      /* s_step < 0 is used for "torque off" */
    }
    /* goal position: start + (target - start) * step / steps */
    {
        int32_t target = s_pose[s_target_pose][i];
        int64_t delta  = (int64_t)target - (int64_t)s_start[i];
        return (uint32_t)(int32_t)((int64_t)s_start[i] + delta * s_step / s_steps);
    }
}

/* One Sync Write (or Sync Read when size_w == 0) per board that has motors. */
static void send_to_boards(uint8_t inst, uint16_t addr, uint8_t size)
{
    uint8_t body[5u + MOTION_MAX_MOTORS * 5u];
    uint8_t pkt[7u + sizeof body + 8u + 2u];
    uint8_t ch, i;

    for (ch = 0; ch < HUB_NUM_BUS; ch++) {
        uint16_t at = 0;
        uint8_t  any = 0;

        body[at++] = inst;
        put_le(&body[at], addr, 2u); at += 2u;
        put_le(&body[at], size, 2u); at += 2u;
        for (i = 0; i < s_num; i++) {
            if (s_motor[i].board != ch) {
                continue;
            }
            if (inst == INST_SYNC_WRITE && addr == ADDR_GOAL_CURRENT && s_motor[i].current == 0u) {
                continue;
            }
            body[at++] = s_motor[i].id;
            if (inst == INST_SYNC_WRITE) {
                put_le(&body[at], value_for(addr, i), size);
                at += size;
            }
            any = 1;
        }
        if (any) {
            hub_port_bus_write(ch, pkt, build_packet(pkt, BROADCAST_ID, body, at));
        }
    }
}

/* ---- the table ----------------------------------------------------------- */

static int32_t get_i32(const uint8_t *at)
{
    return (int32_t)((uint32_t)at[0] | ((uint32_t)at[1] << 8) |
                     ((uint32_t)at[2] << 16) | ((uint32_t)at[3] << 24));
}

static uint8_t set_motors(const uint8_t *p, uint16_t n)
{
    uint8_t count, i;

    if (n < 1u || p[0] > MOTION_MAX_MOTORS || n != (uint16_t)(1u + p[0] * 4u)) {
        return MOTION_ERR_BAD_CMD;
    }
    count = p[0];
    for (i = 0; i < count; i++) {
        uint8_t board = p[1u + i * 4u];
        if (board >= HUB_NUM_BUS || !((HUB_BUS_MASK >> board) & 1u)) {
            return MOTION_ERR_BAD_CMD;      /* that board is switched off */
        }
    }
    for (i = 0; i < count; i++) {
        s_motor[i].board   = p[1u + i * 4u];
        s_motor[i].id      = p[2u + i * 4u];
        s_motor[i].current = (uint16_t)(p[3u + i * 4u] | ((uint16_t)p[4u + i * 4u] << 8));
    }
    s_num = count;
    s_pose_mask = 0;                        /* old poses no longer fit */
    s_current_pose = MOTION_POSE_NONE;
    return MOTION_OK;
}

static uint8_t set_pose(const uint8_t *p, uint16_t n)
{
    uint8_t i;

    if (n < 2u || p[0] >= MOTION_MAX_POSES || s_num == 0u || p[1] != s_num ||
        n != (uint16_t)(2u + s_num * 4u)) {
        return MOTION_ERR_BAD_CMD;
    }
    for (i = 0; i < s_num; i++) {
        s_pose[p[0]][i] = get_i32(&p[2u + i * 4u]);
    }
    s_pose_mask |= (uint8_t)(1u << p[0]);
    return MOTION_OK;
}

/* ---- public ---------------------------------------------------------------- */

void motion_init(void)
{
    s_num = 0;
    s_pose_mask = 0;
    s_state = MOTION_IDLE;
    s_error = MOTION_OK;
    s_current_pose = MOTION_POSE_NONE;
    s_target_pose = MOTION_POSE_NONE;
    s_pc_seen = 0;
}

int motion_owns_bus(void)
{
    return s_state == MOTION_READING || s_state == MOTION_MOVING;
}

void motion_note_pc_traffic(uint32_t now)
{
    s_t_pc = now;
    s_pc_seen = 1;
}

uint8_t motion_play(uint8_t pose, uint16_t duration_ms, uint32_t now)
{
    if (s_state != MOTION_IDLE) {
        return MOTION_ERR_BUSY;
    }
    if (pose >= MOTION_MAX_POSES || s_num == 0u || !((s_pose_mask >> pose) & 1u)) {
        s_error = MOTION_ERR_NO_TABLE;
        return MOTION_ERR_NO_TABLE;
    }
    s_target_pose = pose;
    s_steps = (int16_t)(duration_ms / MOTION_STEP_MS);
    if (s_steps < 1) {
        s_steps = 1;
    }
    s_state = MOTION_WAIT_QUIET;
    s_t_state = now;
    s_error = MOTION_OK;
    return MOTION_OK;
}

uint8_t motion_button(uint8_t button, uint32_t now)
{
    uint8_t wanted = (button == 0u) ? MOTION_POSE_GRASP : MOTION_POSE_PINCH;

    if (s_current_pose == wanted) {
        wanted = MOTION_POSE_OPEN;
    }
    return motion_play(wanted, MOTION_DEFAULT_MS, now);
}

uint8_t motion_command(uint8_t inst, const uint8_t *params, uint16_t n, uint32_t now)
{
    switch (inst) {
    case MOTION_CMD_SET_MOTORS:
        return (s_state != MOTION_IDLE) ? MOTION_ERR_BUSY : set_motors(params, n);
    case MOTION_CMD_SET_POSE:
        return (s_state != MOTION_IDLE) ? MOTION_ERR_BUSY : set_pose(params, n);
    case MOTION_CMD_PLAY:
        if (n != 3u) {
            return MOTION_ERR_BAD_CMD;
        }
        return motion_play(params[0], (uint16_t)(params[1] | ((uint16_t)params[2] << 8)), now);
    case MOTION_CMD_STOP:
        s_state = MOTION_IDLE;
        s_current_pose = MOTION_POSE_NONE;
        return MOTION_OK;
    case MOTION_CMD_TORQUE_OFF:
        s_state = MOTION_IDLE;
        s_current_pose = MOTION_POSE_NONE;
        s_step = -1;
        send_to_boards(INST_SYNC_WRITE, ADDR_TORQUE_ENABLE, 1u);
        return MOTION_OK;
    case MOTION_CMD_BUTTON:
        if (n != 1u || params[0] > 1u) {
            return MOTION_ERR_BAD_CMD;
        }
        return motion_button(params[0], now);
    default:
        return MOTION_ERR_BAD_CMD;
    }
}

int motion_on_bus_packet(uint8_t ch, const uint8_t *pkt, uint16_t total)
{
    uint8_t  body[16];
    uint16_t n, crc;
    uint8_t  i;

    if (!motion_owns_bus()) {
        return 0;
    }
    if (s_state != MOTION_READING) {
        return 1;                           /* nothing is expected while moving */
    }
    crc = hub_crc16(pkt, (uint16_t)(total - 2u));
    if (pkt[total - 2u] != (uint8_t)(crc & 0xFFu) || pkt[total - 1u] != (uint8_t)(crc >> 8)) {
        return 1;
    }
    n = (uint16_t)(total - 9u);             /* instruction .. last parameter */
    if (n > sizeof body) {
        return 1;
    }
    memcpy(body, &pkt[7], n);
    n = motion_unstuff(body, n);
    if (n != 6u || body[0] != INST_STATUS) {    /* 0x55, error, 4 bytes of position */
        return 1;
    }
    for (i = 0; i < s_num; i++) {
        if (s_motor[i].board == ch && s_motor[i].id == pkt[4]) {
            s_start[i] = get_i32(&body[2]);
            s_got[i] = 1;
        }
    }
    return 1;
}

void motion_poll(uint32_t now)
{
    uint8_t i, all;

    switch (s_state) {
    case MOTION_WAIT_QUIET:
        if (!s_pc_seen || (uint32_t)(now - s_t_pc) >= MOTION_QUIET_MS) {
            memset(s_got, 0, sizeof s_got);
            send_to_boards(INST_SYNC_READ, ADDR_PRESENT_POSITION, 4u);
            s_state = MOTION_READING;
            s_t_state = now;
        } else if ((uint32_t)(now - s_t_state) >= MOTION_WAIT_PC_MS) {
            s_state = MOTION_IDLE;
            s_error = MOTION_ERR_PC_BUSY;
        }
        break;

    case MOTION_READING:
        all = 1;
        for (i = 0; i < s_num; i++) {
            if (!s_got[i]) {
                all = 0;
            }
        }
        if (all) {
            s_state = MOTION_MOVING;
            s_step = -1;
            s_t_step = now;
            send_to_boards(INST_SYNC_WRITE, ADDR_GOAL_CURRENT, 2u);
        } else if ((uint32_t)(now - s_t_state) >= MOTION_READ_MS) {
            s_state = MOTION_IDLE;          /* nothing was moved */
            s_error = MOTION_ERR_NO_REPLY;
        }
        break;

    case MOTION_MOVING:
        if ((uint32_t)(now - s_t_step) < MOTION_STEP_MS) {
            break;
        }
        s_t_step = now;
        s_step++;
        if (s_step == 0) {
            send_to_boards(INST_SYNC_WRITE, ADDR_TORQUE_ENABLE, 1u);
        } else {
            send_to_boards(INST_SYNC_WRITE, ADDR_GOAL_POSITION, 4u);
            if (s_step >= s_steps) {
                s_state = MOTION_IDLE;
                s_current_pose = s_target_pose;
            }
        }
        break;

    default:
        break;
    }
}

void motion_status(uint8_t out[5])
{
    out[0] = s_state;
    out[1] = s_error;
    out[2] = s_pose_mask;
    out[3] = s_num;
    out[4] = s_current_pose;
}
