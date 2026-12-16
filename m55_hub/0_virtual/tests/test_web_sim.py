"""Regression checks for the teaching UI's shared simulator adapter."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from web_sim import Demo
from m55hub import crc_ok


class WebSimTest(unittest.TestCase):
    def setUp(self):
        self.demo = Demo()
        self.frames = []

    def send(self, action, value=0):
        result = json.loads(self.demo.dispatch(action, value))
        self.frames.extend(result["events"])
        self.assertEqual(result["rejected"], 0)
        return result

    def finish(self):
        for _ in range(30):
            result = self.send("tick", 200)
            if not result["state"]:
                return result
        self.fail("simulated motion timed out")

    @staticmethod
    def positions(result):
        return [m["pos"] for b in result["boards"] for m in b["motors"]]

    def test_pc_register_round_trip(self):
        result = self.send("pc-read-0-8-132")
        self.assertIn("= 2048", result["host"]["log"])
        self.assertEqual([(e["pc"], e["ch"], e["dir"]) for e in self.frames],
                         [(True, 0, "tx"), (False, 0, "tx"), (False, 0, "rx"), (True, 0, "rx")])
        tx, forwarded, response, rx = [bytes.fromhex(e["hex"]) for e in self.frames]
        self.assertEqual(tx, forwarded)
        self.assertEqual(response, rx)
        self.assertEqual(tx[7:-2], bytes([2, 132, 0, 4, 0]))
        self.assertEqual(int.from_bytes(rx[9:-2], "little"), 2048)
        self.assertTrue(all(crc_ok(packet) for packet in (tx, rx)))

    def test_pc_scan_and_timeout(self):
        for count in (15, 12):
            scan = self.send("pc-scan")
            replies = [e for e in scan["events"] if e["pc"] and e["dir"] == "rx" and e["ch"] < 5]
            self.assertEqual(len(replies), count)
            if count == 15:
                self.send("disconnect")
        failed = self.send("pc-read-3-15-132")
        self.assertFalse(failed["host"]["ok"])
        self.assertEqual([e["dir"] for e in failed["events"] if e["pc"]], ["tx"] * 3)
        self.send("connect")
        self.assertTrue(self.send("pc-read-3-15-132")["host"]["ok"])

    def test_pc_download_motion_and_shared_registers(self):
        packets = self.send("pc-download")["events"]
        self.assertEqual([e["hex"].split()[7] for e in packets if e["dir"] == "tx"],
                         ["A0", "A1", "A1", "A1", "A1", "01"])
        self.send("pc-play-pinch", 500)
        self.assertEqual(self.positions(self.send("state")), [2048] * 15)
        result = self.finish()
        self.assertTrue(result["host"]["ok"])
        self.assertEqual(self.positions(result), [2600]*3 + [2048]*9 + [2600]*3)
        self.assertTrue(any(e["pc"] and e["t"] == 50 for e in self.frames))
        self.assertIn("= 2600", self.send("pc-read-0-8-132")["host"]["log"])
        self.assertTrue(all(crc_ok(bytes.fromhex(e["hex"])) for e in self.frames))
        stopped = self.send("pc-off")
        self.assertFalse(any(m["torque"] for b in stopped["boards"] for m in b["motors"]))

    def test_play_frames_and_interpolation(self):
        start = self.send("grasp", 1000)
        self.assertEqual(start["events"][0]["hex"].split()[7:11], ["A2", "01", "E8", "03"])
        self.assertEqual(self.send("step")["elapsed"], 5)
        self.assertEqual(self.positions(self.send("tick", 104)), [2048]*15)
        self.assertEqual(self.positions(self.send("tick", 1)), [2067]*15)
        done = self.finish()
        self.assertEqual((done["step"], done["elapsed"]), (50, 1090))
        self.assertEqual(self.positions(done), [3000]*15)
        self.assertEqual(len(self.frames), 307)
        self.assertTrue(all(crc_ok(bytes.fromhex(e["hex"])) for e in self.frames))

    def test_short_pinch_and_torque_off(self):
        self.send("pinch", 500)
        done = self.finish()
        self.assertEqual(done["steps"], 25)
        self.assertEqual(self.positions(done), [2600]*3 + [2048]*9 + [2600]*3)
        self.send("open", 2000)
        moving = self.send("tick", 180)
        self.assertEqual(moving["steps"], 100)
        stopped = self.send("off")
        self.assertFalse(any(m["torque"] for b in stopped["boards"] for m in b["motors"]))
        self.assertEqual(self.positions(self.send("tick", 200)), self.positions(moving))

    def test_dead_board_then_buttons(self):
        self.send("disconnect")
        self.send("btn0")
        failed = self.finish()
        self.assertEqual(failed["error"], 0x13)
        self.assertEqual(self.positions(failed), [2048]*15)
        self.assertEqual([e["t"] for e in self.frames if e["ch"] == 3], [15, 65, 115])
        self.send("connect")
        for btn, pose in [("btn0", "grasp"), ("btn0", "open"), ("btn1", "pinch")]:
            self.send(btn)
            self.assertEqual(self.finish()["pose"], pose)

    def test_single_axis_goes_through_commands_and_registers(self):
        start = self.send("jog-8-3000", 1000)
        tx = [e for e in start["events"] if e["ch"] == 240 and e["dir"] == "tx"]
        self.assertEqual([e["hex"].split()[7] for e in tx], ["A1", "A2"])
        self.assertEqual(tx[0]["ids"][1], 8)
        self.assertEqual(self.positions(start), [2048]*15)
        step = self.send("tick", 110)
        axis = step["boards"][0]["motors"][1]
        self.assertEqual((axis["goal"], axis["pos"]), (2067, 2067))
        self.assertEqual(self.positions(self.send("state")), self.positions(step))
        self.assertEqual(self.positions(self.finish()), [2048, 3000]+[2048]*13)
        self.send("jog-8-2048", 500)
        self.assertEqual(self.positions(self.finish()), [2048]*15)

    def test_jog_refuses_missing_board_and_inactive_axes(self):
        for cmd in ["jog-1-3000", "jog-10-3000", "jog-8-4000"]:
            with self.assertRaises(ValueError):
                self.demo.dispatch(cmd)
        self.send("disconnect")
        self.send("jog-12-3000")
        failed = self.finish()
        self.assertEqual(failed["error"], 0x13)
        self.assertEqual(self.positions(failed), [2048]*15)


if __name__ == "__main__":
    unittest.main()
