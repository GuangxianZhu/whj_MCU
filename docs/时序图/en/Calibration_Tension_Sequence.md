# Calibration and Tensioning Sequence Diagrams (calibrate.py / tension.py)

Subject: the official orca_core scripts `scripts/calibrate.py` (calibration) and `scripts/tension.py` (tensioning), checked against `48a3856`, running on 6 M7C boards through the multi-bus router `MultiBusClient`.

Commands (inside the orca_core folder):

```bat
uv run python scripts\tension.py %CFG%
uv run python scripts\calibrate.py %CFG%
uv run python scripts\calibrate.py %CFG% --fingers index middle
```

Arrow rules as in the other documents: solid filled head = request, dashed = return/reply, solid open head = send without waiting for a reply (Sync Write). The bytes and TXEN timing inside one exchange are in Diagram 1 of [Robot_Hand_Communication_Sequence.md](Robot_Hand_Communication_Sequence.md), the connect sequence in its Diagram 2. They are not repeated here.

**How the two relate**: tensioning brings the tendons to the right tightness, calibration then measures the motor position at both hard stops of every joint. Tension first, calibrate second, and calibrate again after any change to the tension.

---

## 1. Key parameters

### Calibration (calibrate.py)

| Item | Value | Source |
|---|---|---|
| Operating mode | 5 (current-based position control) | `run_calibration` |
| Finger drive current | **each motor's own ceiling, 910 mA on the XC330-T288** (not the 300 mA in config) | `_drive_currents()`, `max_current_ma = 910` |
| Wrist drive current | `wrist_calibration_current` | config.yaml |
| One small step | goal = current position + 0.15 rad (about 8.6°) | `calibration_step_size: 0.15` |
| Hard stop detected | 10 consecutive position reads within 0.01 rad | `calibration_num_stable: 10`, `calibration_threshold: 0.01` |
| Time limit per step | 30 s, after that this direction is not recorded | `DRIVE_STEP_TIMEOUT_S = 30` |
| 2 turns without a hard stop | give up, tendon slack or broken | `MAX_DRIVE_TURNS = 2` |
| Before recording a limit | torque off on that motor, wait 50 ms, read position (tension-free) | `TINY_SLEEP = 0.05` |
| Step order | 16 steps: each of 4 thumb joints flex/extend → 4 abd together → 4 MCP together → 4 PIP together → wrist | config.yaml `calibration_sequence` |
| v2.0 | one plain pass, no travel check, no current retries | `expected_motor_travel_deg()` is None |

### Tensioning (tension.py)

| Item | Value | Source |
|---|---|---|
| Winding current | `calibration_current`, 300 mA by default | config.yaml |
| Winding | one direction, then the other, 0.1 rad every 0.1 s, stops after 1 s without motion or 20 s | `run_tension` |
| Current ramp-down | 20 steps × 50 ms, 300 mA to 0 | same |
| Pull | finger motors turn 15° counterclockwise, 10°/s, one step every 50 ms, 30 steps | `TENSION_OFFSET_DEG = 15`, `PULL_SPEED_DEG_S = 10` |
| Settled | read every 50 ms, change < 0.01 rad for 0.5 s, at most 5 s | `SETTLE_*` |
| Hold | current ceiling raised to each motor's own limit (910 mA) while you tighten the tendons by hand | `uncapped_currents()` |
| End | Ctrl+C → current back to 300 mA, mode restored, torque off | `_restore_hand()` |
| Wrist | not wound or pulled | `finger_motor_ids()` leaves out the wrist |

---

## 2. Diagram 1: tensioning (tension.py), whole run

