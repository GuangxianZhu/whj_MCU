# Robot Hand Communication: Sequence Diagrams (PC → 6 × M7C → Adapter Board → Servos)

This kind of chart is a **UML sequence diagram** (Japanese: シーケンス図). Time runs from top to bottom. Each column is a node (a lifeline). Each horizontal arrow is one message between two nodes.

| Arrow | Meaning | Used here for |
|---|---|---|
| Solid line, filled head `->>` | Request / send, waits for an answer (synchronous message) | Ping, Read, Write, Sync Read |
| Dashed line `-->>` | Reply / return (return message) | Servo status packets, function returns |
| Solid line, open head `-)` | Send without waiting for an answer (asynchronous message) | Sync Write (servos do not reply) |
| `loop` / `alt` / `par` frames | Loop / branch / parallel | One round per board, timeout branch, `parallel: true` |
| Yellow note | Internal action or timing on a node | TXEN switching, Return Delay, timeouts |

The diagrams are written in mermaid, so GitHub renders them directly.

---

## 1. Nodes and the code behind them

| Node | What it is | Code |
|---|---|---|
| **PC** | orca_core (`48a3856`) + the multi-bus router | `orca_core/hardware_hand.py` (`OrcaHand`) → `tools/orca/multibus/multibus_client.py` (`MultiBusClient`) → one official `DynamixelClient` per bus → DynamixelSDK |
| **M7C boards 1–6** | KM1M7C MCU, one per finger, each shows up on the PC as one COM port | Byte-by-byte pass-through firmware: UART5 (PC side) ⇄ UART2 (servo side), a GPIO drives TXEN (= DIR) |
| **Adapter board** | One per M7C: TXB0104 (3.3 V ⇄ 5 V) + 74LVC2G241 (merges TX/RX into one DATA line) | Hardware. A1/B1 = DIR, A2/B2 = RX, A3/B3 = TX |
| **Servos (SA)** | 17 Dynamixel servos (fingers XC330-T288, wrist XC430, ID 1) | Servo firmware, Protocol 2.0 |

Board-to-servo mapping (`buses.yaml`):

| Board | Bus name | Servo IDs | Status |
|---|---|---|---|
| M7C 1 | index | 7, 8, 9 | In use |
| M7C 2 | middle | 6, 17, 2 | In use |
| M7C 3 | ring | 5, 4, 3 | Planned |
| M7C 4 | pinky | 14, 15, 16 | Planned |
| M7C 5 | thumb | 13, 12, 11 | Planned |
| M7C 6 | wrist_cmc (wrist + thumb CMC) | 1, 10 | Planned |

### Key timing and parameters

| Item | Value | Source |
|---|---|---|
| Servo bus baud rate | 1 Mbps, 8N1, 1 byte = 10 bits = **10 µs** | `buses.yaml` `baudrate: 1000000` |
| UART5 (PC side) | 1 Mbps, same as UART2 | Pass-through firmware |
| Return Delay (servo waits after receiving a packet) | **20 µs** (address 9 = 10, unit 2 µs) | orca_core `DYNAMIXEL_RETURN_DELAY_TIME_US = 20` |
| Deadline for TXEN back to 0 | Within **20 µs** of the last stop bit (about 2 byte-times at 1 Mbps) | Follows from the row above |
| SDK receive timeout | reply bytes × 0.01 ms + 16 × 2 + 2 ms ≈ **34.1–34.5 ms** | DynamixelSDK `PortHandler.setPacketTimeout` (`LATENCY_TIMER = 16`) |
| Retry after a failed group read | 1 retry → then per-servo reads (at most once per 1 s, a failing servo is skipped for 2 s) | `DynamixelReader.read(retries=1)`, `FALLBACK_*` |
| Retry for torque on/off | 3 times, 0.25 s apart | `set_torque_enabled(retries=3, retry_interval=0.25)` |
| Wait after closing a port | 0.5 s | `MOTOR_PORT_CLOSE_SETTLE_S` |
| Move to neutral | 50 steps × 10 ms ≈ 0.5 s, then wait for Moving = 0 | `NUM_STEPS = 50`, `STEP_SIZE = 0.01` |
| Two-finger demo step | 20 ms, 1.5 s per open or close (75 steps) | `two_finger_demo.py` `STEP_S = 0.02` |
| Order across buses | One bus after another by default (`parallel: false`), one thread per bus with `true` | `buses.yaml` |

