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
    python m55_poses.py play grasp                 # open | grasp | pinch | neutral
    python m55_poses.py button 0                   # same as pressing BTN0 (0 = grasp/open, 1 = pinch/open)
    python m55_poses.py stop                       # stop stepping, servos hold
    python m55_poses.py torque-off                 # let the hand go limp

``--port COM7`` names the M55M1; ``download <config.yaml>`` takes it from
buses.yaml. The table lives in the M55M1's RAM: after a reset or power cycle
of the M55M1, run ``download --from-file`` again (it takes a second).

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
from m55hub import (CMD_BUTTON, CMD_PLAY, CMD_SET_MOTORS, CMD_SET_POSE, CMD_STOP,  # noqa: E402
                    CMD_TORQUE_OFF, MOTION_ERRORS, POSE_NUMBERS, HubLink, crc_ok,
                    make_packet, unstuff)

SAVED = os.path.join(HERE, "m55_poses_saved.json")
POS_SCALE = 2.0 * math.pi / 4096           # radians per raw position unit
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
    """Connect with orca_core, return ``{"device", "motors", "poses"}``.

    ``motors`` is a list of ``[board, motor_id, goal_current_raw]``;
    ``poses`` maps pose name to raw goal positions in the same order.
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
            raw[name] = [None if r is None else int(round(float(r) / POS_SCALE)) for r in radians]
    finally:
        hand.disconnect()

    keep = [i for i, motor_id in enumerate(motor_ids)
            if motor_id in board_of and motor_id not in absent
            and all(raw[name][i] is not None for name in raw)]
    left_out = [motor_ids[i] for i in range(len(motor_ids)) if i not in keep]
    if left_out:
        print(f"Left out (not on a board in buses.yaml, not answering, or not calibrated): "
              f"motor IDs {sorted(left_out)}")
    if not keep:
        raise SystemExit("STOP: no motor is usable.")

    # Read back the Goal Current orca_core just wrote, so the M55M1 uses the same limit.
    device = devices.pop()
    link = HubLink(device)
    motors = []
    try:
        time.sleep(0.2)
        for i in keep:
            motor_id, board = motor_ids[i], board_of[motor_ids[i]]
            params = ADDR_GOAL_CURRENT.to_bytes(2, "little") + (2).to_bytes(2, "little")
            got = link.transact(board, make_packet(motor_id, 0x02, params), timeout=0.1)
            current = 0
            if got and crc_ok(got[0]):
                body = unstuff(got[0][7:-2])
                if len(body) == 4:
                    current = body[2] | (body[3] << 8)
            motors.append([board, motor_id, current])
    finally:
        link.close()
    return {"device": device, "motors": motors,
            "poses": {name: [raw[name][i] for i in keep] for name in raw}}


# ------------------------------------------------------------------------------
# Talking to the M55M1
# ------------------------------------------------------------------------------

def send_table(link: HubLink, table: dict) -> int:
    motors = table["motors"]
    params = bytes([len(motors)]) + b"".join(
        bytes([board, motor_id]) + int(current).to_bytes(2, "little")
        for board, motor_id, current in motors)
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
    return True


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
    ap.add_argument("what", choices=["download", "status", "play", "button", "stop", "torque-off"])
    ap.add_argument("arg", nargs="?", help="config.yaml (download), pose name (play), 0 or 1 (button)")
    ap.add_argument("--port", help="COM port of the M55M1 (default: the one saved by download)")
    ap.add_argument("--from-file", action="store_true",
                    help="download: send the table saved last time, without orca_core")
    ap.add_argument("--demo", action="store_true",
                    help="download: made-up poses for the simulator (needs --port socket://...)")
    ap.add_argument("--ms", type=int, default=1000, help="play: how long the move takes (default 1000)")
    args = ap.parse_args()

    table = None
    if args.what == "download":
        if args.demo:
            if not (args.port or "").startswith("socket://"):
                return fail("--demo is for the simulator only: add --port socket://127.0.0.1:7655")
            table = dict(DEMO_TABLE, device=args.port)
        elif args.from_file:
            if not os.path.isfile(SAVED):
                return fail(f"no saved table yet ({SAVED}). Run: download <config.yaml>")
            with open(SAVED, encoding="utf-8") as handle:
                table = json.load(handle)
        else:
            if not args.arg:
                return fail("give the path of your config.yaml: download <config.yaml>")
            table = compute_table(args.arg)
            with open(SAVED, "w", encoding="utf-8") as handle:
                json.dump(table, handle, indent=1)
            print(f"Saved the table to {SAVED}")

    device = args.port or (table or {}).get("device") or saved_device()
    if not device:
        return fail("which port is the M55M1 on? Add --port COM7")
    try:
        link = HubLink(device)
    except Exception as exc:
        return fail(f"could not open {device}: {exc}")
    time.sleep(0.2)
    link.pump()
    try:
        if args.what == "download":
            error = send_table(link, table)
            if error != 0:
                return fail("download refused: " + explain(error))
            print(f"Downloaded {len(table['motors'])} motors x {len(table['poses'])} poses.")
            print("  board  motor  current   " + "  ".join(f"{n:>7}" for n in table["poses"]))
            for i, (board, motor_id, current) in enumerate(table["motors"]):
                print(f"  {board:5d}  {motor_id:5d}  {current:7d}   "
                      + "  ".join(f"{table['poses'][n][i]:7d}" for n in table["poses"]))
            return 0 if print_status(link) else 1
        if args.what == "status":
            return 0 if print_status(link) else 1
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
                return fail("the move did not finish: "
                            + (st["motion"]["error_text"] if st else "no answer"))
        print_status(link)
        return 0
    finally:
        link.close()


if __name__ == "__main__":
    sys.exit(main())
