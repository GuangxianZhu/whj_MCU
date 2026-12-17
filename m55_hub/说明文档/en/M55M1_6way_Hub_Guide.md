# M55M1 6-way Hub: Functions, Communication, Sequences, Operation

In one sentence: the PC uses a single USB cable to the M55M1. The M55M1 drives 5 KM1M7C boards (called M7C below) over 5 UARTs, and each M7C passes the bytes through to 3 Dynamixel servos: 15 servos in total (the whole hand except the wrist). The M55M1 can forward the PC's packets unchanged (phase 1), and it can also play poses by itself when a button is pressed, with no PC (phase 2).

## 0. Overview

```mermaid
flowchart LR
    PC["PC<br/>orca_core / test scripts"] -- "USB virtual COM<br/>UART0 115200" --> M55["M55M1<br/>hub + motion player<br/>BTN0 / BTN1"]
    M55 -- "UART1 1 Mbps" --> B0["M7C board 0<br/>index 7 8 9"]
    B0 --> LS0["LS level shifter<br/>+ TTL half-duplex"]
    LS0 --> S0["servo ×3"]
    M55 -- "UART7" --> B1["M7C board 1<br/>middle 6 17 2"]
    B1 --> LS1["LS level shifter<br/>+ TTL half-duplex"]
    LS1 --> S1["servo ×3"]
    M55 -- "UART3" --> B2["M7C board 2<br/>ring 5 4 3"]
    B2 --> LS2["LS level shifter<br/>+ TTL half-duplex"]
    LS2 --> S2["servo ×3"]
    M55 -- "UART4" --> B3["M7C board 3<br/>pinky 14 15 16"]
    B3 --> LS3["LS level shifter<br/>+ TTL half-duplex"]
    LS3 --> S3["servo ×3"]
    M55 -- "UART5" --> B4["M7C board 4<br/>thumb 13 12 11"]
    B4 --> LS4["LS level shifter<br/>+ TTL half-duplex"]
    LS4 --> S4["servo ×3"]
    M55 -. "UART6 (off)" .-> B5["M7C board 5<br/>wrist 1 + 10"]
    B5 -.-> LS5["LS level shifter<br/>+ TTL half-duplex"]
    LS5 -.-> S5["servo ×2"]
```

| Item | Status (2026-12-15) |
|---|---|
| Phase 1: PC (orca_core) controls the hand through the M55 | Passed on the real hand (12-14) |
| Phase 2: buttons on the M55 board play poses; pose table built into the firmware; no PC software after power-on | Accepted on the real hand (12-15) |
| Phase 3: pose table kept in the M55 flash; changing the table needs no Keil | **Not done.** Code and simulator tests exist; never run on the real board |
| Wrist line (board 5, servos 1 and 10) | Switched off in the firmware (`HUB_BUS_MASK = 0x1F`) |
| M7C firmware | Unchanged: the existing byte-by-byte pass-through |

### 0.1 System state machine (overview)

```mermaid
flowchart TB
    subgraph PC["PC: prepares the data"]
        P1(["measure how far each joint of this hand can move<br/>(calibration)"]) --> P2(["turn the 3 hand shapes open / grasp / pinch<br/>into a target position for every servo<br/>(position table)"])
        P2 --> P3(["send this position table to the M55"])
    end
    N0["Note: calibration = bend each finger slowly all the way, then straighten it all the way<br/>and write down both end positions of every servo, that is its range"]:::note
    N1["Note: the position table is like a cheat sheet<br/>for each hand shape, where each of the 15 servos should go<br/>every hand differs, so measure first, then convert"]:::note
    P1 -.- N0
    P2 -.- N1
    subgraph M55["M55M1 (main board): remembers the table, moves the hand on a button"]
        M1(["power on<br/>load the stored position table"]) --> M2(["waiting<br/>for a button press"])
        M2 -- "button pressed" --> M3(["move the hand<br/>first check where each servo is and that it is OK<br/>then turn step by step to the target"])
        M3 -- "done, or something wrong so no move" --> M2
    end
    subgraph M7C["M7C ×5 (adapter boards): pass everything through"]
        C1(["pass through<br/>no decisions"])
    end
    subgraph SV["Servos ×15 (motors): actually move the hand"]
        S1(["no force, hand is limp"]) -- "start applying force" --> S2(["turn to the target<br/>and hold it with force"])
        S2 -- "stop applying force" --> S1
    end
    P3 -- "send the position table" --> M2
    M2 -. "reply: received" .-> P3
    M3 -- "ask position / send move command" --> C1
    C1 -- "via level shifter LS + TTL half-duplex line" --> S2
    SV -. "answer: current position" .-> C1
    C1 -. "passed back" .-> M3
    classDef note fill:none,stroke:none,color:#555,text-align:left
```

Solid = sent, dashed = answer. Only "ask position" gets an answer, the servos do not answer a "send move command". Details: each step of moving the hand is in 8.3, each message in the sequence diagrams of section 3.

## 1. What the M55M1 does

| # | Function | What it does | File | Phase |
|---|---|---|---|---|
| 1 | 6-way forwarding | Reads the first byte (board number) of every frame from the PC and sends the Dynamixel packet behind it out on that board's UART; puts the board number in front of every packet coming back and sends it to the PC | `hub.c` | 1 |
| 2 | Packet framing | Cuts packets by the length field in the Dynamixel header; drops PC packets with a wrong CRC; drops and counts bytes that are not a packet; drops a half packet after 5 ms of silence | `hub.c` | 1 |
| 3 | Self status and counters | Board number `F0` = ask the M55 itself: version, packets forwarded per line, junk bytes, CRC errors, lost bytes, motion state | `hub.c` | 1 |
| 4 | Found by the PC automatically | Answers a Ping to `F0`; the PC script uses this to find the M55 among all COM ports | `hub.c` + PC `m55hub.py` | 1 |
| 5 | Pose table | Target positions of 15 motors × 3 poses (open, grasp, pinch), plus each motor's control mode, current limit and calibrated ends | `motion.c`, `pose_table.h` | 2 |
| 6 | Motion player | Reads the present positions, then moves one small step every 20 ms; 1 s to arrive by default | `motion.c` | 2 |
| 7 | Checks before a move | Every servo answers, its control mode matches the table, its position is inside the calibrated range (with whole-turn correction, same rule as orca_core). If one check fails, not a single servo is written | `motion.c` | 2 |
| 8 | Buttons | BTN0 (PI11): grasp ⇄ open; BTN1 (PH1): pinch ⇄ open. Ignored for 1 s after power-on; must be seen released first | `main.c`, `motion.c` | 2 |
| 9 | No movement at power-on | At power-on it only loads the table built into the firmware and sends nothing to any board; only a button or a PC command makes the hand move | `hub.c`, `motion.c` | 2 |
| 10 | Owns the lines during a move | While a move runs, PC packets for the boards are dropped and counted (`pc_busy`); questions to the M55 itself (`F0`) are still answered | `hub.c` | 2 |
| 11 | Table in flash | Save / forget commands; read back from flash at power-on (CRC-32 checked) | `store.c` | 3 (not done) |

