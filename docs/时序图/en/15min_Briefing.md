# Robot Hand Communication: 15-Minute Briefing

Read this once in 15 minutes, in this order, before the briefing. Each section shows its time. **Bold sentences** are the lines to say out loud. Details are in the two sequence-diagram documents in this folder: [Robot_Hand_Communication_Sequence.md](Robot_Hand_Communication_Sequence.md) and [Demo_Open_Grasp_Pinch_Sequence.md](Demo_Open_Grasp_Pinch_Sequence.md).

---

## Minute 1: the whole picture in one sentence

**orca_core on the PC computes where every joint should go and sends it over USB to 6 M7C boards. Each M7C drives the 3 servos of one finger through an adapter board that turns the signals into the servos' single-wire bus.**

```mermaid
flowchart LR
    PC["PC<br/>orca_core + MultiBusClient<br/>computes goals, splits them over 6 boards"] -->|"USB virtual COM ×6"| M["M7C ×6<br/>byte pass-through<br/>switches TXEN"]
    M -->|"UART 3.3 V<br/>TX / RX / DIR"| T["Adapter board ×6<br/>TXB0104 level shift to 5 V<br/>241 merges TX/RX into one line"]
    T -->|"DATA single wire<br/>1 Mbps"| S["Servos ×17<br/>Dynamixel<br/>XC330 / XC430"]
```

| Board | Finger | Servo IDs |
|---|---|---|
| 1 | Index | 7, 8, 9 |
| 2 | Middle | 6, 17, 2 |
| 3 | Ring | 5, 4, 3 |
| 4 | Pinky | 14, 15, 16 |
| 5 | Thumb | 13, 12, 11 |
| 6 | Wrist + thumb base | 1, 10 |

---

## Minutes 2–4: how one exchange works (the core diagram)

**Every exchange is one question from the PC and one answer from the servos. The M7C switches to transmit before sending, switches back to receive right after, and the servos start answering 20 µs later.**

```mermaid
sequenceDiagram
    participant PC as PC
    participant M as M7C
    participant T as Adapter board
    participant SA as Servos
    PC->>M: request packet (read position, 17 bytes)
    Note over M: TXEN = 1 (transmit)
    M->>T: TX
    T->>SA: DATA 0.17 ms
    Note over M: last bit sent, TXEN = 0 (within 20 µs)
    Note over SA: wait 20 µs
    SA-->>T: reply packet 50 bytes 0.5 ms
    T-->>M: RX
    M-->>PC: forwarded unchanged
```

Four numbers to remember:

| Number | Meaning |
|---|---|
| **1 Mbps** | Servo bus speed, 10 µs per byte |
| **20 µs** | How long a servo waits before answering. The M7C must be back in receive mode by then |
| **about 0.7 ms** | Wire time to read the 3 servos of one finger (excluding USB) |
| **about 34 ms** | How long the PC waits before giving up on a missing answer |

Two kinds of packets:

- **Read (Sync Read / Fast Sync Read)**: question and answer, solid arrow out, dashed arrow back.
- **Write (Sync Write)**: send only, no answer. One packet writes the goal positions of 3 servos at once.

---

## Minutes 5–7: what the PC software does

**orca_core is the official open-source software of the ORCA hand. It only supports one serial port, so we added a router, MultiBusClient, that drives 6 ports. Only 17 lines of the official code were changed.**

- Write `port: multibus` in the config, and list in `buses.yaml` which IDs belong to which board.
- At start-up it pings every COM port and sees which IDs answer, which tells it which board drives which finger. If anything does not match, it refuses to start. It never reports "connected" with only one finger.
- Read: the 6 boards are read in turn and the results are put back into 17 values. Write: the IDs are split into 6 packets, one per board.
- 47 automated tests, using the official driver with a simulated serial port.

---

## Minutes 8–11: how the demo runs

**The demo does three poses (open, power grasp, pinch), then returns to neutral, 3 times. Each pose reads the current position once, then moves there in 8 small steps, 20 ms apart.**

```mermaid
sequenceDiagram
    participant PC as PC
    participant M as M7C ×6
    participant SA as Servos ×17
    Note over PC: connect, torque on, mode 5, current limit 300 mA, neutral
    loop 3 times
        loop open / grasp / pinch / neutral
            PC->>M: read current position (boards in turn)
            M-->>PC: 17 positions
            loop 9 points, 20 ms apart
                PC-)M: write goal position (one packet per board)
                M-)SA: forwarded, no reply
            end
        end
        PC->>M: after neutral, check arrival every 20 ms
        M-->>PC: all stopped
    end
    PC->>M: end: torque off servo by servo
```

- **Mode 5 = current-limited position control.** The servo moves toward its goal but never exceeds 300 mA. When it touches an object, the finger stops at the surface instead of pressing on.
- One pose takes about 0.2 s, one cycle about 1 s, most of it waiting for neutral.

---

## Minutes 12–13: current status

| Item | Status |
|---|---|
| Whole hand on U2D2 (official adapter) | Done: calibration, tensioning and poses all passed |
| Whole hand on 1 M7C instead of U2D2 | Working (Nov 4) |
| PC software for several M7C boards | Written, 47 tests passing, applied to orca_core on the company PC |
| 2 boards driving 2 fingers (real hardware) | An adapter board was damaged by 12 V on Nov 16. Repair steps are written. **State the actual result after the repair yourself** |
| 6 boards | Supported by the software (edit `buses.yaml`), hardware not wired yet |

---

## Minutes 14–15: risks and next steps

**Drawing the sequence diagrams exposed 3 risks, each with a countermeasure:**

1. **The M7C has only 20 µs to switch back to receive** (2 byte-times at 1 Mbps). Switching late causes intermittent timeouts. Countermeasure: switch directly in the "transmission complete" interrupt, or raise the servos' reply delay from 20 µs to 100 µs, which costs only 0.08 ms per read.
2. **One board dropping out slows down the other fingers.** Each timeout waits 34 ms, and the 6 boards take turns. Countermeasure: run the 6 boards in parallel (`parallel: true`) and add a "stop everything when one board drops out" guard.
3. **The demo does not wait for each pose to complete.** Each pose gets only about 0.17 s, so the hand slides through them. Countermeasure: raise the steps from 8 to 50, about 1 s per pose.

**Next steps:** get 2 boards running two fingers → measure the real cycle time with `bus_timing.py` → 6 boards → new architecture (a master MCU on top, force sensors later).

---

## Likely questions

| Question | Answer |
|---|---|
| Why 6 M7C boards instead of one U2D2? | Each finger gets its own bus, so a problem on one does not affect the others. It is also the basis for adding sensors and local control on the MCUs later |
| How fast is the control cycle? | On the wire, one finger takes about 0.7 ms to read and 0.3 ms to write. The real value with USB has not been measured yet. Next step: measure with `bus_timing.py` |
| Do the 6 fingers move at the same time? | The 3 servos of one finger share one packet and move together. Fingers are a few milliseconds apart, invisible to the eye |
| Can it crush an object? | Current is capped at 300 mA, no more force beyond that. Finer control needs the force sensors |
| How much of the official code was changed? | One file, 17 added lines, all wrapped in markers, fully reversible |
| What does the M7C firmware do? | Byte-by-byte pass-through: bytes from the PC go to the servos, the servos' answers go back to the PC unchanged, and the transmit/receive direction switches automatically |
| What is this kind of chart called? | A UML sequence diagram (シーケンス図). Solid arrows are requests, dashed arrows are replies |