```mermaid
sequenceDiagram
    autonumber
    actor U as Operator
    participant S as tension.py
    participant H as OrcaHand<br/>run_tension()
    participant MB as MultiBusClient
    participant M as M7C 1–6
    participant T as Adapter boards ×6
    participant SA as Servos ×17

    U->>S: uv run python scripts\tension.py %CFG%
    S->>H: connect_hand()
    H->>MB: find COM ports, Ping, probe, read error status
    MB-->>H: present IDs per board
    S->>H: tension(move_motors=True, offset 15°)

    H->>MB: set_control_mode(5)
    MB->>M: Write 64=0 each → Sync Write 11=5 → Write 64=1 each
    M-->>MB: only the Writes reply

    rect rgb(235, 245, 255)
    Note over H: (1) winding, current 300 mA
    H-)MB: Sync Write 102 = 300 mA
    loop pass 1 backwards −0.1 rad, pass 2 forwards +0.1 rad
        loop every 0.1 s until 1 s without motion or 20 s
            H->>MB: read position (Fast Sync Read 126)
            MB->>M: once per board
            M->>T: pass-through
            T->>SA: DATA
            SA-->>T: position
            T-->>M: RX
            M-->>MB: reply
            MB-->>H: 17 positions
            H-)MB: goal = current ± 0.1 rad (Sync Write 116)
            MB-)M: one packet per board
            M-)T: pass-through
            T-)SA: DATA, no reply
            H->>MB: read position again after 0.1 s, compute motion
            MB-->>H: positions
        end
    end
    end

    rect rgb(240, 255, 240)
    Note over H: (2) ramp-down, about 1 s
    H->>MB: Write 64 = 1 each (torque on)
    loop 20 times, every 50 ms
        H-)MB: Sync Write 102, current 300 → 0 mA
    end
    H->>MB: Write 64 = 0 each (torque off), wait 50 ms
    end

    rect rgb(255, 248, 235)
    Note over H: (3) pull 15° (finger motors only)
    H->>MB: hold_here: read position, goal = current position, torque on
    loop 30 steps, every 50 ms (10°/s)
        H-)MB: Sync Write 116, goal + 0.5° per step
        MB-)M: one packet per board
    end
    loop every 50 ms until still for 0.5 s (at most 5 s)
        H->>MB: read position
        MB-->>H: positions
    end
    H->>MB: hold_here: goal = where the motors actually stopped
    H-)MB: Sync Write 102 = 910 mA (ceiling raised)
    end

    rect rgb(245, 240, 255)
    Note over H: (4) holding, waiting for the tendons to be tightened by hand
    loop every 0.1 s, nothing is sent
        Note over SA: servos hold position on their own<br/>no bus traffic
    end
    U->>S: Ctrl+C
    end

    H-)MB: Sync Write 102 = 300 mA (restored)
    H->>MB: set_control_mode(5), disable_torque()
    MB->>M: Write 64 = 0 each
    M-->>MB: reply
    S->>H: shutdown_hand() → disconnect()
    H-->>S: all COM ports closed
    S-->>U: exit
```

Step by step:

1. Connect, same as the demo.
2. Switch to mode 5: torque off one by one, write the mode to all, torque on one by one.
3. **Winding**: with the current capped at 300 mA, every present finger motor turns a little at a time in one direction (0.1 rad every 0.1 s) until the tendon is straight and the motor has not moved for 1 s, then the same in the other direction. This straightens both tendons. Every push is "read position → write goal → wait 0.1 s → read position".
4. **Ramp-down**: torque on, the current ceiling drops from 300 mA to 0 in 20 steps over 1 s, then torque off, so the tendons relax slowly instead of snapping back.
5. **Pull**: first set the goal to "right here" (so a motor does not chase an old goal), torque on, then turn the finger motors 15° counterclockwise at 10°/s to load the lower spools.
6. Wait until the motors are still (less than 0.01 rad change in 0.5 s), set the goal to where they actually stopped, then raise the current ceiling to 910 mA.
7. **Holding**: the program only checks for Ctrl+C every 0.1 s and **sends nothing on the bus**. The servos hold their position on their own while a person tightens the tendons (ratchet). The higher ceiling gives the servos enough force to resist the person turning the tendon.
8. Ctrl+C: current ceiling back to 300 mA, mode restored, torque off, disconnect.

---

## 3. Diagram 2: calibration (calibrate.py), whole run

