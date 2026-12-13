"""orca_core driving a whole hand through the hub, no hardware.

    OrcaHand -> MultiBusClient -> 6 x official DynamixelClient -> DynamixelSDK
      -> m55hub channel -> TCP -> pretend M55M1 (sim_hub.py) -> 6 pretend
      KM1M7C boards -> 17 pretend servos

Run it inside the orca_core environment (orca_core must have multibus_client.py
and m55hub.py in orca_core/hardware/):

    uv run python -m pytest <whj_MCU>/m55_hub/0_virtual/tests/test_orca_through_hub.py -q -p no:cacheprovider -o addopts=""

Skipped when orca_core (with the multibus addition) is not installed.
"""
from __future__ import annotations

import os
import socket
import sys
import threading

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))          # m55_hub/
sys.path.insert(0, os.path.join(ROOT, "0_virtual"))
sys.path.insert(0, os.path.join(ROOT, "1_phase1_pc_control", "pc"))
sys.path.insert(0, os.path.join(ROOT, "2_phase2_buttons", "pc"))

orca_core = pytest.importorskip("orca_core")
mb = pytest.importorskip("orca_core.hardware.multibus_client")
if getattr(mb, "_m55hub", None) is None:
    pytest.skip("orca_core/hardware/m55hub.py is not installed", allow_module_level=True)

from orca_core import OrcaHand                                   # noqa: E402
from orca_core.hardware.dynamixel_client import DynamixelClient  # noqa: E402

from dxl_sim import SIX_BOARDS                                   # noqa: E402
from sim_hub import HubCore, SimHub, serve                       # noqa: E402

NAMES = ["index", "middle", "ring", "pinky", "thumb", "wrist_cmc"]
LEFT_CONFIG = os.path.join(os.path.dirname(os.path.abspath(orca_core.__file__)),
                           "models", "v2", "orcahand-left", "config.yaml")
ADDR_TORQUE, ADDR_GOAL = 64, 116


@pytest.fixture
def bench(tmp_path, monkeypatch):
    """Yields ``(SimHub, make_config(parallel=False) -> config path)``."""
    monkeypatch.setattr(mb, "MOTOR_PORT_CLOSE_SETTLE_S", 0.0)
    monkeypatch.setattr(OrcaHand, "_port_close_settle_s", 0.0, raising=False)
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    tcp = probe.getsockname()[1]
    probe.close()
    hub = SimHub(mask=0x3F)
    ready, stop = threading.Event(), threading.Event()
    thread = threading.Thread(target=serve, args=("127.0.0.1", tcp, hub),
                              kwargs=dict(ready=ready.set, stop=stop.is_set), daemon=True)
    thread.start()
    assert ready.wait(5)

    def make_config(parallel=False, boards=6):
        text = open(LEFT_CONFIG, encoding="utf-8").read()
        (tmp_path / "config.yaml").write_text(
            text.replace("port: auto", "port: multibus"), encoding="utf-8")
        lines = ["baudrate: 1000000", f"parallel: {'true' if parallel else 'false'}", "buses:"]
        for ch, (name, ids) in list(enumerate(zip(NAMES, SIX_BOARDS)))[:boards]:
            lines.append(f'  {name}: {{ids: {ids}, port: "m55:{ch}@socket://127.0.0.1:{tcp}"}}')
        (tmp_path / mb.BUSES_FILE).write_text("\n".join(lines) + "\n", encoding="utf-8")
        return str(tmp_path / "config.yaml")

    yield hub, make_config
    stop.set()
    thread.join(5)


def connected_hand(config_path):
    hand = OrcaHand(config_path=config_path)
    ok, message = hand.connect(interactive=False)
    assert ok, message
    return hand


@pytest.mark.parametrize("parallel", [False, True])
def test_whole_hand_on_six_boards_behind_one_hub(bench, parallel):
    hub, make_config = bench
    hand = connected_hand(make_config(parallel))
    try:
        client = hand.motor_client
        assert isinstance(client, mb.MultiBusClient) and isinstance(client, DynamixelClient)
        assert client.responding_motor_ids() == list(range(1, 18))
        assert not hand.absent_motor_ids

        position = hand.get_motor_pos()
        assert len(position) == 17 and client.last_read_ok is True
        assert len(hand.get_motor_temp()) == 17

        hand.enable_torque()
        for board in hub.boards:
            assert all(s.table[ADDR_TORQUE] == 1 for s in board.servos.values())

        # one goal per board; each must land on the servo of the right board
        ids = hand.config.motor_ids
        target = client.read_position_velocity_current().position.copy()
        moved = [board_ids[0] for board_ids in SIX_BOARDS]
        for n, motor_id in enumerate(moved):
            target[ids.index(motor_id)] += 0.05 * (n + 1)
        client.write_desired_pos(ids, target)
        after = client.read_position_velocity_current().position
        for motor_id in ids:
            want = target[ids.index(motor_id)]
            assert after[ids.index(motor_id)] == pytest.approx(want, abs=2e-3)
        for ch, board in enumerate(hub.boards):
            goal = int.from_bytes(board.servos[moved[ch]].table[ADDR_GOAL:ADDR_GOAL + 4], "little")
            assert goal != 0

        # 200 full reads in a row, none lost
        for _ in range(200):
            client.read_position_velocity_current()
            assert client.last_read_ok is True

        hand.disable_torque()
        for board in hub.boards:
            assert all(s.table[ADDR_TORQUE] == 0 for s in board.servos.values())
    finally:
        ok, message = hand.disconnect()
    assert ok, message
    status_boards = [b.packets for b in hub.boards]
    assert all(n > 200 for n in status_boards)


