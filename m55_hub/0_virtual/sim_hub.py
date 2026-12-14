"""A pretend M55M1 hub with 6 pretend KM1M7C boards and 17 pretend servos.

Like the firmware, board 5 (wrist) is switched off unless ``--all-boards``
is given, so by default 5 boards and 15 servos answer.

Run it, and everything on the PC can be tried with no hardware at all::

    python sim_hub.py                  # listens on 127.0.0.1:7655
    python ../1_phase1_pc_control/pc/hub_test.py --port socket://127.0.0.1:7655 all

``--phase 1`` pretends the phase 1 firmware (PC controls the hand, nothing
else); the default ``--phase 2`` pretends the phase 2 firmware (the same,
plus the motion player and its two buttons).

Other options: ``--loopback`` (as if TX is wired to RX on all 6 UARTs),
``--dead 3`` (board 3 does not answer), ``--delay-ms 2`` (slow answers),
``--quiet`` (do not print the servo positions when they change).

``HubCore`` follows hub.c of the firmware rule for rule, and ``Motion``
follows motion.c; tests/test_m55hub.py feeds the C code and this file the
same bytes and compares what comes out.
"""
from __future__ import annotations

import argparse
import os
import socket
import sys
import time
import zlib
from typing import Callable, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "1_phase1_pc_control", "pc"))   # m55hub.py

from dxl_sim import SIX_BOARDS, Board                    # noqa: E402
from m55hub import CH_SELF, NUM_BUS, Parser, crc16, crc_ok, make_packet, unstuff   # noqa: E402

HUB_VERSION = {1: 2, 2: 3, 3: 4}    # phase -> HUB_VERSION in that phase's hub.h
DEFAULT_MASK = 0x1F     # same as HUB_BUS_MASK in hub.h: board 5 (wrist) is off for now
GAP_MS = 5
BYTES_PER_POLL = 64


def _sat(value: int) -> int:
    return min(value, 0x7FFF)


class Flash:
    """The one flash page of phase 3 (hub_port_store_read / hub_port_store_write).

    ``fault``: 0 none, 1 writing fails, 2 one bit is written wrong, 3 reading fails.
    With ``path`` the page is kept in that file, so it survives a restart of the simulator."""

    SIZE = 1024

    def __init__(self, path: Optional[str] = None):
        self.path, self.fault = path, 0
        self.data = bytearray(b"\xff" * self.SIZE)
        if path and os.path.isfile(path):
            saved = open(path, "rb").read()[:self.SIZE]
            self.data[:len(saved)] = saved

    def read(self, offset: int, n: int) -> Optional[bytes]:
        if offset % 4 or n % 4 or offset + n > self.SIZE or self.fault == 3:
            return None
        return bytes(self.data[offset:offset + n])

    def write(self, data: bytes) -> bool:
        if len(data) % 4 or len(data) > self.SIZE:
            return False
        self.data[:] = b"\xff" * self.SIZE          # erase
        if self.fault != 1:
            self.data[:len(data)] = data
            if self.fault == 2 and len(data) > 10:
                self.data[10] ^= 0x04
        if self.path:
            with open(self.path, "wb") as handle:
                handle.write(self.data)
        return self.fault != 1