What the M55 does not do (still on the PC): calibration, conversion from pose to motor positions, setting the servos' control mode, arbitrary poses.

| LED | Meaning |
|---|---|
| Green PD5 blinks once a second | Program is running |
| Yellow PD6 on | Forwarding packets or playing a motion |

## 2. How the M55 and the M7C communicate

### 2.1 Wiring

| Board | Finger | M55 UART | M55 TX pin | M55 RX pin | Header | Servo IDs |
|---|---|---|---|---|---|---|
| 0 | index | UART1 | D1 (PB3) | A0 (PB6) | NU4 / NU3 | 7, 8, 9 |
| 1 | middle | UART7 | J7.7 (PE3) | J7.8 (PE2) | J7 | 6, 17, 2 |
| 2 | ring | UART3 | D3 (PC10) | D2 (PC9) | NU4 | 5, 4, 3 |
| 3 | pinky | UART4 | D9 (PI12) | D8 (PI13) | NU2 | 14, 15, 16 |
| 4 | thumb | UART5 | J7.3 (PE7) | J7.4 (PE6) | J7 | 13, 12, 11 |
| 5 (off) | wrist + thumb base | UART6 | D5 (PC12) | D4 (PC11) | NU4 | 1, 10 |
| PC | — | UART0 | PB13 | PB12 | on-board Nu-Link virtual COM | — |

| Item | Value |
|---|---|
| Wires per line | 3: M55 TX → M7C RX, M55 RX ← M7C TX, GND ↔ GND (grounds of all boards tied together) |
| M55 ↔ M7C ↔ servos | 1 Mbps, 8N1 (1 byte = 10 µs), `BUS_BAUD` in `main.c` |
| PC ↔ M55 | 115200, 8N1; `PC_BAUD` in `main.c` must equal `M55HUB_BAUD` on the PC |
| Behind the M7C | M7C pass-through → level shifter (3.3 V ⇄ 5 V) → single-wire TTL half-duplex → 3 servos |
| Logic level | 3.3 V UART |

### 2.2 Frame format

PC ↔ M55, the same in both directions: **1 byte board number + 1 unmodified Dynamixel Protocol 2.0 packet**. Between the M55 and the M7C it is the plain Dynamixel packet, without the board number.

```
PC    → M55   : 00 | FF FF FD 00 07 03 00 01 19 36
                board  `-- Dynamixel packet (Ping servo 7) --'
M55   → brd 0 : FF FF FD 00 07 03 00 01 19 36             (board number removed, sent on UART1)
brd 0 → M55   : FF FF FD 00 07 07 00 55 00 C4 04 34 36 B2  (servo reply, passed through by the M7C)
M55   → PC    : 00 | FF FF FD 00 07 07 00 55 00 C4 04 34 36 B2
                which board it came from
```

| Field | Bytes | Content |
|---|---|---|
| Board number CH | 1 | `00`–`05` = M7C board 0–5; `F0` = the M55 itself (only on the PC ↔ M55 link) |
| Header | 4 | `FF FF FD 00` |
| ID | 1 | Servo ID; `FE` = broadcast; `F0` when talking to the M55 itself |
| LEN | 2 | Little-endian, number of bytes from the instruction to the CRC |
| Instruction INST | 1 | `01` Ping, `02` Read, `03` Write, `82` Sync Read, `83` Sync Write, `55` Status (reply); `A0`–`A7` are the M55's own commands |
| Parameters | LEN − 3 | Depend on the instruction; multi-byte values are little-endian |
| CRC | 2 | Dynamixel 2.0 CRC-16, little-endian |

The PC side `m55hub.py` adds the board number automatically from `buses.yaml` (which servo IDs are on which board); the user never types it.

### 2.3 The M55's own commands (board number `F0`)

| INST | Name | Parameters | The M55 answers |
|---|---|---|---|
| `01` | Ping / status | none | Version, counters, motion state (table 2.4) |
| `A0` | SET_MOTORS motor table | `n`, then n × 13 bytes: `board, ID, current limit (2), control mode, calibrated low end (int32), calibrated high end (int32)` | `55 error` |
| `A1` | SET_POSE one pose | `pose, n`, then n × int32 target positions (same order as the motor table) | `55 error` |
| `A2` | PLAY | `pose, duration low, duration high` (ms) | `55 error` (0 = started; the move runs after the answer) |
| `A3` | STOP | none | Stops where it is |
| `A4` | TORQUE_OFF | none | Torque off on every motor in the table |
| `A5` | BUTTON | `0` or `1` | Same as pressing the button on the board |
| `A6` | SAVE (phase 3) | none | Writes the table to flash and compares the read-back |
| `A7` | FORGET (phase 3) | none | Erases the table in flash |

Pose numbers: `0` open, `1` grasp, `2` pinch.

Real bytes (PC → M55):

| Action | Bytes |
|---|---|
| Ask status | `F0 FF FF FD 00 F0 03 00 01 32 1A` |
| Play grasp in 1000 ms | `F0 FF FF FD 00 F0 06 00 A2 01 E8 03 EC F9` |
| Press BTN0 | `F0 FF FF FD 00 F0 04 00 A5 00 55 06` |
| Torque off | `F0 FF FF FD 00 F0 03 00 A4 EC 19` |
| M55 answers "accepted" | `F0 FF FF FD 00 F0 04 00 55 00 5A A6` |

### 2.4 Status reply (parameters of the answer to Ping `F0`)

| Offset | Bytes | Content |
|---|---|---|
| 0 | 1 | Error byte (always 0) |
| 1 | 1 | Firmware version: phase 1 = 2, phase 2 = 3, phase 3 = 4 |
| 2 | 1 | Number of boards (6) |
| 3 | 2 | Junk bytes from the PC |
| 5 | 2 | Frames from the PC with a wrong CRC (dropped) |
| 7 | 6 × 10 | 5 counters per board, 2 bytes each: packets to the board, packets back to the PC, junk bytes, CRC errors, lost bytes |
| 67 | 1 | Boards switched on (bit n = board n, now `1F`) |
| 68 | 5 | Motion: state (0 idle / 1 waiting for PC to go quiet / 2 reading / 3 moving), last error, poses loaded (bit mask), number of motors, current pose (`FF` = unknown) |
| 73 | 2 | PC packets dropped during moves |
| 75 | 1 | Phase 3 only: bit 0 = a table is in flash, bit 1 = the table was loaded from flash at this power-on |

Counters stop at `0x7FFF`; they do not wrap.

### 2.5 Error codes (error byte of an answer, or "last error" in the status)

| Code | Meaning | Did the hand move? |
|---|---|---|
| 0 | OK | — |
| 1 | No table, or this pose was never downloaded | No |
| 2 | The PC kept talking to the boards for 500 ms; never quiet | No |
| 4 | Malformed command | No |
| 5 | The previous move is still running | No |
| 6 | A motor is outside its calibrated range (still outside after whole-turn correction) | No |
| 7 | A servo's control mode does not match the table | No |
| 8 | Flash write failed (phase 3) | No |
| `10`+N | Board N did not answer the control mode read (asked 3 times) | No |
| `20`+N | Board N did not answer the position read (asked 3 times) | No |
| 3 | Only from firmware older than 12-14 ("a servo did not answer") | No |

### 2.6 Servo registers used by the M55 (Dynamixel X-series control table)

| Address | Name | Length | How the M55 uses it |
|---|---|---|---|
| 11 | Operating Mode | 1 | Sync Read, compared with the table |
| 64 | Torque Enable | 1 | Sync Write 1 / 0 |
| 102 | Goal Current | 2 | Sync Write, before a move |
| 116 | Goal Position | 4 | Sync Write, one step every 20 ms |
| 132 | Present Position | 4 | Sync Read, before a move |

Position unit: 4096 = one full turn of the motor.

### 2.7 Timeouts and retries

| Where | Rule | Value | Setting |
|---|---|---|---|
| M55 receiving | A half packet silent this long is dropped | 5 ms | `HUB_GAP_MS` |
| Before a move | Wait until the PC stops sending to the boards | quiet 20 ms; wait at most 500 ms, else error 2 | `MOTION_QUIET_MS`, `MOTION_WAIT_PC_MS` |
| Control mode / position read | One board at a time (board 0 → 4), wait per try | 50 ms | `MOTION_READ_MS` |
| Same | Ask again if no answer, at most | 3 times, then error `10+N` / `20+N`, no servo written | `MOTION_READ_TRIES` |
| Same | After a board's last answer, wait before the next packet | 5 ms | `MOTION_GAP_MS` |
| Moving | Time per step; steps = duration / 20 ms | 20 ms | `MOTION_STEP_MS` |
| Buttons | Sampled every 10 ms; 3 pressed samples in a row = 1 press; 10 released samples first | 10 ms × 3 | `MOTION_BTN_*` |
| PC: M55 status | Wait for the answer | 0.2 s | `m55hub.py hub_status` |
| PC: M55 command | Wait for the answer | 0.3 s (SAVE 3 s) | `m55hub.py command` |
| PC: finding the M55 | One question per COM port | 0.3 s | `find_hub` |
| PC: `check` reading one register | Wait for the answer | 0.1 s | `m55_poses.py` |
| PC: orca_core through the M55 | Same as with the M7C connected directly: DynamixelSDK's timeout, a failed read retried once | — | orca_core unchanged |

Writes (current, torque, goal position) are Sync Writes: the servos send no reply, the M55 sends them to the 5 boards at once, and there is no retry.

## 3. Sequence diagrams

Solid arrow = request, dashed arrow = reply. Sources: the mermaid in this file (rendered by GitHub), `M55M1_6way_Hub_Sequence.drawio` (editable in draw.io), and the PDF in `pdf/`.

### 3.1 Power-on

```mermaid
sequenceDiagram
    participant BTN as Buttons BTN0/1
    participant M55 as M55M1
    participant M7C as M7C ×5
    participant SA as Servos ×15
    Note over M55: Power-on: clocks, pins, UART0 115200<br/>UART1/7/3/4/5 1 Mbps, receive by interrupt
    Note over M55: hub_init: load pose_table.h built into the firmware<br/>(same checks as a PC download, a failing table is not used)
    Note over M55,SA: Nothing is sent to any board, torque stays off, the hand does not move
    Note over M55: Green LED blinks once a second
    BTN->>M55: Pressed within 1 s of power-on
    Note over M55: Ignored (a button must also be seen released first)
