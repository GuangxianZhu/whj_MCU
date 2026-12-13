# 1 第一阶段：电脑控手

```mermaid
flowchart LR
    PC["PC<br/>orca_core<br/>（一个 COM 口）"] -- "USB 虚拟串口<br/>UART0" --> M55["M55M1<br/>看帧头的板号<br/>分发"]
    M55 -- "UART1 = 板 0" --> B0["M7C 0<br/>食指 7 8 9"]
    M55 -- "UART2 = 板 1" --> B1["M7C 1<br/>中指 6 17 2"]
    M55 -- "UART3 = 板 2" --> B2["M7C 2<br/>无名指 5 4 3"]
    M55 -- "UART4 = 板 3" --> B3["M7C 3<br/>小指 14 15 16"]
    M55 -- "UART5 = 板 4" --> B4["M7C 4<br/>拇指 13 12 11"]
    M55 -. "UART6 = 板 5（先关着）" .-> B5["M7C 5<br/>手腕 1 + 拇指 10"]
```

动作逻辑全部在 PC 的 orca_core。M55 只看每帧第 1 个字节的板号，把后面的 Dynamixel 包原样转给对应的 M7C，应答加上板号送回 PC。M7C 的固件不改。

| 这个文件夹里 | 内容 |
|---|---|
| `firmware/M55_Hub6/` | M55 固件的 Keil 工程：`main.c`（时钟、引脚、中断）、`hub.c`（分发） |
| `pc/hub_test.py` | 测试脚本：status / loopback / scan / stress |
| `pc/m55hub.py` | PC 端：把 M55 后面的每块板变成一个“虚拟串口”，板号自动加 |
| `pc/buses_m55.yaml` | orca_core 用的表：哪些舵机 ID 在哪块板 |
| `改了哪里_文件说明.md` | 固件对照 BSP 原例程逐段说明 |

没有硬件时先做 [`../0_virtual/README.md`](../0_virtual/README.md)，下面的命令在那里都能练。

## `hub_test.py` 是什么，为什么不在 orca_core 里做

`hub_test.py` 是一把“万用表”：只用来查线路通不通，查完就不用了。真正控制手的是 orca_core，在清单的 F 步。

```
           ┌─ status ─┐
           │          │
PC ──USB──→ M55 ──UART──→ M7C ──→ 舵机
           │    └ loopback ┘        │
           └──────── scan / stress ─┘
```

| 命令最后一个词 | 查什么 | 需要接什么 | 手会动吗 |
|---|---|---|---|
| `status` | 只问 M55 自己：活着吗、每一路转发了多少包 | 只插 USB | 不会 |
| `loopback` | 每路 UART 的 TX、RX 短接，发出去的包回得来吗 | 杜邦线，不接 M7C | 不会 |
| `scan` | 每块 M7C 后面有哪些舵机在回答 | M7C 和舵机 | 不会（只读） |
| `stress` | 所有舵机连读 1000 轮，数丢了几次 | M7C 和舵机 | 不会（只读） |
| `all` | status + scan + stress | | 不会 |

不放进 orca_core 的原因：

| | `hub_test.py` | orca_core |
|---|---|---|
| 需要什么 | 只要 pyserial，线接一半也能查 | 要 config、标定，要整只手的电机都在 |
| 出错时 | 一段一段查，哪一步 FAIL 就是哪一段 | 只说“某某电机没应答”，分不出是 USB、M55、哪一路 UART 还是 M7C |
| 能问 M55 吗 | 能（板号 `F0`，M55 回答转发了多少包、收到多少坏包） | 不能，它只认识舵机 |
| 会不会让手动 | 只读不写，不会 | 一连上就可能开力矩 |
| 是谁的代码 | 本仓库的测试工具 | 官方代码，只加了 10 行和一个文件，改得越少以后越容易跟官方更新 |

顺序：先用 `hub_test.py` 把线路查干净（A–E），再上 orca_core（F）。

## 周一联调清单

### 每一步需要的硬件

```
A B   PC ──USB── M55                                        （排针上什么都不接）
C     PC ──USB── M55 ⟲ 5 根杜邦线把 5 路的 TX、RX 各自短接     （不接 M7C）
D     PC ──USB── M55 ──3 根线── M7C × 1 ── 3 个舵机           （舵机电源开）
E F   PC ──USB── M55 ──15 根线── M7C × 5 ── 15 个舵机（整只手） （舵机电源开）
```

