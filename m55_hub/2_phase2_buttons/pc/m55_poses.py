"""Phase 2: download hand poses to the M55M1 and play them.

The M55M1 plays open / grasp / pinch by itself (button on the board, or the
``play`` command here). It cannot do the calibration maths, so this script
does it once on the PC and downloads the result: for every motor, the raw
goal position of each pose.

Run ``download`` inside the orca_core environment (it uses orca_core and the
calibration of your hand); the other commands only need pyserial.

    python m55_poses.py download <config.yaml>     # work out the poses, send them to the M55M1
    python m55_poses.py download --from-file       # send the saved table again (after an M55M1 reset)
    python m55_poses.py download --demo --port socket://127.0.0.1:7655
                                                   # made-up poses, for the simulator ONLY
    python m55_poses.py status
    python m55_poses.py check                      # would a move start now? which motor is in the way?
    python m55_poses.py play grasp                 # open | grasp | pinch | neutral
    python m55_poses.py button 0                   # same as pressing BTN0 (0 = grasp/open, 1 = pinch/open)
    python m55_poses.py stop                       # stop stepping, servos hold
    python m55_poses.py torque-off                 # let the hand go limp
    python m55_poses.py save                       # phase 3 firmware: keep the table over power-off
    python m55_poses.py forget                     # phase 3 firmware: erase the kept table
    python m55_poses.py make-header                # write pose_table.h from the saved table (no M55M1
                                                   # needed): the table is then built into the firmware
    python m55_poses.py make-header --mirror       # the same, for a hand that closes on "open" and opens
                                                   # on "grasp": the bending joints (mcp, pip, dip) swap ends,
                                                   # the spreading joints (abd) stay. Also: check --mirror,
                                                   # download --from-file --mirror. "--mirror all" = every
                                                   # joint, "--mirror 8,9,17" = these motor IDs only
    python m55_poses.py download --from-file --mirror --trim 7:+10
                                                   # fine tuning: motor 7 goes 10 % of its calibrated range
                                                   # further towards its high end, in every pose
                                                   # (several: --trim 7:+10,13:-5; also make-header, check)

The M55M1 is found by itself; ``--port COM7`` names it instead.

Phase 2 firmware: the table lives in the M55M1's RAM. After a reset or power
cycle of the M55M1, run ``download --from-file`` again (it takes a second).
Phase 3 firmware: ``download`` also saves the table in the M55M1's flash
(``--no-save`` to skip that), so after power-on the buttons work with no PC.
Without any download: ``make-header`` turns the saved table into pose_table.h;
copy it into the firmware folder, rebuild and download the firmware with Keil.

All messages are plain ASCII on purpose.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "1_phase1_pc_control", "pc"))   # m55hub.py

import m55hub                                                    # noqa: E402
from m55hub import (CMD_BUTTON, CMD_FORGET, CMD_PLAY, CMD_SAVE, CMD_SET_MOTORS,    # noqa: E402
                    CMD_SET_POSE, CMD_STOP, CMD_TORQUE_OFF, MOTION_ERRORS, POSE_NUMBERS,
                    HubLink, crc_ok, make_packet, unstuff)

SAVED = os.path.join(HERE, "m55_poses_saved.json")
POS_SCALE = 2.0 * math.pi / 4096           # radians per raw position unit
WRAP_MARGIN = 512                          # 1/8 turn, same as MOTION_WRAP_MARGIN in motion.h
TURN = 4096                                # one turn of a servo, same as MOTION_TURN in motion.c
ADDR_OPERATING_MODE = 11
ADDR_TORQUE_ENABLE = 64
ADDR_HARDWARE_ERROR = 70
ADDR_PRESENT_POSITION = 132
# Which finger hangs on which board (1_phase1_pc_control/pc/buses_m55.yaml); only used in messages.
FINGERS = {0: "index", 1: "middle", 2: "ring", 3: "pinky", 4: "thumb", 5: "wrist"}
# Which joint a motor drives when the saved table does not say (tables saved before
# 2026-12-14): the motor IDs of orca_core's models/v2/orcahand-left/config.yaml (MIT licence).
V2_LEFT_JOINTS = {1: "wrist", 10: "thumb_cmc", 13: "thumb_abd", 12: "thumb_mcp", 11: "thumb_dip",
                  7: "index_abd", 8: "index_mcp", 9: "index_pip",
                  6: "middle_abd", 17: "middle_mcp", 2: "middle_pip",
                  5: "ring_abd", 4: "ring_mcp", 3: "ring_pip",
                  14: "pinky_abd", 15: "pinky_mcp", 16: "pinky_pip"}
ADDR_GOAL_CURRENT = 102

# Fraction of each joint's range, 0 = one end, 1 = the other. Same numbers as
# orca_core's packaged demo (orca_core/data/demo_poses.yaml, MIT licence).
FRACTIONS = {
    "open": {
        "thumb_cmc": 0.7, "thumb_abd": 0.8, "thumb_mcp": 0.85, "thumb_dip": 0.75,
        "index_abd": 0.1, "middle_abd": 0.5, "ring_abd": 0.7, "pinky_abd": 0.85,
        "index_mcp": 0.15, "middle_mcp": 0.15, "ring_mcp": 0.15, "pinky_mcp": 0.15,
        "index_pip": 0.1, "middle_pip": 0.1, "ring_pip": 0.1, "pinky_pip": 0.1, "wrist": 0.3},
    "grasp": {
        "thumb_cmc": 0.35, "thumb_abd": 0.55, "thumb_mcp": 0.2, "thumb_dip": 0.85,
        "index_mcp": 0.85, "middle_mcp": 0.85, "ring_mcp": 0.85, "pinky_mcp": 0.85,
        "index_pip": 0.9, "middle_pip": 0.9, "ring_pip": 0.9, "pinky_pip": 0.9, "wrist": 0.55},
    "pinch": {
        "thumb_cmc": 0.45, "thumb_abd": 0.65, "thumb_mcp": 0.4, "thumb_dip": 0.75,
        "index_abd": 0.3, "index_mcp": 0.7, "index_pip": 0.75, "middle_mcp": 0.3,
        "middle_pip": 0.2, "ring_mcp": 0.2, "ring_pip": 0.15, "pinky_mcp": 0.2,
        "pinky_pip": 0.15, "wrist": 0.45},
    "neutral": {},
}


# Made-up table for the simulator: its 5 boards with 3 servos each, and
# positions that are easy to recognise. Never sent to a real COM port.
DEMO_BOARDS = [[7, 8, 9], [6, 17, 2], [5, 4, 3], [14, 15, 16], [13, 12, 11]]
DEMO_TABLE = {
    "motors": [[board, motor_id, 300] for board, ids in enumerate(DEMO_BOARDS) for motor_id in ids],
    "modes": [3] * 15,                      # what the pretend servos power up in
    "limits": [[1900, 3200]] * 15,
    "poses": {"open": [2048] * 15, "grasp": [3000] * 15,
              "pinch": [2600] * 3 + [2048] * 9 + [2600] * 3, "neutral": [2200] * 15},
}


def fail(message: str) -> int:
    print("STOP: " + message)
    return 1


# ------------------------------------------------------------------------------
# Working out the table with orca_core
# ------------------------------------------------------------------------------

def compute_table(config_path: str) -> dict:
    """Connect with orca_core, return ``{"device", "motors", "modes", "limits", "poses"}``.

    ``motors`` is a list of ``[board, motor_id, goal_current_raw]``;
    ``modes`` is the operating mode orca_core put every servo in;
    ``limits`` is the calibrated ``[low end, high end]`` of every motor;
    ``poses`` maps pose name to raw goal positions in the same order.

    Positions are the calibrated ones, without the whole-turn correction
    orca_core works out each time it connects (a servo counts turns only
    while it has power). The M55M1 works that correction out itself before
    every move, from ``limits``, so the table stays right after a power cycle.
    """
    from orca_core import OrcaHand
    from orca_core.hardware import multibus_client as mb

    spec = mb.load_buses(mb.buses_path_for(config_path))
    board_of, devices = {}, set()
    for bus in spec.buses:
        if not m55hub.is_hub_port(bus.port):
            raise SystemExit(f"STOP: bus '{bus.name}' in {spec.path} is not an m55: port. "
                             f"Write it as m55:<board>@<COM port>.")
        board, device = m55hub.parse_port(bus.port)
        devices.add(device)
        for motor_id in bus.motor_ids:
            board_of[motor_id] = board
    if len(devices) != 1:
        raise SystemExit(f"STOP: {spec.path} names more than one M55M1 port: {sorted(devices)}")

    hand = OrcaHand(config_path=config_path)
    ok, message = hand.connect(interactive=False)
    if not ok:
        raise SystemExit("STOP: could not connect: " + str(message))
    try:
        if not hand.calibrated:
            raise SystemExit("STOP: this hand has no complete calibration (calibration.yaml "
                             "beside config.yaml). Calibrate first; this script never calibrates.")
        # Torque on, control mode and Goal Current exactly as every official
        # script sets them. The Goal Current stays in the servos afterwards.
        try:
            hand.init_joints(move_to_neutral=False)
        except TypeError:                       # older orca_core: no such argument
            hand.init_joints()

        motor_ids = list(hand.config.motor_ids)
        absent = set(getattr(hand, "absent_motor_ids", []) or [])
        raw = {}
        for name, fractions in FRACTIONS.items():
            # Same two steps as orca_core's own demo: fractions -> joint
            # angles (clamped to the joint range) -> motor angles.
            joints = hand.pose_from_fractions(fractions).as_dict()
            radians = hand._joint_to_motor_pos(joints)
            # Take this connection's whole-turn correction out again.
            turns = [float(hand._wrap_offsets_dict.get(motor_id, 0.0)) for motor_id in motor_ids]
            raw[name] = [None if r is None else int(round((float(r) - turn) / POS_SCALE))
                         for r, turn in zip(radians, turns)]
        ends = []
        for motor_id in motor_ids:
            pair = hand.motor_limits_dict.get(motor_id)
            ends.append(None if pair is None or pair[0] is None or pair[1] is None
                        else [int(round(float(pair[0]) / POS_SCALE)),
                              int(round(float(pair[1]) / POS_SCALE))])
    finally:
        hand.disconnect()

    keep = [i for i, motor_id in enumerate(motor_ids)
            if motor_id in board_of and motor_id not in absent
            and ends[i] is not None
            and all(raw[name][i] is not None for name in raw)]
    left_out = [motor_ids[i] for i in range(len(motor_ids)) if i not in keep]
    if left_out:
        print(f"Left out (not on a board in buses.yaml, not answering, or not calibrated): "
              f"motor IDs {sorted(left_out)}")
    if not keep:
        raise SystemExit("STOP: no motor is usable.")

    # Read back the Goal Current and the operating mode orca_core just wrote,
    # so the M55M1 uses the same force limit and can check the mode before a move.
    device = devices.pop()
    link = HubLink(device)
    motors, modes = [], []
    try:
        time.sleep(0.2)
        for i in keep:
            motor_id, board = motor_ids[i], board_of[motor_ids[i]]
            current = read_register(link, board, motor_id, ADDR_GOAL_CURRENT, 2)
            mode = read_register(link, board, motor_id, ADDR_OPERATING_MODE, 1)
            if current is None or mode is None:
                raise SystemExit(f"STOP: motor {motor_id} on board {board} did not answer when its "
                                 f"force limit and control mode were read back. Nothing was downloaded.")
            if current == 0:
                raise SystemExit(f"STOP: motor {motor_id} has a force limit (Goal Current) of 0. "
                                 f"Nothing was downloaded.")
            motors.append([board, motor_id, current])
            modes.append(mode)
    finally:
        link.close()
    joint_of = {abs(int(motor_id)): joint for joint, motor_id in hand.config.joint_to_motor_map.items()}
    table = {"device": device, "motors": motors, "modes": modes,
             "joints": [joint_of.get(motor_ids[i], "") for i in keep],
             "limits": [ends[i] for i in keep],
             "poses": {name: [raw[name][i] for i in keep] for name in raw}}
    problem = check_table(table)
    if problem:
        raise SystemExit("STOP: " + problem + " Nothing was downloaded.")
    return table


MISSES = {}         # board -> questions that got no proper answer (every try counts)


def read_register(link: HubLink, board: int, motor_id: int, address: int, size: int):
    """One Dynamixel read through the hub; None if the servo did not answer properly."""
    params = address.to_bytes(2, "little") + size.to_bytes(2, "little")
    for _ in range(3):
        got = link.transact(board, make_packet(motor_id, 0x02, params), timeout=0.1)
        if got and crc_ok(got[0]):
            body = unstuff(got[0][7:-2])
            if len(body) == 2 + size and body[0] == 0x55:
                return int.from_bytes(body[2:], "little")
        MISSES[board] = MISSES.get(board, 0) + 1
    return None


def joint_names(table: dict) -> list:
    """The joint every motor of the table drives ("index_pip", ...), "" when unknown."""
    if "joints" in table:
        return list(table["joints"])
    return [V2_LEFT_JOINTS.get(motor_id, "") for _, motor_id, _ in table["motors"]]


def mirror_ids(table: dict, which: str) -> list:
    """Motor IDs that --mirror <which> swaps: "flex" = bending joints (not *_abd),
    "all" = every motor, or a list of motor IDs like "8,9,17"."""
    ids = [motor_id for _, motor_id, _ in table["motors"]]
    if which == "all":
        return ids
    if which == "flex":
        names = joint_names(table)
        if not all(names):
            raise SystemExit("STOP: this table does not say which joint each motor drives. "
                             "Name the motors yourself: --mirror 8,9,17 (motor IDs), or --mirror all")
        return [motor_id for motor_id, name in zip(ids, names) if not name.endswith("_abd")]
    try:
        chosen = [int(part) for part in which.split(",")]
    except ValueError:
        raise SystemExit(f"STOP: --mirror {which}: write --mirror (bending joints), --mirror all, "
                         f"or motor IDs like --mirror 8,9,17. Put --mirror last on the line.")
    unknown = [motor_id for motor_id in chosen if motor_id not in ids]
    if unknown:
        raise SystemExit(f"STOP: --mirror: motors {unknown} are not in the table (it has {sorted(ids)}).")
    return [motor_id for motor_id in ids if motor_id in chosen]


def mirrored(table: dict, which: str = "all") -> dict:
    """The same table with the pose positions of some motors mirrored inside
    the calibrated range of each motor (low end <-> high end). For a hand whose
    joints run the other way round than its orca_core config says: "open" then
    really opens. Every position stays inside the calibrated range."""
    chosen = set(mirror_ids(table, which))
    out = dict(table, mirrored=sorted(chosen))
    out["poses"] = {name: [low + high - position if motor_id in chosen else position
                           for position, (low, high), (_, motor_id, _)
                           in zip(positions, table["limits"], table["motors"])]
                    for name, positions in table["poses"].items()}
    return out


def trimmed(table: dict, spec: str) -> dict:
    """The same table with some motors moved a little in every pose.
    ``spec`` is like "7:+10,13:-5": motor 7 goes 10 % of its calibrated range
    towards its high end, motor 13 goes 5 % towards its low end. A position
    never leaves the calibrated range (it stops at the end)."""
    ids = [motor_id for _, motor_id, _ in table["motors"]]
    trim = {}
    try:
        for part in spec.split(","):
            motor, percent = part.split(":")
            trim[int(motor)] = float(percent)
    except ValueError:
        raise SystemExit(f"STOP: --trim {spec}: write it like --trim 7:+10 or --trim 7:+10,13:-5 "
                         f"(motor ID : percent of its calibrated range).")
    unknown = [motor_id for motor_id in trim if motor_id not in ids]
    if unknown:
        raise SystemExit(f"STOP: --trim: motors {unknown} are not in the table (it has {sorted(ids)}).")
    if any(abs(percent) > 50 for percent in trim.values()):
        raise SystemExit("STOP: --trim: more than 50 % is not fine tuning. Use a smaller number.")
    out = dict(table, trim=dict(sorted(trim.items())))
    out["poses"] = {
        name: [position if motor_id not in trim else
               min(max(low, high), max(min(low, high),
                                       position + int(round(trim[motor_id] * (high - low) / 100))))
               for position, (low, high), (_, motor_id, _)
               in zip(positions, table["limits"], table["motors"])]
        for name, positions in table["poses"].items()}
    return out


def say_trimmed(table: dict) -> None:
    names = dict(zip((motor_id for _, motor_id, _ in table["motors"]), joint_names(table)))
    print("TRIMMED (percent of the calibrated range, + = towards the high end): "
          + ", ".join(f"{motor_id} {names[motor_id]} {percent:+g} %".replace("  ", " ")
                      for motor_id, percent in table["trim"].items()))


def adjusted(table: dict, mirror, trim) -> dict:
    """--mirror first, then --trim; says what it did."""
    if mirror:
        table = mirrored(table, mirror)
        say_mirrored(table)
    if trim:
        table = trimmed(table, trim)
        say_trimmed(table)
    return table


def say_mirrored(table: dict) -> None:
    names = dict(zip((motor_id for _, motor_id, _ in table["motors"]), joint_names(table)))
    swapped = table["mirrored"]
    kept = [motor_id for _, motor_id, _ in table["motors"] if motor_id not in swapped]
    show = lambda ids: ", ".join(f"{m} {names[m]}".strip() for m in ids) or "none"
    print("MIRRORED inside the calibrated range of the motor: " + show(swapped))
    print("left as orca_core worked them out:                " + show(kept))


def check_table(table: dict) -> str:
    """Empty string if the table makes sense, otherwise what is wrong with it.
    The M55M1 refuses the same things; here the reason can be spelled out."""
    count = len(table["motors"])
    if not (len(table["modes"]) == len(table["limits"]) == count
            and all(len(p) == count for p in table["poses"].values())):
        return "the table is not complete (different number of motors in its parts)."
    for i, ((board, motor_id, current), (low, high)) in enumerate(zip(table["motors"], table["limits"])):
        if current <= 0:
            return f"motor {motor_id} has no force limit."
        if low >= high:
            return (f"motor {motor_id}: calibrated low end {low} is not below its high end {high}. "
                    f"Calibrate this hand again.")
        for name, positions in table["poses"].items():
            if not low - WRAP_MARGIN <= positions[i] <= high + WRAP_MARGIN:
                return (f"motor {motor_id}: pose '{name}' wants position {positions[i]}, far outside "
                        f"its calibrated range {low} .. {high}.")
    return ""


def judge_position(low: int, high: int, position: int):
    """The rule of work_out_shifts() in motion.c, for one motor.

    Returns ``(shift, turns_away)``: ``shift`` is what the M55M1 adds to every
    goal of this motor (0 or one turn up/down), or None when it would refuse
    to move; ``turns_away`` is how many whole turns the reading is from the
    calibrated range (None when no number of whole turns fits)."""
    shift = 0
    if position < low - WRAP_MARGIN:
        shift = -TURN
    elif position > high + WRAP_MARGIN:
        shift = TURN
    if not low + shift - WRAP_MARGIN <= position <= high + shift + WRAP_MARGIN:
        shift = None
    turns = round((position - (low + high) / 2) / TURN)
    if not low + turns * TURN - WRAP_MARGIN <= position <= high + turns * TURN + WRAP_MARGIN:
        turns = None
    return shift, turns


def check_hand(link: HubLink, table: dict) -> bool:
    """Read every servo of the table through the M55M1 and say whether a move
    would start now. Nothing is written to a servo. True = ready."""
    st = link.hub_status()
    if st is None or "motion" not in st:
        print("[FAIL] the M55M1 did not answer (or its firmware has no motion player).")
        return False
    if st["motion"]["state"] != "idle":
        print("[FAIL] a move is running. Wait a moment (or: stop), then run check again.")
        return False
    problems, warnings, rows, holding = [], [], [], []
    if st["motion"]["motors"] != len(table["motors"]):
        problems.append(f"the table inside the M55M1 has {st['motion']['motors']} motors, the table "
                        f"saved on this PC has {len(table['motors'])}: they are not the same table. "
                        f"Make the header again (make-header), rebuild, download.")
    names = list(table["poses"])
    joints = joint_names(table)
    distance = {name: [] for name in names}
    for i, (board, motor_id, _) in enumerate(table["motors"]):
        low, high = table["limits"][i]
        where = f"motor {motor_id} (board {board}, {joints[i] or FINGERS.get(board, '?')})"
        percent = [round(100 * (table["poses"][name][i] - low) / (high - low)) for name in names]
        mode = read_register(link, board, motor_id, ADDR_OPERATING_MODE, 1)
        position = None if mode is None else read_register(link, board, motor_id, ADDR_PRESENT_POSITION, 4)
        if mode is None or position is None:
            rows.append((board, motor_id, None, percent, "?", "NO ANSWER"))
            problems.append(f"{where} does not answer. Is the 12 V servo power on? Is that board "
                            f"wired and powered? (python hub_test.py scan shows which IDs answer)")
            continue
        if position >= 1 << 31:
            position -= 1 << 32
        shift, turns = judge_position(low, high, position)
        torque = read_register(link, board, motor_id, ADDR_TORQUE_ENABLE, 1)
        torque = "?" if torque is None else ("on" if torque else "off")
        if torque == "on":
            holding.append(motor_id)
        result = "ok"
        if mode != table["modes"][i]:
            result = f"MODE {mode}, table says {table['modes'][i]}"
            problems.append(f"{where} is in control mode {mode}, the table was made for mode "
                            f"{table['modes'][i]}. Run orca_core once on this hand "
                            f"(it sets the mode), or make the table again.")
        if shift is None:
            result = "OUT OF RANGE"
            if turns is None:
                problems.append(f"{where} reads {position}: outside its calibrated range {low} .. {high}, "
                                f"and no whole number of turns fits. Most often the limp finger rests "
                                f"past its calibrated end: move it back to the middle by hand and run "
                                f"check again. Only if it stays: the calibration no longer fits this joint.")
            else:
                problems.append(f"{where} reads {position}: that is {abs(turns)} whole turns away from its "
                                f"calibrated range {low} .. {high}. One turn is corrected (as orca_core "
                                f"does), {abs(turns)} are not. Tell Claude this line.")
            rows.append((board, motor_id, None, percent, torque, result))
            continue
        now = round(100 * (position - shift - low) / (high - low))
        if shift and result == "ok":
            result = "ok (reads one turn " + ("low" if shift < 0 else "high") + ": corrected)"
        fault = read_register(link, board, motor_id, ADDR_HARDWARE_ERROR, 1)
        if fault:
            result = f"SERVO ERROR 0x{fault:02X}"
            warnings.append(f"{where} reports a hardware error (0x{fault:02X}, e.g. overload): it will "
                            f"not move until the 12 V servo power is switched off and on again.")
        rows.append((board, motor_id, now, percent, torque, result))
        for name, value in zip(names, percent):
            distance[name].append(abs(now - value))

    print(f"check: {len(table['motors'])} motors. 0 % = calibrated low end of a motor, 100 % = its high end.")
    print(f"  {'board':<14}{'motor':>6}  {'now':>6}   " + " ".join(f"{name:>7}" for name in names)
          + "   torque  result")
    label = {motor_id: joints[i] or FINGERS.get(board, "?")
             for i, (board, motor_id, _) in enumerate(table["motors"])}
    for board, motor_id, now, percent, torque, result in rows:
        print(f"  {board} {label[motor_id]:<12} {motor_id:5d}  "
              + (f"{now:4d} %" if now is not None else "     -")
              + "   " + " ".join(f"{value:5d} %" for value in percent) + f"   {torque:<6}  " + result)
    if holding:
        print(f"Torque is ON in motors {holding}: those hold their position (torque-off lets them go).")
    else:
        print("Torque is off in every motor that answered: no motor is holding the hand.")
    if all(distance[name] for name in names):
        mean = {name: sum(distance[name]) / len(distance[name]) for name in names}
        nearest = min(mean, key=mean.get)
        print("The hand is now nearest to the pose: " + nearest + "   (average distance: "
              + ", ".join(f"{name} {mean[name]:.0f} %" for name in names) + ")")
    # The lines to the boards: what the M55M1 has counted since it was switched on.
    after = link.hub_status()
    noisy = []
    for board in sorted({board for board, _, _ in table["motors"]}):
        bus = after["bus"][board] if after and board < len(after["bus"]) else {}
        counts = (bus.get("bad_crc", 0), bus.get("junk", 0), bus.get("lost", 0), MISSES.get(board, 0))
        if any(counts):
            noisy.append(f"  board {board} {FINGERS.get(board, '?'):<7} damaged packets {counts[0]}, "
                         f"stray bytes {counts[1]}, lost bytes {counts[2]}, "
                         f"unanswered questions in this check {counts[3]}")
    if noisy:
        print("Lines to the boards (counted since the M55M1 was switched on; all 0 on a clean line):")
        print("\n".join(noisy))
        print("  Numbers that grow from one check to the next = that line is loose or noisy "
              "(its 3 wires, its ground).")
    else:
        print("Lines to the boards: no damaged packets, no stray bytes, nothing lost.")
    for line in warnings:
        print("[WARN] " + line)
    if problems:
        print(f"[FAIL] NOT READY: a move would be refused (nothing would move). {len(problems)} reason(s):")
        for line in problems:
            print("   - " + line)
        return False
    print("[ OK ] READY: a move would start now." + (" But see the warnings above." if warnings else ""))
    return not warnings


# ------------------------------------------------------------------------------
# Talking to the M55M1
# ------------------------------------------------------------------------------

def send_table(link: HubLink, table: dict) -> int:
    motors = table["motors"]
    params = bytes([len(motors)]) + b"".join(
        bytes([board, motor_id]) + int(current).to_bytes(2, "little") + bytes([mode])
        + int(low).to_bytes(4, "little", signed=True) + int(high).to_bytes(4, "little", signed=True)
        for (board, motor_id, current), mode, (low, high)
        in zip(motors, table["modes"], table["limits"]))
    error = link.command(CMD_SET_MOTORS, params)
    if error != 0:
        return error
    for name, positions in table["poses"].items():
        params = bytes([POSE_NUMBERS[name], len(positions)]) + b"".join(
            int(p).to_bytes(4, "little", signed=True) for p in positions)
        error = link.command(CMD_SET_POSE, params)
        if error != 0:
            return error
    return 0


def table_block(table: dict) -> bytes:
    """The table as one block of bytes: the commands of send_table() one after
    the other, each as [instruction, length low, length high, parameters].
    This is what motion_import() in the firmware reads."""
    motors = table["motors"]
    params = bytes([len(motors)]) + b"".join(
        bytes([board, motor_id]) + int(current).to_bytes(2, "little") + bytes([mode])
        + int(low).to_bytes(4, "little", signed=True) + int(high).to_bytes(4, "little", signed=True)
        for (board, motor_id, current), mode, (low, high)
        in zip(motors, table["modes"], table["limits"]))
    block = bytes([CMD_SET_MOTORS]) + len(params).to_bytes(2, "little") + params
    for name in sorted(table["poses"], key=POSE_NUMBERS.get):
        positions = table["poses"][name]
        params = bytes([POSE_NUMBERS[name], len(positions)]) + b"".join(
            int(p).to_bytes(4, "little", signed=True) for p in positions)
        block += bytes([CMD_SET_POSE]) + len(params).to_bytes(2, "little") + params
    return block


def header_text(table: dict) -> str:
    """pose_table.h with this table in it (plain ASCII C)."""
    block = table_block(table)
    names = sorted(table["poses"], key=POSE_NUMBERS.get)
    lines = ["/*",
             " * pose_table.h - the pose table built into the firmware.",
             " * Made by: python m55_poses.py make-header     Do not edit by hand.",
             " *",
             " * It belongs to ONE hand and ONE calibration. After a new calibration run",
             " * \"download <config.yaml>\" and \"make-header\" again, rebuild, download.",
             " * Reading it at power-on sends nothing to the boards. Before every move",
             " * the M55M1 checks the control mode and the position of every motor and",
             " * refuses to move if they do not fit this table.",
             " *",
             f" * {len(table['motors'])} motors, poses: {', '.join(names)}"
             + (f"   (MIRRORED motors: {', '.join(map(str, table['mirrored']))})"
                if table.get("mirrored") else "")
             + ("   (TRIMMED: " + ", ".join(f"{m}:{p:+g}" for m, p in table["trim"].items()) + ")"
                if table.get("trim") else ""),
             " *   board  motor  mode  current      low     high   "
             + "  ".join(f"{n:>7}" for n in names)]
    for i, (board, motor_id, current) in enumerate(table["motors"]):
        low, high = table["limits"][i]
        lines.append(f" *   {board:5d}  {motor_id:5d}  {table['modes'][i]:4d}  {current:7d}  "
                     f"{low:7d}  {high:7d}   "
                     + "  ".join(f"{table['poses'][n][i]:7d}" for n in names))
    lines += [" */", "#ifndef POSE_TABLE_H", "#define POSE_TABLE_H", "",
              f"#define POSE_TABLE_LEN {len(block)}", "",
              "static const uint8_t POSE_TABLE[POSE_TABLE_LEN] = {"]
    for at in range(0, len(block), 12):
        lines.append("    " + ", ".join(f"0x{b:02X}" for b in block[at:at + 12]) + ",")
    lines += ["};", "", "#endif", ""]
    return "\n".join(lines)


def explain(error: int) -> str:
    if error == -1:
        return "the M55M1 did not answer"
    return MOTION_ERRORS.get(error, f"error {error}")


def print_status(link: HubLink) -> bool:
    st = link.hub_status()
    if st is None or "motion" not in st:
        print("[FAIL] the M55M1 did not answer (or its firmware has no motion player).")
        return False
    motion = st["motion"]
    names = {number: name for name, number in POSE_NUMBERS.items()}
    print(f"motion: {motion['state']}; motors in table: {motion['motors']}; "
          f"poses loaded: {[names.get(p, p) for p in motion['poses']]}; "
          f"hand is at: {names.get(motion['pose'], 'unknown')}; "
          f"last result: {motion['error_text']}")
    if "saved" in st:               # phase 3 firmware
        print("kept in the M55M1 over power-off: "
              + ("yes" if st["saved"] else "no")
              + ("; the table was read from flash at this power-on" if st["loaded_at_power_on"] else ""))
    return True


def save_table(link: HubLink) -> int:
    """Phase 3: tell the M55M1 to keep the table it has now. Returns 0 if saved,
    1 if this firmware cannot save, 2 if saving failed."""
    st = link.hub_status()
    if st is None or "saved" not in st:
        print("This M55M1 firmware keeps the table only until power-off "
              "(the phase 3 firmware can save it).")
        return 1
    error = link.command(CMD_SAVE, timeout=3.0)
    if error != 0:
        print("STOP: not saved: " + explain(error))
        return 2
    print("Saved in the M55M1: the buttons work after power-on with no PC.")
    return 0


def wait_idle(link: HubLink, timeout: float = 10.0) -> dict:
    deadline = time.time() + timeout
    while True:
        st = link.hub_status()
        if st is None or st["motion"]["state"] == "idle" or time.time() > deadline:
            return st
        time.sleep(0.05)


def saved_device() -> str | None:
    if os.path.isfile(SAVED):
        with open(SAVED, encoding="utf-8") as handle:
            return json.load(handle).get("device")
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["download", "status", "check", "play", "button", "stop",
                                     "torque-off", "save", "forget", "make-header"])
    ap.add_argument("arg", nargs="?", help="config.yaml (download), pose name (play), 0 or 1 (button)")
    ap.add_argument("--port", help="COM port of the M55M1 (default: find it)")
    ap.add_argument("--from-file", action="store_true",
                    help="download: send the table saved last time, without orca_core")
    ap.add_argument("--demo", action="store_true",
                    help="download, check: made-up poses for the simulator (needs --port socket://...)")
    ap.add_argument("--ms", type=int, default=1000, help="play: how long the move takes (default 1000)")
    ap.add_argument("--no-save", action="store_true",
                    help="download: phase 3 firmware: do not keep this table over power-off")
    ap.add_argument("--mirror", nargs="?", const="flex", metavar="WHICH",
                    help="make-header, check, download: for a hand that closes on 'open' and opens on "
                         "'grasp'. Swaps the ends of the calibrated range for the bending joints "
                         "(default), for 'all' joints, or for motor IDs like 8,9,17. Put it last.")
    ap.add_argument("--trim", metavar="MOTOR:PERCENT",
                    help="make-header, check, download: fine tuning, e.g. 7:+10 moves motor 7 by 10 %% of "
                         "its calibrated range towards its high end in every pose (7:+10,13:-5 for several)")
    ap.add_argument("--out", help="make-header: where to write the file (default: pose_table.h "
                                  "beside this script)")
    args = ap.parse_args()

    if args.what == "make-header":
        if not os.path.isfile(SAVED):
            return fail(f"no saved table yet ({SAVED}). Run: download <config.yaml>")
        with open(SAVED, encoding="utf-8") as handle:
            table = json.load(handle)
        if "limits" not in table or "modes" not in table:
            return fail(f"{SAVED} was saved by an older version of this script. "
                        f"Run: download <config.yaml>")
        problem = check_table(table)
        if problem:
            return fail(problem)
        table = adjusted(table, args.mirror, args.trim)
        out = args.out or os.path.join(HERE, "pose_table.h")
        with open(out, "w", encoding="ascii", newline="\n") as handle:
            handle.write(header_text(table))
        print(f"Wrote {out}")
        print(f"  {len(table['motors'])} motors x {len(table['poses'])} poses, "
              f"{len(table_block(table))} bytes, from {SAVED}")
        print("Next: copy it over pose_table.h in the firmware folder (beside main.c and hub.c),")
        print("      Rebuild and Download in Keil. Then:  python m55_poses.py status")
        return 0

    table = None
    if args.what in ("download", "check"):
        if args.demo:
            if not (args.port or "").startswith("socket://"):
                return fail("--demo is for the simulator only: add --port socket://127.0.0.1:7655")
            table = dict(DEMO_TABLE, device=args.port)
        elif args.from_file or args.what == "check":
            if not os.path.isfile(SAVED):
                return fail(f"no saved table yet ({SAVED}). Run: download <config.yaml>")
            with open(SAVED, encoding="utf-8") as handle:
                table = json.load(handle)
            if "limits" not in table or "modes" not in table:
                return fail(f"{SAVED} was saved by an older version of this script. "
                            f"Run: download <config.yaml>")
            problem = check_table(table)
            if problem:
                return fail(problem)
        else:
            if not args.arg:
                return fail("give the path of your config.yaml: download <config.yaml>")
            table = compute_table(args.arg)
            with open(SAVED, "w", encoding="utf-8") as handle:
                json.dump(table, handle, indent=1)
            print(f"Saved the table to {SAVED}")

    if table is not None:
        table = adjusted(table, args.mirror, args.trim)     # the saved file stays as orca_core worked it out

    device = args.port or (table or {}).get("device") or saved_device() or "auto"
    try:
        link = HubLink(device)
    except Exception as exc:
        return fail(f"could not open {device}: {exc}")
    time.sleep(0.2)
    link.pump()
    try:
        if args.what == "download":
            st = link.hub_status()
            if st is not None and "motion" not in st:
                return fail(f"the M55M1 runs firmware version {st['version']} (phase 1): it cannot "
                            f"take a pose table. Flash the phase 2 firmware (M55_Hub6_P2; "
                            f"\"hub_test.py status\" must say version 3), then run: download --from-file")
            error = send_table(link, table)
            if error != 0:
                return fail("download refused: " + explain(error))
            print(f"Downloaded {len(table['motors'])} motors x {len(table['poses'])} poses.")
            print("  board  motor  mode  current      low     high   "
                  + "  ".join(f"{n:>7}" for n in table["poses"]))
            for i, (board, motor_id, current) in enumerate(table["motors"]):
                low, high = table["limits"][i]
                print(f"  {board:5d}  {motor_id:5d}  {table['modes'][i]:4d}  {current:7d}  "
                      f"{low:7d}  {high:7d}   "
                      + "  ".join(f"{table['poses'][n][i]:7d}" for n in table["poses"]))
            if not args.no_save and save_table(link) == 2:
                return 1
            return 0 if print_status(link) else 1
        if args.what == "save":
            if save_table(link) != 0:
                return 1
            return 0 if print_status(link) else 1
        if args.what == "forget":
            error = link.command(CMD_FORGET, timeout=3.0)
            if error != 0:
                return fail(explain(error) if error != 4 else
                            "this M55M1 firmware has nothing to forget (not the phase 3 firmware)")
            print("Erased the table kept in the M55M1. The table in use stays until power-off.")
            return 0 if print_status(link) else 1
        if args.what == "status":
            return 0 if print_status(link) else 1
        if args.what == "check":
            return 0 if check_hand(link, table) else 1
        if args.what == "play":
            if args.arg not in POSE_NUMBERS:
                return fail("play what? " + " | ".join(POSE_NUMBERS))
            error = link.command(CMD_PLAY, bytes([POSE_NUMBERS[args.arg]])
                                 + args.ms.to_bytes(2, "little"))
        elif args.what == "button":
            if args.arg not in ("0", "1"):
                return fail("button 0 or button 1")
            error = link.command(CMD_BUTTON, bytes([int(args.arg)]))
        elif args.what == "stop":
            error = link.command(CMD_STOP)
        else:
            error = link.command(CMD_TORQUE_OFF)
        if error != 0:
            return fail(explain(error))
        if args.what in ("play", "button"):
            st = wait_idle(link)
            if st is None or st["motion"]["error"] != 0:
                print_status(link)
                print("To see which motor is in the way:  python m55_poses.py check")
                return fail("the move did not finish: "
                            + (st["motion"]["error_text"] if st else "no answer"))
        print_status(link)
        return 0
    finally:
        link.close()


if __name__ == "__main__":
    sys.exit(main())
