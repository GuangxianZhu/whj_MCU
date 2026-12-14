# 1 第一阶段：电脑控手

```mermaid
flowchart LR
    PC["PC<br/>orca_core<br/>（一个 COM 口）"] -- "USB 虚拟串口<br/>UART0" --> M55["M55M1<br/>看帧头的板号<br/>分发"]
    M55 -- "UART1 = 板 0" --> B0["M7C 0<br/>食指 7 8 9"]
    M55 -- "UART7 = 板 1" --> B1["M7C 1<br/>中指 6 17 2"]
    M55 -- "UART3 = 板 2" --> B2["M7C 2<br/>无名指 5 4 3"]
    M55 -- "UART4 = 板 3" --> B3["M7C 3<br/>小指 14 15 16"]
    M55 -- "UART5 = 板 4" --> B4["M7C 4<br/>拇指 13 12 11"]
    M55 -. "UART6 = 板 5（先关着）" .-> B5["M7C 5<br/>手腕 1 + 拇指 10"]
```

动作逻辑全部在 PC 的 orca_core。M55 只看每帧第 1 个字节的板号，把后面的 Dynamixel 包原样转给对应的 M7C，应答加上板号送回 PC。M7C 的固件不改。

| 这个文件夹里 | 内容 |
|---|---|
| `firmware/M55_Hub6/` | **周一用这个**：`main.c`（时钟、引脚、中断）、`hub.c`（分发）、`hub.h`、`hub_port.h`，复制进 TxRx 工程；里面的 `Keil/` 是独立工程，不建议用 |
| `firmware/replace_TxRx_main/main.c` | 备用：同样的代码拼成一个文件，只替换 TxRx 工程的 `main.c` |
| `pc/hub_test.py` | 测试脚本：status / loopback / scan / stress |
| `pc/m55hub.py` | PC 端：把 M55 后面的每块板变成一个“虚拟串口”，板号自动加 |
| `pc/buses_m55.yaml` | orca_core 用的表：哪些舵机 ID 在哪块板 |
| `pc/setup_orca.py` | 一条命令把现有的 orca_core 切到“经 M55”（F 步），`--undo` 切回去 |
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

每一步通过再做下一步。命令都在 `m55_hub\1_phase1_pc_control\pc` 里敲。M55 的 COM 号不用填，脚本自己找（见 B 步的说明）。

```bat
cd m55_hub\1_phase1_pc_control\pc
```

### A. 烧固件

**硬件**：PC（装了 Keil 和 M55M1 BSP）+ M55M1，USB 线插在板载调试器那个口。排针上什么都不接，M7C 和舵机不需要。

用你已经能编译、能下载的那个 TxRx 工程，不新建工程。`main.c` 只放硬件部分（时钟、引脚、中断、主循环），分发逻辑在 `hub.c`。

**做法 1（推荐）：把分开的文件加进 TxRx 工程**

1. 打开 TxRx 工程所在的文件夹（BSP 里是 `SampleCode\StdDriver\UART_TxRxFunction\`），把里面的 `main.c` 改名留底，比如 `main_周五.c`。改了名的文件不在工程里，不影响编译。
2. 把这里 `firmware\M55_Hub6\` 里的 4 个文件复制进去：`main.c`、`hub.c`、`hub.h`、`hub_port.h`。
3. 用 Keil 打开原来那个工程。左边 Project 窗口里，在 **User** 组上点右键 → **Add Existing Files to Group 'User'...** → 选 `hub.c` → Add → Close。`.h` 文件不用加。
4. Rebuild，Download（F8）。
5. 板上的绿灯每秒闪一次 = 程序在跑。

| 编译时看到 | 原因 |
|---|---|
| `Undefined symbol hub_init`（或 `hub_poll`） | 第 3 步没做，`hub.c` 没加进工程 |
| `'hub.h' file not found` | `hub.h`、`hub_port.h` 没和 `main.c` 放在同一个文件夹 |

**编辑器里 `HUB_NUM_BUS` 这类名字下面有红色波浪线**：那是 Keil 编辑器边打字边做的检查，不是编译结果，它经常找不到同文件夹里的 `.h` 而误报。以 Rebuild 之后下面 Build Output 窗口的最后一行为准：

| Build Output 最后一行 | 意思 |
|---|---|
| `0 Error(s)` | 编译通过，波浪线不用管，直接 Download |
| 有 Error | 看第一条 error。`'hub.h' file not found` 或 `use of undeclared identifier 'HUB_NUM_BUS'` = `hub.h` 没在 `main.c` 旁边，回到第 2 步把 4 个文件重新复制一遍 |
| 只有 Warning，`0 Error(s)` | 能下载。`discards qualifiers`（main.c 的 `UART_Write` 那两行）是旧版 BSP 才有的无害警告，12-14 起的 `main.c` 已经不再出现；别的警告把文件名和行号告诉我 |

文件一定要用 `git pull` 或网页上 Code → Download ZIP 拿到的原件，不要从网页或聊天里复制文字再粘贴成文件：引号和缩进会被改掉，Python 会报 `invalid syntax`，Keil 会出奇怪的警告。

`HUB_NUM_BUS` 写在 `hub.h` 第 24 行（`#define HUB_NUM_BUS 6u`，意思是一共 6 路）。