### Packet length and wire time on one bus (3 servos, 1 Mbps)

| Action | Instruction | Request bytes | Reply bytes | Wire time (excluding USB) |
|---|---|---|---|---|
| Ping one servo | `0x01` | 10 | 14 | 0.10 + 0.02 + 0.14 ≈ 0.26 ms |
| Read 1 byte (e.g. error status 70) | `0x02` Read | 14 | 12 | ≈ 0.28 ms |
| Write 1 byte (e.g. torque 64) | `0x03` Write | 13 | 11 | ≈ 0.26 ms |
| Read position/velocity/current (10 bytes from 126) × 3 | `0x8A` Fast Sync Read | 17 | 50 (one packet) | 0.17 + 0.02 + 0.50 ≈ **0.69 ms** |
| Same, if the servo lacks Fast Sync Read | `0x82` Sync Read | 17 | 21 × 3 (three packets) | ≈ 0.86 ms |
| Write goal position (116, 4 bytes) × 3 | `0x83` Sync Write | 29 | none | **0.29 ms** |
| Write current limit (102, 2 bytes) × 3 | `0x83` Sync Write | 23 | none | 0.23 ms |
| Write operating mode (11, 1 byte) × 3 | `0x83` Sync Write | 20 | none | 0.20 ms |

Wire time is under 1 ms. A real read adds the USB round trip through the M7C virtual COM port, which has not been measured yet. `tools/orca/bus_timing.py` measures it.

---

## 2. Diagram 1: one bus transaction (byte and signal level)

This is what happens inside every single arrow in the later diagrams. Example: reading the positions of the 3 servos on board k.

```mermaid
sequenceDiagram
    autonumber
    participant PC as PC<br/>DynamixelClient + SDK
    participant M as M7C board k<br/>pass-through firmware
    participant T as Adapter board k<br/>TXB0104 + 241
    participant SA as Servos<br/>3 units

    Note over PC: reader.read()<br/>take _bus_lock, flush RX buffer
    PC->>M: USB virtual COM, 17 bytes<br/>FF FF FD 00 FE 0A 00 8A 7E 00 0A 00 ID ID ID CRC CRC
    Note over PC: setPacketTimeout, about 34.5 ms starts
    Note over M: UART5 receives byte 1<br/>TXEN = 1, byte written to UART2
    M->>T: DIR = 1 (TXB A1 to B1, 3.3 V to 5 V)
    Note over T: 241 transmit path on, receive path off<br/>(no echo on RX while sending)
    M->>T: UART2 TX byte by byte (A3 to B3)
    T->>SA: DATA line, 17 bytes × 10 µs = 0.17 ms
    Note over M: TC = 1 (last stop bit sent)<br/>TXEN = 0, within 20 µs
    M->>T: DIR = 0
    Note over T: 241 transmit off, receive on
    Note over SA: full packet received, CRC ok<br/>wait Return Delay 20 µs
    SA-->>T: DATA line, status packet 50 bytes = 0.50 ms
    T-->>M: B2 to A2 (5 V to 3.3 V), UART2 RX
    Note over M: each byte from UART2<br/>forwarded at once via UART5
    M-->>PC: USB virtual COM, 50 bytes
    Note over PC: fastSyncReadRx collects by length<br/>checks CRC, splits pos/vel/cur of 3 servos<br/>Alert bits recorded, not handled here
```

Step by step:

1. On the PC, `DynamixelReader.read()` takes the bus lock and builds one Fast Sync Read packet (instruction `0x8A`, start address 126, length 10, three IDs).
2. The timeout clock starts, about 34.5 ms.
3. The M7C's UART5 receives the first byte, sets TXEN to 1 and pushes the byte into UART2.
4. DIR is raised to 5 V through TXB A1 to B1 and reaches the 241.
5. The 241 opens its transmit path and closes its receive path, so RX never sees its own echo while sending.
6. The remaining bytes leave UART2 TX one by one through TXB A3 to B3.
7. The 241 puts them on the DATA line. 17 bytes take 0.17 ms.
8. UART2 sets its "transmission complete" (TC) flag and TXEN drops to 0. Using "transmit buffer empty" (TXE) would switch one byte too early and cut off the CRC. Switching later than 20 µs would swallow the start of the servo's reply.
9. DIR = 0 reaches the 241.
10. The 241 closes transmit and opens receive.
11. The servos have the full packet, the CRC is correct, they wait 20 µs.
12. The servos reply with one 50-byte status packet (the data of all three servos in one packet).
13. The reply passes the 241 receive path and TXB B2 to A2, down to 3.3 V, into UART2 RX.
14. The firmware forwards every byte to the PC through UART5 as soon as it arrives.
15. The PC collects all 50 bytes, checks the CRC and splits out the three servos' data.