```

### 3.2 PC finds the M55 and asks its status

```mermaid
sequenceDiagram
    participant PC as PC script<br/>m55hub.py
    participant COM as Other USB serial ports
    participant M55 as M55M1
    PC->>COM: F0 + Ping (ID F0)
    Note over COM: Does not understand, no answer (0.3 s timeout)
    PC->>M55: F0 + Ping (ID F0)
    M55-->>PC: F0 + Status: version, counters, motion state
    Note over PC: Prints "M55M1 found on COMx"<br/>and uses that port from then on
```

### 3.3 Phase 1: orca_core reads and writes servos through the M55

```mermaid
sequenceDiagram
    participant ORCA as PC orca_core<br/>+ m55hub.py
    participant M55 as M55M1
    participant B0 as M7C board 0
    participant SA as Servos 7 8 9
    Note over ORCA: buses.yaml: index = m55:0@auto<br/>The SDK thinks it uses an ordinary COM port
    loop Once per board (board 0 → 4, parallel: false)
        ORCA->>M55: 00 + Sync Read present position (ID 7 8 9)
        M55->>B0: Board number removed, UART1 1 Mbps
        B0->>SA: Pass-through, level shifter, TTL half-duplex
        SA-->>B0: 3 Status packets
        B0-->>M55: Pass-through
        M55-->>ORCA: 00 put in front of each packet
    end
    ORCA-)M55: 00 + Sync Write goal position
    M55-)B0: Forwarded
    B0-)SA: Pass-through (servos send no reply)
    Note over ORCA,SA: Measured on the real hand: one read of 15 servos, median 78 ms (stress)
```

### 3.4 Download the pose table / build it into the firmware (PC present, done once)

```mermaid
sequenceDiagram
    participant USER as Operator
    participant PC as PC<br/>m55_poses.py + orca_core
    participant M55 as M55M1
    participant SA as M7C + servos
    USER->>PC: download config.yaml
    PC->>SA: orca_core connects: control mode, current limit, torque on (forwarded by the M55)
    Note over SA: Hand becomes stiff, does not move
    Note over PC: Calibration turns the 3 poses into motor positions<br/>minus the whole-turn offset, saved in m55_poses_saved.json
    PC->>SA: Read back control mode and current limit
    PC->>M55: F0 + A0 SET_MOTORS (15 rows × 13 bytes)
    M55-->>PC: 55 error 0
    loop 3 poses
        PC->>M55: F0 + A1 SET_POSE
        M55-->>PC: 55 error 0
    end
    Note over M55: Table is in RAM, lost at power-off
    USER->>PC: make-header --mirror --trim ...
    Note over PC: Writes pose_table.h (same bytes as the A0/A1 commands above)
    USER->>M55: Keil Rebuild + Download
    Note over M55: Table is in the firmware, kept over power-off