想换回周五的程序：把 `main.c` 的名字换回来，重新编译下载（`hub.c` 留在工程里不碍事）。

**做法 2（备用）：单文件版，只换 `main.c`**

做法 1 加文件以后编译或下载出问题时用。把 `firmware\replace_TxRx_main\main.c` 复制过去当 `main.c`，工程里什么都不加（之前加过 `hub.c` 的话，在 Project 窗口里对它点右键 → Remove）。这个文件是把上面 4 个文件拼成一个，代码相同，要改的设置用 `/* SETTING */` 标着。

**做法 3（不建议）：独立工程**

把 `firmware\M55_Hub6` 整个文件夹复制到 BSP 的 `SampleCode\StdDriver\` 下面，打开 `M55_Hub6\Keil\M55_Hub6.uvprojx`。这个工程没有在 Keil 里打开过。

### B. 只插 USB：M55 活着吗

**硬件**：和 A 相同，只有 PC + M55M1 + USB 线。排针上什么都不接。

1. 板上 VCOM 拨码开关 1、2 拨到 ON。关掉占着这个 COM 口的串口助手。
2. 运行：

```bat
python hub_test.py status
```

通过：先打印一行 `M55M1 found on COM7`（数字是它自己找到的），然后 `[ OK ] status: hub firmware version 2, boards switched on: [0, 1, 2, 3, 4]`。

不过时：打印 `no M55M1 hub found. Asked: COM3, COM7 ...` = 这些口都问过了，没有一个是 M55。查 USB 线、固件烧了没有、VCOM 拨码开关、有没有别的程序占着这个口。

COM 号怎么自动找的：脚本向电脑上每一个 USB 串口发一个 11 字节的询问（“你是 M55 吗”），只有烧了这个固件的 M55 会回答。别的设备收到后不认识，不会有动作。

| 想要 | 写法 |
|---|---|
| 自动找（默认） | 什么都不写：`python hub_test.py status` |
| 自己指定 | `python hub_test.py --port COM7 status` |
| 整台电脑都固定用某个口，不让它去问别的串口 | 先执行 `set M55HUB_PORT=COM7` |

两段的速度：

| 哪一段 | 速度 | 在哪设 |
|---|---|---|
| PC ↔ M55（调试器的虚拟串口） | 115200 | `main.c` 的 `PC_BAUD`；PC 端默认也是 115200 |
| M55 ↔ M7C ↔ 舵机 | 1 Mbps | `main.c` 的 `BUS_BAUD`；`buses.yaml` 的 `baudrate` |

115200 下，5 块板 15 个舵机读一轮：真机实测 `stress` 的 median 是 78 ms（12-14，每秒 13 次左右），张开闭合够用。其中线上传数据大约占 30 ms，其余是 USB 虚拟串口每次收发的等待。想更快，见本页后面的“PC 这一段提速到 1 Mbps”。

### C. 杜邦线回环：5 路 UART 的引脚对不对（不接 M7C）

**硬件**：PC + M55M1 + USB 线 + 5 根杜邦线。M7C 和舵机不接，舵机电源不用开。

把每一路的 TX 和 RX 用杜邦线短接。引脚表（12-14 按你实际接的脚更新，板 4 当天上午从 D7 / D6 改到 J7.3 / J7.4；三个阶段的固件用同一张表）：

| 板号 | 手指 | 你叫它 | 芯片里的 UART | TX 脚（M55 发） | RX 脚（M55 收） | 在哪排针上 | 短接 |
|---|---|---|---|---|---|---|---|
| 0 | 食指 index | uart 1 | UART1 | D1（PB3） | A0（PB6） | NU4 / NU3 | D1 ↔ A0 |
| 1 | 中指 middle | uart 2 | **UART7** | J7.7（PE3） | J7.8（PE2） | J7 | J7.7 ↔ J7.8 |
| 2 | 无名指 ring | uart 3 | UART3 | D3（PC10） | D2（PC9） | NU4 | D3 ↔ D2 |
| 3 | 小指 pinky | uart 4 | UART4 | D9（PI12） | D8（PI13） | NU2 | D9 ↔ D8 |
| 4 | 拇指 thumb | uart 5 | UART5 | J7.3（PE7） | J7.4（PE6） | J7 | J7.3 ↔ J7.4 |
| 5（关着） | 手腕 + 拇指 CMC | uart 6 | UART6 | D5（PC12） | D4（PC11） | NU4 | 不接 |

- 板号 = 你说的 uart 号减 1。哪根手指接哪一路（12-14 你确认的）和 `buses_m55.yaml` 一致。
- 括号里的 PB3 这类名字是芯片引脚名，D1、A0、J7.7 是板子排针上印的名字，两个说的是同一个脚。
- 板 1 在芯片里走的是 UART7：J7.7 / J7.8 这两个脚芯片只给了 UART7 这一个串口功能。接线照你现在的不用动，板号还是 1，PC 端什么都不用改。
- 如果你那份程序里板 1 用的 UART 编号不是 7，或者脚不是 J7 的第 7、8 针，告诉我，我再改。

```bat
python hub_test.py loopback
```

通过：5 行 `[ OK ] loopback board n`，加一行 `5 boards at the same time`。

不过时：哪一行 FAIL 就是哪一路。先查那根杜邦线；线没问题，告诉我是哪一路，我换脚。

### D. 接 1 块 M7C（板 0）

**硬件**：PC + M55M1 + USB 线 + 1 块 M7C（周五已通的那块，带转接电路和它后面的 3 个舵机）+ 3 根线 + 舵机电源。其余 4 路空着。

1. 断电。拔掉 D1 ↔ A0 的短接线。
2. 接 3 根线，和你已经跑通的那一路接法相同：M55 的 D1（TX）→ M7C 的 RX，M55 的 A0（RX）← M7C 的 TX，GND ↔ GND。
3. 给舵机上电，运行：

```bat
python hub_test.py scan
```

通过：`board 0 (UART1): [...]` 里是这块 M7C 后面的 3 个舵机 ID（食指那块是 `[7, 8, 9]`）。这一路的硬件 12-11 已经确认过，这里验证的是新固件。

不过时：`nothing answers` → TX、RX 是否接反；GND 是否接了；M7C 侧波特率是不是 1 Mbps（`main.c` 的 `BUS_BAUD`）。

### E. 接到 5 块

**硬件**：PC + M55M1 + USB 线 + 5 块 M7C（各带转接电路）+ 15 个舵机（整只手，手腕除外）+ 15 根线 + 舵机电源。

1. 断电，按 C 的表把板 1–4 接上。每块 3 根线：TX、RX、GND。

   “GND 连在一起”的意思：M55 和每一块 M7C 的 GND（地，0 V）之间都要有线连通。UART 的高低电平是相对 GND 量的，地不通，信号就读不对。M55 排针上标 GND 的脚不够 5 个，用面包板边上那条蓝色（−）的长排当汇流条：

   ```
   M55 的 GND ────┐
   M7C 0 的 GND ──┤
   M7C 1 的 GND ──┤   都插在面包板同一条蓝色（−）长排上
   M7C 2 的 GND ──┤
   M7C 3 的 GND ──┤
   M7C 4 的 GND ──┘
   ```

   检查：断电状态下，万用表打到蜂鸣档，一支表笔碰 M55 的 GND，另一支依次碰每块 M7C 的 GND，都响才算接好。
2. `python hub_test.py scan`：应该是 5 行、共 15 个舵机，每块板上的 ID 和最上面的图一致。出现 `[WARN] IDs ... answer on more than one board` = 两条 DATA 线在电源板上连在一起了。
3. `python hub_test.py stress`：通过标准是 `failed reads 0`。把 `median` 那个毫秒数发给我。
4. 最后打印的表里，`junk`、`bad_crc`、`lost` 三列应该都是 0。不是 0 就是那一路有干扰或丢字节。

### F. orca_core 经 M55 控制手

**硬件**：和 E 相同，接线不用动。PC 上多需要 orca_core 的运行环境、`config.yaml` 和标定文件。这一步手会动，手边不要放东西。

不新建 orca_core。继续用现在那份（11 月改过、能控 6 块 M7C 的那份），加 1 个文件、换 1 个文件、换 1 个设置。

**一条命令换好**（在平时运行 orca 脚本的那个环境里敲，`%CFG%` 是你的 `config.yaml` 的路径）：

```bat
uv run python <whj_MCU>\m55_hub\1_phase1_pc_control\pc\setup_orca.py %CFG%
```

它做的就是下面图里的 3 件事，每一件都先留底，不会给手发任何东西：

```
orca_core\orca_core\hardware\
├─ multibus_client.py   ← 用新的覆盖（只比 11 月的多 10 行），旧的留成 multibus_client.py.bak
├─ m55hub.py            ← 新增
└─ 其它文件              ← 不动