class Store:
    """store.c in Python: the pose table kept in flash."""

    SAVED, LOADED = 1, 2
    HEAD_LEN, LAYOUT = 8, 1

    def __init__(self, flash: Flash, motion: "Motion"):
        self.flash, self.motion, self.state = flash, motion, 0

    def _read_block(self) -> Optional[bytes]:
        """The table bytes in the flash, or None if there is no good block."""
        head = self.flash.read(0, self.HEAD_LEN)
        if head is None or head[:6] != b"M55T" + bytes([self.LAYOUT, 0]):
            return None
        length = head[6] | (head[7] << 8)
        if length == 0 or length > Motion.EXPORT_MAX:
            return None
        rest = self.flash.read(self.HEAD_LEN, (length + 4 + 3) & ~3)
        if rest is None:
            return None
        if zlib.crc32(head + rest[:length]) != int.from_bytes(rest[length:length + 4], "little"):
            return None
        return rest[:length]

    def load(self) -> None:
        table = self._read_block()
        self.state = 0
        if table is not None and self.motion.import_table(table):
            self.state = self.SAVED | self.LOADED

    def save(self) -> int:
        if self.motion.state != Motion.IDLE:
            return Motion.ERR_BUSY
        table = self.motion.export_table()
        if not table:
            return Motion.ERR_NO_TABLE
        block = b"M55T" + bytes([self.LAYOUT, 0]) + len(table).to_bytes(2, "little") + table
        block += zlib.crc32(block).to_bytes(4, "little")
        block += b"\xff" * (-len(block) % 4)
        self.state &= ~self.SAVED
        if (self.flash.write(block) and self._read_block() == table
                and self.flash.read(0, len(block)) == block):
            self.state |= self.SAVED
            return Motion.OK
        self.flash.write(b"")                       # leave nothing half written
        return Motion.ERR_FLASH

    def forget(self) -> int:
        if self.motion.state != Motion.IDLE:
            return Motion.ERR_BUSY
        self.state &= ~self.SAVED
        if not self.flash.write(b"") or self._read_block() is not None:
            return Motion.ERR_FLASH
        return Motion.OK


