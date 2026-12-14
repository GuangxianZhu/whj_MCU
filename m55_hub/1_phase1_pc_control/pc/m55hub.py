"""PC side of the M55M1 6-way hub ("PC -> M55M1 -> 6 x KM1M7C -> servos").

Frame format on the PC <-> M55M1 link, the same in both directions::

    [CH] [FF FF FD 00 ID LEN_L LEN_H ... CRC_L CRC_H]
     |    one unmodified Dynamixel Protocol 2.0 packet
     board number: 0..5 = KM1M7C board, 0xF0 = the hub itself

What is in this file:

* ``HubLink``      - owns the one real serial port to the M55M1.
* ``HubChannel``   - looks like a ``serial.Serial`` object, but everything
                     written to it goes to ONE board and everything read from
                     it comes from that board. DynamixelSDK cannot tell the
                     difference from a real COM port.
* ``install()``    - after this call, ``serial.Serial("m55:3@COM7")`` gives a
                     ``HubChannel`` for board 3 behind the M55M1 on COM7.
                     Any other port name behaves exactly as before.

Port name:  ``m55:<board>@<device>``   e.g.  ``m55:0@COM7``
            ``m55:0@auto``   find the M55M1 by itself (see ``find_hub``)
            ``m55:2@socket://127.0.0.1:7655``  (the simulator, sim_hub.py)

Speed of the PC <-> M55M1 link: 115200 unless the environment variable
``M55HUB_BAUD`` says otherwise. It must match ``PC_BAUD`` in the firmware.
(The servo side, M55M1 <-> KM1M7C <-> servos, is 1 Mbps and is not set here.)

Only needs pyserial. All messages are plain ASCII on purpose.
"""
from __future__ import annotations

import os
import threading
import time
from typing import Dict, List, Optional, Tuple

import serial

NUM_BUS = 6
CH_SELF = 0xF0
MAX_PACKET = 320
HDR_LEN = 7
MAGIC = b"\xff\xff\xfd\x00"
PORT_PREFIX = "m55:"
DEFAULT_BAUD = 115200


MOTION_STATES = {0: "idle", 1: "waiting for the PC to go quiet", 2: "reading positions", 3: "moving"}
MOTION_ERRORS = {0: "ok",
                 1: "no table: motors or this pose were never downloaded",
                 2: "the PC kept talking to the boards",
                 3: "a servo did not answer the position read; nothing was moved",
                 4: "bad command",
                 5: "busy: a move is already running",
                 6: "a motor is outside its calibrated range; nothing was moved",
                 7: "a servo is not in the control mode of the table; nothing was moved",
                 8: "the flash of the M55M1 could not be written; nothing is saved"}
# The M55M1 asks one board at a time; the error names the read and the board.
for _board in range(6):
    MOTION_ERRORS[0x10 + _board] = (f"board {_board} did not answer the control mode read "
                                    f"(asked 3 times); nothing was moved")
    MOTION_ERRORS[0x20 + _board] = (f"board {_board} did not answer the position read "
                                    f"(asked 3 times); nothing was moved")
CMD_SET_MOTORS, CMD_SET_POSE, CMD_PLAY = 0xA0, 0xA1, 0xA2
CMD_STOP, CMD_TORQUE_OFF, CMD_BUTTON = 0xA3, 0xA4, 0xA5
CMD_SAVE, CMD_FORGET = 0xA6, 0xA7           # phase 3 firmware only
POSE_NUMBERS = {"open": 0, "grasp": 1, "pinch": 2, "neutral": 3}


def hub_baud() -> int:
    return int(os.environ.get("M55HUB_BAUD", DEFAULT_BAUD))


# ------------------------------------------------------------------------------
# Protocol helpers
# ------------------------------------------------------------------------------

def crc16(data: bytes) -> int:
    """CRC-16 of Dynamixel Protocol 2.0."""
    crc = 0
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x8005) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def crc_ok(packet: bytes) -> bool:
    crc = crc16(packet[:-2])
    return packet[-2] == (crc & 0xFF) and packet[-1] == (crc >> 8)


