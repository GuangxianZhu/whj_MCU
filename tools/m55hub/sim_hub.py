"""A pretend M55M1 hub with 6 pretend KM1M7C boards and 17 pretend servos.

Like the firmware, board 5 (wrist) is switched off unless ``--all-boards``
is given, so by default 5 boards and 15 servos answer.

Run it, and the PC software can be tested with no hardware at all::

    python sim_hub.py                  # listens on 127.0.0.1:7655
    python hub_test.py --port socket://127.0.0.1:7655 all

Options: ``--loopback`` (as if TX is wired to RX on all 6 UARTs),
``--dead 3`` (board 3 does not answer), ``--delay-ms 2`` (slow answers).

``HubCore`` below follows firmware/m55_hub/M55_Hub6/hub.c rule for rule; the test
test_m55hub.py feeds both the same bytes and compares what comes out.
"""
from __future__ import annotations

import argparse
import socket
import time
from typing import Callable, List, Optional

from dxl_sim import SIX_BOARDS, Board
from m55hub import CH_SELF, NUM_BUS, Parser, crc16, crc_ok

HUB_VERSION = 2
DEFAULT_MASK = 0x1F     # same as HUB_BUS_MASK in hub.h: board 5 (wrist) is off for now
GAP_MS = 5
BYTES_PER_POLL = 64


def _sat(value: int) -> int:
    return min(value, 0x7FFF)


class HubCore:
    """hub.c in Python. ``pc_out`` and ``bus_out[ch]`` collect what it sends."""

    def __init__(self, mask: int = DEFAULT_MASK):
        self.mask = mask
        self.pc = Parser(has_ch=True)
        self.bus = [Parser(has_ch=False) for _ in range(NUM_BUS)]
        self.pc_in = bytearray()
        self.bus_in = [bytearray() for _ in range(NUM_BUS)]
        self.pc_out = bytearray()
        self.bus_out = [bytearray() for _ in range(NUM_BUS)]
        self.now_ms = 0
        self.pc_junk = 0
        self.pc_bad_crc = 0
        self.stats = [dict(to_bus=0, to_pc=0, junk=0, bad_crc=0) for _ in range(NUM_BUS)]
        self._pc_t = 0
        self._bus_t = [0] * NUM_BUS

    def _status_frame(self, motor_id: int) -> bytes:
        params = bytes([HUB_VERSION, NUM_BUS])
        params += _sat(self.pc_junk).to_bytes(2, "little")
        params += _sat(self.pc_bad_crc).to_bytes(2, "little")
        for st in self.stats:
            for key in ("to_bus", "to_pc", "junk", "bad_crc"):
                params += _sat(st[key]).to_bytes(2, "little")
            params += (0).to_bytes(2, "little")     # hardware "lost" counter
        params += bytes([self.mask])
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
                elif (self.mask >> ch) & 1:
                    self.bus_out[ch] += packet
                    self.stats[ch]["to_bus"] += 1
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
                    self.pc_out += bytes([ch]) + packet
                    st["to_pc"] += 1
            if parser.buf and self.now_ms - self._bus_t[ch] >= GAP_MS:
                st["junk"] += parser.drop_partial()

    def busy(self) -> bool:
        return bool(self.pc_in) or any(self.bus_in)


class SimHub:
    """HubCore wired to 6 pretend boards. Bytes from the PC in, bytes to the PC out."""

    def __init__(self, layout: Optional[List[List[int]]] = None,
                 clock: Callable[[], float] = time.monotonic, mask: int = DEFAULT_MASK):
        self.core = HubCore(mask)
        self.boards = [Board(ids) for ids in (layout or SIX_BOARDS)]
        self._clock = clock
        self._t0 = clock()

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


def serve(host: str, port: int, hub: SimHub, delay_ms: float = 0.0,
          ready: Optional[Callable[[], None]] = None,
          stop: Optional[Callable[[], bool]] = None) -> None:
    """Accept one PC program at a time, forever (or until ``stop()`` is true)."""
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
            conn.settimeout(0.05)
            with conn:
                while not (stop and stop()):
                    try:
                        data = conn.recv(4096)
                    except socket.timeout:
                        hub.idle()
                        continue
                    except OSError:
                        break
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
    args = ap.parse_args()

    hub = SimHub(mask=0x3F if args.all_boards else DEFAULT_MASK)
    for board in hub.boards:
        board.loopback = args.loopback
    for ch in args.dead:
        hub.boards[ch].dead = True
    print(f"Pretend M55M1 hub listening on socket://{args.host}:{args.tcp}")
    for ch, board in enumerate(hub.boards):
        state = "DEAD" if board.dead else ("loopback" if board.loopback else "ok")
        if not (hub.core.mask >> ch) & 1:
            state = "switched OFF in the firmware"
        print(f"  board {ch}: servo IDs {sorted(board.servos)}  [{state}]")
    print("Leave this window open. Ctrl+C to stop.")
    try:
        serve(args.host, args.tcp, hub, args.delay_ms)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