class Motion:
    """motion.c in Python, rule for rule. ``send(ch, packet)`` puts a packet on a bus."""

    MAX_MOTORS, MAX_POSES = 17, 8
    STEP_MS, DEFAULT_MS, QUIET_MS, WAIT_PC_MS, READ_MS = 20, 1000, 20, 500, 50
    READ_TRIES, GAP_MS = 3, 5
    IDLE, WAIT_QUIET, READING, MOVING = 0, 1, 2, 3
    OK, ERR_NO_TABLE, ERR_PC_BUSY, ERR_NO_REPLY, ERR_BAD_CMD, ERR_BUSY = 0, 1, 2, 3, 4, 5
    ERR_RANGE, ERR_MODE, ERR_FLASH = 6, 7, 8
    ERR_MODE_READ, ERR_POS_READ = 0x10, 0x20        # + the board that did not answer
    EXPORT_MAX = 4 + MAX_MOTORS * 13 + MAX_POSES * (5 + MAX_MOTORS * 4)
    TURN, WRAP_MARGIN = 4096, 512
    POSE_OPEN, POSE_GRASP, POSE_PINCH, POSE_NONE = 0, 1, 2, 0xFF

    def __init__(self, mask: int, send: Callable[[int, bytes], None]):
        self.mask, self.send = mask, send
        self.motors: List[tuple] = []           # (board, id, current)
        self.modes: List[int] = []              # operating mode every servo must be in
        self.limits: List[tuple] = []           # (low end, high end) of every motor
        self.mode_read: List[int] = []
        self.read_step = 0                      # 0 = reading modes, 1 = reading positions
        self.torque = 0                         # value for the next torque write
        self.shift: List[int] = []              # 0 or one turn up/down, worked out per move
        self.poses = {}                         # pose -> [positions]
        self.state, self.error = self.IDLE, self.OK
        self.current_pose = self.target_pose = self.POSE_NONE
        self.start: List[int] = []
        self.got: List[bool] = []
        self.step = self.steps = 0
        self.t_state = self.t_step = self.t_pc = 0
        self.pc_seen = False
        self.read_board, self.read_try = 0, 0    # the board being asked, and how often
        self.all_in, self.t_all = False, 0
        self.store: Optional[Store] = None      # phase 3 only

    def export_table(self) -> bytes:
        """The table as the commands the PC sends: [instruction, length, parameters] ..."""
        if not self.motors or not self.poses:
            return b""
        params = bytes([len(self.motors)]) + b"".join(
            bytes([board, motor_id]) + current.to_bytes(2, "little") + bytes([mode])
            + low.to_bytes(4, "little", signed=True) + high.to_bytes(4, "little", signed=True)
            for (board, motor_id, current), mode, (low, high)
            in zip(self.motors, self.modes, self.limits))
        out = bytes([0xA0]) + len(params).to_bytes(2, "little") + params
        for pose in sorted(self.poses):
            params = bytes([pose, len(self.motors)]) + b"".join(
                p.to_bytes(4, "little", signed=True) for p in self.poses[pose])
            out += bytes([0xA1]) + len(params).to_bytes(2, "little") + params
        return out

    def import_table(self, data: bytes) -> bool:
        """Take a block made by export_table(), through the same checks as a download."""
        ok = self.state == self.IDLE and len(data) > 0
        self.motors, self.poses, self.current_pose = [], {}, self.POSE_NONE
        at = 0
        while ok and at < len(data):
            if len(data) - at < 3:
                ok = False
                break
            length = data[at + 1] | (data[at + 2] << 8)
            params = data[at + 3:at + 3 + length]
            if length > len(data) - at - 3:
                ok = False
            elif data[at] == 0xA0 and not self.motors:
                ok = self.command(0xA0, params, 0) == self.OK
            elif data[at] == 0xA1:
                ok = self.command(0xA1, params, 0) == self.OK
            else:
                ok = False
            at += 3 + length
        if not ok or not self.motors or not self.poses:
            self.motors, self.poses = [], {}
            return False
        return True

    def owns_bus(self) -> bool:
        return self.state in (self.READING, self.MOVING)

    def note_pc_traffic(self, now: int) -> None:
        self.t_pc, self.pc_seen = now, True

    def _value(self, addr: int, i: int) -> int:
        if addr == 102:
            return self.motors[i][2]
        if addr == 64:
            return self.torque
        if self.step <= 0:
            return self.start[i] & 0xFFFFFFFF   # stay where you are
        start, target = self.start[i], self.poses[self.target_pose][i] + self.shift[i]
        num = (target - start) * self.step
        quotient = abs(num) // self.steps       # C division rounds toward zero
        return (start + (quotient if num >= 0 else -quotient)) & 0xFFFFFFFF

    def _send_to_board(self, ch: int, inst: int, addr: int, size: int) -> bool:
        """One Sync Write or Sync Read to one board; False = no motor there, nothing sent."""
        params = addr.to_bytes(2, "little") + size.to_bytes(2, "little")
        found = False
        for i, (board, motor_id, current) in enumerate(self.motors):
            if board != ch:
                continue
            params += bytes([motor_id])
            if inst == 0x83:
                params += self._value(addr, i).to_bytes(size, "little")
            found = True
        if found:
            self.send(ch, make_packet(0xFE, inst, params))
        return found

    def _send_to_boards(self, inst: int, addr: int, size: int) -> None:
        for ch in range(NUM_BUS):
            self._send_to_board(ch, inst, addr, size)

    def play(self, pose: int, duration_ms: int, now: int) -> int:
        if self.state != self.IDLE:
            return self.ERR_BUSY
        if pose >= self.MAX_POSES or not self.motors or pose not in self.poses:
            self.error = self.ERR_NO_TABLE
            return self.ERR_NO_TABLE
        self.target_pose = pose
        self.steps = max(duration_ms // self.STEP_MS, 1)
        self.state, self.t_state, self.error = self.WAIT_QUIET, now, self.OK
        return self.OK

    def button(self, button: int, now: int) -> int:
        wanted = self.POSE_GRASP if button == 0 else self.POSE_PINCH
        if self.current_pose == wanted:
            wanted = self.POSE_OPEN
        return self.play(wanted, self.DEFAULT_MS, now)

    def command(self, inst: int, p: bytes, now: int) -> int:
        n = len(p)
        busy = self.state != self.IDLE
        if inst == 0xA0:
            if busy:
                return self.ERR_BUSY
            if n < 1 or p[0] > self.MAX_MOTORS or n != 1 + p[0] * 13:
                return self.ERR_BAD_CMD
            raw = [p[1 + i * 13:14 + i * 13] for i in range(p[0])]
            rows = [(r[0], r[1], r[2] | (r[3] << 8)) for r in raw]
            limits = [(int.from_bytes(r[5:9], "little", signed=True),
                       int.from_bytes(r[9:13], "little", signed=True)) for r in raw]
            for (board, _, current), (low, high) in zip(rows, limits):
                if board >= NUM_BUS or not (self.mask >> board) & 1:
                    return self.ERR_BAD_CMD     # that board is switched off
                if current == 0 or low >= high:
                    return self.ERR_BAD_CMD     # no force limit, or the ends are the wrong way round
            self.modes, self.limits = [r[4] for r in raw], limits
            self.motors, self.poses, self.current_pose = rows, {}, self.POSE_NONE
            return self.OK
        if inst == 0xA1:
            if busy:
                return self.ERR_BUSY
            count = len(self.motors)
            if n < 2 or p[0] >= self.MAX_POSES or count == 0 or p[1] != count or n != 2 + count * 4:
                return self.ERR_BAD_CMD
            targets = [int.from_bytes(p[2 + i * 4:6 + i * 4], "little", signed=True)
                       for i in range(count)]
            if any(t < low - self.WRAP_MARGIN or t > high + self.WRAP_MARGIN
                   for t, (low, high) in zip(targets, self.limits)):
                return self.ERR_BAD_CMD         # far outside the calibrated range: a wrong table
            self.poses[p[0]] = targets
            return self.OK
        if inst == 0xA2:
            if n != 3:
                return self.ERR_BAD_CMD
            return self.play(p[0], p[1] | (p[2] << 8), now)
        if inst == 0xA3:
            self.state, self.current_pose = self.IDLE, self.POSE_NONE
            return self.OK
        if inst == 0xA4:
            self.state, self.current_pose, self.torque = self.IDLE, self.POSE_NONE, 0
            self._send_to_boards(0x83, 64, 1)
            return self.OK
        if inst == 0xA5:
            if n != 1 or p[0] > 1:
                return self.ERR_BAD_CMD
            return self.button(p[0], now)
        if inst in (0xA6, 0xA7) and self.store is not None:
            if n != 0:
                return self.ERR_BAD_CMD
            return self.store.save() if inst == 0xA6 else self.store.forget()
        return self.ERR_BAD_CMD

    def on_bus_packet(self, ch: int, packet: bytes) -> bool:
        if not self.owns_bus():
            return False
        if self.state != self.READING or not crc_ok(packet) or len(packet) - 9 > 16:
            return True
        body = unstuff(packet[7:-2])
        if not body or body[0] != 0x55 or len(body) != (3 if self.read_step == 0 else 6):
            return True
        for i, (board, motor_id, _) in enumerate(self.motors):
            if board == ch and motor_id == packet[4]:
                if self.read_step == 0:
                    self.mode_read[i] = body[2]
                else:
                    self.start[i] = int.from_bytes(body[2:6], "little", signed=True)
                self.got[i] = True
        return True

    def _work_out_shifts(self) -> bool:
        """Whole-turn shift of every motor (orca_core's rule); False = out of range."""
        self.shift = [0] * len(self.motors)
        for i, (low, high) in enumerate(self.limits):
            pos, shift = self.start[i], 0
            if pos < low - self.WRAP_MARGIN:
                shift = -self.TURN
            elif pos > high + self.WRAP_MARGIN:
                shift = self.TURN
            if pos < low + shift - self.WRAP_MARGIN or pos > high + shift + self.WRAP_MARGIN:
                return False
            self.shift[i] = shift
        return True

    def _send_read(self, ch: int) -> bool:
        if self.read_step == 0:
            return self._send_to_board(ch, 0x82, 11, 1)
        return self._send_to_board(ch, 0x82, 132, 4)

    def _read_next_board(self, start: int, now: int) -> bool:
        """Ask the first board from ``start`` on that has motors (one board at a time)."""
        for ch in range(start, NUM_BUS):
            if self._send_read(ch):
                self.read_board, self.read_try = ch, 1
                self.all_in, self.t_state = False, now
                return True
        return False

    def poll(self, now: int) -> None:
        if self.state == self.WAIT_QUIET:
            if not self.pc_seen or now - self.t_pc >= self.QUIET_MS:
                self.got = [False] * len(self.motors)
                self.start = self.start[:len(self.motors)] + [0] * (len(self.motors) - len(self.start))
                self.mode_read = [0] * len(self.motors)
                self.read_step = 0
                self.state, self.t_state = self.READING, now
                self._read_next_board(0, now)
            elif now - self.t_state >= self.WAIT_PC_MS:
                self.state, self.error = self.IDLE, self.ERR_PC_BUSY
        elif self.state == self.READING:
            board_in = all(got for got, motor in zip(self.got, self.motors)
                           if motor[0] == self.read_board)
            if not board_in:
                if now - self.t_state < self.READ_MS:
                    return                  # still waiting for this board
                if self.read_try < self.READ_TRIES:
                    self.read_try += 1      # a read moves nothing: ask again
                    self._send_read(self.read_board)
                    self.t_state = now
                else:
                    self.state = self.IDLE
                    self.error = (self.ERR_MODE_READ if self.read_step == 0
                                  else self.ERR_POS_READ) + self.read_board
                return
            if not self.all_in:
                self.all_in, self.t_all = True, now
            if now - self.t_all < self.GAP_MS:
                return                      # a servo has only just stopped talking: wait a moment
            if self._read_next_board(self.read_board + 1, now):
                return                      # the next board is being asked
            if self.read_step == 0:         # every board has answered this read
                if self.mode_read != self.modes:
                    self.state, self.error = self.IDLE, self.ERR_MODE
                else:
                    self.got = [False] * len(self.motors)
                    self.read_step = 1
                    self._read_next_board(0, now)
            elif not self._work_out_shifts():
                self.state, self.error = self.IDLE, self.ERR_RANGE
            else:
                self.state, self.step, self.t_step = self.MOVING, -2, now
                self._send_to_boards(0x83, 102, 2)
        elif self.state == self.MOVING:
            if now - self.t_step < self.STEP_MS:
                return
            self.t_step = now
            self.step += 1
            if self.step == 0:
                self.torque = 1
                self._send_to_boards(0x83, 64, 1)
            else:
                self._send_to_boards(0x83, 116, 4)
                if self.step >= self.steps:
                    self.state, self.current_pose = self.IDLE, self.target_pose

    def status(self) -> bytes:
        mask = sum(1 << pose for pose in self.poses)
        return bytes([self.state, self.error, mask, len(self.motors), self.current_pose])


class HubCore:
    """hub.c in Python. ``pc_out`` and ``bus_out[ch]`` collect what it sends.

    ``phase`` 1 is the phase 1 firmware (no motion player), 2 the phase 2
    firmware, 3 the phase 3 firmware (the pose table is kept in ``flash``;
    making a new HubCore with the same ``flash`` is a power cycle).
    """

    def __init__(self, mask: int = DEFAULT_MASK, phase: int = 2, flash: Optional[Flash] = None,
                 builtin: bytes = b""):
        self.mask = mask
        self.phase = phase
        self.builtin = builtin          # POSE_TABLE of pose_table.h (empty = none built in)
        self.pc = Parser(has_ch=True)
        self.bus = [Parser(has_ch=False) for _ in range(NUM_BUS)]
        self.pc_in = bytearray()
        self.bus_in = [bytearray() for _ in range(NUM_BUS)]
        self.pc_out = bytearray()
        self.bus_out = [bytearray() for _ in range(NUM_BUS)]
        self.now_ms = 0
        self.pc_junk = 0
        self.pc_bad_crc = 0
        self.pc_busy = 0
        self.motion = (Motion(mask, lambda ch, packet: self.bus_out[ch].extend(packet))
                       if phase >= 2 else None)
        if self.motion is not None and builtin:
            self.motion.import_table(builtin)
        self.flash = (flash or Flash()) if phase >= 3 else None
        if self.flash is not None:
            self.motion.store = Store(self.flash, self.motion)
            self.motion.store.load()
        self.stats = [dict(to_bus=0, to_pc=0, junk=0, bad_crc=0) for _ in range(NUM_BUS)]
        self._pc_t = 0
        self._bus_t = [0] * NUM_BUS

    def _status_frame(self, motor_id: int) -> bytes:
        params = bytes([HUB_VERSION[self.phase], NUM_BUS])
        params += _sat(self.pc_junk).to_bytes(2, "little")
        params += _sat(self.pc_bad_crc).to_bytes(2, "little")
        for st in self.stats:
            for key in ("to_bus", "to_pc", "junk", "bad_crc"):
                params += _sat(st[key]).to_bytes(2, "little")
            params += (0).to_bytes(2, "little")     # hardware "lost" counter
        params += bytes([self.mask])
        if self.motion:
            params += self.motion.status() + _sat(self.pc_busy).to_bytes(2, "little")
        if self.flash is not None:
            params += bytes([self.motion.store.state])
        length = len(params) + 4
        head = b"\xff\xff\xfd\x00" + bytes([motor_id, length & 0xFF, length >> 8, 0x55, 0]) + params
        crc = crc16(head)
        return bytes([CH_SELF]) + head + bytes([crc & 0xFF, crc >> 8])

    def poll(self) -> None:
        # PC link
        chunk = bytes(self.pc_in[:BYTES_PER_POLL])
        del self.pc_in[:BYTES_PER_POLL]
        for byte in chunk:
            before = self.pc.junk
            frames = self.pc.feed(bytes([byte]))
            self._pc_t = self.now_ms
            self.pc_junk += self.pc.junk - before
            for ch, packet in frames:
                if not crc_ok(packet):
                    self.pc_bad_crc += 1
                elif ch == CH_SELF:
                    if packet[7] == 0x01:
                        self.pc_out += self._status_frame(packet[4])
                    elif self.motion:
                        error = self.motion.command(packet[7], unstuff(packet[8:-2]), self.now_ms)
                        head = b"\xff\xff\xfd\x00" + bytes([packet[4], 4, 0, 0x55, error])
                        crc = crc16(head)
                        self.pc_out += bytes([CH_SELF]) + head + bytes([crc & 0xFF, crc >> 8])
                elif self.motion and self.motion.owns_bus():
                    self.pc_busy += 1
                elif (self.mask >> ch) & 1:
                    self.bus_out[ch] += packet
                    self.stats[ch]["to_bus"] += 1
                    if self.motion:
                        self.motion.note_pc_traffic(self.now_ms)
        if self.pc.buf and self.now_ms - self._pc_t >= GAP_MS:
            self.pc_junk += self.pc.drop_partial()
        # the 6 buses
        for ch in range(NUM_BUS):
            if not (self.mask >> ch) & 1:
                self.bus_in[ch].clear()     # board switched off: not listened to
                continue
            parser, st = self.bus[ch], self.stats[ch]
            chunk = bytes(self.bus_in[ch][:BYTES_PER_POLL])
            del self.bus_in[ch][:BYTES_PER_POLL]
            for byte in chunk:
                before = parser.junk
                frames = parser.feed(bytes([byte]))
                self._bus_t[ch] = self.now_ms
                st["junk"] += parser.junk - before
                for _, packet in frames:
                    if not crc_ok(packet):
                        st["bad_crc"] += 1
                    if not (self.motion and self.motion.on_bus_packet(ch, packet)):
                        self.pc_out += bytes([ch]) + packet
                        st["to_pc"] += 1
            if parser.buf and self.now_ms - self._bus_t[ch] >= GAP_MS:
                st["junk"] += parser.drop_partial()
        if self.motion:
            self.motion.poll(self.now_ms)

    def busy(self) -> bool:
        return bool(self.pc_in) or any(self.bus_in)


class SimHub:
    """HubCore wired to 6 pretend boards. Bytes from the PC in, bytes to the PC out."""

    def __init__(self, layout: Optional[List[List[int]]] = None,
                 clock: Callable[[], float] = time.monotonic, mask: int = DEFAULT_MASK,
                 phase: int = 2, flash: Optional[Flash] = None, builtin: bytes = b""):
        self.core = HubCore(mask, phase, flash, builtin)
        self.boards = [Board(ids) for ids in (layout or SIX_BOARDS)]
        self._layout = layout
        self._clock = clock
        self._t0 = clock()

    def power_cycle(self, servos_too: bool = True) -> None:
        """Power off and on. The M55M1 forgets everything except its flash page;
        with ``servos_too`` the servos lose torque, force limit and goal as well
        (their position and control mode stay)."""
        old = self.core
        self.core = HubCore(old.mask, old.phase, old.flash, old.builtin)
        self._t0 = self._clock()
        if servos_too:
            for board in self.boards:
                for servo in board.servos.values():
                    servo.table[64] = 0
                    servo.table[102:104] = servo.table[38:40]      # back to the current limit
                    servo.table[116:120] = servo.table[132:136]

    def feed(self, data: bytes) -> bytes:
        core = self.core
        core.pc_in += data
        while True:
            core.now_ms = int((self._clock() - self._t0) * 1000)
            core.poll()
            for ch, board in enumerate(self.boards):
                if core.bus_out[ch]:
                    out = bytes(core.bus_out[ch])
                    core.bus_out[ch].clear()
                    core.bus_in[ch] += board.feed(out)
            if not core.busy():
                break
        out = bytes(core.pc_out)
        core.pc_out.clear()
        return out

    def idle(self) -> bytes:
        return self.feed(b"")

    def hand_text(self) -> str:
        """One short line: torque (ON / off / mix), then the present position of every servo
        that is switched on, board by board (servo IDs in rising order)."""
        parts, torque = [], set()
        for ch, board in enumerate(self.boards):
            if not (self.core.mask >> ch) & 1:
                continue
            servos = [s for _, s in sorted(board.servos.items())]
            torque.update(bool(s.table[64]) for s in servos)
            parts.append(f"b{ch} " + " ".join(
                str(int.from_bytes(s.table[132:136], "little", signed=True)) for s in servos))
        state = "ON " if torque == {True} else "off" if torque == {False} else "mix"
        return state + " | " + " | ".join(parts)


def serve(host: str, port: int, hub: SimHub, delay_ms: float = 0.0,
          ready: Optional[Callable[[], None]] = None,
          stop: Optional[Callable[[], bool]] = None,
          show: Optional[Callable[[str], None]] = None) -> None:
    """Accept one PC program at a time, forever (or until ``stop()`` is true).

    ``show(text)`` is called with the servo positions when they have changed
    (at most 4 times a second).
    """
    shown, shown_at = hub.hand_text(), 0.0

    def watch() -> None:
        nonlocal shown, shown_at
        if show is None or time.monotonic() - shown_at < 0.25:
            return
        text = hub.hand_text()
        if text != shown:
            shown, shown_at = text, time.monotonic()
            show(text)
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((host, port))
    server.listen(1)
    server.settimeout(0.2)
    if ready:
        ready()
    try:
        while not (stop and stop()):
            try:
                conn, _ = server.accept()
            except socket.timeout:
                continue
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            conn.settimeout(0.005)
            with conn:
                while not (stop and stop()):
                    watch()
                    try:
                        data = conn.recv(4096)
                    except socket.timeout:
                        data = None         # nothing from the PC: let time pass in the hub
                    except OSError:
                        break
                    if data is None:
                        out = hub.idle()
                        if out:
                            try:
                                conn.sendall(out)
                            except OSError:
                                break
                        continue
                    if not data:
                        break
                    out = hub.feed(data)
                    if out:
                        if delay_ms:
                            time.sleep(delay_ms / 1000.0)
                        try:
                            conn.sendall(out)
                        except OSError:
                            break
    finally:
        server.close()


def main() -> None:
    ap = argparse.ArgumentParser(description="Pretend M55M1 hub + 6 boards + 17 servos")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--tcp", type=int, default=7655, help="TCP port (default 7655)")
    ap.add_argument("--loopback", action="store_true",
                    help="as if TX is wired to RX on all 6 UARTs")
    ap.add_argument("--dead", type=int, action="append", default=[],
                    help="board that does not answer (repeatable)")
    ap.add_argument("--delay-ms", type=float, default=0.0, help="delay every answer")
    ap.add_argument("--all-boards", action="store_true",
                    help="switch board 5 (wrist) on too, as with HUB_BUS_MASK 0x3F")
    ap.add_argument("--phase", type=int, choices=[1, 2, 3], default=2,
                    help="which firmware to pretend: 1 = PC control only, 2 = plus motion player, "
                         "3 = plus the pose table kept in flash")
    ap.add_argument("--flash-file",
                    default=os.environ.get("M55SIM_FLASH") or os.path.join(HERE, "sim_flash.bin"),
                    help="phase 3: file that plays the flash page (kept between runs)")
    ap.add_argument("--quiet", action="store_true",
                    help="do not print the servo positions when they change")
    args = ap.parse_args()

    title = os.environ.get("M55SIM_TITLE")
    if title and os.name == "nt":       # window title, when started by virtual_menu.py
        try:
            import ctypes
            ctypes.windll.kernel32.SetConsoleTitleW(title)
        except Exception:
            pass

    flash = Flash(args.flash_file) if args.phase >= 3 else None
    hub = SimHub(mask=0x3F if args.all_boards else DEFAULT_MASK, phase=args.phase, flash=flash)
    for board in hub.boards:
        board.loopback = args.loopback
    for ch in args.dead:
        hub.boards[ch].dead = True
    print(f"Pretend M55M1 hub (phase {args.phase} firmware) listening on "
          f"socket://{args.host}:{args.tcp}")
    for ch, board in enumerate(hub.boards):
        state = "DEAD" if board.dead else ("loopback" if board.loopback else "ok")
        if not (hub.core.mask >> ch) & 1:
            state = "switched OFF in the firmware"
        print(f"  board {ch}: servo IDs {sorted(board.servos)}  [{state}]")
    if args.phase >= 3:
        store = hub.core.motion.store
        print(f"  flash page: {args.flash_file}")
        print("  pose table read from flash at power-on: "
              + (f"yes, {len(hub.core.motion.motors)} motors" if store.state & store.LOADED else "no"))
    print("Leave this window open. Ctrl+C to stop. Stopping and starting again = power off and on.")

    def show(text: str) -> None:
        print(time.strftime("[%H:%M:%S] ") + text, flush=True)

    if not args.quiet:
        print("Servo positions are printed when they change (raw units, 2048 = middle),")
        print("board by board, servo IDs in the order listed above. First column: torque ON / off.")
        show(hub.hand_text())
    try:
        serve(args.host, args.tcp, hub, args.delay_ms, show=None if args.quiet else show)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