```mermaid
sequenceDiagram
    autonumber
    actor U as Operator
    participant S as calibrate.py
    participant H as OrcaHand<br/>run_calibration()
    participant MB as MultiBusClient
    participant M as M7C 1–6
    participant SA as Servos ×17

    U->>S: uv run python scripts\calibrate.py %CFG% --fingers index middle
    S->>H: connect_hand()
    H->>MB: find COM ports, Ping, probe, read error status
    MB-->>H: present IDs per board
    S->>H: calibrate(joints=...)

    Note over H: filter calibration_sequence down to the requested steps<br/>joints of motors that did not answer are skipped
    H->>MB: disable_torque(), set_control_mode(5)
    H-)MB: Sync Write 102: fingers 910 mA, wrist wrist_calibration_current
    MB-)M: one packet per board

    loop every step (e.g. step 11: all 4 MCP flex)
        Note over H,SA: _drive_step(): drive this step's joints to the hard stop, see Diagram 3
        H->>MB: drive to the stop, record the limit
        MB-->>H: limit position of each motor
        alt this step is "extend", both limits known
            Note over H: ratio = motor travel / joint travel (ROM in config)
            H->>H: commit_result(): write calibration.yaml
            H->>MB: joints back to 0° (51 Sync Writes, 10 ms apart)
            MB-)M: one packet per board
        else only one limit known
            H->>H: commit_result(): write this limit to the file first
        end
    end

    H-)MB: Sync Write 102 = 300 mA (back to max_current)
    S->>H: shutdown_hand() → disconnect()
    MB->>M: Write 64 = 0 each
    M-->>MB: reply
    S-->>U: exit
```

Step by step:

1. Connect. With `--fingers index middle`, only the steps for the index and middle fingers run, and every other joint keeps its previous calibration.
2. Steps are taken from `calibration_sequence` in config.yaml. Joints whose motors did not answer at connect are skipped automatically (with only boards 1 and 2 wired, only index and middle are calibrated).
3. Torque off, mode 5, and the current ceiling set to the drive current: **fingers use the motor's own ceiling of 910 mA**, the wrist uses `wrist_calibration_current`.
4. Each step calls `_drive_step()` once, which drives all joints listed in that step to their hard stops together (Diagram 3).
5. Once both ends ("flex" and "extend") of a joint are measured, the ratio = motor position difference / joint angle difference (joint angles from `joint_roms` in config).
6. **calibration.yaml is written after every step**, so an interrupted run keeps the work already done.
7. Joints with both ends measured return to 0° (50 segments, 10 ms each).
8. At the end the current ceiling goes back to 300 mA, and disconnect turns torque off servo by servo.

---

## 4. Diagram 3: one calibration step expanded (step 11: index and middle MCP flex)

```mermaid
sequenceDiagram
    autonumber
    participant PC as PC<br/>_drive_step()
    participant M1 as M7C 1<br/>index 7/8/9
    participant M2 as M7C 2<br/>middle 6/17/2
    participant T as Adapter boards ×2
    participant SA as Servos

    PC->>M1: Write 64 = 0 each (all torque off)
    M1-->>PC: reply
    PC->>M2: same
    M2-->>PC: reply
    PC-)M1: Sync Write 102 (drive current of this step)
    PC-)M2: Sync Write 102
    PC->>M1: Write 64 = 1, index MCP only (ID 8)
    M1-->>PC: reply
    PC->>M2: Write 64 = 1, middle MCP only (ID 17)
    M2-->>PC: reply
    PC->>M1: read start position (Fast Sync Read 126)
    M1-->>PC: reply
    PC->>M2: read start position
    M2-->>PC: reply

    loop until both motors have stopped, at most 30 s
        Note over PC: _set_motor_pos(relative) reads the current position first
        PC->>M1: Fast Sync Read 126
        M1->>T: pass-through
        T->>SA: DATA
        SA-->>T: position
        T-->>M1: RX
        M1-->>PC: reply
        PC->>M2: Fast Sync Read 126
        M2-->>PC: reply
        PC-)M1: Sync Write 116: ID 8 goal = current + 0.15 rad
        M1-)T: pass-through
        T-)SA: DATA, no reply
        PC-)M2: Sync Write 116: ID 17 goal = current + 0.15 rad
        Note over PC: sleep 0.1 ms, then read position and current again
        PC->>M1: Fast Sync Read 126
        M1-->>PC: position, current
        PC->>M2: Fast Sync Read 126
        M2-->>PC: position, current
        Note over PC: last 10 positions within 0.01 rad, hard stop reached<br/>more than 2 turns without stopping, give up this direction
    end

    PC->>M1: Write 64 = 0, torque off ID 8
    M1-->>PC: reply
    Note over PC: wait 50 ms for the tendon tension to release
    PC->>M1: read position
    M1-->>PC: recorded as the "flex" limit of ID 8
    PC->>M2: Write 64 = 0, torque off ID 17
    M2-->>PC: reply
    Note over PC: wait 50 ms
    PC->>M2: read position
    M2-->>PC: recorded as the "flex" limit of ID 17
```