**Difference for a write (Sync Write)**: steps 11–15 do not happen. The servos do not reply, so the PC returns as soon as the packet is sent.

**Timeout branch**: see Diagram 5 in section 6.

---

## 3. Diagram 2: start-up (connect)

`OrcaHand.connect()` → `MultiBusClient.connect()`. Boards are handled one at a time. The diagram shows board k, and the `loop` means boards 1–6 repeat in turn.

```mermaid
sequenceDiagram
    autonumber
    participant PC as PC<br/>OrcaHand + MultiBusClient
    participant M as M7C board k
    participant T as Adapter board k
    participant SA as Servos on this board

    Note over PC: config.yaml has port = multibus<br/>read buses.yaml next to it
    alt no port in buses.yaml (find COM ports automatically)
        loop every COM port with a USB vendor ID
            PC->>M: _ping_ids: openPort + 1 Mbps
            loop every ID not yet assigned
                PC->>M: Ping, 10 bytes
                M->>T: TXEN=1, send, TC, TXEN=0
                T->>SA: DATA
                SA-->>T: status 14 bytes (model number)
                T-->>M: RX
                M-->>PC: 14 bytes (missing ID waits for the 34 ms timeout)
            end
            Note over PC: closePort, wait 0.5 s<br/>the IDs that answered name the bus
        end
    else port written in buses.yaml
        Note over PC: use that COM port, touch no other port
    end

    loop every board k = 1…6 (buses.yaml order)
        PC->>M: DynamixelClient.connect()<br/>openPort, setBaudRate 1 Mbps
        loop the 3 IDs of this board
            PC->>M: Ping (_read_model_numbers)
            M->>T: pass-through
            T->>SA: DATA
            SA-->>T: model number
            T-->>M: RX
            M-->>PC: 14 bytes
        end
        loop 3 readers (pos/vel/cur, temperature, Moving)
            PC->>M: Fast Sync Read 0x8A probe
            M->>T: pass-through
            T->>SA: DATA
            SA-->>T: one combined status packet
            T-->>M: RX
            M-->>PC: success means Fast from now on, failure means 0x82
        end
        loop the 3 IDs of this board
            PC->>M: Read address 70 Hardware Error (check_overload_and_reboot)
            M->>T: pass-through
            T->>SA: DATA
            SA-->>T: 1 byte error status
            T-->>M: RX
            M-->>PC: 12 bytes
        end
        opt overload bit 0x20 set
            PC->>M: Reboot 0x08, then wait for the servo
        end
        Note over PC: no ID answers, whole connect fails, open boards closed<br/>some IDs missing, warning only, treated as unplugged
    end
    Note over PC: prints multibus: index=COMx [7, 8, 9], middle=COMy [6, 17, 2]<br/>connect leaves torque as is, the hand does not move
```

Step by step:

1. `port: multibus` in `config.yaml` makes `_create_motor_client` use `MultiBusClient`. The routing table comes from `buses.yaml`.
2. Without a COM port in the table, `resolve_bus_ports` opens every USB serial port and pings the IDs one by one. A port that answers becomes that bus. If one port answers IDs of two buses, or two ports claim one bus, start-up is refused. Each port is closed after probing, followed by a 0.5 s wait.
3. Every ID that is not on a probed port costs a full 34 ms timeout, so automatic detection is slower than writing the COM port down.
4. Then the boards are connected one by one: open the port, set 1 Mbps.
5. Ping the 3 IDs of the board and record their model numbers. Only servos that answered count as present. All later reads and writes only address present servos.
6. Probe Fast Sync Read. If the servo firmware supports it, one packet reads all 3 servos. Otherwise it falls back to normal Sync Read (one reply packet per servo).
7. Read address 70 (hardware error) of each servo. A servo with the overload bit set is rebooted.
8. If no ID on a board answers, the boards already opened are closed and connect fails. It never reports "connected" with only one finger (change 3 in hardware_hand.py).
9. Connect does not touch torque, so the hand does not move.

---

## 4. Diagram 3: initialization (init_joints)