orca_core\orca_core\hardware_hand.py   ← 不动（11 月改的 3 处保留）

手的设置文件夹\
├─ config.yaml          ← 不动（已经是 port: multibus）
├─ buses.yaml           ← 换成 M55 版，旧的留成 buses_6com.yaml
└─ calibration.yaml     ← 不动
```

通过：最后一行 `[ OK ] done.`。退回 6 个 COM 口的接法：同一条命令后面加 `--undo`。

`buses.yaml` 里不用填 COM 号：M55 版的端口写的是 `m55:0@auto`，`auto` = 自己找 M55（和 B 步同一个办法）。换 USB 口、COM 号变了也不用改文件。想写死就把 `auto` 换成 `COM7`。

**端口名怎么读**：`m55:0@COM7` 里 `@` 后面的 `COM7` 是 **M55 的 COM 口**（电脑和 M55 之间那一根 USB 线），不是 M7C 的。`@` 前面的 `0` 是板号，表示 M55 后面的第几块 M7C。

```
经过 M55（现在）：电脑只看得到 1 个 COM 口

  电脑 ──USB── COM7 ── M55M1 ─┬─ UART1 ── M7C 板 0（食指）    m55:0@COM7
                              ├─ UART7 ── M7C 板 1（中指）    m55:1@COM7
                              ├─ UART3 ── M7C 板 2（无名指）  m55:2@COM7
                              ├─ UART4 ── M7C 板 3（小指）    m55:3@COM7
                              └─ UART5 ── M7C 板 4（拇指）    m55:4@COM7

