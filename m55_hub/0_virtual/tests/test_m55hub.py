"""Tests of the M55M1 hub that need no hardware.

    pip install pytest pyserial dynamixel-sdk
    python -m pytest tests -q -p no:cacheprovider        (from m55_hub/0_virtual)

1. hub.c (+ motion.c in phase 2), compiled for the PC, and the Python
   simulator get the same random bytes and must send exactly the same bytes
   back. Done for the phase 1 firmware and for the phase 2 firmware.
   Skipped when no C compiler is installed.
2. The official DynamixelSDK talks to pretend servos through the hub channel.
3. The motion player of phase 2 (open / grasp / pinch, buttons).
"""
from __future__ import annotations

import os
import random
import shutil
import subprocess
import sys
import threading

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))          # m55_hub/
sys.path.insert(0, os.path.join(ROOT, "0_virtual"))
sys.path.insert(0, os.path.join(ROOT, "1_phase1_pc_control", "pc"))

import m55hub                                   # noqa: E402
from dxl_sim import SIX_BOARDS, status         # noqa: E402
from m55hub import CH_SELF, make_packet         # noqa: E402
from sim_hub import Flash, HubCore, SimHub, serve   # noqa: E402

FIRMWARE = {1: os.path.join(ROOT, "1_phase1_pc_control", "firmware", "M55_Hub6"),
            2: os.path.join(ROOT, "2_phase2_buttons", "firmware", "M55_Hub6_P2"),
            3: os.path.join(ROOT, "3_phase3_no_pc", "firmware", "M55_Hub6_P3")}
HOST_TEST = os.path.join(HERE, "hub_host_test.c")


# ------------------------------------------------------------------------------
# 1. hub.c against the Python model
# ------------------------------------------------------------------------------

def _build(tmp_path_factory, phase, mask):
    cc = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if cc is None:
        pytest.skip("no C compiler")
    folder = FIRMWARE[phase]
    sources = [os.path.join(folder, "hub.c")]
    if phase >= 2:
        sources.append(os.path.join(folder, "motion.c"))
    if phase >= 3:
        sources.append(os.path.join(folder, "store.c"))
    exe = str(tmp_path_factory.mktemp("hub") / "hub_host_test")
    subprocess.run([cc, "-std=c99", "-Wall", "-Wextra", "-Werror", f"-DHUB_BUS_MASK={mask}",
                    "-I", folder, *sources, HOST_TEST, "-o", exe], check=True)
    return exe


@pytest.fixture(scope="module",
                params=[(1, 0x3F), (1, 0x1F), (2, 0x3F), (2, 0x1F), (3, 0x3F), (3, 0x1F)],
                ids=["phase1-6boards", "phase1-5boards", "phase2-6boards", "phase2-5boards",
                     "phase3-6boards", "phase3-5boards"])
def c_hub(request, tmp_path_factory):
    """The firmware core built for the PC; yields (exe, mask, phase).
    Mask 0x1F is what hub.h ships with."""
    phase, mask = request.param
    return _build(tmp_path_factory, phase, mask), mask, phase


@pytest.fixture(scope="module",
                params=[(2, 0x3F), (2, 0x1F), (3, 0x3F), (3, 0x1F)],
                ids=["phase2-6boards", "phase2-5boards", "phase3-6boards", "phase3-5boards"])
def c_hub2(request, tmp_path_factory):
    """Firmware core with the motion player, built for the PC; yields (exe, mask, phase)."""
    phase, mask = request.param
    return _build(tmp_path_factory, phase, mask), mask, phase


@pytest.fixture(scope="module", params=[0x3F, 0x1F], ids=["6boards", "5boards"])
def c_hub3(request, tmp_path_factory):
    """Phase 3 firmware core built for the PC; yields (exe, mask)."""
    return _build(tmp_path_factory, 3, request.param), request.param


@pytest.mark.parametrize("phase", [1, 2, 3])
def test_hub_h_ships_with_the_wrist_board_off(phase):
    text = open(os.path.join(FIRMWARE[phase], "hub.h"), encoding="utf-8").read()
    assert "#define HUB_BUS_MASK       0x1Fu" in text
    assert f"#define HUB_VERSION        {phase + 1}u" in text


def test_phase2_firmware_is_phase1_plus_motion():
    """Files that phase 2 does not touch must stay identical to phase 1."""
    for name in ["hub_port.h", os.path.join("Keil", "Nu_Link_Driver.ini")]:
        one = open(os.path.join(FIRMWARE[1], name), "rb").read()
        two = open(os.path.join(FIRMWARE[2], name), "rb").read()
        assert one == two, name


def test_phase3_firmware_is_phase2_plus_the_flash_store():
    """Everything that decides whether and how the hand moves must be the same
    code in phase 2 and phase 3: phase 3 only adds lines, it changes none."""
    import difflib
    for name in ["motion.c", "motion.h", "hub.c", "hub.h", "hub_port.h", "main.c", "pose_table.h"]:
        two = open(os.path.join(FIRMWARE[2], name), encoding="ascii").read().split("\n")
        three = open(os.path.join(FIRMWARE[3], name), encoding="ascii").read().split("\n")
        removed = [line[2:] for line in difflib.ndiff(two, three) if line.startswith("- ")]
        # the only lines of phase 2 that phase 3 words differently
        allowed = ("#define HUB_VERSION", "* and the motion commands 0xA0..0xA5", "uint8_t  out[1u + HDR_LEN",
                   "*   2. Copy this main.c", "*      into that folder.",
                   "*      'User'... -> hub.c and motion.c.", "*   4. Rebuild, download.")
        assert all(line.strip().startswith(allowed) for line in removed), (name, removed)


def test_c_builtin_checks_pass(c_hub):
    exe, mask, _ = c_hub
    if mask != 0x3F:
        pytest.skip("the built-in checks walk over all 6 boards")
    out = subprocess.run([exe], capture_output=True, text=True)
    assert out.returncode == 0, out.stdout


def _random_chunk(rng, with_ch):
    kind = rng.random()
    packet = make_packet(rng.randrange(0, 253),
                         rng.choice([1, 2, 3, 0x55, 0x82, 0x83, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0xA6, 0xA7]),
                         bytes(rng.randrange(256) for _ in range(rng.choice([0, 0, 3, 8, 40, 250]))))
    head = bytes([rng.choice([0, 1, 2, 3, 4, 5, 5, CH_SELF])]) if with_ch else b""
    if kind < 0.55:
        return head + packet                                    # a good frame
    if kind < 0.65:
        return head + packet[:rng.randrange(1, len(packet))]    # cut short
    if kind < 0.75:
        bad = bytearray(packet)
        bad[rng.randrange(len(bad))] ^= 1 << rng.randrange(8)   # one bit flipped
        return head + bytes(bad)
    if kind < 0.85:
        return bytes(rng.randrange(256) for _ in range(rng.randrange(1, 30)))   # noise
    if kind < 0.92:
        return bytes([rng.choice([6, 7, 0x80, 0xFF])]) + packet  # wrong board number
    return head + b"\xff\xff\xfd\x00\x01" + bytes([rng.randrange(256), rng.randrange(256)])


def _run_python(core):
    while True:
        core.poll()
        if not core.busy():
            break
    out = []
    if core.pc_out:
        out.append("p " + bytes(core.pc_out).hex())
        core.pc_out.clear()
    for ch in range(6):
        if core.bus_out[ch]:
            out.append(f"b {ch} " + bytes(core.bus_out[ch]).hex())
            core.bus_out[ch].clear()
    out.append(".")
    return out


@pytest.mark.parametrize("seed", range(20))
def test_hub_c_and_python_model_agree_byte_for_byte(c_hub, seed):
    c_hub, mask, phase = c_hub
    rng = random.Random(seed)
    core = HubCore(mask, phase)
    script, expected = [], []
    for _ in range(400):
        roll = rng.random()
        if roll < 0.45:
            data = _random_chunk(rng, with_ch=True)
            script.append("P " + data.hex())
            core.pc_in += data
        elif roll < 0.85:
            ch = rng.randrange(6)
            data = _random_chunk(rng, with_ch=False)
            script.append(f"B {ch} " + data.hex())
            core.bus_in[ch] += data
        else:
            ms = rng.choice([1, 2, 4, 5, 6, 20])
            script.append(f"T {ms}")
            core.now_ms += ms
        if rng.random() < 0.6:
            script.append("R")
            expected += _run_python(core)
    script += ["R", "S"]
    expected += _run_python(core)
    stats = [min(core.pc_junk, 0x7FFF), min(core.pc_bad_crc, 0x7FFF)]
    if phase >= 2:
        stats.append(min(core.pc_busy, 0x7FFF))
    for st in core.stats:
        stats += [min(st[k], 0x7FFF) for k in ("to_bus", "to_pc", "junk", "bad_crc")]
    expected.append("s " + " ".join(map(str, stats)))

    out = subprocess.run([c_hub, "--script"], input="\n".join(script) + "\n",
                         capture_output=True, text=True, check=True)
    assert out.stdout.split("\n")[:-1] == expected


# ------------------------------------------------------------------------------
# 2. DynamixelSDK through the hub channel, over a real TCP socket
# ------------------------------------------------------------------------------

@pytest.fixture
def sim():
    """A simulator on a free TCP port; yields (SimHub, device string)."""
    import socket
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    hub = SimHub(mask=0x3F)
    ready, stop = threading.Event(), threading.Event()
    thread = threading.Thread(target=serve, args=("127.0.0.1", port, hub),
                              kwargs=dict(ready=ready.set, stop=stop.is_set), daemon=True)
    thread.start()
    assert ready.wait(5)
    yield hub, f"socket://127.0.0.1:{port}"
    stop.set()
    thread.join(5)


def test_port_names():
    assert m55hub.parse_port("m55:3@COM7") == (3, "COM7")
    assert m55hub.parse_port("M55:0@socket://127.0.0.1:7655") == (0, "socket://127.0.0.1:7655")
    for bad in ("m55:COM7", "m55:6@COM7", "m55:x@COM7", "m55:1@"):
        with pytest.raises(Exception):
            m55hub.parse_port(bad)
    assert m55hub.is_hub_port("m55:1@COM3") and not m55hub.is_hub_port("COM3")


def test_install_leaves_ordinary_ports_alone():
    import serial
    m55hub.install()
    m55hub.install()
    with pytest.raises(serial.SerialException):
        serial.Serial("/dev/this-port-does-not-exist")
    assert isinstance(serial.Serial(), m55hub._real_serial_class)   # unopened, as before