`OrcaHand.init_joints()`: torque on → operating mode → current limit → move to neutral. `MultiBusClient` splits every call by ID across the boards. The diagram shows board k.

```mermaid
sequenceDiagram
    autonumber
    participant PC as PC<br/>OrcaHand + MultiBusClient
    participant M as M7C board k
    participant T as Adapter board k
    participant SA as Servos on this board

    rect rgb(235, 245, 255)
    Note over PC: enable_torque() → set_torque_enabled
    loop each ID (one by one, acknowledged)
        PC->>M: Write address 64 = 1 (13 bytes)
        M->>T: pass-through
        T->>SA: DATA
        SA-->>T: status 11 bytes
        T-->>M: RX
        M-->>PC: success. On failure retry every 0.25 s, up to 3 times
    end
    end

    rect rgb(240, 255, 240)
    Note over PC: set_control_mode → set_operating_mode(5)
    loop each ID
        PC->>M: Write address 64 = 0 (torque off, EEPROM needs it)
        M-->>PC: status (middle nodes as above, omitted)
    end
    PC-)M: Sync Write address 11 = 5 (current-based position control), 20 bytes
    M-)T: pass-through
    T-)SA: DATA, no reply
    loop each ID
        PC->>M: Write address 64 = 1
        M-->>PC: status
    end
    end

    rect rgb(255, 248, 235)
    Note over PC: set_max_current(300 mA) → write_desired_current
    PC-)M: Sync Write address 102 Goal Current (23 bytes)
    M-)T: pass-through
    T-)SA: DATA, no reply
    Note over SA: XC430 (wrist, model 1080) has no such register and is skipped
    end

    rect rgb(245, 240, 255)
    Note over PC: set_neutral_position(): 50 steps × 10 ms
    PC->>M: Fast Sync Read 126 (current position, start of the interpolation)
    M-->>PC: 50 bytes
    loop 50 steps, 10 ms apart
        PC-)M: Sync Write 116 Goal Position (29 bytes)
        M-)T: pass-through
        T-)SA: DATA, no reply
    end
    loop until every Moving = 0, at most 5 s
        PC->>M: Fast Sync Read 122 Moving
        M-->>PC: reply
    end
    end
```

Step by step:

1. Torque is switched on with **individual Writes** (one question, one answer per servo), so a servo that failed is known. Failures are retried 3 times, 0.25 s apart.
2. The operating mode lives in EEPROM (address 11), so torque goes off first. One Sync Write sets all 3 servos, then torque goes back on one by one. Mode 5 = current-based position control.
3. The current limit is written with Sync Write to address 102, 300 mA by default. The wrist XC430 has no current control and is skipped.
4. Neutral: read the current position once as the start point, write goal positions in 50 Sync Writes 10 ms apart, then poll Moving (address 122) until every servo has arrived.
5. Simplification: from the second frame on, the pass-through between M7C and servos is identical to Diagram 1, so only the PC–M7C arrows are drawn.

---

## 5. Diagram 4: control cycle (all 6 boards)

Example: one "close" of the two-finger demo `two_finger_demo.py`: `hand.set_joint_positions(closed, num_steps=75, step_size=0.02)`. With the default `parallel: false`, boards 1→6 take turns.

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

With `parallel: true`, the 6 boards run the same step at the same time (one thread per board):

```mermaid
sequenceDiagram
    participant PC as PC<br/>MultiBusClient._each
    participant M1 as M7C 1
    participant M2 as M7C 2
    participant M6 as M7C 6

    par thread 1
        PC-)M1: Sync Write 116
    and thread 2
        PC-)M2: Sync Write 116
    and thread 6 (boards 3–5 the same)
        PC-)M6: Sync Write 116
    end
    Note over PC: the step ends when every thread is done<br/>time = slowest board, not the sum of 6
```

Step by step:

1. One `set_joint_positions` call first reads all positions once as the start of the interpolation. The read goes board by board, one Fast Sync Read round trip per board.
2. The answers of the 6 boards are put back into 17 values in the `motor_ids` order of `config.yaml`. If any board fails, `last_read_ok` becomes False and the demo prints a warning.
3. Each of the 75 steps only writes: one Sync Write (29 bytes) per board. Servos do not reply, so the PC sends to the next board right away.
4. Steps are separated by `sleep(20 ms)`. A real step takes 20 ms + the write time of all 6 boards (with `parallel: false`).
5. The 6 boards do not take effect at the same instant. They are one USB write apart. The 3 servos of one finger share one packet and move together.
6. Today only boards 1 and 2 are in use. IDs of boards 3–6 are not in `buses.yaml`, are treated as unplugged and are skipped automatically.