原来的接法：每块 M7C 自己一根 USB 线，电脑看得到 6 个 COM 口

  电脑 ─┬─USB── COM3 ── M7C（食指）    COM3
        ├─USB── COM4 ── M7C（中指）    COM4
        └─ ……
```

| 写法 | `@` 后面是谁的口 | M7C 的 USB 线 |
|---|---|---|
| `m55:0@auto` | M55 的，自动找 | 不插 |
| `m55:0@COM7` | M55 的，你指定 | 不插 |
| `COM3` | M7C 自己的 | 每块都插 |

- 经过 M55 时，5 行的 `@` 后面写同一个口（同一块 M55），只有板号不同。
- 经过 M55 时，M7C 在电脑上没有 COM 口。M7C 的 USB 线不用插到电脑上。
- 想知道 M55 现在是哪个 COM 号：跑 B 步的 `python hub_test.py status`，第一行 `M55M1 found on COMx` 就是。

不用脚本、手动做也行，结果相同：

| 步 | 文件 | 从哪拿 | 做法 |
|---|---|---|---|
| 1 | `m55hub.py` | 这里的 `pc\` | 复制进 `orca_core\orca_core\hardware\` |
| 2 | `multibus_client.py` | 仓库根目录 `tools\orca\multibus\` | 先把旧的复制一份留底，再覆盖 |
| 3 | `buses.yaml` | 这里的 `pc\buses_m55.yaml` | 旧的改名 `buses_6com.yaml`；新的复制到 `config.yaml` 旁边，改名 `buses.yaml` |

**不复制整个文件、直接在自己的文件上改（`setup_orca.py` 跑不了时用）**：一共 3 处。

改动 1：把 `pc\m55hub.py` 复制到 `orca_core\orca_core\hardware\` 里，和 `multibus_client.py` 放在一起。这个文件是新增的，不用改内容。

改动 2：打开 `orca_core\orca_core\hardware\multibus_client.py`，找到这一行（在文件开头的 import 后面）：

```python
logger = logging.getLogger(__name__)
```

在它下面空一行，加这 5 行（`from` 和 `_m55hub.install()` 前面是 4 个空格）：

```python
try:
    from . import m55hub as _m55hub
    _m55hub.install()
except ImportError:
    _m55hub = None
