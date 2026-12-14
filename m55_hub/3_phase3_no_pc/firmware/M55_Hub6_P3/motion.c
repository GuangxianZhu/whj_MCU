/*
 * motion.c - see motion.h.
 *
 * One move, step by step:
 *   1. WAIT_QUIET  wait until the PC has not used the boards for 20 ms
 *   2. READING     a. Sync Read "operating mode" on every board: must be the
 *                     mode the table was made for
 *                  b. Sync Read "present position": work out the whole-turn
 *                     shift of every motor, must be inside its calibrated range
 *   3. MOVING      step -2: Sync Write goal current (the force limit)
 *                  step -1: Sync Write goal position = where the servo is now,
 *                           so that turning torque on cannot make it jump
 *                  step  0: Sync Write torque on
 *                  step 1..N: Sync Write goal position, a bit closer each time
 * If a servo does not answer in step 2, or a check fails, nothing is written.
 */
#include "motion.h"
#include "hub.h"
#include "hub_port.h"
#include "store.h"

#include <string.h>

#define ADDR_OPERATING_MODE    11u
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
    uint8_t  mode;          /* operating mode the servo must be in             */
    uint16_t current;       /* goal current to write before torque on, never 0 */
    int32_t  low;           /* calibrated end positions, as orca_core stores them */
    int32_t  high;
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
static int32_t  s_shift[MOTION_MAX_MOTORS];             /* 0 or one turn up/down  */
static uint8_t  s_mode_read[MOTION_MAX_MOTORS];         /* operating mode read in step 2a */
static uint8_t  s_read_step;                            /* 0 = step 2a, 1 = step 2b */
static uint8_t  s_read_board;                           /* the board that is being asked now */
static uint8_t  s_read_try;                             /* 1.. = how often it has been asked */
static uint8_t  s_all_in;                               /* every answer of this board has come */
static uint32_t s_t_all;                                /* ... and when the last one did       */
static uint8_t  s_torque;                               /* value for the next torque write */
static int16_t  s_step;                                 /* -2, -1, 0, 1..s_steps */
static int16_t  s_steps;
static uint32_t s_t_state;                              /* when this state began  */
static uint32_t s_t_step;                               /* when the last step went out */
static uint32_t s_t_pc;                                 /* last PC packet to a board */
static uint8_t  s_pc_seen;

static uint32_t s_btn_t[2];                             /* last look at the button  */
static uint8_t  s_btn_seen[2];                          /* looked at least once     */
static uint8_t  s_btn_low[2];                           /* looks in a row: pressed  */
static uint8_t  s_btn_high[2];                          /* looks in a row: released */
static uint8_t  s_btn_armed[2];                         /* was seen released        */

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
        return s_torque;
    }
    if (s_step <= 0) {
        return (uint32_t)s_start[i];        /* stay where you are */
    }
    /* goal position: start + (target - start) * step / steps */
    {
        int64_t target = (int64_t)s_pose[s_target_pose][i] + s_shift[i];
        int64_t delta  = target - (int64_t)s_start[i];
        return (uint32_t)(int32_t)((int64_t)s_start[i] + delta * s_step / s_steps);
    }
}

/* One Sync Write or Sync Read to one board. Returns 0 (and sends nothing)
 * when the table has no motor on that board. */