| 步骤 | PC | M55M1 + USB 线 | 杜邦线 | M7C（含转接电路） | 舵机 | 舵机电源 | PC 上的软件 |
|---|---|---|---|---|---|---|---|
| A 烧固件 | ✔ | ✔ | — | — | — | — | Keil、M55M1 BSP |
| B status | ✔ | ✔ | — | — | — | — | Python + pyserial |
| C loopback | ✔ | ✔ | 5 根（短接用） | — | — | — | 同上 |
| D 接 1 块 | ✔ | ✔ | 3 根 | 1 块（周五已通的那块） | 它后面的 3 个 | ✔ | 同上 |
| E 接 5 块 | ✔ | ✔ | 15 根 | 5 块 | 15 个（整只手，手腕除外） | ✔ | 同上 |
| F orca_core | ✔ | ✔ | 15 根 | 5 块 | 15 个 | ✔ | orca_core 环境 + `config.yaml`、标定文件 |

要带齐的东西：PC、NuMaker-M55M1、USB 线 1 根、杜邦线 15 根以上、M7C 5 块（各带转接电路）、手（15 个舵机）、舵机电源。手腕那块 M7C 和 1、10 号舵机这一阶段用不到。

M7C 和舵机怎么供电，照周五那一路的接法，每块都一样。

每一步通过再做下一步。命令都在 `m55_hub\1_phase1_pc_control\pc` 里敲，`COM7` 换成 M55 的 COM 号。

```bat
cd m55_hub\1_phase1_pc_control\pc
```

### A. 烧固件

**硬件**：PC（装了 Keil 和 M55M1 BSP）+ M55M1，USB 线插在板载调试器那个口。排针上什么都不接，M7C 和舵机不需要。