def test_status_and_raw_transactions(sim):
    hub, device = sim
    link = m55hub.HubLink(device)
    try:
        st = link.hub_status()
        assert st["version"] == 3 and st["boards"] == 6 and st["enabled"] == [0, 1, 2, 3, 4, 5]
        for ch, ids in enumerate(SIX_BOARDS):
            for motor_id in range(18):
                got = link.transact(ch, make_packet(motor_id, 1), timeout=0.2 if motor_id in ids else 0.01)
                assert bool(got) == (motor_id in ids), (ch, motor_id)
        # six requests sent back to back: every answer lands on its own board
        for ch, ids in enumerate(SIX_BOARDS):
            link.send(ch, make_packet(ids[0], 1))
        import time
        time.sleep(0.2)
        for ch, ids in enumerate(SIX_BOARDS):
            assert link.take(ch, 4096) == status(ids[0], bytes([0xC4, 0x04, 52]))
        assert link.hub_status()["bus"][5]["to_pc"] >= 3
    finally:
        link.close()


def test_dynamixel_sdk_reads_and_writes_through_the_hub(sim):
    import dynamixel_sdk as dxl
    import serial
    hub, device = sim
    m55hub.install()
    packet = dxl.PacketHandler(2.0)
    ports = []
    try:
        for ch, ids in enumerate(SIX_BOARDS):
            port = dxl.PortHandler(f"m55:{ch}@{device}")
            assert port.openPort() and port.setBaudRate(1000000)
            assert isinstance(port.ser, m55hub.HubChannel)
            ports.append(port)
            for motor_id in ids:
                model, result, error = packet.ping(port, motor_id)
                assert (model, result, error) == (1220, dxl.COMM_SUCCESS, 0)
            # a servo of another board must not answer here
            other = SIX_BOARDS[(ch + 1) % 6][0]
            assert packet.ping(port, other)[1] != dxl.COMM_SUCCESS

            # torque on, sync write goals, sync read positions back
            writer = dxl.GroupSyncWrite(port, packet, 116, 4)
            reader = dxl.GroupSyncRead(port, packet, 132, 4)
            for n, motor_id in enumerate(ids):
                assert packet.write1ByteTxRx(port, motor_id, 64, 1) == (dxl.COMM_SUCCESS, 0)
                goal = 1000 + 100 * ch + n
                writer.addParam(motor_id, list(goal.to_bytes(4, "little")))
                reader.addParam(motor_id)
            assert writer.txPacket() == dxl.COMM_SUCCESS
            assert reader.txRxPacket() == dxl.COMM_SUCCESS
            for n, motor_id in enumerate(ids):
                assert reader.getData(motor_id, 132, 4) == 1000 + 100 * ch + n
        # the goals really arrived at the right pretend servo
        for ch, ids in enumerate(SIX_BOARDS):
            for n, motor_id in enumerate(ids):
                table = hub.boards[ch].servos[motor_id].table
                assert int.from_bytes(table[116:120], "little") == 1000 + 100 * ch + n
    finally:
        for port in ports:
            port.closePort()
    assert not m55hub._links        # the shared port was closed with the last channel


def test_a_dead_board_times_out_and_the_others_keep_working(sim):
    import dynamixel_sdk as dxl
    hub, device = sim
    m55hub.install()
    hub.boards[2].dead = True
    packet = dxl.PacketHandler(2.0)
    ports = [dxl.PortHandler(f"m55:{ch}@{device}") for ch in range(6)]
    try:
        for port in ports:
            assert port.openPort() and port.setBaudRate(1000000)
        for ch, ids in enumerate(SIX_BOARDS):
            result = packet.ping(ports[ch], ids[0])[1]
            assert (result == dxl.COMM_SUCCESS) == (ch != 2)
    finally:
        for port in ports:
            port.closePort()


def test_loopback_mode_returns_every_packet_unchanged(sim):
    hub, device = sim
    for board in hub.boards:
        board.loopback = True
    link = m55hub.HubLink(device)
    try:
        for ch in range(6):
            for want in (make_packet(ch + 1, 1), make_packet(0xFE, 0x83, bytes(range(250)))):
                assert link.transact(ch, want, timeout=0.3) == [want]
    finally:
        link.close()


def test_wrist_board_switched_off_is_silent_and_reported(sim):
    hub, device = sim
    hub.core.mask = 0x1F                       # what the firmware ships with
    link = m55hub.HubLink(device)
    try:
        st = link.hub_status()
        assert st["mask"] == 0x1F and st["enabled"] == [0, 1, 2, 3, 4]
        assert link.transact(5, make_packet(1, 1), timeout=0.05) == []
        assert hub.boards[5].packets == 0      # nothing was sent out on UART6
        assert link.transact(4, make_packet(13, 1), timeout=0.2) != []
    finally:
        link.close()


# ------------------------------------------------------------------------------
# 3. Phase 2: motions played by the hub itself (motion.c / sim_hub.Motion)
# ------------------------------------------------------------------------------

FIVE = SIX_BOARDS[:5]
MOTORS = [(ch, motor_id, 300) for ch, ids in enumerate(FIVE) for motor_id in ids]
LIMITS = [(-140000, 3100) if m == 15 else (1400, 3100)   # calibrated ends of every motor
          for _, m, _ in MOTORS]                         # (15: see the closed-loop test)
POSES = {0: [2048 + 10 * i for i in range(15)],          # open
         1: [3000 - 20 * i for i in range(15)],          # grasp
         2: [1500 + 7 * i for i in range(15)]}           # pinch


def _frame(inst, params=b""):
    return bytes([CH_SELF]) + make_packet(CH_SELF, inst, params)


def _table_frames():
    out = _frame(0xA0, bytes([len(MOTORS)]) + b"".join(
        bytes([b, m]) + c.to_bytes(2, "little") + bytes([3])       # 3 = the pretend servos' mode
        + low.to_bytes(4, "little", signed=True) + high.to_bytes(4, "little", signed=True)
        for (b, m, c), (low, high) in zip(MOTORS, LIMITS)))
    for pose, positions in POSES.items():
        out += _frame(0xA1, bytes([pose, len(positions)]) + b"".join(
            p.to_bytes(4, "little", signed=True) for p in positions))
    return out


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def _loaded_hub():
    clock = Clock()
    hub = SimHub(clock=clock)                  # 5 boards, like the firmware default
    replies = hub.feed(_table_frames())
    assert replies.count(b"\x55\x00") == 4     # 4 commands accepted
    return hub, clock


def _run(hub, clock, ms):
    for _ in range(ms):
        clock.t += 0.001
        hub.idle()


def _positions(hub, register=132):
    return [int.from_bytes(hub.boards[b].servos[m].table[register:register + 4], "little")
            for b, m, _ in MOTORS]


def test_play_walks_every_motor_to_the_pose_and_sets_current_and_torque():
    hub, clock = _loaded_hub()
    motion = hub.core.motion
    assert hub.feed(_frame(0xA2, bytes([1]) + (400).to_bytes(2, "little")))[9] == 0
    _run(hub, clock, 80)                       # both reads done (board by board), current written, torque still off
    assert motion.state == motion.MOVING
    for b, m, _ in MOTORS:
        table = hub.boards[b].servos[m].table
        assert table[64] == 0 and int.from_bytes(table[102:104], "little") == 300
    _run(hub, clock, 45)                       # goal = where it is, then torque on
    for b, m, _ in MOTORS:
        table = hub.boards[b].servos[m].table
        assert table[64] == 1 and int.from_bytes(table[102:104], "little") == 300
    _run(hub, clock, 200)                      # half way: between start and target
    for now, target in zip(_positions(hub), POSES[1]):
        assert min(2048, target) < now < max(2048, target)
    _run(hub, clock, 300)
    assert motion.state == motion.IDLE and motion.current_pose == 1
    assert _positions(hub) == POSES[1]
    assert hub.boards[5].packets == 0          # the wrist board was never touched


def test_buttons_toggle_grasp_and_pinch_against_open():
    hub, clock = _loaded_hub()
    motion = hub.core.motion
    for button, expected in [(0, 1), (0, 0), (1, 2), (1, 0), (0, 1), (1, 2)]:
        assert hub.feed(_frame(0xA5, bytes([button])))[9] == 0
        _run(hub, clock, 1200)
        assert motion.state == motion.IDLE and motion.current_pose == expected
        assert _positions(hub) == POSES[expected]


def _set_position(hub, motor_id, position):
    board = next(b for b, m, _ in MOTORS if m == motor_id)
    table = hub.boards[board].servos[motor_id].table
    table[132:136] = table[116:120] = position.to_bytes(4, "little", signed=True)


def _signed_positions(hub):
    return [int.from_bytes(hub.boards[b].servos[m].table[132:136], "little", signed=True)
            for b, m, _ in MOTORS]


def test_a_servo_that_reads_one_turn_off_after_a_power_cycle_still_goes_to_the_same_place():
    """A servo forgets its turn count when it loses power: the same shaft angle
    then reads 4096 higher or lower. The targets of that motor move with it."""
    hub, clock = _loaded_hub()
    motion = hub.core.motion
    _set_position(hub, 8, 2048 - 4096)          # reads one turn low
    _set_position(hub, 12, 2048 + 4096)         # reads one turn high
    assert hub.feed(_frame(0xA2, bytes([1]) + (400).to_bytes(2, "little")))[9] == 0
    _run(hub, clock, 600)
    assert motion.state == motion.IDLE and motion.error == motion.OK and motion.current_pose == 1
    want = list(POSES[1])
    want[[m for _, m, _ in MOTORS].index(8)] -= 4096
    want[[m for _, m, _ in MOTORS].index(12)] += 4096
    assert _signed_positions(hub) == want
    # every motor travelled less than one turn
    assert all(abs(now - before) < 2000 for now, before in
               zip(_signed_positions(hub), [2048 - 4096 if m == 8 else 2048 + 4096 if m == 12 else 2048
                                            for _, m, _ in MOTORS]))