def make_packet(motor_id: int, instruction: int, params: bytes = b"") -> bytes:
    """One Protocol 2.0 packet (byte stuffing included)."""
    body = bytes([instruction]) + bytes(params)
    body = body.replace(b"\xff\xff\xfd", b"\xff\xff\xfd\xfd")
    length = len(body) + 2
    head = MAGIC + bytes([motor_id, length & 0xFF, length >> 8]) + body
    crc = crc16(head)
    return head + bytes([crc & 0xFF, crc >> 8])


def unstuff(body: bytes) -> bytes:
    return body.replace(b"\xff\xff\xfd\xfd", b"\xff\xff\xfd")


class Parser:
    """Cuts a byte stream into packets. Same rules as hub.c."""

    def __init__(self, has_ch: bool):
        self.has_ch = has_ch
        self.buf = bytearray()
        self.junk = 0
        self.t_last = 0.0

    def _prefix_ok(self) -> bool:
        buf, o = self.buf, int(self.has_ch)
        if self.has_ch and buf and buf[0] >= NUM_BUS and buf[0] != CH_SELF:
            return False
        got = buf[o:o + 4]
        if got != MAGIC[:len(got)]:
            return False
        if len(buf) >= o + HDR_LEN:
            length = buf[o + 5] | (buf[o + 6] << 8)
            if length < 3 or length > MAX_PACKET - HDR_LEN:
                return False
        return True

    def feed(self, data: bytes) -> List[Tuple[Optional[int], bytes]]:
        """Add bytes; returns the completed ``(board or None, packet)`` list."""
        out = []
        o = int(self.has_ch)
        for byte in data:
            self.buf.append(byte)
            while self.buf and not self._prefix_ok():
                del self.buf[0]
                self.junk += 1
            if len(self.buf) >= o + HDR_LEN:
                length = self.buf[o + 5] | (self.buf[o + 6] << 8)
                if len(self.buf) == o + HDR_LEN + length:
                    ch = self.buf[0] if self.has_ch else None
                    out.append((ch, bytes(self.buf[o:])))
                    self.buf.clear()
        return out

    def drop_partial(self) -> int:
        dropped = len(self.buf)
        self.junk += dropped
        self.buf.clear()
        return dropped


# ------------------------------------------------------------------------------
# The one real port, shared by up to 6 channels
# ------------------------------------------------------------------------------

_real_serial_class = serial.Serial      # replaced world-wide by install()
_links: Dict[str, "HubLink"] = {}
_links_lock = threading.Lock()


def _open_device(device: str, baud: int):
    if "://" in device:
        ser = serial.serial_for_url(device, baudrate=baud, timeout=0)
        sock = getattr(ser, "_socket", None)
        if sock is not None:        # simulator over TCP: send small packets at once
            import socket
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        return ser
    return _real_serial_class(port=device, baudrate=baud,
                              bytesize=serial.EIGHTBITS, timeout=0)


AUTO = "auto"
NUVOTON_USB_VID = 0x0416        # the Nu-Link debugger on the NuMaker board
_found: Optional[str] = None    # what "auto" turned out to be, for this program run


def _usb_serial_ports() -> list:
    """Serial ports worth asking, most likely first. Only USB ones (a
    Bluetooth port can hang for seconds when opened), Nuvoton ones first."""
    from serial.tools import list_ports
    ports = [p for p in list_ports.comports() if getattr(p, "vid", None) is not None]
    ports.sort(key=lambda p: (p.vid != NUVOTON_USB_VID, str(p.device)))
    return ports


def _answers_as_hub(device: str, baud: int) -> bool:
    try:
        link = HubLink(device, baud)
    except Exception:           # port busy, gone, not openable
        return False
    try:
        time.sleep(0.05)
        link.pump()
        return link.hub_status(timeout=0.3) is not None
    except Exception:
        return False
    finally:
        link.close()


