"""Check the M55M1 hub step by step. Works on the real board and on sim_hub.py.

    python hub_test.py status      # is the M55M1 alive?
    python hub_test.py loopback    # each UART: TX wired to its own RX
    python hub_test.py scan        # which servo IDs sit behind which board
    python hub_test.py stress      # 1000 rounds of reading all servos
    python hub_test.py all         # status + scan + stress

The M55M1 is found by itself (every USB serial port is asked "are you the
hub?"). ``--port COM7`` names it instead; ``--port socket://127.0.0.1:7655``
talks to the simulator.
Exit code 0 = everything passed.
"""
from __future__ import annotations

import argparse
import sys
import time

from m55hub import HubLink, crc_ok, hub_baud, make_packet, unstuff

PING, SYNC_READ = 0x01, 0x82
ADDR_PRESENT_POS = 132

# board number -> (UART of the M55M1, TX pin, RX pin). The same table as in main.c.
BOARD_WIRING = {
    0: ("UART1", "D1", "A0"),
    1: ("UART7", "J7.7", "J7.8"),
    2: ("UART3", "D3", "D2"),
    3: ("UART4", "D9", "D8"),
    4: ("UART5", "J7.3", "J7.4"),
    5: ("UART6", "D5", "D4"),
}


def do_status(link: HubLink):
    """Prints the status; returns the list of boards switched on, or None."""
    st = link.hub_status()
    if st is None:
        print("[FAIL] status: the M55M1 did not answer.")
        print("       Check: right COM port? firmware flashed? PC_BAUD in main.c ="
              f" {hub_baud()}? VCOM switches 1 and 2 ON? other program using the port?")
        return None
    print(f"[ OK ] status: hub firmware version {st['version']}, "
          f"boards switched on: {st['enabled']}")
    print(f"       from PC: junk bytes {st['pc_junk']}, bad CRC {st['pc_bad_crc']}")
    print("       board  to_board  to_PC  junk  bad_crc  lost")
    for ch, b in enumerate(st["bus"]):
        if ch not in st["enabled"]:
            print(f"         {ch}    (switched off in the firmware, HUB_BUS_MASK in hub.h)")
            continue
        print(f"         {ch}    {b['to_bus']:7d} {b['to_pc']:6d} {b['junk']:5d} "
              f"{b['bad_crc']:8d} {b['lost']:5d}")
    return st["enabled"]


def do_loopback(link: HubLink, boards, rounds: int) -> bool:
    """TX wired to RX on each UART: what goes out must come back unchanged."""
    all_ok = True
    for ch in boards:
        bad = 0
        packets = [make_packet(ch + 1, PING),
                   make_packet(0xFE, 0x83, bytes(range(200)))]      # a long one
        for i in range(rounds):
            want = packets[i % 2]
            got = link.transact(ch, want, timeout=0.1)
            if got != [want]:
                bad += 1
        ok = bad == 0
        all_ok &= ok
        uart, tx, rx = BOARD_WIRING[ch]
        print(f"[{' OK ' if ok else 'FAIL'}] loopback board {ch} ({uart}): "
              f"{rounds - bad}/{rounds} came back unchanged")
        if bad == rounds:
            print(f"       Nothing came back: is {tx} (TX) wired to {rx} (RX)?")
    # all six at once: answers must not get mixed up
    for ch in boards:
        link.clear(ch)
    for ch in boards:
        link.send(ch, make_packet(ch + 10, PING))
    time.sleep(0.1)
    mixed = [ch for ch in boards
             if link.take(ch, 4096) != make_packet(ch + 10, PING)]
    ok = not mixed
    all_ok &= ok
    print(f"[{' OK ' if ok else 'FAIL'}] loopback, {len(boards)} boards at the same time"
          + ("" if ok else f": wrong on boards {mixed}"))
    return all_ok


