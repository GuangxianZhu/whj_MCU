"""Tests of the M55M1 hub that need no hardware.

    pip install pytest pyserial dynamixel-sdk
    python -m pytest test_m55hub.py -q

1. hub.c (the firmware core, compiled for the PC) and the Python simulator
   get the same random bytes and must send exactly the same bytes back.
   Skipped when no C compiler is installed.
2. The official DynamixelSDK talks to pretend servos through the hub channel.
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
sys.path.insert(0, HERE)

import m55hub                                   # noqa: E402
from dxl_sim import SIX_BOARDS, status         # noqa: E402
from m55hub import CH_SELF, make_packet         # noqa: E402
from sim_hub import HubCore, SimHub, serve      # noqa: E402

FIRMWARE = os.path.normpath(os.path.join(HERE, "..", "..", "firmware", "m55_hub", "M55_Hub6"))
HOST_TEST = os.path.normpath(os.path.join(FIRMWARE, "..", "test", "hub_host_test.c"))


# ------------------------------------------------------------------------------
# 1. hub.c against the Python model
# ------------------------------------------------------------------------------

@pytest.fixture(scope="module", params=[0x3F, 0x1F], ids=["6boards", "5boards"])
def c_hub(request, tmp_path_factory):
    """hub.c built for the PC; yields (exe, mask). 0x1F is what hub.h ships with."""
    cc = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if cc is None:
        pytest.skip("no C compiler")
    mask = request.param
    exe = str(tmp_path_factory.mktemp("hub") / "hub_host_test")
    subprocess.run([cc, "-std=c99", "-Wall", "-Wextra", "-Werror", f"-DHUB_BUS_MASK={mask}",
                    "-I", FIRMWARE, os.path.join(FIRMWARE, "hub.c"), HOST_TEST, "-o", exe],
                   check=True)
    return exe, mask


def test_hub_h_ships_with_the_wrist_board_off():
    text = open(os.path.join(FIRMWARE, "hub.h"), encoding="utf-8").read()
    assert "#define HUB_BUS_MASK       0x1Fu" in text


def test_c_builtin_checks_pass(c_hub):
    exe, mask = c_hub
    if mask != 0x3F:
        pytest.skip("the built-in checks walk over all 6 boards")
    out = subprocess.run([exe], capture_output=True, text=True)
    assert out.returncode == 0, out.stdout


def _random_chunk(rng, with_ch):
    kind = rng.random()
    packet = make_packet(rng.randrange(0, 253), rng.choice([1, 2, 3, 0x55, 0x82, 0x83]),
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
    c_hub, mask = c_hub
    rng = random.Random(seed)
    core = HubCore(mask)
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
        assert st["version"] == 2 and st["boards"] == 6 and st["enabled"] == [0, 1, 2, 3, 4, 5]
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
