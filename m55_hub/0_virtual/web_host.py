"""PC-side tools on the same in-memory wire as the hand. Never opens a port."""
import io
from contextlib import redirect_stdout

import hub_test
import m55_poses as poses
from m55hub import (CMD_BUTTON, CMD_PLAY, CMD_SET_POSE, CMD_STOP, CMD_TORQUE_OFF,
                    HubLink, Parser, crc_ok, make_packet, unstuff)

REGISTERS = {11: 1, 64: 1, 102: 2, 116: 4, 132: 4}
PORT = "--port socket://127.0.0.1:7655"


class WebLink(HubLink):
    """Replace serial I/O only. Inherit the command and hub_status decoders."""

    def __init__(self, demo):
        self.demo = demo

    def transact(self, ch, packet, timeout=0.05, replies=1):
        demo = self.demo
        request = bytes([ch]) + packet
        demo.capture(ch, "tx", request[1:], pc=True)
        if packet[7] == CMD_SET_POSE:
            demo.events[-1]["ids"] = [mid for _, mid, _ in demo.hub.core.motion.motors]
        response = demo.hub.feed(request)
        got = []
        for channel, frame in Parser(has_ch=True).feed(response):
            demo.capture(channel, "rx", frame, pc=True)
            if channel == ch:
                got.append(frame)
        if len(got) < replies:
            # Instant simulated responses. Advance the idle virtual clock for
            # missing replies instead of sleeping in a browser worker.
            demo.ms += round(timeout * 1000)
            demo.hub.idle()
        return got


def run(demo, action, duration):
    args = action.split("-")
    op = args[1]
    if len(args) != {"read": 5, "ping": 4, "sync": 3, "play": 3, "button": 3}.get(op, 2):
        raise ValueError("Invalid PC command arguments")
    link = WebLink(demo)
    out = io.StringIO()
    ok = True
    move = op in ("play", "button")
    if demo.hub.core.motion.state and op not in ("stop", "off"):
        return dict(ok=False, code=action, log="Motion in progress", move=False)
    demo.start = demo.ms
    with redirect_stdout(out):
        if op in ("status", "scan", "stress"):
            code = f"python hub_test.py {PORT} {op}" + (" --rounds 1" if op == "stress" else "")
            channels = hub_test.do_status(link)
            ok = channels is not None
            if channels is not None and op != "status":
                ids = hub_test.do_scan(link, channels, 17)
                ok = any(ids.values())
                if op == "stress" and ok:
                    ok = hub_test.do_stress(link, ids, 1)
                hub_test.do_status(link)
            print("RESULT:", "PASS" if ok else "FAIL")
        elif op in ("read", "ping", "sync"):
            ch = int(args[2])
            if not 0 <= ch < 5:
                raise ValueError("Unknown board")
            if op == "sync":
                ids = list(demo.hub.boards[ch].servos)
                params = bytes([132, 0, 4, 0, *ids])
                code = f"link.transact({ch}, make_packet(0xFE, 0x82, {params!r}), replies={len(ids)})"
                packets = link.transact(ch, make_packet(0xFE, 0x82, params), replies=len(ids))
                values = {p[4]: int.from_bytes(unstuff(p[9:-2]), "little", signed=True)
                          for p in packets if crc_ok(p) and p[7:9] == b"\x55\0"}
                ok = set(ids) == values.keys()
                print(f"B{ch}  Sync Read  @132  {len(values)}/{len(ids)}")
                for mid, pos in values.items():
                    print(f"ID {mid:02d}  Present Position = {pos}")
            else:
                mid = int(args[3])
                if not 0 <= mid <= 17:
                    raise ValueError("Unknown ID")
                if op == "read":
                    addr = int(args[4])
                    if addr not in REGISTERS:
                        raise ValueError("Unknown register")
                    size = REGISTERS[addr]
                    code = f"m55_poses.read_register(link, {ch}, {mid}, {addr}, {size})"
                    value = poses.read_register(link, ch, mid, addr, size)
                    ok = value is not None
                    print(f"B{ch}  ID {mid:02d}  READ @{addr} ({size} B) = {value}")
                else:
                    code = f"link.transact({ch}, make_packet({mid}, 0x01))"
                    got = link.transact(ch, make_packet(mid, 0x01))
                    ok = bool(got and crc_ok(got[0]) and got[0][4] == mid and got[0][7:9] == b"\x55\0")
                    if ok:
                        print(f"B{ch}  ID {mid:02d}  model {int.from_bytes(got[0][9:11], 'little')}"
                              f"  firmware {got[0][11]}")
            if not ok:
                print("TIMEOUT: missing response")
        elif op in ("download", "play", "button", "stop", "off", "motion"):
            code = "python m55_poses.py "
            if op == "download":
                code += "download --demo --no-save"
                err = poses.send_table(link, poses.DEMO_TABLE)
            elif op == "play":
                pose = poses.POSE_NUMBERS.get(args[2])
                if pose is None:
                    raise ValueError("Unknown pose")
                code += f"play {args[2]} --ms {duration}"
                err = link.command(CMD_PLAY, bytes([pose]) + duration.to_bytes(2, "little"))
            elif op == "button":
                code += "button " + args[2]
                err = link.command(CMD_BUTTON, bytes([int(args[2])]))
            elif op == "motion":
                code += "status"
                err = 0
            else:
                code += "stop" if op == "stop" else "torque-off"
                err = link.command(CMD_STOP if op == "stop" else CMD_TORQUE_OFF)
            code += " " + PORT
            ok = err == 0
            if not ok:
                print(poses.explain(err))
            elif move:
                print("ACK 0x00  command accepted")
            else:
                ok = poses.print_status(link)
        else:
            raise ValueError("Unknown PC action")
    return dict(ok=ok, code=code, log=out.getvalue().strip(), move=move and ok)


def finish(demo):
    out = io.StringIO()
    with redirect_stdout(out):
        poses.print_status(WebLink(demo))
    return dict(log=out.getvalue().strip(), ok=not demo.hub.core.motion.error)