def do_scan(link: HubLink, boards, max_id: int):
    """Ping every ID on every board; returns {board: [ids]}."""
    found = {}
    print("scan: asking every board for servo IDs 0..%d" % max_id)
    for ch in boards:
        ids = []
        for motor_id in range(max_id + 1):
            got = link.transact(ch, make_packet(motor_id, PING), timeout=0.02)
            if got and crc_ok(got[0]) and got[0][4] == motor_id and got[0][7] == 0x55:
                ids.append(motor_id)
        found[ch] = ids
        print(f"  board {ch} ({BOARD_WIRING[ch][0]}): " + (str(ids) if ids else "nothing answers"))
    total = sum(len(v) for v in found.values())
    seen = [m for v in found.values() for m in v]
    doubles = sorted({m for m in seen if seen.count(m) > 1})
    print(f"[{' OK ' if total else 'FAIL'}] scan: {total} servos found")
    if doubles:
        print(f"[WARN] IDs {doubles} answer on more than one board: "
              f"two data lines are joined somewhere.")
    return found


def do_stress(link: HubLink, found, rounds: int) -> bool:
    """Sync Read the position of every servo, board by board, many times."""
    boards = {ch: ids for ch, ids in found.items() if ids}
    if not boards:
        print("[FAIL] stress: no servos to read")
        return False
    fails = {ch: 0 for ch in boards}
    times = []
    for _ in range(rounds):
        t0 = time.perf_counter()
        for ch, ids in boards.items():
            params = ADDR_PRESENT_POS.to_bytes(2, "little") + (4).to_bytes(2, "little") + bytes(ids)
            got = link.transact(ch, make_packet(0xFE, SYNC_READ, params),
                                timeout=0.05, replies=len(ids))
            good = [p for p in got if crc_ok(p) and len(unstuff(p[7:-2])) == 6]
            if sorted(p[4] for p in good) != sorted(ids):
                fails[ch] += 1
        times.append((time.perf_counter() - t0) * 1000)
    times.sort()
    total_fail = sum(fails.values())
    print(f"[{' OK ' if total_fail == 0 else 'FAIL'}] stress: {rounds} rounds, "
          f"{len(boards)} boards, {sum(map(len, boards.values()))} servos, "
          f"failed reads {total_fail}")
    for ch, n in fails.items():
        if n:
            print(f"       board {ch}: {n} failed")
    print(f"       one round of all boards: min {times[0]:.2f} ms, "
          f"median {times[len(times) // 2]:.2f} ms, max {times[-1]:.2f} ms "
          f"(= {1000 / times[len(times) // 2]:.0f} Hz)")
    return total_fail == 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", default="auto",
                    help="COM port of the M55M1 (default: find it), "
                         "or socket://127.0.0.1:7655 for the simulator")
    ap.add_argument("--baud", type=int, default=None,
                    help="speed of the PC link (default 115200, must equal PC_BAUD in main.c)")
    ap.add_argument("--rounds", type=int, default=None)
    ap.add_argument("--max-id", type=int, default=17)
    ap.add_argument("what", choices=["status", "loopback", "scan", "stress", "all"])
    args = ap.parse_args()

    try:
        link = HubLink(args.port, args.baud)
    except Exception as exc:
        print(f"[FAIL] could not open {args.port}: {exc}")
        return 2
    if args.port.strip().lower() == "auto":
        print(f"M55M1 found on {link.device}")
    time.sleep(0.2)
    link.pump()
    ok = True
    try:
        boards = do_status(link)
        ok = boards is not None
        if ok and args.what == "loopback":
            ok &= do_loopback(link, boards, args.rounds or 100)
        if ok and args.what in ("scan", "stress", "all"):
            found = do_scan(link, boards, args.max_id)
            ok &= any(found.values())
            if args.what in ("stress", "all") and ok:
                ok &= do_stress(link, found, args.rounds or 1000)
        if ok and args.what != "status":
            do_status(link)
    finally:
        link.close()
    print("RESULT: " + ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