```

改动 3：打开 `config.yaml` 旁边的 `buses.yaml`（先复制一份留底，叫 `buses_6com.yaml`），把 `buses:` 下面的内容换成这 5 行，`baudrate` 和 `parallel` 两行不动：

```yaml
buses:
  index:  {ids: [7, 8, 9],    port: "m55:0@auto"}
  middle: {ids: [6, 17, 2],   port: "m55:1@auto"}
  ring:   {ids: [5, 4, 3],    port: "m55:2@auto"}
  pinky:  {ids: [14, 15, 16], port: "m55:3@auto"}
  thumb:  {ids: [13, 12, 11], port: "m55:4@auto"}
```

- 每行开头是 2 个空格，不能用 Tab。手腕那一行（`wrist_cmc`）不写，或者前面加 `#`。
- `auto` 找不到 M55 时换成 COM 号，比如 `"m55:0@COM7"`，5 行写同一个 COM 号。
- `config.yaml` 不用改（`port: multibus` 保持原样），`hardware_hand.py` 不用改。

**换好以后验证**：用 4 个现成的脚本由轻到重各跑一遍。

```
不会动 ───────────────────────────────────────→ 动得最多
① bus_timing.py   ② neutral.py   ③ manual_control.py   ④ main_demo.py
```

| 顺序 | 脚本 | 在哪 | 做什么 | 手会动吗 | 通过标准 |
|---|---|---|---|---|---|
| ① | `bus_timing.py` | 本仓库 `tools\orca\` | 连上手，把所有电机连读 200 轮，报每轮多少毫秒 | 不会 | `connect: True`，`stale / failed reads: 0` |
| ② | `neutral.py` | orca_core 的 `scripts\` | 开力矩，走到中立位 | 会，幅度小 | 手回到中立姿势 |
| ③ | `manual_control.py` | orca_core 的 `scripts\` | 屏幕上每个关节一个滑块，拖哪个动哪个 | 拖才动 | 每根手指都跟着滑块动，没有动错手指 |
| ④ | `main_demo.py` | orca_core 的 `examples\` | 张开、握拳、捏，循环 3 次 | 会，幅度大 | 动作完整、不卡 |

```bat
uv run python <whj_MCU>\tools\orca\bus_timing.py %CFG%
uv run python scripts\neutral.py %CFG%
uv run python scripts\manual_control.py %CFG%
uv run python examples\main_demo.py %CFG%
```

①不通就不做②。②③正常了再做④。②③④需要这只手的标定文件在 `config.yaml` 旁边；没有标定文件时官方脚本会自己开始标定，所以先确认文件在。

规则：

- 新的 `multibus_client.py` 两种接法都认：端口写 `COM3` 这种是原来 6 个 COM 口的走法，写 `m55:0@auto` 或 `m55:0@COM7` 这种才经过 M55。
- 退回 6 个 COM 口的接法：`setup_orca.py %CFG% --undo`（或手动把 `buses.yaml` 换回留底的 `buses_6com.yaml`），代码不用动。
- 公司那份 `multibus_client.py` 如果自己改过，脚本会把它留成 `.bak`，换完以后对比一下。
- A–E 不需要碰 orca_core，做到这一步再动。

orca_core 启动时会提示 1、10 号电机没有应答并把它们排除，这是预期的（手腕那块板关着）。

`buses.yaml` 里的 `baudrate: 1000000` 是舵机那一段的速度，不要改。PC ↔ M55 这一段的 115200 不用在 orca_core 里设。

## PC 这一段提速到 1 Mbps（可选，第一阶段通过以后再试）

1. `main.c` 里 `PC_BAUD` 改成 `1000000u`，重新编译烧录。
2. `python hub_test.py --baud 1000000 status`。通过就说明调试器的虚拟串口支持 1 Mbps；再跑一次 `stress`，`failed reads 0` 才算能用。
3. 之后运行 orca_core 或 `m55_poses.py` 之前先执行 `set M55HUB_BAUD=1000000`，`hub_test.py` 每次加 `--baud 1000000`。

不通就把 `PC_BAUD` 改回 `115200u`。

## 以后启用手腕那一路（板 5）

1. `hub.h` 里 `HUB_BUS_MASK` 从 `0x1Fu` 改成 `0x3Fu`（单文件版在 `main.c` 里，标着 `/* SETTING */`），重新编译烧录。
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
| 板号和 UART | 板 0–5 = M55 的 UART1、UART7、UART3、UART4、UART5、UART6（C 步的引脚表） |
| 包的长度 | M55 从 Dynamixel 包头里的长度字段知道一包到哪里结束 |
| 出错时 | 不像包的字节丢掉并计数；PC 发来的包 CRC 不对就不转发；半个包停 5 ms 以上就丢掉 |

板号由 `m55hub.py` 按 `buses.yaml` 自动加，不用手填。