def test_the_margin_is_one_eighth_of_a_turn_like_orca_core():
    hub, clock = _loaded_hub()
    motion = hub.core.motion
    _set_position(hub, 7, 1400 - 512)           # exactly at the margin: not shifted
    _set_position(hub, 9, 3100 + 512)
    hub.feed(_frame(0xA2, bytes([0]) + (100).to_bytes(2, "little")))
    _run(hub, clock, 300)
    assert motion.error == motion.OK and _signed_positions(hub) == POSES[0]
    _set_position(hub, 7, 1400 - 513 + 4096 - 4096)     # one unit further: now one turn low ...
    hub.feed(_frame(0xA2, bytes([1]) + (100).to_bytes(2, "little")))
    _run(hub, clock, 300)
    # ... but 887 is not inside 1400-4096 .. 3100-4096 either: refused, see next test
    assert motion.error == motion.ERR_RANGE


def test_a_motor_outside_its_calibrated_range_means_nothing_moves():
    hub, clock = _loaded_hub()
    motion = hub.core.motion
    _set_position(hub, 4, 2048 + 2 * 4096)      # two turns away: not something a power cycle does
    before = _signed_positions(hub)
    assert hub.feed(_frame(0xA5, bytes([0])))[9] == 0       # the command itself is accepted
    _run(hub, clock, 600)
    assert motion.state == motion.IDLE and motion.error == motion.ERR_RANGE
    assert motion.current_pose == motion.POSE_NONE
    assert _signed_positions(hub) == before
    assert all(hub.boards[b].servos[m].table[64] == 0 for b, m, _ in MOTORS)
    st = hub.feed(_frame(0x01))
    assert m55hub.MOTION_ERRORS[6].startswith("a motor is outside its calibrated range")
    _set_position(hub, 4, 2048)                 # put right: the next press works
    assert hub.feed(_frame(0xA5, bytes([0])))[9] == 0
    _run(hub, clock, 1200)
    assert motion.error == motion.OK and motion.current_pose == 1 and st


def test_turning_torque_on_cannot_make_a_servo_jump_to_an_old_goal():
    """The pretend servo goes straight to whatever goal is in its table the
    moment it gets torque. The hub writes "stay where you are" first."""
    hub, clock = _loaded_hub()
    seen = set()
    for b, m, _ in MOTORS:
        hub.boards[b].servos[m].table[116:120] = (500).to_bytes(4, "little")   # goal left from earlier
    hub.feed(_frame(0xA2, bytes([1]) + (400).to_bytes(2, "little")))
    for _ in range(600):
        _run(hub, clock, 1)
        seen.update(_signed_positions(hub))
    assert hub.core.motion.current_pose == 1
    assert min(seen) >= 2048 and max(seen) <= 3000          # never anywhere near 500


def test_a_servo_in_another_control_mode_means_nothing_is_written():
    """orca_core sets the control mode every time it connects. The hub cannot
    know what a servo was used for in between, so it looks before every move."""
    hub, clock = _loaded_hub()
    motion = hub.core.motion
    hub.boards[1].servos[17].table[11] = 0      # e.g. left in current control mode
    before = [bytes(hub.boards[b].servos[m].table[64:120]) for b, m, _ in MOTORS]
    assert hub.feed(_frame(0xA5, bytes([0])))[9] == 0
    _run(hub, clock, 600)
    assert motion.state == motion.IDLE and motion.error == motion.ERR_MODE
    assert [bytes(hub.boards[b].servos[m].table[64:120]) for b, m, _ in MOTORS] == before
    hub.boards[1].servos[17].table[11] = 3
    assert hub.feed(_frame(0xA5, bytes([0])))[9] == 0
    _run(hub, clock, 1200)
    assert motion.error == motion.OK and motion.current_pose == 1


def test_nothing_is_ever_sent_to_a_board_without_a_button_or_a_command():
    """Power-on, table download, status questions: the servos see nothing."""
    hub, clock = _loaded_hub()
    _run(hub, clock, 3000)
    hub.feed(_frame(0x01))
    _run(hub, clock, 3000)
    assert all(board.packets == 0 for board in hub.boards)


def test_a_servo_that_does_not_answer_means_nothing_moves():
    hub, clock = _loaded_hub()
    motion = hub.core.motion
    hub.boards[2].dead = True
    before = _positions(hub, 116)
    hub.feed(_frame(0xA2, bytes([1]) + (400).to_bytes(2, "little")))
    _run(hub, clock, 600)
    assert motion.state == motion.IDLE and motion.error == motion.ERR_MODE_READ + 2   # names the board
    assert _positions(hub, 116) == before
    assert all(hub.boards[b].servos[m].table[64] == 0 for b, m, _ in MOTORS)


def test_pc_packets_are_dropped_while_a_move_owns_the_boards_and_flow_again_after():
    hub, clock = _loaded_hub()
    ping = bytes([0]) + make_packet(7, 1)
    assert hub.feed(ping) != b""
    _run(hub, clock, 30)
    hub.feed(_frame(0xA2, bytes([1]) + (400).to_bytes(2, "little")))
    _run(hub, clock, 100)
    assert hub.feed(ping) == b"" and hub.core.pc_busy == 1
    _run(hub, clock, 600)
    assert hub.feed(ping) != b""


def test_a_pc_that_keeps_talking_blocks_the_move_with_a_clear_error():
    hub, clock = _loaded_hub()
    motion = hub.core.motion
    ping = bytes([0]) + make_packet(7, 1)
    hub.feed(ping)
    hub.feed(_frame(0xA2, bytes([1]) + (400).to_bytes(2, "little")))
    for _ in range(60):                        # the PC polls every 10 ms, never quiet
        hub.feed(ping)
        _run(hub, clock, 10)
    assert motion.state == motion.IDLE and motion.error == motion.ERR_PC_BUSY
    assert all(hub.boards[b].servos[m].table[64] == 0 for b, m, _ in MOTORS)


def test_play_without_a_table_and_bad_commands_are_refused():
    hub = SimHub(clock=Clock())
    assert hub.feed(_frame(0xA2, bytes([1, 0x90, 0x01])))[9] == 1       # no table
    ends = (1000).to_bytes(4, "little") + (3000).to_bytes(4, "little")
    assert hub.feed(_frame(0xA0, bytes([1, 5, 1, 44, 1, 3]) + ends))[9] == 4    # board 5 is off
    assert hub.feed(_frame(0xA0, bytes([2, 0, 7, 44, 1, 3]) + ends))[9] == 4    # wrong length
    assert hub.feed(_frame(0xA0, bytes([1, 0, 7, 44, 1])))[9] == 4              # old format
    assert hub.feed(_frame(0xA0, bytes([1, 0, 7, 0, 0, 3]) + ends))[9] == 4     # no force limit
    assert hub.feed(_frame(0xA0, bytes([1, 0, 7, 44, 1, 3]) + ends[4:] + ends[:4]))[9] == 4   # ends swapped
    assert hub.core.motion.motors == []                                         # nothing was taken
    assert hub.feed(_frame(0xA0, bytes([1, 0, 7, 44, 1, 3]) + ends))[9] == 0
    far = (3000 + 513).to_bytes(4, "little")
    assert hub.feed(_frame(0xA1, bytes([0, 1]) + far))[9] == 4                  # pose far outside the range
    assert hub.core.motion.poses == {}
    assert hub.feed(_frame(0xA1, bytes([0, 1, 0, 0, 0, 0])))[9] == 4    # no motors yet
    assert hub.feed(_frame(0xEE))[9] == 4                               # unknown command


def test_status_reports_the_motion_player(sim):
    hub, device = sim
    link = m55hub.HubLink(device)
    try:
        hub.core.mask = hub.core.motion.mask = 0x1F
        assert link.command(m55hub.CMD_PLAY, bytes([1, 0x90, 0x01])) == 1
        link.ser.write(_table_frames())
        import time
        time.sleep(0.2)
        link.pump()
        link.clear(CH_SELF)
        st = link.hub_status()
        assert st["motion"]["motors"] == 15 and st["motion"]["poses"] == [0, 1, 2]
        assert link.command(m55hub.CMD_BUTTON, bytes([0])) == 0
        deadline = time.time() + 5
        while time.time() < deadline and link.hub_status()["motion"]["pose"] != 1:
            time.sleep(0.05)
        st = link.hub_status()
        assert st["motion"]["pose"] == 1 and st["motion"]["state"] == "idle"
        assert _positions(hub) == POSES[1]
    finally:
        link.close()


def _closed_loop_transcript(step, mask, deaf=lambda round_no, ch: False):
    """Drive one hub implementation together with pretend boards.

    ``step(lines) -> output lines`` runs the implementation; what it sends to
    a board is answered by a pretend board and fed back on the next round.
    ``deaf(round_no, board)`` true = that board does not answer in that round."""
    from dxl_sim import Board
    boards = [Board(ids) for ids in SIX_BOARDS]
    boards[3].servos[15].table[132:136] = (-131073).to_bytes(4, "little", signed=True)  # FF FF FD FF
    boards[0].servos[8].table[132:136] = (2048 - 4096).to_bytes(4, "little", signed=True)   # one turn low
    boards[4].servos[12].table[132:136] = (2048 + 4096).to_bytes(4, "little")               # one turn high
    transcript, pending = [], []
    script = [["P " + _table_frames().hex()],
              ["P " + _frame(0xA5, bytes([0])).hex()]] + [["T 7"]] * 220 \
        + [["P " + _frame(0xA5, bytes([1])).hex()]] + [["T 7"]] * 40 \
        + [["P " + (bytes([1]) + make_packet(6, 1)).hex()], ["P " + _frame(0xA3).hex()]] \
        + [["T 7"]] * 10 + [["P " + _frame(0xA4).hex()], ["P " + _frame(0x01).hex()]]
    for round_no, lines in enumerate(script):
        out = step(pending + lines + ["R"])
        transcript.append(out)
        pending = []
        for line in out:
            if line.startswith("b "):
                ch = int(line[2])
                if deaf(round_no, ch):
                    continue
                reply = boards[ch].feed(bytes.fromhex(line[4:]))
                if reply and (mask >> ch) & 1:
                    pending.append(f"B {ch} " + reply.hex())
    return transcript