def test_one_board_unplugged_leaves_the_other_five_working(bench):
    hub, make_config = bench
    hub.boards[3].dead = True                      # pinky board has no power
    hand = OrcaHand(config_path=make_config())
    ok, message = hand.connect(interactive=False)
    try:
        if ok:
            assert sorted(hand.absent_motor_ids) == sorted(SIX_BOARDS[3])
            assert len(hand.get_motor_pos()) == 17
        else:
            # refusing to start is acceptable, but the message must name the bus
            assert "pinky" in message
    finally:
        hand.disconnect()


def test_five_boards_with_the_wrist_board_switched_off(bench):
    """What runs first on the real hand: HUB_BUS_MASK 0x1F, no wrist_cmc bus."""
    hub, make_config = bench
    hub.core.mask = 0x1F
    hand = connected_hand(make_config(boards=5))
    try:
        client = hand.motor_client
        assert client.responding_motor_ids() == sorted(m for ids in SIX_BOARDS[:5] for m in ids)
        assert sorted(hand.absent_motor_ids) == [1, 10]
        assert len(hand.get_motor_pos()) == 17 and client.last_read_ok is True
        hand.enable_torque()
        for board in hub.boards[:5]:
            assert all(s.table[ADDR_TORQUE] == 1 for s in board.servos.values())
        hand.disable_torque()
    finally:
        ok, message = hand.disconnect()
    assert ok, message
    assert hub.boards[5].packets == 0          # the wrist UART stayed silent


def test_phase2_poses_worked_out_by_orca_core_are_played_by_the_hub(bench, tmp_path, monkeypatch):
    """m55_poses.py download: orca_core does the calibration maths, the hub
    stores the result, and a (pretend) press of BTN0 walks the servos there."""
    import json
    import time

    import m55_poses
    import m55hub as tools_m55hub

    hub, make_config = bench
    hub.core.mask = hub.core.motion.mask = 0x1F
    config = make_config(boards=5)
    ids = [m for board in SIX_BOARDS for m in board]
    with open(tmp_path / "calibration.yaml", "w", encoding="utf-8") as handle:
        handle.write("calibrated: true\nmotor_limits:\n")
        handle.writelines(f"  {m}: [2.0, 4.5]\n" for m in sorted(ids))
        handle.write("joint_to_motor_ratios:\n")
        handle.writelines(f"  {m}: 0.02\n" for m in sorted(ids))
    monkeypatch.setattr(m55_poses, "SAVED", str(tmp_path / "saved.json"))

    table = m55_poses.compute_table(config)
    on_boards = sorted(m for board in SIX_BOARDS[:5] for m in board)
    assert sorted(m for _, m, _ in table["motors"]) == on_boards       # 1 and 10 left out
    assert all(SIX_BOARDS[b].count(m) == 1 for b, m, _ in table["motors"])
    assert all(current > 0 for _, _, current in table["motors"])       # Goal Current read back
    assert set(table["poses"]) == {"open", "grasp", "pinch", "neutral"}
    assert table["poses"]["open"] != table["poses"]["grasp"]
    for positions in table["poses"].values():                         # inside the motor limits
        assert all(2.0 / m55_poses.POS_SCALE - 2 <= p <= 4.5 / m55_poses.POS_SCALE + 2
                   for p in positions)
    json.dumps(table)

    link = tools_m55hub.HubLink(table["device"])
    try:
        assert m55_poses.send_table(link, table) == 0
        assert link.command(tools_m55hub.CMD_BUTTON, bytes([0])) == 0
        deadline = time.time() + 5
        while time.time() < deadline and link.hub_status()["motion"]["pose"] != 1:
            time.sleep(0.05)
        assert link.hub_status()["motion"]["error"] == 0
    finally:
        link.close()
    for (board, motor_id, _), want in zip(table["motors"], table["poses"]["grasp"]):
        table_bytes = hub.boards[board].servos[motor_id].table
        assert int.from_bytes(table_bytes[132:136], "little", signed=True) == want
        assert table_bytes[ADDR_TORQUE] == 1
    assert hub.boards[5].packets == 0


