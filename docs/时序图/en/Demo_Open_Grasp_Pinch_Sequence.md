# Demo Sequence Diagram: Open → Power Grasp → Pinch (main_demo.py)

Subject: the official orca_core demo `examples/main_demo.py` (checked against `48a3856`), running on 6 M7C boards through the multi-bus router `MultiBusClient`. Default motion: **open_hand → power_grasp → pinch → back to neutral**, repeated 3 times.

Command (inside the orca_core folder):

```bat
uv run python examples\main_demo.py %CFG%
```

The arrows follow the same rules as [Robot_Hand_Communication_Sequence.md](Robot_Hand_Communication_Sequence.md) (section 0): solid filled head = request, dashed = return/reply, solid open head = send without waiting for a reply (Sync Write). The bytes and TXEN timing inside one "PC → M7C → adapter board → servo" exchange are in Diagram 1 of that document. Connect and initialization are in its Diagrams 2 and 3 and are not repeated here.

---

## 1. Key parameters

| Item | Default | Source |
|---|---|---|
| Cycles | 3 | `main_demo.py --cycles 3` |
| Interpolation steps per pose | 8 steps (9 points including the start) | `--num-steps 8` |
| Time between steps | 20 ms | `--step-size 0.02` |
| Pose definition | Each joint = a fraction of its range of motion (ROM) | `main` in `orca_core/data/demo_poses.yaml` |
| Wait after returning to neutral | Moving and position checked every 20 ms, at most 5 s, arrived when error < 0.06 rad | `wait_for_motion_complete(timeout=5, poll_interval=0.02)` |
| Wait after torque off | 0.1 s | `MOTOR_TORQUE_DISABLE_SETTLE_S` |
| Servo bus | 1 Mbps, Return Delay 20 µs | `buses.yaml`, orca_core |

The three poses (`demo_poses.yaml`, fractions of the joint range: 0 = joint minimum, 1 = joint maximum):

| Joint | open_hand | power_grasp | pinch |
|---|---|---|---|
| Index MCP / PIP | 0.15 / 0.10 | 0.85 / 0.90 | 0.70 / 0.75 |
| Middle MCP / PIP | 0.15 / 0.10 | 0.85 / 0.90 | 0.30 / 0.20 |
| Ring, pinky MCP / PIP | 0.15 / 0.10 | 0.85 / 0.90 | 0.20 / 0.15 |
| Thumb CMC / abd / MCP / DIP | 0.70 / 0.80 / 0.85 / 0.75 | 0.35 / 0.55 / 0.20 / 0.85 | 0.45 / 0.65 / 0.40 / 0.75 |
| Wrist | 0.30 | 0.55 | 0.45 |

Joints not listed in a pose stay at neutral. Servos without a board (boards 3–6 are not wired yet) are treated as unplugged and skipped.

---

## 2. Diagram 1: the whole demo (function level)

The PC is split into three columns (demo script, `OrcaHand`, `MultiBusClient`), plus three hardware columns. Each arrow in the "M7C 1–6" column stands for boards 1→6 in `buses.yaml` order, one after another. Diagram 2 expands it.