1. 把 `firmware\M55_Hub6` 整个文件夹复制到 BSP 的 `SampleCode\StdDriver\` 下面，变成 `M55M1BSP\SampleCode\StdDriver\M55_Hub6\`，和 `UART_TxRxFunction` 并排。
2. 用 Keil 打开 `M55_Hub6\Keil\M55_Hub6.uvprojx`，Build（F7），Download（F8）。
3. 板上的绿灯每秒闪一次 = 程序在跑。

不过时：工程打不开或编译报错，就复制一份 BSP 自带的 `SampleCode\StdDriver\UART_TxRxFunction`，把 `main.c` 换成这里的，把 `hub.c`、`hub.h`、`hub_port.h` 放到 `main.c` 旁边，在 Keil 左边 User 组上右键 → Add Existing Files → 选 `hub.c`。

### B. 只插 USB：M55 活着吗

**硬件**：和 A 相同，只有 PC + M55M1 + USB 线。排针上什么都不接。

1. 板上 VCOM 拨码开关 1、2 拨到 ON。关掉占着这个 COM 口的串口助手。
2. 运行：

```bat
python hub_test.py --port COM7 status
```

通过：`[ OK ] status: hub firmware version 2, boards switched on: [0, 1, 2, 3, 4]`。

不过时：最可能是调试器的虚拟串口不支持 1 Mbps。把 `main.c` 里的 `PC_BAUD` 改成 `115200` 重新烧，以后每条 `hub_test.py` 命令都加 `--baud 115200`：

```bat
python hub_test.py --port COM7 --baud 115200 status
```

115200 能通就先用它往下做，并告诉我。

### C. 杜邦线回环：5 路 UART 的引脚对不对（不接 M7C）

**硬件**：PC + M55M1 + USB 线 + 5 根杜邦线。M7C 和舵机不接，舵机电源不用开。

在 Arduino 排针上把每一路的 TX 和 RX 用杜邦线短接：

| 板号 | UART | RX 脚 | TX 脚 | 短接 |
|---|---|---|---|---|
| 0 | UART1 | D0（PB2） | D1（PB3） | D0 ↔ D1 |
| 1 | UART2 | A4（PB0） | A5（PB1） | A4 ↔ A5 |
| 2 | UART3 | D2（PC9） | D3（PC10） | D2 ↔ D3 |
| 3 | UART4 | D13（PA2） | D10（PA3） | D13 ↔ D10 |
| 4 | UART5 | D6（PB4） | D7（PB5） | D6 ↔ D7 |
| 5（关着） | UART6 | D4（PC11） | D5（PC12） | 不接 |

```bat
python hub_test.py --port COM7 loopback
```

通过：5 行 `[ OK ] loopback board n`，加一行 `5 boards at the same time`。

不过时：哪一行 FAIL 就是哪一路。先查那根杜邦线；线没问题，告诉我是哪一路，我换脚。

你已经跑通的那一路用的是哪个 UART、哪两个脚，周一告诉我，我把上面这张表和 `main.c` 改成和它一致。

### D. 接 1 块 M7C（板 0）

**硬件**：PC + M55M1 + USB 线 + 1 块 M7C（周五已通的那块，带转接电路和它后面的 3 个舵机）+ 3 根线 + 舵机电源。其余 4 路空着。

1. 断电。拔掉 D0 ↔ D1 的短接线。
2. 接 3 根线，和你已经跑通的那一路接法相同：M55 的 D1（TX）→ M7C 的 RX，M55 的 D0（RX）← M7C 的 TX，GND ↔ GND。
3. 给舵机上电，运行：

```bat
python hub_test.py --port COM7 scan
```

通过：`board 0 (UART1): [...]` 里是这块 M7C 后面的 3 个舵机 ID（食指那块是 `[7, 8, 9]`）。这一路的硬件 12-11 已经确认过，这里验证的是新固件。

不过时：`nothing answers` → TX、RX 是否接反；GND 是否接了；M7C 侧波特率是不是 1 Mbps（`main.c` 的 `BUS_BAUD`）。

### E. 接到 5 块

**硬件**：PC + M55M1 + USB 线 + 5 块 M7C（各带转接电路）+ 15 个舵机（整只手，手腕除外）+ 15 根线 + 舵机电源。

1. 断电，按 C 的表把板 1–4 接上（每块 3 根线，GND 全部连在一起）。
2. `python hub_test.py --port COM7 scan`：应该是 5 行、共 15 个舵机，每块板上的 ID 和最上面的图一致。出现 `[WARN] IDs ... answer on more than one board` = 两条 DATA 线在电源板上连在一起了。
3. `python hub_test.py --port COM7 stress`：通过标准是 `failed reads 0`。把 `median` 那个毫秒数发给我。
4. 最后打印的表里，`junk`、`bad_crc`、`lost` 三列应该都是 0。不是 0 就是那一路有干扰或丢字节。

### F. orca_core 经 M55 控制手

**硬件**：和 E 相同，接线不用动。PC 上多需要 orca_core 的运行环境、`config.yaml` 和标定文件。这一步手会动，手边不要放东西。

在公司电脑的 orca_core 里只动 2 个文件和 1 个设置：

1. 把这里的 `pc\m55hub.py` 复制到 `orca_core\orca_core\hardware\`。
2. 把仓库根目录 `tools\orca\multibus\multibus_client.py` 复制到同一个文件夹，覆盖旧的（只多了 10 行，用来认 `m55:` 这种端口）。
3. 把这里的 `pc\buses_m55.yaml` 复制到 `config.yaml` 旁边，改名 `buses.yaml`（先把原来的改名留底），把里面的 `COM7` 都换成 M55 的 COM 号。
4. 按原来的顺序验证：`bus_timing.py` → `manual_control.py` → 中立 → `main_demo.py`。

orca_core 启动时会提示 1、10 号电机没有应答并把它们排除，这是预期的（手腕那块板关着）。

B 里如果改用了 115200，运行 orca 命令前先执行 `set M55HUB_BAUD=115200`。

## 以后启用手腕那一路（板 5）

1. `firmware\M55_Hub6\hub.h` 里 `HUB_BUS_MASK` 从 `0x1Fu` 改成 `0x3Fu`，重新编译烧录。
2. `buses.yaml` 里去掉 `wrist_cmc` 那一行开头的 `#`。
3. 接线：UART6，D4（RX）、D5（TX）。

## 帧格式

两个方向相同：**1 个字节的板号 + 1 个原样的 Dynamixel 包**。

```
PC  → M55 ： 00 │ FF FF FD 00 07 03 00 01 19 36
             ↑    └──── 原样的 Dynamixel 包 ────┘
             板号
M55 → 板 0： FF FF FD 00 07 03 00 01 19 36            （去掉板号，从 UART1 发出）
板 0 → M55： FF FF FD 00 07 07 00 55 00 C4 04 34 36 B2 （舵机的应答，M7C 透传回来）
M55 → PC  ： 00 │ FF FF FD 00 07 07 00 55 00 C4 04 34 36 B2
             ↑ 从哪块板回来的
```

| 规则 | 内容 |
|---|---|
| 板号 | `00`–`05` = 6 块 M7C（`05` 现在关着，发给它的包 M55 直接丢掉）；`F0` = M55 自己 |
| 板号和 UART | 板号 n = M55 的 UART(n+1) |
| 包的长度 | M55 从 Dynamixel 包头里的长度字段知道一包到哪里结束 |
| 出错时 | 不像包的字节丢掉并计数；PC 发来的包 CRC 不对就不转发；半个包停 5 ms 以上就丢掉 |

板号由 `m55hub.py` 按 `buses.yaml` 自动加，不用手填。