@pytest.mark.parametrize("deaf_board", [None, 2])
def test_motion_c_and_python_model_agree_through_whole_moves(c_hub2, deaf_board):
    """deaf_board: that board misses the first question of the first move (it is
    asked again and the move runs) and every question of the second move (the
    move is refused, the error names the board)."""
    exe, mask, phase = c_hub2

    def deaf(round_no, ch):
        return ch == deaf_board and (round_no < 10 or round_no >= 222)
    proc = subprocess.Popen([exe, "--script"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            text=True, bufsize=1)

    def c_step(lines):
        proc.stdin.write("\n".join(lines) + "\n")
        proc.stdin.flush()
        out = []
        while True:
            line = proc.stdout.readline().rstrip("\n")
            out.append(line)
            if line == ".":
                return out

    core = HubCore(mask, phase)

    def py_step(lines):
        for line in lines:
            if line[0] == "P":
                core.pc_in += bytes.fromhex(line[2:])
            elif line[0] == "B":
                core.bus_in[int(line[2])] += bytes.fromhex(line[4:])
            elif line[0] == "T":
                core.now_ms += int(line[2:])
        out = _run_python(core)
        errors.add(core.motion.error)
        return out

    errors = set()
    try:
        c_out = _closed_loop_transcript(c_step, mask, deaf)
    finally:
        proc.stdin.close()
        proc.wait(5)
    py_out = _closed_loop_transcript(py_step, mask, deaf)
    assert c_out == py_out
    assert sum(1 for out in py_out for line in out if line.startswith("b ")) > 200
    if deaf_board is not None:
        asked = [line[4:] for out in py_out for line in out if line.startswith(f"b {deaf_board} ")]
        mode_read = [a for a in asked if a[14:16] == "82" and a[16:20] == "0b00"]
        assert len(mode_read) == 2 + 3          # first move: asked twice; second move: three times, then refused
        assert errors == {core.motion.OK, core.motion.ERR_MODE_READ + deaf_board}
        return
    assert core.motion.current_pose == core.motion.POSE_NONE     # after stop + torque off


# ------------------------------------------------------------------------------
# 3b. Phase 3: the pose table kept in flash (store.c / sim_hub.Store)
# ------------------------------------------------------------------------------

def _hub3(flash=None, mask=0x1F):
    clock = Clock()
    return SimHub(clock=clock, phase=3, flash=flash, mask=mask), clock


def _saved_hub():
    hub, clock = _hub3()
    assert hub.feed(_table_frames()).count(b"\x55\x00") == 4
    assert hub.feed(_frame(0xA6))[9] == 0
    return hub, clock


def _packets_to_boards(hub):
    return sum(board.packets for board in hub.boards)


def test_saved_table_is_there_after_power_off_and_the_button_works_with_no_pc():
    hub, clock = _saved_hub()
    store = hub.core.motion.store
    assert store.state == store.SAVED
    hub.power_cycle()
    motion, store = hub.core.motion, hub.core.motion.store
    assert store.state == store.SAVED | store.LOADED
    assert len(motion.motors) == 15 and sorted(motion.poses) == [0, 1, 2]
    assert motion.modes == [3] * 15 and motion.limits == list(LIMITS)
    assert hub.feed(_frame(0xA5, bytes([0])))[9] == 0          # as if BTN0 was pressed
    _run(hub, clock, 1200)
    assert motion.error == motion.OK and motion.current_pose == 1
    assert _positions(hub) == POSES[1]


def test_power_on_with_a_saved_table_sends_nothing_to_the_boards():
    """Reading the table back must not move anything, however long nobody presses a button."""
    hub, clock = _saved_hub()
    before = _packets_to_boards(hub)
    for _ in range(3):
        hub.power_cycle()
        _run(hub, clock, 5000)
        assert hub.core.motion.store.state & hub.core.motion.store.LOADED
        assert hub.core.motion.state == hub.core.motion.IDLE
    assert _packets_to_boards(hub) == before == 0
    assert all(s.table[64] == 0 for board in hub.boards for s in board.servos.values())


def test_power_on_with_nothing_saved_has_no_table():
    hub, clock = _hub3()
    assert hub.core.motion.store.state == 0 and hub.core.motion.motors == []
    assert hub.feed(_frame(0xA5, bytes([0])))[9] == 1          # no table
    assert hub.feed(_frame(0xA6))[9] == 1                      # nothing to save either
    _run(hub, clock, 200)
    assert _packets_to_boards(hub) == 0


def test_any_damaged_byte_in_the_flash_means_no_table_at_power_on():
    """Flip one bit of every byte of the saved block in turn: never accepted."""
    hub, _ = _saved_hub()
    good = bytes(hub.core.flash.data)
    used = len(good.rstrip(b"\xff"))
    assert used > 300
    for at in range(used):
        flash = Flash()
        flash.data[:] = good
        flash.data[at] ^= 1 << (at % 8)
        core = HubCore(0x1F, 3, flash)
        assert core.motion.store.state == 0 and core.motion.motors == [] and core.motion.poses == {}, at
    flash = Flash()
    flash.data[:] = good
    assert HubCore(0x1F, 3, flash).motion.store.state == 3     # the undamaged one is accepted


def test_a_table_whose_crc_is_right_but_whose_content_is_wrong_is_still_refused():
    """The block is checked twice: CRC first, then every row like a download from the PC."""
    import zlib
    hub, _ = _saved_hub()
    block = bytes(hub.core.flash.data)
    length = block[6] | (block[7] << 8)

    def with_table(table):
        out = b"M55T" + bytes([1, 0]) + len(table).to_bytes(2, "little") + table
        out += zlib.crc32(out).to_bytes(4, "little")
        flash = Flash()
        flash.data[:len(out)] = out
        return HubCore(0x1F, 3, flash).motion

    table = bytearray(block[8:8 + length])
    assert with_table(bytes(table)).motors                     # the real one
    no_force = bytearray(table); no_force[4 + 2:4 + 4] = b"\x00\x00"
    assert with_table(bytes(no_force)).motors == []            # a motor without force limit
    board_off = bytearray(table); board_off[4] = 5
    assert with_table(bytes(board_off)).motors == []           # a motor on the board that is off
    ends = bytearray(table); ends[4 + 5:4 + 13] = ends[4 + 9:4 + 13] + ends[4 + 5:4 + 9]
    assert with_table(bytes(ends)).motors == []                # low end above high end
    cut = bytes(table[:-3])
    assert with_table(cut).motors == []                        # last pose cut short
    assert with_table(bytes(table) + b"\xa2\x00\x00").motors == []   # a command that is not table data
    assert with_table(bytes([0xA1]) + table[1:]).motors == []  # poses before motors


def test_a_table_saved_for_six_boards_is_refused_by_firmware_built_for_five():
    hub, _ = _hub3(mask=0x3F)
    motors = MOTORS + [(5, 1, 300)]
    frame = _frame(0xA0, bytes([len(motors)]) + b"".join(
        bytes([b, m]) + c.to_bytes(2, "little") + bytes([3])
        + (1400).to_bytes(4, "little") + (3100).to_bytes(4, "little") for b, m, c in motors))
    frame += _frame(0xA1, bytes([0, len(motors)]) + b"".join((2048).to_bytes(4, "little") for _ in motors))
    assert hub.feed(frame).count(b"\x55\x00") == 2 and hub.feed(_frame(0xA6))[9] == 0
    assert HubCore(0x3F, 3, hub.core.flash).motion.store.state == 3
    assert HubCore(0x1F, 3, hub.core.flash).motion.motors == []


@pytest.mark.parametrize("fault", [1, 2])
def test_a_flash_that_does_not_take_the_table_is_reported_and_leaves_nothing_behind(fault):
    hub, clock = _hub3()
    hub.feed(_table_frames())
    hub.core.flash.fault = fault                # 1: writing fails, 2: one bit comes out wrong
    assert hub.feed(_frame(0xA6))[9] == 8
    assert hub.core.motion.store.state == 0
    hub.core.flash.fault = 0
    assert bytes(hub.core.flash.data) == b"\xff" * Flash.SIZE
    assert len(hub.core.motion.motors) == 15    # the table in use is untouched
    hub.power_cycle()
    assert hub.core.motion.motors == []
    assert hub.feed(_frame(0xA5, bytes([0])))[9] == 1


def test_a_flash_that_cannot_be_read_means_no_table():
    hub, _ = _saved_hub()
    hub.core.flash.fault = 3
    hub.power_cycle()
    assert hub.core.motion.store.state == 0 and hub.core.motion.motors == []


def test_forget_erases_the_saved_table_but_keeps_the_one_in_use_until_power_off():
    hub, clock = _saved_hub()
    assert hub.feed(_frame(0xA7))[9] == 0
    assert hub.core.motion.store.state == 0 and len(hub.core.motion.motors) == 15
    assert bytes(hub.core.flash.data) == b"\xff" * Flash.SIZE
    hub.power_cycle()
    assert hub.core.motion.motors == []


def test_save_and_forget_are_refused_while_a_move_is_running():
    hub, clock = _saved_hub()
    hub.feed(_frame(0xA5, bytes([0])))
    _run(hub, clock, 100)
    assert hub.feed(_frame(0xA6))[9] == 5 and hub.feed(_frame(0xA7))[9] == 5
    assert hub.feed(_frame(0xA6, b"\x00"))[9] == 4             # takes no parameters
    _run(hub, clock, 1200)
    assert hub.feed(_frame(0xA6))[9] == 0


def test_a_newer_download_replaces_the_saved_table_only_when_saved_again():
    hub, clock = _saved_hub()
    other = {0: [2100] * 15, 1: [2900] * 15}
    frames = _table_frames().split(bytes([CH_SELF]) + b"\xff\xff\xfd")[1]
    frames = bytes([CH_SELF]) + b"\xff\xff\xfd" + frames         # SET_MOTORS again
    for pose, positions in other.items():
        frames += _frame(0xA1, bytes([pose, 15]) + b"".join(p.to_bytes(4, "little") for p in positions))
    assert hub.feed(frames).count(b"\x55\x00") == 3
    hub.power_cycle()
    assert hub.core.motion.poses[1] == POSES[1]                 # still the saved one
    assert hub.feed(frames).count(b"\x55\x00") == 3 and hub.feed(_frame(0xA6))[9] == 0
    hub.power_cycle()
    assert hub.core.motion.poses == other


def test_after_power_off_a_servo_that_woke_up_one_turn_off_still_goes_to_the_same_place():
    """Phase 3 and the whole-turn correction together: the no-PC case."""
    hub, clock = _saved_hub()
    hub.power_cycle()
    _set_position(hub, 8, 2048 - 4096)
    _set_position(hub, 12, 2048 + 4096)
    assert hub.feed(_frame(0xA5, bytes([0])))[9] == 0
    _run(hub, clock, 1200)
    motion = hub.core.motion
    assert motion.error == motion.OK and motion.current_pose == 1
    want = list(POSES[1])
    want[[m for _, m, _ in MOTORS].index(8)] -= 4096
    want[[m for _, m, _ in MOTORS].index(12)] += 4096
    assert _signed_positions(hub) == want
    for b, m, _ in MOTORS:
        assert int.from_bytes(hub.boards[b].servos[m].table[102:104], "little") == 300


def test_store_c_and_python_model_agree_including_the_flash_page(c_hub3):
    """Same script into store.c + motion.c + hub.c and into the Python model:
    same bytes out, same flash page, across power cycles, damage and faults."""
    exe, mask = c_hub3
    core = [HubCore(mask, 3)]
    script, expected = [], []

    def both(line):
        script.append(line)
        c = core[0]
        if line[0] == "P":
            c.pc_in += bytes.fromhex(line[2:])
        elif line[0] == "T":
            c.now_ms += int(line[2:])
        elif line[0] == "R":
            expected.extend(_run_python(c))
        elif line[0] == "Z":
            core[0] = HubCore(mask, 3, c.flash)
        elif line[0] == "F":
            c.flash.fault = int(line[2:])
        elif line[0] == "X":
            at, xor = map(int, line[2:].split())
            c.flash.data[at] ^= xor
        elif line[0] == "D":
            expected.append("f " + bytes(c.flash.data).hex())

    def ask(inst, params=b""):
        both("P " + _frame(inst, params).hex())
        both("R")

    ask(0xA6)                                   # nothing to save
    both("P " + _table_frames().hex()); both("R")
    ask(0xA6); both("D"); ask(0x01)             # saved
    both("Z"); ask(0x01); both("D")             # power cycle: loaded
    ask(0xA5, bytes([0]))                       # a button press starts the two reads
    for _ in range(5):
        both("T 30"); both("R")
    ask(0xA6); ask(0xA7)                        # busy
    both("T 60"); both("R")                     # the reads time out (no boards here)
    ask(0x01)
    both("X 40 16"); both("Z"); ask(0x01); ask(0xA5, bytes([1]))    # damaged: no table
    both("P " + _table_frames().hex()); both("R")
    both("F 1"); ask(0xA6); both("D"); both("Z"); ask(0x01)         # writing fails
    both("F 0"); both("P " + _table_frames().hex()); both("R")
    both("F 2"); ask(0xA6); both("D")                               # a bit written wrong
    both("F 0"); ask(0xA6); both("D"); ask(0xA7); both("D"); ask(0x01)
    ask(0xA6); both("F 3"); both("Z"); ask(0x01)                    # cannot be read
    both("F 0"); both("Z"); ask(0x01); both("D")

    out = subprocess.run([exe, "--script"], input="\n".join(script) + "\n",
                         capture_output=True, text=True, check=True)
    assert out.stdout.split("\n")[:-1] == expected
    assert sum(1 for line in expected if line.startswith("f ")) == 7
    assert len({line for line in expected if line.startswith("f ")}) >= 2


# ------------------------------------------------------------------------------
# 4. The two phases side by side, and the command-line tool of phase 2
# ------------------------------------------------------------------------------

def test_phase1_simulator_has_no_motion_player():
    hub = SimHub(phase=1)
    reply = hub.feed(_frame(0x01))
    assert reply[10] == 2                                   # HUB_VERSION of phase 1
    assert len(reply) == 1 + 7 + 2 + 6 + 60 + 1 + 2
    assert hub.feed(_frame(0xA5, bytes([0]))) == b""        # motion commands: no answer
    ping = bytes([0]) + make_packet(7, 1)
    assert hub.feed(ping)[:1] == b"\x00"                    # passing packets on still works


def test_phase2_status_is_phase1_status_plus_seven_bytes():
    one, two = SimHub(phase=1).feed(_frame(0x01)), SimHub(phase=2).feed(_frame(0x01))
    assert two[10] == 3 and len(two) == len(one) + 7
    assert two[11:-9] == one[11:-2]                         # same counters, same order


def _poses_cli(*args):
    tool = os.path.join(ROOT, "2_phase2_buttons", "pc", "m55_poses.py")
    return subprocess.run([sys.executable, tool, *args], capture_output=True, text=True, timeout=60)


def test_poses_tool_demo_table_is_refused_on_a_real_port():
    out = _poses_cli("download", "--demo", "--port", "COM7")
    assert out.returncode == 1 and "simulator only" in out.stdout
    out = _poses_cli("download", "--demo")
    assert out.returncode == 1 and "simulator only" in out.stdout


def test_poses_tool_from_the_command_line(sim):
    hub, device = sim
    hub.core.mask = hub.core.motion.mask = 0x1F
    out = _poses_cli("play", "grasp", "--port", device)
    assert out.returncode == 1 and "no table" in out.stdout
    out = _poses_cli("download", "--demo", "--port", device)
    assert out.returncode == 0 and "Downloaded 15 motors x 4 poses" in out.stdout
    out = _poses_cli("button", "0", "--port", device)
    assert out.returncode == 0 and "hand is at: grasp" in out.stdout
    assert {int.from_bytes(s.table[132:136], "little")
            for board in hub.boards[:5] for s in board.servos.values()} == {3000}
    out = _poses_cli("button", "0", "--port", device)
    assert out.returncode == 0 and "hand is at: open" in out.stdout
    out = _poses_cli("play", "pinch", "--ms", "200", "--port", device)
    assert out.returncode == 0 and "hand is at: pinch" in out.stdout
    out = _poses_cli("torque-off", "--port", device)
    assert out.returncode == 0
    assert all(s.table[64] == 0 for board in hub.boards[:5] for s in board.servos.values())
    out = _poses_cli("status", "--port", device.replace("socket://", "socket://x"))
    assert out.returncode == 1 and "STOP" in out.stdout


def test_check_says_whether_a_move_would_start_and_which_motor_is_in_the_way(sim):
    """`m55_poses.py check` reads every servo through the hub (writes nothing)
    and applies the rules of the firmware, so the reason of a refusal has a name."""
    hub, device = sim
    hub.core.mask = hub.core.motion.mask = 0x1F
    assert _poses_cli("download", "--demo", "--port", device).returncode == 0
    before = [bytes(s.table[64:120]) for b in hub.boards for s in b.servos.values()]

    out = _poses_cli("check", "--demo", "--port", device)
    assert out.returncode == 0 and "[ OK ] READY" in out.stdout, out.stdout
    assert "Lines to the boards: no damaged packets" in out.stdout
    assert "Torque is off in every motor that answered" in out.stdout
    assert [bytes(s.table[64:120]) for b in hub.boards for s in b.servos.values()] == before   # read only
    assert "nearest to the pose: open" in out.stdout            # the pretend servos start at 2048

    servo = hub.boards[0].servos[8]
    servo.table[132:136] = (2048 - 4096).to_bytes(4, "little", signed=True)     # woke up one turn low
    out = _poses_cli("check", "--demo", "--port", device)
    assert out.returncode == 0 and "reads one turn low: corrected" in out.stdout, out.stdout
    assert _poses_cli("play", "grasp", "--ms", "100", "--port", device).returncode == 0   # and it does move
    assert _poses_cli("play", "open", "--ms", "100", "--port", device).returncode == 0
    out = _poses_cli("check", "--demo", "--port", device)       # after a move the servos hold
    assert "Torque is ON in motors [7, 8, 9, 6, 17, 2, 5, 4, 3, 14, 15, 16, 13, 12, 11]" in out.stdout, out.stdout
    assert _poses_cli("torque-off", "--port", device).returncode == 0

    servo.table[132:136] = (2048 + 2 * 4096).to_bytes(4, "little")              # two turns: nobody corrects that
    out = _poses_cli("check", "--demo", "--port", device)
    assert out.returncode == 1 and "NOT READY" in out.stdout, out.stdout
    assert "motor 8 (board 0, index_mcp) reads 10240: that is 2 whole turns away" in out.stdout
    out = _poses_cli("play", "grasp", "--port", device)         # the firmware agrees
    assert out.returncode == 1 and "outside its calibrated range" in out.stdout
    assert "m55_poses.py check" in out.stdout
    servo.table[132:136] = (2048).to_bytes(4, "little")

    hub.boards[4].servos[12].table[11] = 5                      # another control mode than the table
    out = _poses_cli("check", "--demo", "--port", device)
    assert out.returncode == 1 and "motor 12 (board 4, thumb_mcp) is in control mode 5" in out.stdout
    hub.boards[4].servos[12].table[11] = 3

    hub.boards[4].servos[12].table[70] = 0x20                   # overload: the servo will not move
    out = _poses_cli("check", "--demo", "--port", device)
    assert out.returncode == 1 and "[WARN] motor 12 (board 4, thumb_mcp) reports a hardware error (0x20" in out.stdout
    assert "READY: a move would start now. But see the warnings" in out.stdout
    hub.boards[4].servos[12].table[70] = 0

    hub.boards[2].dead = True
    out = _poses_cli("check", "--demo", "--port", device)
    assert out.returncode == 1 and out.stdout.count("does not answer") == 3, out.stdout
    assert "(board 2, ring_abd) does not answer" in out.stdout
    assert "board 2 ring    damaged packets 0, stray bytes 0, lost bytes 0, unanswered questions in this check 9" in out.stdout
    hub.boards[2].dead = False

    out = _poses_cli("check", "--demo", "--port", "COM7")
    assert out.returncode == 1 and "simulator only" in out.stdout
    out = _poses_cli("check", "--demo", "--port", device, "--mirror", "all")    # what a mirrored table would be
    assert "MIRRORED" in out.stdout and "nearest to the pose: grasp" in out.stdout, out.stdout
    out = _poses_cli("download", "--demo", "--port", device, "--mirror")        # bending joints only
    assert out.returncode == 0 and "13 thumb_abd" in out.stdout
    assert _poses_cli("play", "open", "--ms", "100", "--port", device).returncode == 0
    ends = {m: int.from_bytes(s.table[132:136], "little") for b in hub.boards[:5] for m, s in b.servos.items()}
    assert {m for m, p in ends.items() if p == 2048} == {7, 6, 5, 14, 13}       # abd: as orca_core says
    assert {p for m, p in ends.items() if m not in (7, 6, 5, 14, 13)} == {1900 + 3200 - 2048}
    assert _poses_cli("torque-off", "--port", device).returncode == 0
    assert all(s.table[64] == 0 for b in hub.boards[:5] for s in b.servos.values())


@pytest.fixture
def sim3():
    """A simulator with the phase 3 firmware (5 boards); yields (SimHub, device string)."""
    import socket
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    hub = SimHub(phase=3, mask=0x1F)
    ready, stop = threading.Event(), threading.Event()
    thread = threading.Thread(target=serve, args=("127.0.0.1", port, hub),
                              kwargs=dict(ready=ready.set, stop=stop.is_set), daemon=True)
    thread.start()
    assert ready.wait(5)
    yield hub, f"socket://127.0.0.1:{port}"
    stop.set()
    thread.join(5)


def test_poses_tool_keeps_the_table_over_power_off_with_the_phase3_firmware(sim3):
    hub, device = sim3
    out = _poses_cli("download", "--demo", "--port", device)
    assert out.returncode == 0 and "Saved in the M55M1" in out.stdout, out.stdout
    assert "kept in the M55M1 over power-off: yes" in out.stdout
    hub.power_cycle()
    out = _poses_cli("status", "--port", device)
    assert "motors in table: 15" in out.stdout
    assert "kept in the M55M1 over power-off: yes; the table was read from flash at this power-on" in out.stdout
    out = _poses_cli("button", "0", "--port", device)           # no download since power-on
    assert out.returncode == 0 and "hand is at: grasp" in out.stdout
    assert {int.from_bytes(s.table[132:136], "little")
            for board in hub.boards[:5] for s in board.servos.values()} == {3000}
    out = _poses_cli("forget", "--port", device)
    assert out.returncode == 0 and "kept in the M55M1 over power-off: no" in out.stdout
    hub.power_cycle()
    out = _poses_cli("button", "0", "--port", device)
    assert out.returncode == 1 and "no table" in out.stdout
    out = _poses_cli("download", "--demo", "--no-save", "--port", device)
    assert out.returncode == 0 and "kept in the M55M1 over power-off: no" in out.stdout
    out = _poses_cli("save", "--port", device)
    assert out.returncode == 0 and "kept in the M55M1 over power-off: yes" in out.stdout
    hub.core.flash.fault = 1
    out = _poses_cli("save", "--port", device)
    assert out.returncode == 1 and "could not be written" in out.stdout


def test_poses_tool_says_so_when_the_firmware_cannot_save(sim):
    hub, device = sim
    hub.core.mask = hub.core.motion.mask = 0x1F
    out = _poses_cli("download", "--demo", "--port", device)
    assert out.returncode == 0 and "only until power-off" in out.stdout
    assert "kept in the M55M1" not in out.stdout
    out = _poses_cli("save", "--port", device)
    assert out.returncode == 1 and "only until power-off" in out.stdout
    out = _poses_cli("forget", "--port", device)
    assert out.returncode == 1 and "nothing to forget" in out.stdout


def test_real_board_test_tool_passes_on_both_phases():
    import socket
    tool = os.path.join(ROOT, "1_phase1_pc_control", "pc", "hub_test.py")
    for phase in (1, 2, 3):
        probe = socket.socket()
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
        probe.close()
        hub = SimHub(phase=phase)
        ready, stop = threading.Event(), threading.Event()
        thread = threading.Thread(target=serve, args=("127.0.0.1", port, hub),
                                  kwargs=dict(ready=ready.set, stop=stop.is_set), daemon=True)
        thread.start()
        assert ready.wait(5)
        try:
            out = subprocess.run([sys.executable, tool, "--port", f"socket://127.0.0.1:{port}",
                                  "all", "--rounds", "50"], capture_output=True, text=True, timeout=120)
        finally:
            stop.set()
            thread.join(5)
        assert out.returncode == 0 and "RESULT: PASS" in out.stdout, out.stdout


def test_virtual_menu_runs_all_phases_and_cleans_up(tmp_path):
    """Start-Virtual.bat only sets Python up and starts this menu."""
    import socket
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    menu = os.path.join(ROOT, "0_virtual", "virtual_menu.py")
    out = subprocess.run([sys.executable, menu, "--tcp", str(port)],
                         input="2\n6\n5\n6\n7\nA\n2\nC\n8\nN\n4\nx\n"
                               "D\n5\nP\n8\n6\nF\nP\n6\nQ\n",        # phase 3
                         env=dict(os.environ, M55SIM_FLASH=str(tmp_path / "flash.bin")),
                         capture_output=True, text=True, timeout=180)
    assert out.returncode == 0, out.stdout + out.stderr
    text = out.stdout
    assert "[ OK ] scan: 15 servos found" in text
    assert "STOP: no table" in text                       # BTN0 before the download
    assert "Downloaded 15 motors x 4 poses." in text
    assert "hand is at: grasp" in text and "hand is at: pinch" in text
    assert "board 3 (UART4): nothing answers" in text     # A
    assert "firmware has no motion player" in text        # C
    assert "[ OK ] loopback, 5 boards at the same time" in text
    assert "Type one of" in text
    phase3 = text[text.index("phase 3 firmware (pose table kept over power-off)"):]
    assert "Saved in the M55M1: the buttons work after power-on with no PC." in phase3     # D, 5
    after_power = phase3[phase3.index("[ OK ] power off and on"):]
    assert "the table was read from flash at this power-on" in after_power               # P, 8
    assert "Downloaded" not in after_power and "hand is at: grasp" in after_power        # 6 with no 5
    assert "Erased the table kept in the M55M1" in after_power                            # F
    assert after_power.rstrip().count("STOP: no table") == 1                              # P, 6
    with pytest.raises(OSError):                          # the simulator is gone again
        socket.create_connection(("127.0.0.1", port), timeout=0.5)


def test_start_virtual_bat_is_plain_ascii_with_crlf():
    data = open(os.path.join(ROOT, "0_virtual", "Start-Virtual.bat"), "rb").read()
    data.decode("ascii")
    assert b"\n" not in data.replace(b"\r\n", b"") and b"virtual_menu.py" in data


@pytest.mark.parametrize("phase", [1, 2])
def test_pc_link_speed_is_the_same_in_firmware_and_pc_tools(phase):
    import re
    text = open(os.path.join(FIRMWARE[phase], "main.c"), encoding="utf-8").read()
    pc = int(re.search(r"#define PC_BAUD\s+(\d+)u", text).group(1))
    bus = int(re.search(r"#define BUS_BAUD\s+(\d+)u", text).group(1))
    assert pc == m55hub.DEFAULT_BAUD == 115200      # debugger virtual COM port
    assert bus == 1000000                           # servo side


def test_single_file_firmware_is_up_to_date():
    """firmware/replace_TxRx_main/main.c = the separate files joined (tools/gen_m55_single_main.py)."""
    repo = os.path.normpath(os.path.join(ROOT, ".."))
    out = subprocess.run([sys.executable, os.path.join(repo, "tools", "gen_m55_single_main.py"),
                          repo, "--check"], capture_output=True, text=True)
    assert out.returncode == 0, out.stdout
    for phase, folder in ((1, "1_phase1_pc_control"), (2, "2_phase2_buttons")):
        text = open(os.path.join(ROOT, folder, "firmware", "replace_TxRx_main", "main.c"),
                    encoding="ascii").read()
        # phase 2 also takes pose_table.h when that file lies beside it
        assert text.count("#include") == 3 + (phase == 2) and '#include "NuMicro.h"' in text
        assert ('__has_include("pose_table.h")' in text) == (phase == 2)
        assert f"#define HUB_VERSION        {phase + 1}u" in text
        assert text.count("int main(void)") == 1
        assert ("motion_poll" in text) == (phase == 2)


# ------------------------------------------------------------------------------
# 5. "auto": finding the port of the M55M1
# ------------------------------------------------------------------------------

class _FakePort:
    def __init__(self, device, vid):
        self.device, self.vid = device, vid


def _free_tcp_port():
    import socket
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    return port


def test_auto_finds_the_hub_among_other_ports(sim, monkeypatch):
    from serial.tools import list_ports
    hub, device = sim
    silent = f"socket://127.0.0.1:{_free_tcp_port()}"            # nobody there
    ports = [_FakePort("BLUETOOTH", None),                       # not USB: must not be opened
             _FakePort(silent, 0x0403), _FakePort(device, 0x0416)]
    monkeypatch.setattr(list_ports, "comports", lambda: ports)
    monkeypatch.setattr(m55hub, "_found", None)
    monkeypatch.delenv("M55HUB_PORT", raising=False)
    assert [p.device for p in m55hub._usb_serial_ports()] == [device, silent]   # Nuvoton first
    assert m55hub.find_hub() == device
    assert m55hub.parse_port("m55:2@auto") == (2, "auto")
    link = m55hub.HubLink("auto")
    try:
        assert link.device == device and link.hub_status()["version"] == 3
        got = link.transact(0, make_packet(7, 1))
        assert got and got[0][4] == 7
    finally:
        link.close()
    channel = m55hub.HubChannel("m55:1@auto", 1000000)           # what DynamixelSDK opens
    try:
        channel.write(make_packet(6, 1))
        import time
        time.sleep(0.2)
        assert channel.read(100)[4:5] == b"\x06"
    finally:
        channel.close()


def test_auto_says_what_it_asked_when_nothing_answers(monkeypatch):
    from serial.tools import list_ports
    silent = f"socket://127.0.0.1:{_free_tcp_port()}"
    monkeypatch.setattr(list_ports, "comports", lambda: [_FakePort(silent, 0x0403)])
    monkeypatch.setattr(m55hub, "_found", None)
    monkeypatch.delenv("M55HUB_PORT", raising=False)
    with pytest.raises(Exception) as error:
        m55hub.HubLink("auto")
    assert "no M55M1 hub found" in str(error.value) and silent in str(error.value)
    monkeypatch.setenv("M55HUB_PORT", "COM99")                   # the environment variable wins
    assert m55hub.find_hub() == "COM99"


def test_buses_file_ships_with_auto_ports():
    text = open(os.path.join(ROOT, "1_phase1_pc_control", "pc", "buses_m55.yaml"),
                encoding="utf-8").read()
    live = [line for line in text.split("\n") if "port:" in line and not line.lstrip().startswith("#")]
    assert len(live) == 5 and all(f'"m55:{n}@auto"' in line for n, line in enumerate(live))


def test_tools_find_the_hub_without_a_port_argument(sim, monkeypatch):
    hub, device = sim
    hub.core.mask = hub.core.motion.mask = 0x1F
    env = dict(os.environ, M55HUB_PORT=device)
    tool = os.path.join(ROOT, "1_phase1_pc_control", "pc", "hub_test.py")
    out = subprocess.run([sys.executable, tool, "scan"], capture_output=True, text=True,
                         timeout=60, env=env)
    assert out.returncode == 0 and f"M55M1 found on {device}" in out.stdout
    assert "[ OK ] scan: 15 servos found" in out.stdout
    poses = os.path.join(ROOT, "2_phase2_buttons", "pc", "m55_poses.py")
    out = subprocess.run([sys.executable, poses, "status"], capture_output=True, text=True,
                         timeout=60, env=env)
    assert out.returncode == 0 and "motion: idle" in out.stdout


def test_setup_orca_switches_and_undoes_with_backups(tmp_path):
    """setup_orca.py against a pretend orca_core that has the November files."""
    package = tmp_path / "site" / "orca_core"
    (package / "hardware").mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "hardware" / "multibus_client.py").write_text("# november version\n", encoding="utf-8")
    hand = tmp_path / "hand"
    hand.mkdir()
    (hand / "config.yaml").write_text("port: multibus\n", encoding="utf-8")
    (hand / "buses.yaml").write_text('buses:\n  index: {ids: [7, 8, 9], port: "COM5"}\n', encoding="utf-8")
    tool = os.path.join(ROOT, "1_phase1_pc_control", "pc", "setup_orca.py")
    env = dict(os.environ, PYTHONPATH=str(tmp_path / "site"))

    def run(*args):
        return subprocess.run([sys.executable, tool, str(hand / "config.yaml"), *args],
                              capture_output=True, text=True, env=env, timeout=60)

    for _ in range(2):                                      # the second run changes nothing
        out = run()
        assert out.returncode == 0 and "[ OK ] done." in out.stdout, out.stdout + out.stderr
        assert (package / "hardware" / "multibus_client.py.bak").read_text() == "# november version\n"
        assert "m55hub begin" in (package / "hardware" / "multibus_client.py").read_text(encoding="utf-8")
        assert (package / "hardware" / "m55hub.py").read_bytes() == \
            open(os.path.join(ROOT, "1_phase1_pc_control", "pc", "m55hub.py"), "rb").read()
        assert '"COM5"' in (hand / "buses_6com.yaml").read_text(encoding="utf-8")
        assert "m55:0@auto" in (hand / "buses.yaml").read_text(encoding="utf-8")
    out = run("--undo")
    assert out.returncode == 0 and '"COM5"' in (hand / "buses.yaml").read_text(encoding="utf-8")
    out = subprocess.run([sys.executable, tool, str(hand / "nope.yaml")], capture_output=True,
                         text=True, env=env)
    assert out.returncode == 1 and "STOP" in out.stdout