static uint8_t send_to_board(uint8_t ch, uint8_t inst, uint16_t addr, uint8_t size)
{
    uint8_t  body[5u + MOTION_MAX_MOTORS * 5u];
    uint8_t  pkt[7u + sizeof body + 8u + 2u];
    uint16_t at = 0;
    uint8_t  any = 0;
    uint8_t  i;

    body[at++] = inst;
    put_le(&body[at], addr, 2u); at += 2u;
    put_le(&body[at], size, 2u); at += 2u;
    for (i = 0; i < s_num; i++) {
        if (s_motor[i].board != ch) {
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
    return any;
}

/* One Sync Write per board that has motors. */
static void send_to_boards(uint8_t inst, uint16_t addr, uint8_t size)
{
    uint8_t ch;

    for (ch = 0; ch < HUB_NUM_BUS; ch++) {
        (void)send_to_board(ch, inst, addr, size);
    }
}

/* The read of this step (2a: control mode, 2b: position) to one board. */
static uint8_t send_read(uint8_t ch)
{
    if (s_read_step == 0u) {
        return send_to_board(ch, INST_SYNC_READ, ADDR_OPERATING_MODE, 1u);
    }
    return send_to_board(ch, INST_SYNC_READ, ADDR_PRESENT_POSITION, 4u);
}

/* Ask the first board from `from` on that has motors. One board at a time,
 * the way the PC does it. Returns 0 when no board is left to ask. */
static uint8_t read_next_board(uint8_t from, uint32_t now)
{
    uint8_t ch;

    for (ch = from; ch < HUB_NUM_BUS; ch++) {
        if (send_read(ch)) {
            s_read_board = ch;
            s_read_try = 1;
            s_all_in = 0;
            s_t_state = now;
            return 1;
        }
    }
    return 0;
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

    if (n < 1u || p[0] > MOTION_MAX_MOTORS || n != (uint16_t)(1u + p[0] * 13u)) {
        return MOTION_ERR_BAD_CMD;
    }
    count = p[0];
    for (i = 0; i < count; i++) {
        const uint8_t *row = &p[1u + i * 13u];
        if (row[0] >= HUB_NUM_BUS || !((HUB_BUS_MASK >> row[0]) & 1u)) {
            return MOTION_ERR_BAD_CMD;      /* that board is switched off */
        }
        if (row[2] == 0u && row[3] == 0u) {
            return MOTION_ERR_BAD_CMD;      /* no force limit: never move like that */
        }
        if (get_i32(&row[5]) >= get_i32(&row[9])) {
            return MOTION_ERR_BAD_CMD;      /* low end must be below high end */
        }
    }
    for (i = 0; i < count; i++) {
        const uint8_t *row = &p[1u + i * 13u];
        s_motor[i].board   = row[0];
        s_motor[i].id      = row[1];
        s_motor[i].current = (uint16_t)(row[2] | ((uint16_t)row[3] << 8));
        s_motor[i].mode    = row[4];
        s_motor[i].low     = get_i32(&row[5]);
        s_motor[i].high    = get_i32(&row[9]);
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
        /* a target far outside the calibrated range is a wrong table */
        int64_t target = get_i32(&p[2u + i * 4u]);
        if (target < (int64_t)s_motor[i].low - MOTION_WRAP_MARGIN ||
            target > (int64_t)s_motor[i].high + MOTION_WRAP_MARGIN) {
            return MOTION_ERR_BAD_CMD;
        }
    }
    for (i = 0; i < s_num; i++) {
        s_pose[p[0]][i] = get_i32(&p[2u + i * 4u]);
    }
    s_pose_mask |= (uint8_t)(1u << p[0]);
    return MOTION_OK;
}

static void put_i32(uint8_t *at, int32_t value)
{
    put_le(at, (uint32_t)value, 4u);
}

uint16_t motion_export(uint8_t *out, uint16_t max)
{
    uint16_t at = 0, n;
    uint8_t  i, pose;

    if (s_num == 0u || s_pose_mask == 0u || max < MOTION_EXPORT_MAX) {
        return 0;
    }
    n = (uint16_t)(1u + s_num * 13u);
    out[at++] = MOTION_CMD_SET_MOTORS;
    out[at++] = (uint8_t)(n & 0xFFu);
    out[at++] = (uint8_t)(n >> 8);
    out[at++] = s_num;
    for (i = 0; i < s_num; i++) {
        out[at++] = s_motor[i].board;
        out[at++] = s_motor[i].id;
        out[at++] = (uint8_t)(s_motor[i].current & 0xFFu);
        out[at++] = (uint8_t)(s_motor[i].current >> 8);
        out[at++] = s_motor[i].mode;
        put_i32(&out[at], s_motor[i].low);  at += 4u;
        put_i32(&out[at], s_motor[i].high); at += 4u;
    }
    for (pose = 0; pose < MOTION_MAX_POSES; pose++) {
        if (!((s_pose_mask >> pose) & 1u)) {
            continue;
        }
        n = (uint16_t)(2u + s_num * 4u);
        out[at++] = MOTION_CMD_SET_POSE;
        out[at++] = (uint8_t)(n & 0xFFu);
        out[at++] = (uint8_t)(n >> 8);
        out[at++] = pose;
        out[at++] = s_num;
        for (i = 0; i < s_num; i++) {
            put_i32(&out[at], s_pose[pose][i]); at += 4u;
        }
    }
    return at;
}

int motion_import(const uint8_t *in, uint16_t n)
{
    uint16_t at = 0;
    uint8_t  ok = (uint8_t)(s_state == MOTION_IDLE && n > 0u);

    s_num = 0;
    s_pose_mask = 0;
    s_current_pose = MOTION_POSE_NONE;
    while (ok && at < n) {
        uint16_t len;

        if ((uint16_t)(n - at) < 3u) {
            ok = 0;
            break;
        }
        len = (uint16_t)(in[at + 1u] | ((uint16_t)in[at + 2u] << 8));
        if (len > (uint16_t)(n - at - 3u)) {
            ok = 0;
        } else if (in[at] == MOTION_CMD_SET_MOTORS && s_num == 0u) {
            ok = (uint8_t)(set_motors(&in[at + 3u], len) == MOTION_OK);
        } else if (in[at] == MOTION_CMD_SET_POSE) {
            ok = (uint8_t)(set_pose(&in[at + 3u], len) == MOTION_OK);
        } else {
            ok = 0;
        }
        at = (uint16_t)(at + 3u + len);
    }
    if (!ok || s_num == 0u || s_pose_mask == 0u) {
        s_num = 0;
        s_pose_mask = 0;
        return 0;
    }
    return 1;
}

int motion_busy(void)
{
    return s_state != MOTION_IDLE;
}

/* Whole-turn shift of every motor, from the positions just read (s_start).
 * Same rule as orca_core: more than 1/8 turn below the low end = the servo
 * reads one turn low, so its targets go one turn down; same upwards.
 * Returns 0 if a motor is outside its range even after that. */
static int work_out_shifts(void)
{
    uint8_t i;

    for (i = 0; i < s_num; i++) {
        int64_t pos  = s_start[i];
        int64_t low  = s_motor[i].low;
        int64_t high = s_motor[i].high;
        int64_t shift = 0;

        if (pos < low - MOTION_WRAP_MARGIN) {
            shift = -MOTION_TURN;
        } else if (pos > high + MOTION_WRAP_MARGIN) {
            shift = MOTION_TURN;
        }
        if (pos < low + shift - MOTION_WRAP_MARGIN || pos > high + shift + MOTION_WRAP_MARGIN) {
            return 0;
        }
        s_shift[i] = (int32_t)shift;
    }
    return 1;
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
    memset(s_btn_seen, 0, sizeof s_btn_seen);
    memset(s_btn_low, 0, sizeof s_btn_low);
    memset(s_btn_high, 0, sizeof s_btn_high);
    memset(s_btn_armed, 0, sizeof s_btn_armed);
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

int motion_button_sample(uint8_t n, uint8_t pressed, uint32_t now)
{
    if (n > 1u) {
        return 0;
    }
    if (s_btn_seen[n] && (uint32_t)(now - s_btn_t[n]) < MOTION_BTN_SAMPLE_MS) {
        return 0;
    }
    s_btn_seen[n] = 1;
    s_btn_t[n] = now;
    if (!pressed) {
        s_btn_low[n] = 0;
        if (s_btn_high[n] < MOTION_BTN_IDLE_COUNT) {
            s_btn_high[n]++;
        }
        if (s_btn_high[n] >= MOTION_BTN_IDLE_COUNT && now >= MOTION_BTN_BOOT_MS) {
            s_btn_armed[n] = 1;
        }
        return 0;
    }
    s_btn_high[n] = 0;
    if (!s_btn_armed[n]) {
        return 0;
    }
    if (s_btn_low[n] <= MOTION_BTN_PRESS_COUNT) {
        s_btn_low[n]++;
    }
    return s_btn_low[n] == MOTION_BTN_PRESS_COUNT;      /* true exactly once per press */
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
        s_torque = 0;
        send_to_boards(INST_SYNC_WRITE, ADDR_TORQUE_ENABLE, 1u);
        return MOTION_OK;
    case MOTION_CMD_BUTTON:
        if (n != 1u || params[0] > 1u) {
            return MOTION_ERR_BAD_CMD;
        }
        return motion_button(params[0], now);
    case MOTION_CMD_SAVE:
        return (n != 0u) ? MOTION_ERR_BAD_CMD : store_save();
    case MOTION_CMD_FORGET:
        return (n != 0u) ? MOTION_ERR_BAD_CMD : store_forget();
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
    /* 0x55, error, then 1 byte of mode (step 2a) or 4 bytes of position (step 2b) */
    if (body[0] != INST_STATUS || n != ((s_read_step == 0u) ? 3u : 6u)) {
        return 1;
    }
    for (i = 0; i < s_num; i++) {
        if (s_motor[i].board == ch && s_motor[i].id == pkt[4]) {
            if (s_read_step == 0u) {
                s_mode_read[i] = body[2];
            } else {
                s_start[i] = get_i32(&body[2]);
            }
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
            s_read_step = 0;
            s_state = MOTION_READING;
            s_t_state = now;
            (void)read_next_board(0u, now);
        } else if ((uint32_t)(now - s_t_state) >= MOTION_WAIT_PC_MS) {
            s_state = MOTION_IDLE;
            s_error = MOTION_ERR_PC_BUSY;
        }
        break;

    case MOTION_READING:
        all = 1;
        for (i = 0; i < s_num; i++) {
            if (s_motor[i].board == s_read_board && !s_got[i]) {
                all = 0;
            }
        }
        if (!all) {
            if ((uint32_t)(now - s_t_state) < MOTION_READ_MS) {
                break;                      /* still waiting for this board */
            }
            if (s_read_try < MOTION_READ_TRIES) {
                s_read_try++;               /* a read moves nothing: ask again */
                (void)send_read(s_read_board);
                s_t_state = now;
            } else {
                s_state = MOTION_IDLE;      /* nothing was written */
                s_error = (uint8_t)(((s_read_step == 0u) ? MOTION_ERR_MODE_READ
                                                         : MOTION_ERR_POS_READ) + s_read_board);
            }
            break;
        }
        if (!s_all_in) {
            s_all_in = 1;                   /* the last answer of this board has just come in */
            s_t_all = now;
        }
        if ((uint32_t)(now - s_t_all) < MOTION_GAP_MS) {
            /* A servo has only just stopped talking. The PC never sends the
             * next packet this soon, the M55M1 would. Wait a moment. */
            break;
        }
        if (read_next_board((uint8_t)(s_read_board + 1u), now)) {
            break;                          /* the next board is being asked */
        }
        /* every board has answered this read */
        if (s_read_step == 0u) {
            for (i = 0; i < s_num; i++) {
                if (s_mode_read[i] != s_motor[i].mode) {
                    all = 0;
                }
            }
            if (!all) {
                s_state = MOTION_IDLE;      /* nothing was written */
                s_error = MOTION_ERR_MODE;
            } else {
                memset(s_got, 0, sizeof s_got);
                s_read_step = 1;
                (void)read_next_board(0u, now);
            }
        } else if (!work_out_shifts()) {
            s_state = MOTION_IDLE;          /* nothing was written */
            s_error = MOTION_ERR_RANGE;
        } else {
            s_state = MOTION_MOVING;
            s_step = -2;
            s_t_step = now;
            send_to_boards(INST_SYNC_WRITE, ADDR_GOAL_CURRENT, 2u);
        }
        break;

    case MOTION_MOVING:
        if ((uint32_t)(now - s_t_step) < MOTION_STEP_MS) {
            break;
        }
        s_t_step = now;
        s_step++;
        if (s_step == 0) {
            s_torque = 1;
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
