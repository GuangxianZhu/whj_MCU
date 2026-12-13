"""Pretend servos and pretend KM1M7C boards, for testing without hardware.

A ``Board`` is one KM1M7C running the transparent firmware plus the servos on
its data line: bytes in, answers out. Timing is ideal (answers are instant).
"""
from __future__ import annotations

import os
import sys
from typing import Dict, Iterable, List

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "1_phase1_pc_control", "pc"))   # m55hub.py

from m55hub import Parser, crc_ok, make_packet, unstuff   # noqa: E402

PING, READ, WRITE, REBOOT = 0x01, 0x02, 0x03, 0x08
SYNC_READ, SYNC_WRITE, STATUS = 0x82, 0x83, 0x55
BROADCAST = 0xFE
ADDR_TORQUE, ADDR_GOAL_POS, ADDR_PRESENT_POS = 64, 116, 132

# The planned 6-board split of the ORCA left hand (see tools/orca/multibus/buses.yaml).
SIX_BOARDS: List[List[int]] = [
    [7, 8, 9],       # 0 index
    [6, 17, 2],      # 1 middle
    [5, 4, 3],       # 2 ring
    [14, 15, 16],    # 3 pinky
    [13, 12, 11],    # 4 thumb x3
    [1, 10],         # 5 wrist + thumb CMC
]


def status(motor_id: int, params: bytes = b"", error: int = 0) -> bytes:
    return make_packet(motor_id, STATUS, bytes([error]) + bytes(params))


class Servo:
    """An XC330-T288-T as far as its control table goes."""

    def __init__(self, motor_id: int):
        self.id = motor_id
        self.table = bytearray(256)
        self.table[0:2] = (1220).to_bytes(2, "little")   # model number
        self.table[6] = 52                                 # firmware version
        self.table[7] = motor_id
        self.table[8] = 3                                  # 1 Mbps
        self.table[9] = 10                                 # return delay, 20 us
        self.table[11] = 3                                 # position mode
        self.table[31] = 70                                # temperature limit
        self.table[38:40] = (1750).to_bytes(2, "little")   # current limit
        self.table[63] = 0x35                              # shutdown mask
        self.table[ADDR_PRESENT_POS:ADDR_PRESENT_POS + 4] = (2048).to_bytes(4, "little")
        self.table[ADDR_GOAL_POS:ADDR_GOAL_POS + 4] = (2048).to_bytes(4, "little")
        self.table[146] = 31                               # temperature

    def write(self, address: int, data: bytes) -> int:
        if address < 64 and self.table[ADDR_TORQUE]:
            return 0x07  # EEPROM is locked while torque is on
        self.table[address:address + len(data)] = data
        # Worst case on purpose: a servo that gets torque goes straight to
        # whatever goal position is still in its table.
        if (address <= ADDR_GOAL_POS < address + len(data)
                or address <= ADDR_TORQUE < address + len(data)) and self.table[ADDR_TORQUE]:
            self.table[ADDR_PRESENT_POS:ADDR_PRESENT_POS + 4] = \
                self.table[ADDR_GOAL_POS:ADDR_GOAL_POS + 4]
        return 0


class Board:
    """One KM1M7C (transparent) with the servos on its data line."""

    def __init__(self, motor_ids: Iterable[int]):
        self.servos: Dict[int, Servo] = {m: Servo(m) for m in motor_ids}
        self.dead = False          # True = board unplugged: nothing answers
        self.loopback = False      # True = TX wired to RX: everything comes back
        self.packets = 0
        self._parser = Parser(has_ch=False)

    def feed(self, data: bytes) -> bytes:
        """Bytes arriving on the board's UART; returns the bytes it sends back."""
        if self.dead:
            return b""
        if self.loopback:
            return bytes(data)
        out = b""
        for _, packet in self._parser.feed(data):
            self.packets += 1
            if crc_ok(packet):
                body = unstuff(packet[7:-2])
                out += self._answer(packet[4], body[0], body[1:])
        return out

    def _answer(self, motor_id: int, instruction: int, params: bytes) -> bytes:
        servos = self.servos
        if instruction == PING and motor_id in servos:
            table = servos[motor_id].table
            return status(motor_id, bytes([table[0], table[1], table[6]]))
        if instruction == PING and motor_id == BROADCAST:
            return b"".join(status(m, bytes([s.table[0], s.table[1], s.table[6]]))
                            for m, s in sorted(servos.items()))
        if instruction == READ and motor_id in servos:
            address = params[0] | (params[1] << 8)
            size = params[2] | (params[3] << 8)
            return status(motor_id, servos[motor_id].table[address:address + size])
        if instruction == WRITE and motor_id in servos:
            address = params[0] | (params[1] << 8)
            return status(motor_id, error=servos[motor_id].write(address, params[2:]))
        if instruction == REBOOT and motor_id in servos:
            servos[motor_id].table[ADDR_TORQUE] = 0
            return status(motor_id)
        if instruction == SYNC_READ and motor_id == BROADCAST:
            address = params[0] | (params[1] << 8)
            size = params[2] | (params[3] << 8)
            return b"".join(status(t, servos[t].table[address:address + size])
                            for t in params[4:] if t in servos)
        if instruction == SYNC_WRITE and motor_id == BROADCAST:
            address = params[0] | (params[1] << 8)
            size = params[2] | (params[3] << 8)
            step = size + 1
            for at in range(4, len(params), step):
                if params[at] in servos:
                    servos[params[at]].write(address, params[at + 1:at + step])
        return b""