# ------------------------------------------------------------------------------
# 6. The pose table built into the firmware (pose_table.h), no download
# ------------------------------------------------------------------------------

sys.path.insert(0, os.path.join(ROOT, "2_phase2_buttons", "pc"))
import m55_poses                                # noqa: E402

BUILTIN = {"motors": [list(m) for m in MOTORS], "modes": [3] * 15,
           "limits": [list(pair) for pair in LIMITS],
           "poses": {"open": POSES[0], "grasp": POSES[1], "pinch": POSES[2]}}


def _builtin_hub(phase=2, table=BUILTIN, mask=0x1F, flash=None):
    clock = Clock()
    return SimHub(clock=clock, phase=phase, mask=mask, flash=flash,
                  builtin=m55_poses.table_block(table)), clock


@pytest.mark.parametrize("phase", [2, 3])
def test_firmware_ships_without_a_built_in_table(phase):
    text = open(os.path.join(FIRMWARE[phase], "pose_table.h"), encoding="ascii").read()
    assert "#define POSE_TABLE_LEN 0\n" in text and "POSE_TABLE[" not in text


def test_header_block_is_the_download_commands_one_after_the_other():
    """What make-header writes is byte for byte what the firmware would export
    after a download of the same table."""
    hub, _ = _hub3()
    assert hub.feed(_table_frames()).count(b"\x55\x00") == 4
    assert m55_poses.table_block(BUILTIN) == hub.core.motion.export_table()