def find_hub(baud: Optional[int] = None) -> str:
    """The port the M55M1 hub is on.

    Asks every USB serial port of this PC "are you the hub?" (one 11-byte
    status request to board 0xF0, which only the hub firmware answers) and
    returns the first that says yes. The environment variable ``M55HUB_PORT``
    skips the search. The answer is remembered until the program ends.
    """
    global _found
    forced = os.environ.get("M55HUB_PORT", "").strip()
    if forced:
        return forced
    if _found:
        return _found
    asked = []
    for port in _usb_serial_ports():
        asked.append(str(port.device))
        if _answers_as_hub(port.device, baud or hub_baud()):
            _found = port.device
            return _found
    raise serial.SerialException(
        "no M55M1 hub found. Asked: " + (", ".join(asked) or "no USB serial port on this PC")
        + ". Check: USB cable in, firmware flashed, VCOM switches 1 and 2 ON, no other "
          "program using the port, PC_BAUD in main.c = " + str(baud or hub_baud())
        + ". Or name the port yourself, for example COM7.")


def resolve_device(device: str, baud: Optional[int] = None) -> str:
    """``"auto"`` -> the port found by ``find_hub``; anything else unchanged."""
    return find_hub(baud) if device.strip().lower() == AUTO else device


class HubLink:
    """The serial port to the M55M1 and the sorting of what comes back."""

    def __init__(self, device: str, baud: Optional[int] = None):
        device = resolve_device(device, baud)
        self.device = device
        self.ser = _open_device(device, baud or hub_baud())
        self.lock = threading.RLock()
        self._parser = Parser(has_ch=True)
        self._rx: Dict[int, bytearray] = {ch: bytearray() for ch in range(NUM_BUS)}
        self._rx[CH_SELF] = bytearray()
        self.users = 0

    # -- sharing ---------------------------------------------------------------
    @classmethod
    def acquire(cls, device: str) -> "HubLink":
        device = resolve_device(device)
        key = device.upper()
        with _links_lock:
            link = _links.get(key)
            if link is None:
                link = _links[key] = cls(device)
            link.users += 1
            return link

    def release(self) -> None:
        with _links_lock:
            self.users -= 1
            if self.users <= 0:
                _links.pop(self.device.upper(), None)
                self.close()

    def close(self) -> None:
        try:
            self.ser.close()
        except Exception:
            pass

    # -- traffic ---------------------------------------------------------------
    def send(self, ch: int, packet: bytes) -> None:
        with self.lock:
            self.ser.write(bytes([ch]) + bytes(packet))

    def pump(self) -> None:
        """Take whatever arrived and sort it into the per-board buffers."""
        with self.lock:
            while True:
                data = self.ser.read(4096)
                if not data:
                    break
                for ch, packet in self._parser.feed(data):
                    self._rx[ch] += packet

    def available(self, ch: int) -> int:
        self.pump()
        with self.lock:
            return len(self._rx[ch])

    def take(self, ch: int, size: int) -> bytes:
        self.pump()
        with self.lock:
            out = bytes(self._rx[ch][:size])
            del self._rx[ch][:size]
            return out

    def clear(self, ch: int) -> None:
        self.pump()
        with self.lock:
            self._rx[ch].clear()

    # -- convenience for tools (no DynamixelSDK needed) --------------------------
    def transact(self, ch: int, packet: bytes, timeout: float = 0.05,
                 replies: int = 1) -> List[bytes]:
        """Send one packet to board ``ch``; return up to ``replies`` packets
        that come back within ``timeout`` seconds."""
        self.clear(ch)
        self.send(ch, packet)
        parser = Parser(has_ch=False)
        got: List[bytes] = []
        deadline = time.perf_counter() + timeout
        while len(got) < replies and time.perf_counter() < deadline:
            chunk = self.take(ch, 4096)
            if chunk:
                got += [p for _, p in parser.feed(chunk)]
            else:
                time.sleep(0.0002)
        return got

    def hub_status(self, timeout: float = 0.2) -> Optional[dict]:
        """Ask the M55M1 itself for its version and counters."""
        got = self.transact(CH_SELF, make_packet(CH_SELF, 0x01), timeout)
        if not got or not crc_ok(got[0]) or got[0][7] != 0x55:
            return None
        p = got[0][9:-2]

        def u16(at):
            return p[at] | (p[at + 1] << 8)

        status = {"version": p[0], "boards": p[1],
                  "pc_junk": u16(2), "pc_bad_crc": u16(4), "bus": []}
        for ch in range(p[1]):
            at = 6 + ch * 10
            status["bus"].append({"to_bus": u16(at), "to_pc": u16(at + 2),
                                  "junk": u16(at + 4), "bad_crc": u16(at + 6),
                                  "lost": u16(at + 8)})
        at = 6 + p[1] * 10
        # version 2 and later: which boards are switched on in the firmware
        status["mask"] = p[at] if len(p) > at else (1 << p[1]) - 1
        status["enabled"] = [ch for ch in range(p[1]) if (status["mask"] >> ch) & 1]
        if len(p) >= at + 8:        # version 3 and later: the motion player
            status["motion"] = {"state": MOTION_STATES.get(p[at + 1], str(p[at + 1])),
                                "error": p[at + 2],
                                "error_text": MOTION_ERRORS.get(p[at + 2], "?"),
                                "poses": [n for n in range(8) if (p[at + 3] >> n) & 1],
                                "motors": p[at + 4],
                                "pose": None if p[at + 5] == 0xFF else p[at + 5]}
            status["pc_busy"] = u16(at + 6)
        if len(p) >= at + 9:        # version 4 and later: the table kept in flash
            status["saved"] = bool(p[at + 8] & 1)
            status["loaded_at_power_on"] = bool(p[at + 8] & 2)
        return status

    def command(self, inst: int, params: bytes = b"", timeout: float = 0.3) -> int:
        """Send one command to the M55M1 itself; returns its error byte
        (0 = accepted), or -1 when it did not answer."""
        got = self.transact(CH_SELF, make_packet(CH_SELF, inst, params), timeout)
        if not got or not crc_ok(got[0]) or got[0][7] != 0x55:
            return -1
        return got[0][8]


