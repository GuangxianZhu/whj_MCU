"""Menu for trying both phases with no hardware. Started by Start-Virtual.bat.

It starts the pretend M55M1 (sim_hub.py) in a window of its own and then runs,
for every menu choice, exactly the command you would type yourself; the
command is printed first so you can see what it was.

    python virtual_menu.py            # the menu
    python virtual_menu.py --tcp 7700 # another TCP port for the simulator

All messages are plain ASCII on purpose.
"""
from __future__ import annotations

import argparse
import os
import socket
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
SIM = os.path.join(HERE, "sim_hub.py")
HUB_TEST = os.path.join(ROOT, "1_phase1_pc_control", "pc", "hub_test.py")
POSES = os.path.join(ROOT, "2_phase2_buttons", "pc", "m55_poses.py")

MODES = {                       # name -> (extra simulator options, what it pretends)
    "normal":   ([], "phase 2 firmware, 5 boards ok"),
    "loopback": (["--loopback"], "TX wired to RX on every UART"),
    "dead3":    (["--dead", "3"], "board 3 has no power"),
    "phase1":   (["--phase", "1"], "phase 1 firmware (no motion player)"),
    "phase3":   (["--phase", "3"], "phase 3 firmware (pose table kept over power-off)"),
}

MENU = """
================= Virtual M55M1 - no hardware needed =================
 Simulator now: {state}
 Its window shows the servo positions whenever they change.

 Phase 1 - the PC talks to the servos through the M55M1
   1  status     is the M55M1 alive, how many packets did it pass on
   2  scan       which servos answer behind which board
   3  stress     read all servos 1000 times, count failures
   4  loopback   as if every UART had TX wired to RX

 Phase 2 - the M55M1 moves the hand by itself
   5  download   put the demo pose table into the M55M1 (do this first)
   6  BTN0       press button 0: grasp, press again: open
   7  BTN1       press button 1: pinch, press again: open
   8  motion status
   9  torque off (the hand goes limp)

 Phase 3 - the pose table stays in the M55M1 over power-off (no PC needed)
   D  phase 3 firmware in the M55M1    (then 5: download now also saves)
   P  power off and on                 (then 6: works without 5)
   F  forget the saved table           (then P and 6: the table is gone)

 Break it on purpose, then try the numbers above again
   A  board 3 loses power              (try 2, then 5 and 6)
   B  the M55M1 is reset               (try 6: the table is gone)
   C  phase 1 firmware in the M55M1    (try 8)
   N  everything back to normal

   Q  quit
======================================================================"""


class Bench:
    def __init__(self, tcp: int):
        self.tcp = tcp
        self.device = f"socket://127.0.0.1:{tcp}"
        self.proc = None
        self.mode = "normal"
        self.log = None

    # ---- the simulator ------------------------------------------------------

    def stop(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None

    def start(self, mode: str) -> bool:
        """(Re)start the simulator in ``mode``; False when it did not come up."""
        self.stop()
        self.mode = mode
        command = [sys.executable, "-u", SIM, "--tcp", str(self.tcp)] + MODES[mode][0]
        env = dict(os.environ, M55SIM_TITLE="Pretend M55M1 - servo positions")
        if os.name == "nt":
            self.proc = subprocess.Popen(command, env=env,
                                         creationflags=subprocess.CREATE_NEW_CONSOLE)
        else:                   # no second window here: its output goes to a file
            if self.log is None:
                self.log = os.path.join(tempfile.gettempdir(), f"m55_sim_{self.tcp}.log")
            self.proc = subprocess.Popen(command, env=env, stdout=open(self.log, "w"),
                                         stderr=subprocess.STDOUT)
        deadline = time.time() + 10
        while time.time() < deadline:
            if self.proc.poll() is not None:
                break
            try:
                socket.create_connection(("127.0.0.1", self.tcp), timeout=0.5).close()
                time.sleep(0.2)
                return True
            except OSError:
                time.sleep(0.2)
        print(f"[ERROR] the simulator did not start on TCP port {self.tcp}.")
        print("        Is another simulator window still open? Close it and choose N.")
        self.stop()
        return False

    def alive(self) -> bool:
        if self.proc is not None and self.proc.poll() is None:
            return True
        print("[info] the simulator window was closed; starting it again.")
        return self.start(self.mode)

    def state(self) -> str:
        if self.proc is None or self.proc.poll() is not None:
            return "NOT RUNNING (choose N)"
        text = "running - " + MODES[self.mode][1]
        if self.log:
            text += f"  (output in {self.log})"
        return text

    # ---- one command --------------------------------------------------------

    def run(self, script: str, *args: str) -> int:
        if not self.alive():
            return 1
        shown = os.path.relpath(script, ROOT)
        print()
        print("> python " + shown + " " + " ".join(args))
        print()
        return subprocess.run([sys.executable, script, *args]).returncode

    def hub_test(self, what: str) -> int:
        return self.run(HUB_TEST, "--port", self.device, what)

    def poses(self, *what: str) -> int:
        return self.run(POSES, *what, "--port", self.device)


def choose(bench: Bench, choice: str) -> bool:
    """Do one menu choice. False = quit."""
    c = choice.strip().upper()
    if c == "Q":
        return False
    if c in ("1", "2", "3"):
        if bench.mode == "loopback":
            bench.start("normal")
        bench.hub_test({"1": "status", "2": "scan", "3": "stress"}[c])
    elif c == "4":
        print("[info] restarting the simulator with TX wired to RX ...")
        if bench.start("loopback"):
            bench.hub_test("loopback")
            print("[info] back to the normal simulator (the pose table is gone, like after a reset).")
            bench.start("normal")
    elif c == "5":
        bench.poses("download", "--demo")
    elif c == "6":
        bench.poses("button", "0")
    elif c == "7":
        bench.poses("button", "1")
    elif c == "8":
        bench.poses("status")
    elif c == "9":
        bench.poses("torque-off")
    elif c == "D":
        if bench.start("phase3"):
            print("[ OK ] simulator restarted: " + MODES["phase3"][1])
    elif c == "P":
        if bench.start(bench.mode):
            print("[ OK ] power off and on: " + MODES[bench.mode][1]
                  + (". Look at 8: was a table read from flash?" if bench.mode == "phase3"
                     else ". This firmware keeps the pose table only until power-off."))
    elif c == "F":
        bench.poses("forget")
    elif c in ("A", "B", "C", "N"):
        mode = {"A": "dead3", "B": "normal", "C": "phase1", "N": "normal"}[c]
        if bench.start(mode):
            print("[ OK ] simulator restarted: " + MODES[mode][1]
                  + (". The pose table is gone." if c == "B" else ""))
    elif c:
        print("Type one of: 1-9, A, B, C, D, F, N, P, Q")
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tcp", type=int, default=7655, help="TCP port of the simulator")
    args = ap.parse_args()
    try:
        import serial  # noqa: F401
    except ImportError:
        print("[ERROR] pyserial is missing. Run: pip install pyserial")
        return 1
    bench = Bench(args.tcp)
    try:
        if not bench.start("normal"):
            return 1
        while True:
            print(MENU.format(state=bench.state()))
            try:
                choice = input("Choose: ")
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if not choose(bench, choice):
                break
            if choice.strip() and sys.stdin.isatty():
                try:
                    input("\nPress Enter for the menu ... ")
                except (EOFError, KeyboardInterrupt):
                    print()
                    break
    finally:
        bench.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