---

## 6. Diagram 5: error (a board does not answer)

```mermaid
sequenceDiagram
    autonumber
    participant PC as PC<br/>DynamixelReader
    participant M as M7C board k
    participant T as Adapter board k
    participant SA as Servos

    PC->>M: Fast Sync Read
    M->>T: pass-through
    T->>SA: DATA
    alt servos answer normally
        SA-->>T: status
        T-->>M: RX
        M-->>PC: 50 bytes, last_read_ok = True
    else no answer (power off, broken wire, TXEN late and header lost)
        Note over PC: full wait of about 34.5 ms, COMM_RX_TIMEOUT<br/>flush RX buffer
        PC->>M: 1 retry with normal Sync Read 0x82
        Note over PC: another full wait of about 34 ms
        PC->>M: per-servo Read (only if 1 s since the last full fallback)
        Note over PC: about 34 ms each<br/>a failing servo is skipped for 2 s
        Note over PC: returns the last cached values<br/>last_read_ok = False
    end
```

Step by step:

1. A normal read takes under 1 ms on the wire.
2. Without an answer the SDK waits the full 34.5 ms before declaring a timeout, retries once, then reads servo by servo. The worst case is about 34 ms × 5, roughly 0.17 s per read.
3. With `parallel: false` this wait blocks every board behind it, so the other fingers slow down too.

---

## 7. Diagram 6: shutdown (disconnect)

```mermaid
sequenceDiagram
    autonumber
    participant PC as PC<br/>MultiBusClient.disconnect
    participant M as M7C board k
    participant T as Adapter board k
    participant SA as Servos

    loop every board k = 1…6
        loop every ID on this board
            PC->>M: Write address 64 = 0 (torque off, no retry)
            M->>T: pass-through
            T->>SA: DATA
            SA-->>T: status
            T-->>M: RX
            M-->>PC: 11 bytes
        end
        Note over PC: closePort. A failing board does not stop the rest<br/>servos left with torque on are reported at the end
    end
```

---

## 8. Assumptions and open points

| Item | Status |
|---|---|
| M7C pass-through firmware | **Not in the repository.** Drawn as described: UART5 ⇄ UART2 byte-by-byte pass-through, a GPIO drives TXEN. Whether TXEN is released by the TC flag, the TXE flag or a delay is **not confirmed yet**. This is the most critical point at 1 Mbps |
| How UART5 reaches the PC | Assumed to be an on-board USB-serial bridge (virtual COM). USB round-trip time **not measured** |
| Code version | PC side: `tools/orca/multibus/` in this repository (reviewed version, applied by hand to orca_core with 47 tests passing). orca_core drawn from `48a3856`. If the company PC runs `e7a8540`, function names are the same, details may differ slightly |
| Fast Sync Read | Probed at start-up, falls back to 0x82 if unsupported. Which one the servos use is **not confirmed**. The `bus_timing.py` log shows it |
| Boards 3–6, ID mapping | Drawn from the commented-out plan in `buses.yaml`, not wired yet |
| Polarity of the 241 output enables | Drawn as described in HANDOFF: "DIR = 1 transmit, DIR = 0 receive" |

## 9. Problems found while drawing

1. **The TXEN window is tight.** At 1 Mbps, 20 µs is only 2 byte-times. If the firmware polls TC in the main loop, or another interrupt arrives at that moment (for example the UART5 receive interrupt), TXEN can be released later than 20 µs. The servo's reply header is lost, which shows up as intermittent timeouts. Either switch TXEN directly in the TC interrupt, or raise the Return Delay to about 100 µs (address 9 = 50), which costs 80 µs per read.
2. **One board dropping out slows down every finger.** The 34 ms timeout is fixed in the SDK. With `parallel: false`, one failed read can take about 0.17 s in the worst case, while the other boards wait in line. With 6 boards, switch to `parallel: true`, or add a "stop everything when one board drops out" guard (`改动说明.md` section 7, not done yet).
3. **A step takes longer than 20 ms.** Besides `sleep(20 ms)`, each step includes the write time of 6 boards (with USB), so the "1.5 s" of 75 steps is really longer. An exact period needs timer compensation, not a fixed sleep.