```mermaid
sequenceDiagram
    autonumber
    actor U as Operator
    participant D as main_demo.py<br/>+ demo_runner.py
    participant H as OrcaHand<br/>hardware_hand.py
    participant MB as MultiBusClient
    participant M as M7C 1–6
    participant T as Adapter boards ×6
    participant SA as Servos ×17

    U->>D: uv run python examples\main_demo.py %CFG%
    D->>H: create_hand_from_args()<br/>read config.yaml, calibration.yaml
    H-->>D: OrcaHand object (not connected yet)

    D->>H: connect_hand() → connect()
    H->>MB: port = multibus, find COM ports, connect each board
    MB->>M: Ping, Fast Sync Read probe, read error status
    M->>T: pass-through
    T->>SA: DATA
    SA-->>T: status
    T-->>M: RX
    M-->>MB: reply
    MB-->>H: present IDs per board
    H-->>D: success = True (torque untouched, hand still)
    Note over D,H: settle_hardware_version()<br/>version written in config is used directly, no bus traffic

    D->>H: init_joints()
    H->>MB: torque on, mode 5, current limit 300 mA
    MB->>M: Write 64 / Sync Write 11 / Sync Write 102
    M-->>MB: only the individual Writes reply
    alt calibration.yaml incomplete
        H->>H: calibrate(): drive every joint to its hard stops (risky, see section 5)
    end
    H->>MB: neutral: 1 read + 50 Sync Writes, 10 ms each
    MB-)M: Goal Position
    H->>MB: wait until arrived (wait_for_motion)
    MB-->>H: all arrived
    H-->>D: initialization done

    D->>D: run_demo(): pose_from_fractions()<br/>turn the 3 poses' fractions into joint angles
    loop 3 cycles
        D->>H: set_joint_positions(open_hand, 8 steps, 20 ms)
        H->>MB: read current position once (interpolation start)
        MB-->>H: 17 positions
        loop 9 points, sleep 20 ms between points
            H->>MB: write_desired_pos()
            MB-)M: one Sync Write 116 per board
            M-)T: pass-through
            T-)SA: DATA, no reply
        end
        H-->>D: returns (does not wait for the servos to arrive)
        D->>H: set_joint_positions(power_grasp, 8 steps, 20 ms)
        Note over H,SA: same as above: 1 read + 9 writes
        H-->>D: returns
        D->>H: set_joint_positions(pinch, 8 steps, 20 ms)
        Note over H,SA: same as above
        H-->>D: returns
        D->>H: set_neutral_position(8 steps, 20 ms)
        Note over H,SA: 1 read + 9 writes
        H->>MB: _settle_neutral_move() → wait_for_motion()
        loop every 20 ms until all arrived or 5 s
            MB->>M: Fast Sync Read 122 Moving + Fast Sync Read 126 position
            M-->>MB: reply
        end
        MB-->>H: arrived (timeout only logs a warning)
        H-->>D: returns
    end

    alt normal end or Ctrl+C
        D->>H: shutdown_hand() → stop_task(), disconnect()
        H->>MB: disable_torque()
        loop every board, every ID
            MB->>M: Write 64 = 0
            M->>T: pass-through
            T->>SA: DATA
            SA-->>T: status
            T-->>M: RX
            M-->>MB: reply
        end
        H->>H: sleep 0.1 s, close all COM ports
        H-->>D: disconnect() -> success
        D-->>U: print result, exit
    end
```

Step by step:

1. The operator runs `main_demo.py` inside the orca_core folder, followed by the path of their own `config.yaml`.
2. `create_hand_from_args()` reads the config and the `calibration.yaml` next to it and builds an `OrcaHand`. No serial port is opened yet.
3. `connect()`: because of `port: multibus`, `MultiBusClient` takes over, finds the COM ports, pings and probes each board (Diagram 2 of the other document). Torque is left as it was, so the hand does not move.
4. `settle_hardware_version()`: a version written in config is used directly. With port `multibus` it finds no official ORCA controller board and sends nothing.
5. `init_joints()`: torque on, mode 5, current limit, then move to neutral and wait for arrival (Diagram 3 of the other document).
6. **If `calibration.yaml` is incomplete, this step runs a full calibration automatically** (driving joints to their hard stops). Calibrate before running the demo.
7. `run_demo()` turns the fractions of the three poses into joint angles (`joint min + fraction × range`) and clamps them to the joint limits.
8. Each pose is one `set_joint_positions()` call: read all positions once as the start, then write 9 points with a 20 ms sleep between them.
9. **A pose returns as soon as it is written, without waiting for the servos to arrive**, and the next pose starts immediately. Only the move to neutral waits for arrival.
10. After neutral, Moving (address 122) and position are read every 20 ms until all servos have stopped within 0.06 rad of the goal. After 5 s it only logs a warning.
11. One cycle is done. It runs 3 times.
12. At the end or on Ctrl+C, `shutdown_hand()` runs: torque off servo by servo (each must reply), wait 0.1 s, close all COM ports.

---

## 3. Diagram 2: one pose expanded to 6 boards (power_grasp)

With `parallel: false` (the default), boards 1→6 take turns.