@pytest.mark.parametrize("phase", [2, 3])
def test_after_a_power_cycle_the_hub_goes_exactly_where_orca_core_would_go(bench, tmp_path, monkeypatch, phase):
    """The safety case for running without a PC.

    phase 2: only the servos lose power (the M55M1 keeps the table in RAM).
    phase 3: the M55M1 loses power too and reads the table back from its flash.

    A servo forgets its turn count when it loses power, so the same shaft
    angle can read 4096 higher or lower afterwards. orca_core notices that
    each time it connects. Here the table is made once, the servos are then
    "power cycled" into other turns, and a fresh orca_core session is asked
    where it would send every motor for the grasp. A button press on the hub,
    with the old table and no PC involved, must end in the same place with
    the same force limit.
    """
    import time

    import m55_poses
    import m55hub as tools_m55hub

    hub, make_config = bench
    hub.core = HubCore(0x1F, phase)
    config = make_config(boards=5)
    ids = [m for board in SIX_BOARDS for m in board]
    with open(tmp_path / "calibration.yaml", "w", encoding="utf-8") as handle:
        handle.write("calibrated: true\nmotor_limits:\n")
        handle.writelines(f"  {m}: [2.0, 4.5]\n" for m in sorted(ids))
        handle.write("joint_to_motor_ratios:\n")
        handle.writelines(f"  {m}: 0.02\n" for m in sorted(ids))
    monkeypatch.setattr(m55_poses, "SAVED", str(tmp_path / "saved.json"))

    table = m55_poses.compute_table(config)             # made once, before the power cycle
    link = tools_m55hub.HubLink(table["device"])
    try:
        assert m55_poses.send_table(link, table) == 0
        if phase == 3:
            assert m55_poses.save_table(link) == 0
    finally:
        link.close()

    # Power cycle: torque off, force limit back to the servo's default, and
    # some servos wake up one turn lower or higher than before.
    turned = {7: -4096, 17: +4096, 4: -4096, 16: +4096, 12: -4096}
    for board, motor_id, _ in table["motors"]:
        servo = hub.boards[board].servos[motor_id].table
        here = 2048 + turned.get(motor_id, 0)
        servo[132:136] = servo[116:120] = here.to_bytes(4, "little", signed=True)
        servo[ADDR_TORQUE] = 0
        servo[102:104] = (1750).to_bytes(2, "little")

    # What orca_core itself would do now.
    hand = OrcaHand(config_path=config)
    ok, message = hand.connect(interactive=False)
    assert ok, message
    try:
        hand.init_joints(move_to_neutral=False)
        joints = hand.pose_from_fractions(m55_poses.FRACTIONS["grasp"]).as_dict()
        radians = hand._joint_to_motor_pos(joints)
        orca_goal = {m: r / m55_poses.POS_SCALE for m, r in zip(hand.config.motor_ids, radians)
                     if r is not None}
        orca_turns = {m: round(off / m55_poses.POS_SCALE)
                      for m, off in hand._wrap_offsets_dict.items()}
    finally:
        hand.disconnect()
    on_boards = {m for _, m, _ in table["motors"]}
    assert {m: t for m, t in orca_turns.items() if t and m in on_boards} == turned   # it saw the same turns
    orca_current = {m: int.from_bytes(hub.boards[b].servos[m].table[102:104], "little")
                    for b, m, _ in table["motors"]}

    # Power cycle again, into the same turns; this time only the hub is there.
    if phase == 3:
        before = sum(board.packets for board in hub.boards)
        hub.power_cycle(servos_too=False)       # the servos are done by hand just below
        assert hub.core.motion.store.state == 3 and len(hub.core.motion.motors) == 15
        assert sum(board.packets for board in hub.boards) == before     # power-on sent nothing
    for board, motor_id, _ in table["motors"]:
        servo = hub.boards[board].servos[motor_id].table
        here = 2048 + turned.get(motor_id, 0)
        servo[132:136] = servo[116:120] = here.to_bytes(4, "little", signed=True)
        servo[ADDR_TORQUE] = 0
        servo[102:104] = (1750).to_bytes(2, "little")
    travelled = {}
    link = tools_m55hub.HubLink(table["device"])
    try:
        assert link.command(tools_m55hub.CMD_BUTTON, bytes([0])) == 0
        deadline = time.time() + 5
        while time.time() < deadline and link.hub_status()["motion"]["state"] != "idle":
            for board, motor_id, _ in table["motors"]:
                servo = hub.boards[board].servos[motor_id].table
                travelled.setdefault(motor_id, set()).add(
                    int.from_bytes(servo[132:136], "little", signed=True))
            time.sleep(0.01)
        status = link.hub_status()["motion"]
        assert status["error"] == 0 and status["pose"] == 1
    finally:
        link.close()

    for board, motor_id, _ in table["motors"]:
        servo = hub.boards[board].servos[motor_id].table
        now = int.from_bytes(servo[132:136], "little", signed=True)
        assert abs(now - orca_goal[motor_id]) <= 1, motor_id            # same place as orca_core
        assert int.from_bytes(servo[102:104], "little") == orca_current[motor_id]   # same force limit
        assert servo[ADDR_TORQUE] == 1
        start = 2048 + turned.get(motor_id, 0)
        low, high = min(start, now), max(start, now)
        assert all(low <= p <= high for p in travelled[motor_id]), motor_id   # straight there, no detour
    assert hub.boards[5].packets == 0