Step by step:

1. All torque off, the drive current of this step written, then **only the motors of this step are switched on** (here ID 8 and ID 17). Other joints exert no force.
2. The start position is read once, to know how far the motor has turned.
3. Each round: read the current position, set the goal to current + 0.15 rad with a Sync Write, then immediately read position and current again. One round is 2 reads and 1 write, each going to every board.
4. Once the tendon is tight and the joint presses its mechanical stop, the current ceiling keeps the motor from turning and the position stops changing. When the last 10 reads are within 0.01 rad, that motor has reached its stop.
5. If it turns 2 full turns without meeting a stop, the tendon is slack or broken and this direction is abandoned.
6. At the stop, **torque goes off motor by motor, 50 ms wait, then the position is read**. This is the position with the tendon unloaded, not the position the motor was pulling to. It is recorded as this end's limit.
7. The next step (step 12) drives the same joints in the "extend" direction, after which the ratio can be computed.

---

## 5. Time estimate

| Part | Estimate |
|---|---|
| Tension winding | until the motors stall, at most 20 s per pass, two passes |
| Tension ramp-down + pull + settle | about 1 + 1.5 + 0.5–5 s |
| Tension hold | up to the person, ends with Ctrl+C |
| One calibration step | 3 exchanges × each board per round, plus 10 rounds after the stop. Slacker tendons and longer travel take longer, at most 30 s |
| Full-hand calibration, 16 steps | tens of seconds to a few minutes. With 2 boards, only about 6 steps for index and middle |

USB round trip not measured. Measure the real round time with `tools/orca/bus_timing.py`.

---

## 6. Problems found

1. **Calibration drives the fingers at 910 mA, not 300 mA.** Finger motors are driven at their own ceiling, and `calibration_current: default` in config does not change that (same in `48a3856` and `e7a8540`). That is 3 times the usual 300 mA, so tendons, stops and spools carry more force and the motors run hotter. Tensioning and calibration have already passed on this hand, so the structure handles it, but watch worn tendons.
2. **The tension hold also runs at a 910 mA ceiling, for as long as the person takes.** If a joint is stuck away from its goal during the hold, the motor keeps pushing at close to 910 mA, heats up and may trip its overload protection. Tighten the tendons promptly and do not leave the hand in this phase.
3. **Calibration slows down badly when a board drops out.** Each round reads twice. Without an answer every read waits about 34 ms for the timeout and then retries. Detecting the stop needs 10 rounds in a row, so the 30 s limit is easily used up and the limit of that step is not recorded. Run `check_buses.py` before calibrating to confirm every board is online.
4. **A dropout does not stop anything immediately.** Calibration and tensioning only turn torque off on Ctrl+C or at the end. If a board drops out midway, that finger's servos keep their last goal and current.

## 7. Assumptions and open points

| Item | Status |
|---|---|
| orca_core version | Drawn from `48a3856`. `e7a8540` uses the same drive current (910 mA) and raises the ceiling during the tension hold the same way. Other details may differ slightly |
| Finger drive current 910 mA | From source: `max_current_ma = 910` for the XC330-T288. Not confirmed on hardware |
| Calibration steps | From the left-hand v2 config.yaml, 16 steps |
| M7C pass-through firmware, USB round trip | Same as section 8 of [Robot_Hand_Communication_Sequence.md](Robot_Hand_Communication_Sequence.md) |
