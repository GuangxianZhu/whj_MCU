"""Deterministic SimHub session shared by localhost and the Pages Web Worker."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from sim_hub import SimHub
from dxl_sim import ADDR_PRESENT_POS, ADDR_TORQUE, Board, SIX_BOARDS
from m55hub import (CH_SELF, CMD_BUTTON, CMD_PLAY, CMD_STOP, CMD_TORQUE_OFF,
                    POSE_NUMBERS, Parser, crc_ok, make_packet)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "2_phase2_buttons" / "pc"))
from m55_poses import DEMO_TABLE, V2_LEFT_JOINTS, table_block  # noqa: E402

POSES = {value: key for key, value in POSE_NUMBERS.items()}


class TraceBoard(Board):
    """Tap the two sides of the virtual wire without synthesizing packets."""

    def __init__(self, ids, channel, capture):
        super().__init__(ids)
        self.channel = channel
        self.capture = capture

    def feed(self, data):
        result = super().feed(data)
        for direction, stream in (("tx", data), ("rx", result)):
            for _, packet in Parser(has_ch=False).feed(stream):
                self.capture(self.channel, direction, packet)
        return result


class Demo:
    def __init__(self):
        self.ms = self.start = 0
        self.events = []
        # Avoid floating point truncation of 1.001 s to 1000 ms.
        self.hub = SimHub(phase=2, builtin=table_block(DEMO_TABLE),
                          clock=lambda: (self.ms + 0.1) / 1000 if self.ms else 0)
        self.hub.boards = [TraceBoard(ids, i, self.capture) for i, ids in enumerate(SIX_BOARDS)]

    def capture(self, channel, direction, packet):
        self.events.append(dict(t=self.ms-self.start, ch=channel, dir=direction,
                                hex=packet.hex(" ").upper(), valid=crc_ok(packet)))

    def command(self, action, duration):
        motion = self.hub.core.motion
        if action in ("disconnect", "connect"):
            if motion.state:
                return motion.ERR_BUSY
            self.hub.boards[3].dead = action == "disconnect"
            return 0
        if action in POSE_NUMBERS:
            inst = CMD_PLAY
            params = bytes([POSE_NUMBERS[action]]) + duration.to_bytes(2, "little")
        elif action in ("btn0", "btn1"):
            inst, params = CMD_BUTTON, bytes([int(action[-1])])
        elif action in ("stop", "off"):
            inst, params = (CMD_STOP if action == "stop" else CMD_TORQUE_OFF), b""
        else:
            raise ValueError("Unknown action")

        if not motion.state:
            self.start = self.ms
        packet = make_packet(CH_SELF, inst, params)
        self.capture(CH_SELF, "tx", packet)
        reply = self.hub.feed(bytes([CH_SELF]) + packet)
        if len(reply) != 12 or reply[0] != CH_SELF or not crc_ok(reply[1:]):
            raise RuntimeError("Invalid SimHub reply")
        self.capture(CH_SELF, "rx", reply[1:])
        return reply[9]

    def snapshot(self):
        motion = self.hub.core.motion
        boards = []
        for channel, board in enumerate(self.hub.boards):
            if not self.hub.core.mask & (1 << channel):
                continue
            motors = []
            for mid, servo in board.servos.items():
                data = servo.table
                pos = int.from_bytes(data[ADDR_PRESENT_POS:ADDR_PRESENT_POS + 4], "little", signed=True)
                motors.append(dict(id=mid, joint=V2_LEFT_JOINTS[mid], pos=pos, torque=bool(data[ADDR_TORQUE])))
            boards.append(dict(channel=channel, online=not board.dead, motors=motors))
        return dict(boards=boards, state=motion.state, error=motion.error,
                    elapsed=self.ms-self.start, step=0 if motion.error else max(0, motion.step),
                    steps=motion.steps,
                    pose=POSES.get(motion.current_pose), target=POSES.get(motion.target_pose))

    def dispatch(self, action="state", value=0):
        self.events = []
        error = 0
        if action in ("tick", "step"):
            # One teaching step stops at the next bus exchange or motion error.
            for _ in range(200 if action == "step" else min(max(value, 0), 200)):
                if not self.hub.core.motion.state:
                    break
                self.ms += 1
                self.hub.idle()
                if action == "step" and self.events:
                    break
        elif action != "state":
            if value not in (0, 500, 1000, 2000, 4000):
                raise ValueError("Invalid duration")
            error = self.command(action, value or 1000)
        return json.dumps(dict(self.snapshot(), rejected=error, events=self.events))