@pytest.mark.parametrize("phase", [2, 3])
def test_built_in_table_is_there_at_power_on_and_the_button_works_with_no_pc(phase):
    hub, clock = _builtin_hub(phase)
    motion = hub.core.motion
    assert len(motion.motors) == 15 and sorted(motion.poses) == [0, 1, 2]
    assert motion.modes == [3] * 15 and motion.limits == list(LIMITS)
    assert hub.feed(_frame(0xA5, bytes([0])))[9] == 0          # as if BTN0 was pressed
    _run(hub, clock, 1200)
    assert motion.error == motion.OK and motion.current_pose == 1
    assert _positions(hub) == POSES[1]
    hub.power_cycle()                                           # still there, nothing downloaded
    assert len(hub.core.motion.motors) == 15
    assert hub.feed(_frame(0xA5, bytes([1])))[9] == 0
    _run(hub, clock, 1200)
    assert hub.core.motion.error == 0 and _positions(hub) == POSES[2]


@pytest.mark.parametrize("phase", [2, 3])
def test_power_on_with_a_built_in_table_sends_nothing_to_the_boards(phase):
    hub, clock = _builtin_hub(phase)
    for _ in range(3):
        _run(hub, clock, 5000)
        assert hub.core.motion.state == hub.core.motion.IDLE
        hub.power_cycle()
    assert _packets_to_boards(hub) == 0
    assert all(s.table[64] == 0 for board in hub.boards for s in board.servos.values())