```

### 3.5 Play one pose (`play grasp`, phase 2)

```mermaid
sequenceDiagram
    participant PC as PC<br/>m55_poses.py
    participant M55 as M55M1
    participant M7C as M7C boards 0–4<br/>→ servos ×15
    PC->>M55: F0 + A2 PLAY(grasp, 3000 ms)
    M55-->>PC: 55 error 0 (accepted)
    Note over M55: State 1: wait until the PC is quiet towards the boards for 20 ms
    loop Board 0 → 4, one at a time (wait 50 ms per try, at most 3 tries)
        M55->>M7C: Sync Read address 11 (control mode)
        M7C-->>M55: 3 Status packets
        Note over M55: 5 ms after the last answer
    end
    loop Board 0 → 4
        M55->>M7C: Sync Read address 132 (present position)
        M7C-->>M55: 3 Status packets
    end
    alt Wrong mode / out of range / board does not answer
        Note over M55: Error 7 / 6 / 10+N, 20+N<br/>no servo written, hand does not move
    else All checks pass
        Note over M55: Whole-turn correction (same rule as orca_core)
        M55-)M7C: Sync Write address 102 current limit (all 5 boards at once)
        M55-)M7C: 20 ms later: Sync Write 116 goal = present position
        M55-)M7C: 20 ms later: Sync Write 64 torque on
        loop One step every 20 ms, 3000 / 20 = 150 steps
            M55-)M7C: Sync Write 116 goal position (linear interpolation)
        end
        Note over M55: Current pose = grasp, back to state 0
    end
    loop Every 50 ms until idle
        PC->>M55: F0 + Ping
        M55-->>PC: Status
    end
    Note over PC,M55: During the move, PC packets for the boards are dropped (pc_busy counter)
```

### 3.6 Buttons with no PC software (how phase 2 was accepted)

```mermaid
sequenceDiagram
    participant USER as Operator
    participant M55 as M55M1
    participant HAND as M7C + servos
    Note over USER,HAND: Everything powered off and on again, no program running on the PC
    Note over M55: Pose table loaded from the firmware
    USER->>M55: Press BTN0 (3 samples in a row = 1 press)
    Note over M55: Hand now = open / unknown → go to grasp
    M55->>HAND: Read mode, read position (as in 3.5)
    M55-)HAND: Current, goal, torque, then 50 steps in 1 s
    USER->>M55: Press BTN0 again
    Note over M55: Hand now = grasp → go to open
    M55-)HAND: Same, back to open
    USER->>M55: Press BTN1
    Note over M55: → pinch, press again → open
```

### 3.7 Check (`check`, read only, the hand does not move)

```mermaid
sequenceDiagram
    participant PC as PC<br/>m55_poses.py check
    participant M55 as M55M1
    participant SA as M7C + servos
    PC->>M55: F0 + Ping
    M55-->>PC: Version, motors in table, counters per line
    loop 15 motors, one at a time (wait 0.1 s each)
        PC->>M55: Board number + Read address 11 / 132 / 64 / 70
        M55->>SA: Forwarded
        SA-->>M55: Mode, position, torque, hardware error
        M55-->>PC: Board number added
    end
    Note over PC: Same rules as the M55<br/>prints each motor's % of its calibrated range and the nearest pose<br/>[ OK ] READY, or which motor blocks the move