```mermaid
sequenceDiagram
    autonumber
    participant PC as PC<br/>OrcaHand + MultiBusClient
    participant M1 as M7C 1<br/>index 7/8/9
    participant M2 as M7C 2<br/>middle 6/17/2
    participant M3 as M7C 3<br/>ring 5/4/3
    participant M4 as M7C 4<br/>pinky 14/15/16
    participant M5 as M7C 5<br/>thumb 13/12/11
    participant M6 as M7C 6<br/>wrist+CMC 1/10
    participant T as Adapter boards ×6
    participant SA as Servos ×17

    Note over PC: set_joint_positions(power_grasp)<br/>clamp → _linear_waypoints_to()<br/>get_joint_position() for the start point
    PC->>M1: Fast Sync Read 126 (17 bytes)
    M1->>T: pass-through
    T->>SA: DATA of board 1
    SA-->>T: 50 bytes
    T-->>M1: RX
    M1-->>PC: index positions
    PC->>M2: Fast Sync Read 126
    M2->>T: pass-through
    T->>SA: DATA of board 2
    SA-->>T: 50 bytes
    T-->>M2: RX
    M2-->>PC: middle positions
    PC->>M3: Fast Sync Read 126
    M3-->>PC: ring positions (middle nodes as above)
    PC->>M4: Fast Sync Read 126
    M4-->>PC: pinky positions
    PC->>M5: Fast Sync Read 126
    M5-->>PC: thumb positions
    PC->>M6: Fast Sync Read 126 (2 IDs)
    M6-->>PC: wrist and CMC positions
    Note over PC: joint angle to motor position (_joint_to_motor_pos, uses calibration)<br/>9 waypoints, point 0 = current position

    loop points 0…8 (sleep 20 ms between points)
        Note over PC: _set_motor_pos() → write_desired_pos()
        PC-)M1: Sync Write 116 × 7/8/9 (29 bytes)
        M1-)T: pass-through
        T-)SA: DATA of board 1
        PC-)M2: Sync Write 116 × 6/17/2
        M2-)T: pass-through
        T-)SA: DATA of board 2
        PC-)M3: Sync Write 116 × 5/4/3
        M3-)T: pass-through
        T-)SA: DATA of board 3
        PC-)M4: Sync Write 116 × 14/15/16
        M4-)T: pass-through
        T-)SA: DATA of board 4
        PC-)M5: Sync Write 116 × 13/12/11
        M5-)T: pass-through
        T-)SA: DATA of board 5
        PC-)M6: Sync Write 116 × 1/10 (24 bytes)
        M6-)T: pass-through
        T-)SA: DATA of board 6
    end
    Note over SA: each servo chases the new goal in mode 5<br/>no more force above 300 mA (this limits grip force on an object)
    Note over PC: back to demo_runner, the next pose pinch starts at once
```

Step by step:

1. The goal angles are clamped to the joint limits, then all positions are read once as the start point. The read goes board by board, one Fast Sync Read round trip each (about 0.7 ms on the wire, plus USB).
2. The calibration converts joint angles into motor positions, and 9 points are spaced evenly between start and goal.
3. For each point, every board gets one Sync Write (address 116, goal position). Servos do not reply.
4. Points are 20 ms apart, so one pose takes about 8 × 20 ms = 160 ms plus 1 read and 9 rounds of writes.
5. The call returns after the last point while the servos are still moving. The next pose starts from a "half-way" position.
6. When grasping an object, mode 5 caps the current at 300 mA, so the finger stops at the object's surface instead of pressing on.

---

## 4. Time budget per cycle (estimate)

| Part | Contents | Estimate |
|---|---|---|
| One pose | 1 read (6 boards) + 9 writes (6 boards each) + 8 × 20 ms | about 0.17–0.2 s |
| Three poses | | about 0.5–0.6 s |
| Back to neutral | Same as one pose + waiting for arrival (2 reads × 6 boards every 20 ms) | 0.2 s + the servos' real travel time (at most 5 s) |
| One cycle | | about 1 s, mostly waiting for neutral |

USB round trip not measured. The estimate assumes under 1 ms per board per exchange. Measure the real value with `tools/orca/bus_timing.py`.

---

## 5. Problems found

1. **No waiting between the three poses.** The official demo gives each pose only about 0.17 s before sending the next one. The servos are usually redirected before they arrive, so the hand "slides through" the poses and only stops at neutral. To make every pose complete, use `--num-steps 50` (about 1 s per pose), or add `sleep(0.5)` after each move as `two_finger_demo.py` does.
2. **No calibration means automatic hard-stop calibration.** `init_joints()` runs a full calibration when `calibration.yaml` is incomplete. With multiple buses only the connected fingers are calibrated, but it is still better to run `scripts\calibrate.py` on its own first. `two_finger_demo.py` refuses to run without calibration, which is safer.
3. **No stop on dropout.** If a board drops out during the demo, reads time out (about 34 ms, a few times), writes are still sent, the other fingers keep moving, and the script does not stop by itself. Ctrl+C stops it and goes through torque off.
4. **The 6 boards do not move at exactly the same time.** The 6 Sync Writes of one point are sent board by board, a few milliseconds apart. Invisible to the eye, but "arriving together" across fingers is not strictly synchronous.

## 6. Assumptions and open points

| Item | Status |
|---|---|
| "The open / close / grasp code" | Drawn for the official orca_core `examples/main_demo.py` (default open-close-pinch). If `tools/orca/multibus/two_finger_demo.py` (two-finger open/close) was meant, a separate diagram can be added |
| orca_core version on the user's PC | Drawn from `48a3856`. `main_demo.py` in `e7a8540` has the same flow, details may differ |
| Servo profile (velocity, acceleration) | Not confirmed whether a trajectory profile is set during the demo, so "not arriving" is an inference |
| M7C pass-through firmware, USB round trip | Same as section 8 of the other document |