def test_built_in_table_still_refuses_a_hand_that_does_not_fit_it():
    """The checks before a move are the same as after a download."""
    hub, clock = _builtin_hub()
    _set_position(hub, 7, 2048 + 3 * 4096)                      # three turns away: not this table
    before = _packets_to_boards(hub)
    assert hub.feed(_frame(0xA5, bytes([0])))[9] == 0
    _run(hub, clock, 1200)
    assert hub.core.motion.error == hub.core.motion.ERR_RANGE
    assert all(s.table[64] == 0 for board in hub.boards for s in board.servos.values())
    assert _packets_to_boards(hub) > before                     # it only read, it wrote nothing


@pytest.mark.parametrize("damage", ["wrist board is off", "low above high", "cut short", "pose far outside"])
def test_built_in_table_that_fails_the_checks_is_not_used(damage):
    table = {key: [list(row) if isinstance(row, (list, tuple)) else row for row in value]
             if key != "poses" else {name: list(p) for name, p in value.items()}
             for key, value in BUILTIN.items()}
    block = None
    if damage == "wrist board is off":
        table["motors"][0][0] = 5
    elif damage == "low above high":
        table["limits"][3] = [3100, 1400]
    elif damage == "pose far outside":
        table["poses"]["grasp"][2] = 90000
    else:
        block = m55_poses.table_block(table)[:-7]
    clock = Clock()
    hub = SimHub(clock=clock, phase=2, mask=0x1F,
                 builtin=block if block is not None else m55_poses.table_block(table))
    assert hub.core.motion.motors == [] and hub.core.motion.poses == {}
    assert hub.feed(_frame(0xA5, bytes([0])))[9] == 1           # no table
    _run(hub, clock, 300)
    assert _packets_to_boards(hub) == 0


def test_a_download_replaces_the_built_in_table_until_power_off():
    hub, clock = _builtin_hub()
    other = dict(BUILTIN, poses={"open": [p + 5 for p in POSES[0]]})
    frames = _frame(0xA0, m55_poses.table_block(other)[3:3 + 1 + 15 * 13])
    frames += _frame(0xA1, bytes([0, 15]) + b"".join(
        p.to_bytes(4, "little", signed=True) for p in other["poses"]["open"]))
    assert hub.feed(frames).count(b"\x55\x00") == 2
    assert sorted(hub.core.motion.poses) == [0]
    hub.power_cycle()
    assert sorted(hub.core.motion.poses) == [0, 1, 2]           # the built-in one again


def test_phase3_flash_table_wins_over_the_built_in_one_and_bad_flash_keeps_it():
    hub, clock = _builtin_hub(3)
    assert hub.core.motion.store.state == 0 and len(hub.core.motion.motors) == 15
    other = dict(BUILTIN, poses={"open": POSES[0]})
    hub2 = SimHub(clock=clock, phase=3, mask=0x1F, flash=hub.core.flash)
    assert hub2.feed(_frame(0xA0, m55_poses.table_block(other)[3:3 + 1 + 15 * 13])
                     + _frame(0xA1, m55_poses.table_block(other)[3 + 1 + 15 * 13 + 3:]))\
        .count(b"\x55\x00") == 2
    assert hub2.feed(_frame(0xA6))[9] == 0                      # saved in flash: only "open"
    hub.power_cycle()
    assert sorted(hub.core.motion.poses) == [0]                 # flash wins
    hub.core.flash.data[40] ^= 0x10                             # flash damaged
    hub.power_cycle()
    assert sorted(hub.core.motion.poses) == [0, 1, 2]           # back to the built-in table


def _build_with_header(tmp_path_factory, phase, mask, header):
    cc = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if cc is None:
        pytest.skip("no C compiler")
    folder = str(tmp_path_factory.mktemp("fw"))
    for name in os.listdir(FIRMWARE[phase]):
        if name.endswith((".c", ".h")):
            shutil.copy(os.path.join(FIRMWARE[phase], name), folder)
    with open(os.path.join(folder, "pose_table.h"), "w", encoding="ascii") as handle:
        handle.write(header)
    sources = [os.path.join(folder, n) for n in ["hub.c", "motion.c"] + (["store.c"] if phase == 3 else [])]
    exe = os.path.join(folder, "hub_host_test")
    subprocess.run([cc, "-std=c99", "-Wall", "-Wextra", "-Werror", f"-DHUB_BUS_MASK={mask}",
                    "-I", folder, *sources, HOST_TEST, "-o", exe], check=True)
    return exe