# ------------------------------------------------------------------------------
# One board, dressed up as a serial port
# ------------------------------------------------------------------------------

def parse_port(name: str) -> Tuple[int, str]:
    """``"m55:3@COM7"`` -> ``(3, "COM7")``."""
    rest = name.strip()[len(PORT_PREFIX):]
    board, sep, device = rest.partition("@")
    if not sep or not board.strip().isdigit() or not device.strip():
        raise serial.SerialException(
            f"bad hub port name {name!r}: write it as m55:<board>@<port>, "
            f"for example m55:0@COM7")
    ch = int(board)
    if ch >= NUM_BUS:
        raise serial.SerialException(
            f"bad hub port name {name!r}: board must be 0..{NUM_BUS - 1}")
    return ch, device.strip()


def is_hub_port(name) -> bool:
    return isinstance(name, str) and name.strip().lower().startswith(PORT_PREFIX)


class HubChannel:
    """The part of ``serial.Serial`` that DynamixelSDK uses, for one board."""

    def __init__(self, port=None, baudrate=None, **_ignored):
        self.channel, self.device = parse_port(port)
        self.port = self.name = port
        self.baudrate = baudrate     # speed of the servo bus; the hub does not use it
        self._link = HubLink.acquire(self.device)
        self._tx = Parser(has_ch=False)
        self.is_open = True

    def write(self, data) -> int:
        data = bytes(data)
        for _, packet in self._tx.feed(data):
            self._link.send(self.channel, packet)
        return len(data)

    def read(self, size: int = 1) -> bytes:
        return self._link.take(self.channel, size)

    @property
    def in_waiting(self) -> int:
        return self._link.available(self.channel)

    def reset_input_buffer(self) -> None:
        self._link.clear(self.channel)

    def reset_output_buffer(self) -> None:
        self._tx.buf.clear()

    def flush(self) -> None:
        pass

    def close(self) -> None:
        if self.is_open:
            self.is_open = False
            self._link.release()

    def isOpen(self) -> bool:  # old pyserial spelling
        return self.is_open


def install() -> None:
    """Make ``serial.Serial("m55:<board>@<port>")`` open a hub channel.

    Every other port name is passed to the real ``serial.Serial`` untouched.
    Calling it twice does nothing the second time.
    """
    if getattr(serial.Serial, "_m55hub", False):
        return

    real = serial.Serial

    class Serial(real):  # type: ignore[misc, valid-type]
        _m55hub = True

        def __new__(cls, port=None, *args, **kwargs):
            if is_hub_port(port):
                return HubChannel(port, *args, **kwargs)
            return real(port, *args, **kwargs)

    global _real_serial_class
    _real_serial_class = real
    serial.Serial = Serial