```

## 4. What runs on the PC

The PC needs only Python 3 + pyserial (`pip install pyserial`). `download` also needs the orca_core environment and this hand's calibration file. The M55's COM port is found automatically (or `--port COM7`, or `set M55HUB_PORT=COM7`).

### 4.1 `hub_test.py`: check the lines (read only, the hand does not move)

Location: `m55_hub/1_phase1_pc_control/pc/`

| Command | Checks | Needs | Pass |
|---|---|---|---|
| `python hub_test.py status` | Is the M55 alive, version, counters | USB only | `hub firmware version 3` |
| `python hub_test.py loopback` | UART pins of each line (TX shorted to RX) | Jumper wires, no M7C | 5 lines OK |
| `python hub_test.py scan` | Which servo IDs are behind each M7C | M7C + servos | 15 IDs on 5 boards |
| `python hub_test.py stress` | Reads all servos 1000 times, counts failures | Same | `failed reads 0` |
| `python hub_test.py all` | status + scan + stress | Same | Same |

### 4.2 `m55_poses.py`: the only PC program of phase 2

Location: `m55_hub/2_phase2_buttons/pc/`

| Command | What it does | Does the hand move? | Sent to the M55 |
|---|---|---|---|
| `download <config.yaml>` | Uses orca_core and the calibration to make the pose table, sends it to the M55, saves a json | Torque on, no motion | A0, A1 |
| `download --from-file` | Sends the json saved last time again, without orca_core | No | A0, A1 |
| `make-header` | json → `pose_table.h`, to build into the firmware | No | nothing |
| `status` | M55 state: motors in table, current pose, last error | No | Ping |
| `check` | Reads every servo's mode, position, torque, hardware error; says whether a move is allowed | No | forwarded Reads |
| `play open/grasp/pinch --ms 3000` | Makes the M55 play one pose | Yes | A2 |
| `button 0` / `button 1` | Same as pressing BTN0 / BTN1 | Yes | A5 |
| `stop` | Stops a move midway | Stops | A3 |
| `torque-off` | Torque off, the hand goes limp | Relaxes | A4 |
| `save` / `forget` | Phase 3: put the table in / take it out of flash | No | A6 / A7 |

Options used for this hand (at acceptance on 12-15): `--mirror` (bending joints swapped within their calibrated range) and `--trim 7:-10` (index side-to-side joint moved 10 % towards the middle finger). `download`, `check` and `make-header` must use the same options.

### 4.3 `setup_orca.py`: switch orca_core to "through the M55"

Location: `m55_hub/1_phase1_pc_control/pc/`

| Command | What it does |
|---|---|
| `uv run python setup_orca.py <config.yaml>` | Copies `m55hub.py` into orca_core, updates `multibus_client.py` (5 extra lines), swaps `buses.yaml` for the M55 version; old files kept as `.bak` / `buses_6com.yaml` |
| Same with `--undo` | Back to 6 COM ports connected directly to the M7C boards |

After the switch, orca_core's own scripts (`neutral.py`, `manual_control.py`, `main_demo.py`) run through the M55 unchanged.

## 5. Where the software is and how to use it

### 5.1 Location

GitHub repository `GuangxianZhu/whj_MCU`, branch `main`, folder `m55_hub/`.

```
m55_hub/
├─ README.md                    entry point, progress table
├─ 说明文档/                     this document (Chinese), sequence drawio, PDF, PNG
│   └─ en/                      English version
├─ 0_virtual/                   no hardware: fake M55, fake M7C and fake servos on the PC
│   └─ Start-Virtual.bat        double-click for a menu
├─ 1_phase1_pc_control/
│   ├─ firmware/M55_Hub6/       main.c, hub.c, hub.h, hub_port.h
│   ├─ firmware/replace_TxRx_main/main.c   same code in one file (fallback)
│   └─ pc/                      m55hub.py, hub_test.py, setup_orca.py, buses_m55.yaml
├─ 2_phase2_buttons/            <- in use now
│   ├─ firmware/M55_Hub6_P2/    phase 1 files + motion.c, motion.h, pose_table.h
│   ├─ firmware/replace_TxRx_main/main.c
│   └─ pc/m55_poses.py
└─ 3_phase3_no_pc/              not done
    └─ firmware/M55_Hub6_P3/    phase 2 + store.c, store.h (also needs the BSP's fmc.c)
```

Each phase's firmware contains everything of the earlier phases: with the phase 2 firmware the PC can still control the hand through the M55.

### 5.2 Flashing (Keil, phase 2)

| Step | Action |
|---|---|
| 1 | Use the NuMaker-M55M1 BSP project `SampleCode\StdDriver\UART_TxRxFunction` (the copy that already downloads); rename its `main.c` to keep it |
| 2 | Copy `main.c, hub.c, hub.h, hub_port.h, motion.c, motion.h, pose_table.h` from `2_phase2_buttons/firmware/M55_Hub6_P2/` into that folder |
| 3 | Keil: right-click group User → Add Existing Files → `hub.c`, `motion.c` |
| 4 | Project → Rebuild all target files (0 Error) → Flash → Download |
| 5 | Green LED blinks once a second = running; `python hub_test.py status` shows `version 3` |

Fallback: use only `firmware/replace_TxRx_main/main.c` as `main.c`, and add no other file to the project.

### 5.3 Every-time procedure

| Step | Action | Pass |
|---|---|---|
| 1 | Power on (3.3 V and servo 12 V in either order), wait 3 s | Green LED blinks |
| 2 | Close orca_core and any serial terminal (a COM port can be used by one program only) | — |
| 3 | `python m55_poses.py status` | `motors in table: 15` |
| 4 | `python m55_poses.py check --mirror --trim 7:-10` | `[ OK ] READY` |
| 5 | `python m55_poses.py play open --ms 3000`, then grasp, open, pinch | Correct motions |
| 6 | Press BTN0, BTN1 | grasp / open; pinch / open |
| 7 | `python m55_poses.py torque-off`, power off | Hand relaxes |

Without a PC: after step 1 go straight to step 6.

After re-tensioning tendons or recalibrating: `download <config.yaml>` → `check` → `make-header` (same options) → reflash in Keil (step B3 of the phase 2 README).

### 5.4 One-click entry points

| Entry | What it does |
|---|---|
| `Start-M55Hub-Test.bat` in the repository root | Pulls the latest main from GitHub, makes a Python environment with pyserial, opens the test menu |
| `m55_hub/0_virtual/Start-Virtual.bat` | Practise the commands on the simulator, no hardware |
| Online demo https://guangxianzhu.github.io/whj_MCU/#pc | See PC ↔ board frames and the hand's motion in a browser |

## 6. Verification and limits

| Item | Status |
|---|---|
| Phase 1 orca_core through the M55: scan 15, stress 0 failures, open/close | Passed on the real hand |
| Phase 2 command play, buttons, power cycle with no PC software | Passed on the real hand |
| Checks before a move (wrong mode, out of range, no answer, button held at power-on) | Confirmed in the simulator that no motor moves; not deliberately triggered on the real hand |
| C firmware core vs. PC simulator | Byte-for-byte identical (automated tests) |
| Phase 3 flash read/write | Passed in the simulator only; never run on the real board |
| PC ↔ M55 at 1 Mbps | Not tried; 115200 now |
| Wrist line | Off; set `HUB_BUS_MASK` to `0x3F` to switch it on |
| The M55 knows only 3 fixed poses | Arbitrary poses and calibration still need orca_core on the PC |

## 7. Handover: where the software is, which hardware runs it, and in what order

### 7.1 Which software runs on which hardware

```mermaid
flowchart TB
    subgraph PCBOX["PC (Windows)"]
        KEIL["Keil MDK<br/>builds and flashes the M55 firmware"]
        PY["Python scripts<br/>hub_test.py / m55_poses.py / setup_orca.py"]
        ORCA["orca_core<br/>calibration, tension, pose conversion"]
    end
    subgraph M55BOX["NuMaker-M55M1"]
        FW["Phase 2 firmware<br/>main.c hub.c motion.c pose_table.h"]
    end
    subgraph M7CBOX["KM1M7C ×5"]
        PT["Pass-through firmware (unchanged, not in this repository)"]
    end
    LS["LS level shifter ×5<br/>(hardware, no software)"]
    SV["Dynamixel servo ×15<br/>(servo's own firmware)"]
    KEIL -- "USB (Nu-Link flashing)" --> FW
    PY -- "USB virtual COM 115200" --> FW
    ORCA -- "same USB virtual COM" --> FW
    FW -- "UART 1 Mbps ×5" --> PT
    PT --> LS --> SV
```

| Hardware | Software it runs | Where the software is | Owner |
|---|---|---|---|
| PC (Windows) | Keil MDK + NuMaker-M55M1 BSP | Keil install folder; BSP folder called `<BSP>` | — |
| PC | Python 3 + pyserial | `<whj_MCU>\m55_hub\1_phase1_pc_control\pc\`, `<whj_MCU>\m55_hub\2_phase2_buttons\pc\` | this repository |
| PC | orca_core (calibration, tension, demo scripts) | `<orca_core>`; the hand's settings are in the folder of `config.yaml` (called `<hand settings>`) | official code + 2 files added in phase 1 |
| M55M1 | Phase 2 firmware | Sources in `<whj_MCU>\m55_hub\2_phase2_buttons\firmware\M55_Hub6_P2\`; built in the Keil project at `<BSP>\SampleCode\StdDriver\UART_TxRxFunction\` | this repository |
| KM1M7C ×5 | Pass-through firmware | Not in this repository, unchanged | — |
| LS ×5 | None (level shifter circuit) | — | — |
| Servo ×15 | Servo's own firmware | — | — |

### 7.2 Exact folders and files

`<whj_MCU>` = where you cloned this repository (GitHub `GuangxianZhu/whj_MCU`, branch `main`).

| Item | Exact location | Use |
|---|---|---|
| Entry point | `<whj_MCU>\m55_hub\README.md` | Progress table, the four folders |
| This document | `<whj_MCU>\m55_hub\说明文档\` (English in `en\`) | md, drawio, PDF |
| Line-check script | `<whj_MCU>\m55_hub\1_phase1_pc_control\pc\hub_test.py` | status / loopback / scan / stress |
| PC-side driver | `<whj_MCU>\m55_hub\1_phase1_pc_control\pc\m55hub.py` | Used by the other scripts and by orca_core; not run directly |
| orca_core switch script | `<whj_MCU>\m55_hub\1_phase1_pc_control\pc\setup_orca.py` | Switches orca_core to "through the M55"; `--undo` switches back |
| M55 version of buses.yaml | `<whj_MCU>\m55_hub\1_phase1_pc_control\pc\buses_m55.yaml` | Copied by setup_orca.py |
| Pose table program | `<whj_MCU>\m55_hub\2_phase2_buttons\pc\m55_poses.py` | All phase 2 PC commands |
| Saved pose table | `<whj_MCU>\m55_hub\2_phase2_buttons\pc\m55_poses_saved.json` | Written by `download`; read by `make-header`, `check`, `--from-file` |
| Generated header | `<whj_MCU>\m55_hub\2_phase2_buttons\pc\pose_table.h` | Written by `make-header`; copy it into the Keil project folder |
| Firmware sources (preferred) | `<whj_MCU>\m55_hub\2_phase2_buttons\firmware\M55_Hub6_P2\` | 7 files, copied into the Keil project folder |
| Firmware single-file version (fallback) | `<whj_MCU>\m55_hub\2_phase2_buttons\firmware\replace_TxRx_main\main.c` | Replaces only `main.c` |
| Keil project folder | `<BSP>\SampleCode\StdDriver\UART_TxRxFunction\` (`main.c`, `hub.c`, `motion.c`, `pose_table.h` etc. go here) | In Keil: right-click the `main.c` tab → Open Containing Folder |
| Keil project file | The `.uvprojx` in the Keil subfolder of `<BSP>\SampleCode\StdDriver\UART_TxRxFunction\` (the one already in use) | Double-click to open in Keil |
| Files added to orca_core | `<orca_core>\orca_core\hardware\m55hub.py`, `multibus_client.py` (old one kept as `.bak`) | Put there by setup_orca.py |
| Hand settings | `<hand settings>\config.yaml`, `buses.yaml` (old one kept as `buses_6com.yaml`), `calibration.yaml` | Used by orca_core and `download` |
| Phase 3 (not done) | `<whj_MCU>\m55_hub\3_phase3_no_pc\` | Later |
| Simulator | `<whj_MCU>\m55_hub\0_virtual\Start-Virtual.bat` | Practice without hardware |

### 7.3 Order and commands from scratch

Do the next step only after the previous one passes. Commands are typed in the Windows command prompt; if `python` is not found, use `py`.

| Step | Hardware | Where | Command or action | Pass |
|---|---|---|---|---|
| 1 Get the code | PC | any folder | `git clone https://github.com/GuangxianZhu/whj_MCU.git`; afterwards always `git pull` first | `whj_MCU\m55_hub\` exists |
| 2 Python library | PC | any | `pip install pyserial` | No error |
| 3 Firmware into the project | PC | `<BSP>\SampleCode\StdDriver\UART_TxRxFunction\` | Rename the original `main.c` to keep it; copy the 7 files of `M55_Hub6_P2\` here (do not overwrite your own `pose_table.h` if you already have one) | Files beside `main.c` |
| 4 Build and flash | PC + M55M1 (USB) | Keil | Right-click group User → Add Existing Files → `hub.c`, `motion.c`; Project → Rebuild all target files → Flash → Download | `0 Error`, green LED blinks every second |
| 5 Is the M55 alive | PC + M55M1 | `cd <whj_MCU>\m55_hub\1_phase1_pc_control\pc` | `python hub_test.py status` | `M55M1 found on COMx`, `hub firmware version 3` |
| 6 Wiring | Power off; connect 5 M7C, LS, servos | — | TX, RX, GND of each line as in table 2.1; GND of all 6 boards tied together | Continuity beeper: every GND connected |
| 7 Check servos | Everything powered (3.3 V, servo 12 V) | Same as step 5 | `python hub_test.py scan`, then `python hub_test.py stress` | All 15 IDs; `failed reads 0` |
| 8 Switch orca_core to the M55 | Same | orca_core environment | `uv run python <whj_MCU>\m55_hub\1_phase1_pc_control\pc\setup_orca.py <hand settings>\config.yaml` | `[ OK ] done.` |
| 9 orca_core controls the hand through the M55 | Same | `<orca_core>` | `uv run python scripts\neutral.py <config.yaml>`, then `uv run python examples\main_demo.py <config.yaml>` | Neutral pose, then open/grasp work |
| 10 Make the pose table | Same; stop any orca_core program first | `<orca_core>` (orca_core environment) | `uv run python <whj_MCU>\m55_hub\2_phase2_buttons\pc\m55_poses.py download <config.yaml> --mirror --trim 7:-10` | Prints a 15-row table, saved as `pc\m55_poses_saved.json` |
| 11 Check | Same | `<whj_MCU>\m55_hub\2_phase2_buttons\pc` | `python m55_poses.py check --mirror --trim 7:-10` | `[ OK ] READY` |
| 12 Try motions from the command line | Same; hand on the 12 V switch | Same | `python m55_poses.py play open --ms 3000`, then `grasp`, `open`, `pinch` | Correct motions and directions |
| 13 Table to header | PC | Same | `python m55_poses.py make-header --mirror --trim 7:-10` | `pc\pose_table.h` written |
| 14 Table into the firmware | PC + M55M1 | Keil project folder | Copy `pc\pose_table.h` over the old one in `<BSP>\SampleCode\StdDriver\UART_TxRxFunction\`; Rebuild → Download | `0 Error` |
| 15 Confirm it is built in | Everything powered | `<whj_MCU>\m55_hub\2_phase2_buttons\pc` | Without running download: `python m55_poses.py status` | `motors in table: 15` |
| 16 Acceptance | Everything powered off and on, nothing running on the PC | On the board | Press BTN0, again; press BTN1, again | grasp / open; pinch / open |
| 17 Finish | Same | `<whj_MCU>\m55_hub\2_phase2_buttons\pc` | `python m55_poses.py torque-off`, then power off | Hand relaxes |

`--mirror --trim 7:-10` are the options this hand used at acceptance on 12-15; the options last actually used take precedence. Steps 10, 11 and 13 must use the same string.

Daily use: power on → step 15 `status` → step 11 `check` → buttons or `play` → step 17.

After re-tensioning or recalibrating: in `<orca_core>` run `uv run python scripts\tension.py <config.yaml>` and `uv run python scripts\calibrate.py <config.yaml>`, then redo steps 10–15.

To go back to 6 COM ports connected directly to the M7C boards: `uv run python <whj_MCU>\m55_hub\1_phase1_pc_control\pc\setup_orca.py <config.yaml> --undo`.

## 8. Compared with the old architecture: what changed

Old architecture = the wiring of the 11-30 sequence diagrams: the PC connects to 6 M7C boards with 6 USB cables, and all motion logic is in orca_core on the PC. New architecture = an M55M1 in between.

### 8.1 Structure: which side does what

Old (PC directly to 6 × M7C):

```mermaid
flowchart LR
    PC["PC orca_core<br/>calibration, pose conversion<br/>read positions, interpolation<br/>write 6 boards every 20 ms<br/>decides which motion"]
    PC -- "USB" --> M1["M7C 1 pass-through<br/>index 7 8 9"]
    M1 --> L1["LS level shifter<br/>+ TTL half-duplex"]
    L1 --> S1["servo ×3"]
    PC -- "USB" --> M2["M7C 2 pass-through<br/>middle 6 17 2"]
    M2 --> L2["LS level shifter<br/>+ TTL half-duplex"]
    L2 --> S2["servo ×3"]
    PC -- "USB" --> M3["M7C 3 pass-through<br/>ring 5 4 3"]
    M3 --> L3["LS level shifter<br/>+ TTL half-duplex"]
    L3 --> S3["servo ×3"]
    PC -- "USB" --> M4["M7C 4 pass-through<br/>pinky 14 15 16"]
    M4 --> L4["LS level shifter<br/>+ TTL half-duplex"]
    L4 --> S4["servo ×3"]
    PC -- "USB" --> M5["M7C 5 pass-through<br/>thumb 13 12 11"]
    M5 --> L5["LS level shifter<br/>+ TTL half-duplex"]
    L5 --> S5["servo ×3"]
    PC -- "USB" --> M6["M7C 6 pass-through<br/>wrist 1 10"]
    M6 --> L6["LS level shifter<br/>+ TTL half-duplex"]
    L6 --> S6["servo ×2"]
```

New (PC → M55M1 → 5 × M7C, phase 2):

```mermaid
flowchart LR
    PC["PC orca_core<br/>calibration, pose conversion<br/>makes the pose table once, downloads it<br/>(not needed when running on buttons)"]
    PC -- "1 USB<br/>UART0 115200" --> M55["M55M1 (new)<br/>forwarding by board number<br/>motion player: read, check, interpolate<br/>write 5 boards every 20 ms<br/>buttons BTN0 / BTN1 pick the motion"]
    M55 -- "UART1" --> B0["M7C board 0 pass-through<br/>index 7 8 9"]
    B0 --> L0["LS level shifter<br/>+ TTL half-duplex"]
    L0 --> S0["servo ×3"]
    M55 -- "UART7" --> B1["M7C board 1 pass-through<br/>middle 6 17 2"]
    B1 --> L1["LS level shifter<br/>+ TTL half-duplex"]
    L1 --> S1["servo ×3"]
    M55 -- "UART3" --> B2["M7C board 2 pass-through<br/>ring 5 4 3"]
    B2 --> L2["LS level shifter<br/>+ TTL half-duplex"]
    L2 --> S2["servo ×3"]
    M55 -- "UART4" --> B3["M7C board 3 pass-through<br/>pinky 14 15 16"]
    B3 --> L3["LS level shifter<br/>+ TTL half-duplex"]
    L3 --> S3["servo ×3"]
    M55 -- "UART5" --> B4["M7C board 4 pass-through<br/>thumb 13 12 11"]
    B4 --> L4["LS level shifter<br/>+ TTL half-duplex"]
    L4 --> S4["servo ×3"]
    M55 -. "UART6 (off)" .-> B5["M7C board 5 pass-through<br/>wrist 1 10"]
    B5 -.-> L5["LS level shifter<br/>+ TTL half-duplex"]
    L5 -.-> S5["servo ×2"]
```

| Function | Old | New, phase 1 | New, phase 2 (now) |
|---|---|---|---|
| Calibration | PC | PC | PC |
| Pose → motor position conversion | PC, for every motion | PC, for every motion | PC once, result downloaded to the M55 |
| Set the servos' control mode | PC | PC | PC (kept in the servos) |
| Write current limit, torque on | PC | PC | **M55** |
| Read present positions | PC | PC (forwarded by the M55) | **M55** |
| Interpolate, write goal every 20 ms | PC | PC (forwarded by the M55) | **M55** |
| Decide which motion | Script on the PC | Script on the PC | **M55 buttons** (or a PC command) |
| Checks before moving (mode, range, whole turn) | PC, when orca_core connects | PC, when orca_core connects | **M55, before every move** |
| Which board a packet goes to | PC (6 COM ports) | **M55** (board number) | **M55** |
| Pass-through to the servos | M7C | M7C | M7C (firmware unchanged) |
| Level shifting, TTL half-duplex | LS | LS | LS |
| PC to boards | 6 USB cables | 1 USB cable | 1 USB cable; PC software not needed when running on buttons |
| Wrist line | board 6 | board 5, off | board 5, off |

Board numbers: old 1–5 = new boards 0–4 (index, middle, ring, pinky, thumb), old 6 = new board 5 (wrist). The "adapter boards" in the old diagram are the LS.

### 8.2 Control cycle: one "close / grasp"

Old (11-30 diagram 4, unchanged): the PC's `set_joint_positions` first reads board by board, then writes the 6 boards in each of 75 steps.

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

    Note over PC: (1) get_joint_position()<br/>read_position_velocity_current() board by board
    PC->>M1: Fast Sync Read 126 × 3 IDs
    M1->>T: pass-through
    T->>SA: DATA of board 1
    SA-->>T: 50 bytes
    T-->>M1: RX
    M1-->>PC: pos/vel/cur of 7/8/9
    PC->>M2: Fast Sync Read 126 × 3 IDs
    M2->>T: pass-through
    T->>SA: DATA of board 2
    SA-->>T: 50 bytes
    T-->>M2: RX
    M2-->>PC: 6/17/2
    PC->>M3: Fast Sync Read
    M3->>T: pass-through
    T->>SA: DATA of board 3
    SA-->>T: reply
    T-->>M3: RX
    M3-->>PC: 5/4/3
    PC->>M4: Fast Sync Read
    M4->>T: pass-through
    T->>SA: DATA of board 4
    SA-->>T: reply
    T-->>M4: RX
    M4-->>PC: 14/15/16
    PC->>M5: Fast Sync Read
    M5->>T: pass-through
    T->>SA: DATA of board 5
    SA-->>T: reply
    T-->>M5: RX
    M5-->>PC: 13/12/11
    PC->>M6: Fast Sync Read × 2 IDs
    M6->>T: pass-through
    T->>SA: DATA of board 6
    SA-->>T: reply
    T-->>M6: RX
    M6-->>PC: 1/10
    Note over PC: put the 17 values back in motor_ids order<br/>any board missing, last_read_ok = False<br/>compute 75 waypoints (joint angle to motor position)

    loop (2) 75 steps, sleep 20 ms each
        Note over PC: write_desired_pos() splits IDs by buses.yaml
        PC-)M1: Sync Write 116 × 7/8/9 (29 bytes)
        M1-)T: pass-through
        T-)SA: DATA of board 1, no reply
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
        PC-)M6: Sync Write 116 × 1/10
        M6-)T: pass-through
        T-)SA: DATA of board 6
    end
    Note over SA: each servo tracks its goal in mode 5<br/>current capped at Goal Current
```

New (phase 2): BTN0 is pressed and the M55 does the whole motion by itself, without the PC.

```mermaid
sequenceDiagram
    autonumber
    participant BTN as Button BTN0
    participant M55 as M55M1<br/>motion player
    participant B0 as M7C board 0<br/>index 7/8/9
    participant B1 as M7C board 1<br/>middle 6/17/2
    participant B2 as M7C board 2<br/>ring 5/4/3
    participant B3 as M7C board 3<br/>pinky 14/15/16
    participant B4 as M7C board 4<br/>thumb 13/12/11
    participant T as LS + TTL half-duplex ×5
    participant SA as Servos ×15

    BTN->>M55: Pressed (hand is open → grasp)
    Note over M55: No PC involved. Wait until the PC is quiet towards the boards for 20 ms
    Note over M55: ① Read control mode (address 11), one board at a time
    M55->>B0: Sync Read 11 × 7/8/9
    B0->>T: Pass-through
    T->>SA: board 0 DATA
    SA-->>T: Status ×3
    T-->>B0: RX
    B0-->>M55: 7/8/9 control mode (5 ms before the next board)
    M55->>B1: Sync Read 11 × 6/17/2
    B1->>T: Pass-through
    T->>SA: board 1 DATA
    SA-->>T: Status ×3
    T-->>B1: RX
    B1-->>M55: 6/17/2 control mode (5 ms before the next board)
    M55->>B2: Sync Read 11 × 5/4/3
    B2->>T: Pass-through
    T->>SA: board 2 DATA
    SA-->>T: Status ×3
    T-->>B2: RX
    B2-->>M55: 5/4/3 control mode (5 ms before the next board)
    M55->>B3: Sync Read 11 × 14/15/16
    B3->>T: Pass-through
    T->>SA: board 3 DATA
    SA-->>T: Status ×3
    T-->>B3: RX
    B3-->>M55: 14/15/16 control mode (5 ms before the next board)
    M55->>B4: Sync Read 11 × 13/12/11
    B4->>T: Pass-through
    T->>SA: board 4 DATA
    SA-->>T: Status ×3
    T-->>B4: RX
    B4-->>M55: 13/12/11 control mode (5 ms before the next board)
    Note over M55: ② Read present position (address 132), one board at a time
    M55->>B0: Sync Read 132 × 7/8/9
    B0->>T: Pass-through
    T->>SA: board 0 DATA
    SA-->>T: Status ×3
    T-->>B0: RX
    B0-->>M55: 7/8/9 position (5 ms before the next board)
    M55->>B1: Sync Read 132 × 6/17/2
    B1->>T: Pass-through
    T->>SA: board 1 DATA
    SA-->>T: Status ×3
    T-->>B1: RX
    B1-->>M55: 6/17/2 position (5 ms before the next board)
    M55->>B2: Sync Read 132 × 5/4/3
    B2->>T: Pass-through
    T->>SA: board 2 DATA
    SA-->>T: Status ×3
    T-->>B2: RX
    B2-->>M55: 5/4/3 position (5 ms before the next board)
    M55->>B3: Sync Read 132 × 14/15/16
    B3->>T: Pass-through
    T->>SA: board 3 DATA
    SA-->>T: Status ×3
    T-->>B3: RX
    B3-->>M55: 14/15/16 position (5 ms before the next board)
    M55->>B4: Sync Read 132 × 13/12/11
    B4->>T: Pass-through
    T->>SA: board 4 DATA
    SA-->>T: Status ×3
    T-->>B4: RX
    B4-->>M55: 13/12/11 position (5 ms before the next board)
    Note over M55: ③ Checks: all 15 answer, modes match the table, inside the calibrated range after whole-turn correction<br/>any check fails → nothing written, hand does not move
    Note over M55: ④ Prepare: current limit (102) → 20 ms → goal = present position (116) → 20 ms → torque on (64)<br/>each a Sync Write to all 5 boards at once, passed through to the servos
    loop ⑤ 50 steps (1 s), one every 20 ms, fixed step time
        par 5 UARTs send on their own
            M55-)B0: Sync Write 116 × 7/8/9
            B0-)T: Pass-through
            T-)SA: board 0 DATA, no reply
        and
            M55-)B1: Sync Write 116 × 6/17/2
            B1-)T: Pass-through
            T-)SA: board 1 DATA, no reply
        and
            M55-)B2: Sync Write 116 × 5/4/3
            B2-)T: Pass-through
            T-)SA: board 2 DATA, no reply
        and
            M55-)B3: Sync Write 116 × 14/15/16
            B3-)T: Pass-through
            T-)SA: board 3 DATA, no reply
        and
            M55-)B4: Sync Write 116 × 13/12/11
            B4-)T: Pass-through
            T-)SA: board 4 DATA, no reply
        end
    end
    Note over M55: Current pose = grasp, back to idle
    Note over SA: Servos track the goal in mode 5<br/>current stays under Goal Current
```

| Item | Old | New, phase 2 |
|---|---|---|
| Started by | Script on the PC | Button on the M55 board (or a `PLAY` from the PC) |
| What is read | Fast Sync Read 126 (position, velocity, current), once per board | Sync Read 11 (control mode) round + Sync Read 132 (position) round, once per board each |
| Read order | Board 1 → 6, over USB | Board 0 → 4, over UART; 5 ms after a board's last answer before the next; ask again after 50 ms if incomplete, at most 3 times |
| Checks before moving | Only when orca_core connects | Before every move: mode, range, whole-turn correction; if one fails nothing is written |
| Preparation before writing | Done when orca_core connects | Every time: current limit → goal = present position → torque on |
| Writes per step | PC sends one Sync Write per USB port, 6 in turn | M55 sends one Sync Write per UART, 5 almost at once |
| Time per step | 20 ms sleep + time of 6 USB writes | Fixed 20 ms |
| Steps | 75 (demo script setting) | Duration / 20 ms: button 1 s = 50 steps, `play --ms 3000` = 150 steps |
| PC packets during the move | — | Dropped and counted (`pc_busy`) |

In phase 1 the control cycle is the same as the old one, except that every packet goes to the M55 first and the M55 forwards it to the right M7C by board number (see 3.3).

### 8.3 State machine of the M55 motion player

```mermaid
stateDiagram-v2
    state "0 idle" as IDLE
    state "1 wait for PC to go quiet" as QUIET
    state "2a read control mode (board 0→4)" as MODE
    state "2b read position (board 0→4)" as POS
    state "3 moving (one step every 20 ms)" as MOVE
    [*] --> IDLE: power-on, table loaded from firmware, nothing sent
    IDLE --> QUIET: button or PLAY
    QUIET --> MODE: PC quiet for 20 ms
    QUIET --> IDLE: timeout 500 ms, error 2
    MODE --> POS: all answer, modes match
    MODE --> IDLE: no answer 10+N or wrong mode 7
    POS --> MOVE: all answer, inside range after whole-turn correction
    POS --> IDLE: no answer 20+N or out of range 6
    MOVE --> IDLE: done, current pose updated
    MOVE --> IDLE: STOP or TORQUE_OFF
```

A button or PLAY is accepted only when a pose table is loaded and no move is running (else error 1 or 5). The state numbers are the "motion state" of the status reply in 2.4 (2a and 2b are both reported as 2).