@pytest.mark.parametrize("phase,mask", [(2, 0x1F), (2, 0x3F), (3, 0x1F), (3, 0x3F)])
@pytest.mark.parametrize("good", [True, False], ids=["good-table", "refused-table"])
def test_c_firmware_with_a_built_in_table_agrees_with_the_python_model(tmp_path_factory, phase, mask, good):
    """hub.c + motion.c built with a pose_table.h made by the tool: same bytes
    out as the model, from power-on, with no download."""
    table = BUILTIN if good else dict(BUILTIN, limits=[[3100, 1400]] + [list(p) for p in LIMITS[1:]])
    exe = _build_with_header(tmp_path_factory, phase, mask, m55_poses.header_text(table))
    core = HubCore(mask, phase, builtin=m55_poses.table_block(table))
    assert (len(core.motion.motors) == 15) == good
    script, expected = [], []

    def both(line):
        script.append(line)
        if line[0] == "P":
            core.pc_in += bytes.fromhex(line[2:])
        elif line[0] == "T":
            core.now_ms += int(line[2:])
        elif line[0] == "R":
            expected.extend(_run_python(core))

    def ask(inst, params=b""):
        both("P " + _frame(inst, params).hex())
        both("R")

    both("T 50"); both("R")                     # power-on: silence
    ask(0x01)                                   # status: the table is (not) there
    ask(0xA5, bytes([0]))                       # button: the reads start (or "no table")
    for _ in range(6):
        both("T 30"); both("R")
    ask(0x01)
    ask(0xA2, bytes([2]) + (500).to_bytes(2, "little"))
    for _ in range(6):
        both("T 30"); both("R")
    ask(0x01)
    out = subprocess.run([exe, "--script"], input="\n".join(script) + "\n",
                         capture_output=True, text=True, check=True)
    assert out.stdout.split("\n")[:-1] == expected
    assert len(expected) > 5


def test_make_header_from_the_command_line(tmp_path):
    """Also: the tool works from any folder as long as m55hub.py is beside it."""
    import json
    for name, folder in [("m55_poses.py", "2_phase2_buttons"), ("m55hub.py", "1_phase1_pc_control")]:
        shutil.copy(os.path.join(ROOT, folder, "pc", name), tmp_path)
    tool = str(tmp_path / "m55_poses.py")

    def run(*args):
        return subprocess.run([sys.executable, tool, *args], capture_output=True, text=True, timeout=60)

    out = run("make-header")
    assert out.returncode == 1 and "no saved table yet" in out.stdout
    with open(tmp_path / "m55_poses_saved.json", "w", encoding="utf-8") as handle:
        json.dump(dict(BUILTIN, device="COM7"), handle)
    out = run("make-header")
    assert out.returncode == 0 and "15 motors x 3 poses" in out.stdout, out.stdout
    text = open(tmp_path / "pose_table.h", encoding="ascii").read()
    assert text == m55_poses.header_text(BUILTIN)
    assert f"#define POSE_TABLE_LEN {len(m55_poses.table_block(BUILTIN))}\n" in text
    # --mirror: for a hand that closes on "open": every position swaps ends inside its own range
    out = run("make-header", "--mirror", "--out", str(tmp_path / "m.h"))
    assert out.returncode == 0 and "MIRRORED" in out.stdout, out.stdout
    flipped = m55_poses.mirrored(BUILTIN, "flex")           # plain --mirror: the bending joints only
    assert open(tmp_path / "m.h", encoding="ascii").read() == m55_poses.header_text(flipped)
    assert "MIRRORED motors: 2, 3, 4, 8, 9, 11, 12, 15, 16, 17)" in m55_poses.header_text(flipped) and "MIRRORED" not in text
    assert "left as orca_core worked them out:                7 index_abd, 6 middle_abd, 5 ring_abd, " \
           "14 pinky_abd, 13 thumb_abd" in out.stdout, out.stdout
    spread = {7, 6, 5, 14, 13}                               # the *_abd motors: fingers apart / together
    for name, positions in BUILTIN["poses"].items():
        for i, ((low, high), (_, motor_id, _)) in enumerate(zip(BUILTIN["limits"], BUILTIN["motors"])):
            if motor_id in spread:
                assert flipped["poses"][name][i] == positions[i]
            else:
                assert flipped["poses"][name][i] - low == high - positions[i]
    assert m55_poses.mirrored(flipped, "flex")["poses"] == BUILTIN["poses"]     # twice = the original
    assert m55_poses.check_table(flipped) == ""
    everything = m55_poses.mirrored(BUILTIN, "all")
    assert all(everything["poses"][n][i] == low + high - BUILTIN["poses"][n][i]
               for n in BUILTIN["poses"] for i, (low, high) in enumerate(BUILTIN["limits"]))
    two = m55_poses.mirrored(BUILTIN, "8,9")
    assert two["mirrored"] == [8, 9]
    # --trim: fine tuning of single motors, in percent of their calibrated range, never past an end
    out = run("make-header", "--mirror", "--trim", "7:+10,13:-5", "--out", str(tmp_path / "t.h"))
    assert out.returncode == 0 and "TRIMMED" in out.stdout and "7 index_abd +10 %" in out.stdout, out.stdout
    tuned = m55_poses.trimmed(flipped, "7:+10,13:-5")
    assert open(tmp_path / "t.h", encoding="ascii").read() == m55_poses.header_text(tuned)
    assert "(TRIMMED: 7:+10, 13:-5)" in m55_poses.header_text(tuned)
    for name, positions in flipped["poses"].items():
        for i, ((low, high), (_, motor_id, _)) in enumerate(zip(BUILTIN["limits"], BUILTIN["motors"])):
            step = {7: 0.10, 13: -0.05}.get(motor_id, 0) * (high - low)
            want = min(high, max(low, positions[i] + round(step)))
            assert tuned["poses"][name][i] == want and low <= want <= high
    assert m55_poses.check_table(tuned) == ""
    far = m55_poses.trimmed(BUILTIN, "7:+50")               # stops at the end of the range
    assert all(far["poses"][n][0] <= BUILTIN["limits"][0][1] for n in far["poses"])
    for bad, text in [("7:+60", "not fine tuning"), ("99:+5", "not in the table"), ("7+5", "write it like")]:
        out = run("make-header", "--trim", bad, "--out", str(tmp_path / "bad.h"))
        assert out.returncode == 1 and text in out.stderr and not os.path.exists(tmp_path / "bad.h")
    out = run("make-header", "--mirror", "99", "--out", str(tmp_path / "bad.h"))
    assert out.returncode == 1 and "not in the table" in out.stderr and not os.path.exists(tmp_path / "bad.h")
    out = run("make-header", "--out", str(tmp_path / "bad.h"), "--mirror", "config.yaml")
    assert out.returncode == 1 and "Put --mirror last" in out.stderr
    assert json.load(open(tmp_path / "m55_poses_saved.json", encoding="utf-8"))["poses"] == BUILTIN["poses"]
    with open(tmp_path / "m55_poses_saved.json", "w", encoding="utf-8") as handle:
        json.dump(dict(BUILTIN, limits=[[3100, 1400]] * 15), handle)
    out = run("make-header", "--out", str(tmp_path / "x.h"))
    assert out.returncode == 1 and not os.path.exists(tmp_path / "x.h"), out.stdout


def test_poses_tool_names_the_phase1_firmware_when_a_download_cannot_work():
    """Seen on the real board 12-14: phase 1 firmware ignores the table, the
    tool only said "did not answer"."""
    import socket
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    hub = SimHub(phase=1, mask=0x1F)
    ready, stop = threading.Event(), threading.Event()
    thread = threading.Thread(target=serve, args=("127.0.0.1", port, hub),
                              kwargs=dict(ready=ready.set, stop=stop.is_set), daemon=True)
    thread.start()
    assert ready.wait(5)
    try:
        out = _poses_cli("download", "--demo", "--port", f"socket://127.0.0.1:{port}")
        assert out.returncode == 1, out.stdout
        assert "firmware version 2 (phase 1)" in out.stdout and "download --from-file" in out.stdout
    finally:
        stop.set()


def _watch_sends(hub):
    """Every packet the motion player sends to a board: (time, board, instruction, address)."""
    core, motion = hub.core, hub.core.motion
    sent, real = [], motion.send

    def send(ch, packet):
        sent.append((core.now_ms, ch, packet[7], packet[8] | (packet[9] << 8)))
        return real(ch, packet)
    motion.send = send
    return sent


def test_before_a_move_the_m55_asks_one_board_at_a_time_and_leaves_a_gap():
    """Real hand 12-14: `play` was refused with "a servo did not answer" while
    the same servos answered the PC. The PC asks one board at a time, with
    milliseconds between two packets. The M55M1 now reads the same way."""
    hub, clock = _loaded_hub()
    motion = hub.core.motion
    sent = _watch_sends(hub)
    hub.feed(_frame(0xA2, bytes([1]) + (200).to_bytes(2, "little")))
    _run(hub, clock, 600)
    assert motion.error == motion.OK and motion.current_pose == 1
    reads = [(t, ch, addr) for t, ch, inst, addr in sent if inst == 0x82]
    boards = sorted({b for b, _, _ in MOTORS})
    assert [(ch, addr) for _, ch, addr in reads] == [(b, 11) for b in boards] + [(b, 132) for b in boards]
    times = [t for t, _, _ in reads]
    assert all(b - a >= motion.GAP_MS for a, b in zip(times, times[1:]))
    first_write = min(t for t, _, inst, _ in sent if inst == 0x83)
    assert first_write - times[-1] >= motion.GAP_MS
    assert not any(inst == 0x83 for t, _, inst, _ in sent if t <= times[-1])    # no write before the last read


def test_no_answer_to_the_second_read_names_the_position_read_and_the_board():
    hub, clock = _loaded_hub()
    motion = hub.core.motion
    sent, send = _watch_sends(hub), None
    send = motion.send

    def gate(ch, packet):
        if packet[7] == 0x82 and packet[8] == 132:
            hub.boards[2].dead = True           # dies between the two reads
        return send(ch, packet)
    motion.send = gate
    hub.feed(_frame(0xA2, bytes([1]) + (200).to_bytes(2, "little")))
    _run(hub, clock, 800)
    assert motion.state == motion.IDLE and motion.error == motion.ERR_POS_READ + 2
    assert [ch for _, ch, inst, addr in sent if addr == 132] == [0, 1, 2, 2, 2]    # asked 3 times, then gave up
    assert not any(inst == 0x83 for _, _, inst, _ in sent)                         # nothing was written


def test_a_board_that_misses_one_question_is_asked_again():
    hub, clock = _loaded_hub()
    motion = hub.core.motion
    sent, asked = _watch_sends(hub), []
    send = motion.send

    def gate(ch, packet):
        if ch == 3 and packet[7] == 0x82:
            asked.append(packet[8])
            hub.boards[3].dead = len(asked) == 1    # deaf for the very first question only
        return send(ch, packet)
    motion.send = gate
    hub.feed(_frame(0xA2, bytes([1]) + (200).to_bytes(2, "little")))
    _run(hub, clock, 800)
    assert motion.error == motion.OK and motion.current_pose == 1
    assert asked == [11, 11, 132]
