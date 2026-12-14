#!/usr/bin/env python3
"""Generate the three "what changed" documents from the real source files.

    python tools/gen_m55_changes_doc.py .

Writes
  m55_hub/1_phase1_pc_control/改了哪里_文件说明.md   (phase 1 against the BSP sample)
  m55_hub/2_phase2_buttons/比第一阶段多改了哪里.md    (phase 2 against phase 1)
  m55_hub/3_phase3_no_pc/比第二阶段多改了哪里.md      (phase 3 against phase 2)

Every "现在" code block and every diff is taken from the files in this
repository at run time, so the documents cannot drift from the code. The
"原文" blocks of the first document are short excerpts of the BSP sample
SampleCode/StdDriver/UART_TxRxFunction/main.c (OpenNuvoton/M55M1BSP, Apache-2.0).
"""
import difflib
import os
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "."
FW = "m55_hub/1_phase1_pc_control/firmware/M55_Hub6/"
PC = "m55_hub/1_phase1_pc_control/pc/"
FW2 = "m55_hub/2_phase2_buttons/firmware/M55_Hub6_P2/"
FW3 = "m55_hub/3_phase3_no_pc/firmware/M55_Hub6_P3/"


def cut(path, start, end=None, lang=None, through=None):
    """Lines of ``path`` from the first one containing ``start`` to the next
    one containing ``end`` (both included), as a fenced code block. Without
    ``end`` the block runs to the closing brace of the function."""
    lines = open(os.path.join(ROOT, path), encoding="utf-8").read().split("\n")
    a = next(i for i, line in enumerate(lines) if start in line)
    if end is None:
        # ``through``: keep going to the closing brace of that later function
        c = a if through is None else next(i for i in range(a, len(lines)) if through in lines[i])
        b = next(i for i in range(c, len(lines)) if lines[i] == "}")
    else:
        b = next(i for i in range(a, len(lines)) if end in lines[i])
    lang = lang or ("c" if path.endswith((".c", ".h")) else "python")
    return f"```{lang}\n" + "\n".join(lines[a:b + 1]) + "\n```"


def orig(text):
    return "```c\n" + text.strip("\n") + "\n```"


DOC = []
add = DOC.append

add("""# 改了哪里：文件说明（原文 + 备注）

这是**第一阶段**（电脑控手）的改动说明。这份文档由 `tools/gen_m55_changes_doc.py` 从仓库里的源文件直接截取生成，“现在”的代码和文件里的一字不差。第二阶段在这个基础上又加了什么，看 [`../2_phase2_buttons/比第一阶段多改了哪里.md`](../2_phase2_buttons/比第一阶段多改了哪里.md)。

## 0. 先看全貌

```
PC                                   M55M1                          M7C × 5（不改）
┌───────────────────────┐   USB    ┌──────────────────────┐  UART  ┌──────────┐
│ orca_core             │  虚拟串口 │ main.c  管硬件：      │ ─────→ │ 透传固件  │→ 舵机
│  └ multibus_client.py │ ───────→ │   时钟 引脚 中断 LED  │ ←───── │（原样）   │
│      （加了 10 行）    │ ←─────── │ hub.c   管分发：      │        └──────────┘
│  └ m55hub.py（新）     │          │   看板号 转发 加板号   │
└───────────────────────┘          └──────────────────────┘
```

| 文件（相对这个文件夹） | 新增还是改动 | 对照的原文 | 在哪运行 |
|---|---|---|---|
| `firmware/M55_Hub6/main.c` | **改写** | BSP 例程 `SampleCode\\StdDriver\\UART_TxRxFunction\\main.c`（你那一路透传也是从它改的） | M55 |
| `firmware/M55_Hub6/hub.c`、`hub.h`、`hub_port.h` | 新增 | 无 | M55 |
| 你的 TxRx 工程（Keil） | **改动：User 组里加 1 个文件 `hub.c`**（第 5 节） | 例程的 `Keil\\UART_TxRxFunction.uvprojx` | Keil |
| `firmware/M55_Hub6/Keil/` | 备用的独立工程，不建议用 | 同上 | Keil |
| 仓库根目录的 `tools/orca/multibus/multibus_client.py` | **改动：加 10 行** | 11 月的版本 | PC |
| `pc/m55hub.py` | 新增 | 无 | PC |
| `pc/buses_m55.yaml` | 新增 | 11 月的 `buses.yaml` | PC |
| `pc/hub_test.py` | 新增（只用于测试） | 无 | PC |
| `../0_virtual/sim_hub.py`、`dxl_sim.py` | 新增（假的 M55、M7C、舵机） | 无 | PC |

**没有动的**：M7C 的固件、舵机的任何设置、orca_core 的其它文件（`hardware_hand.py` 还是 11 月加的那 3 处）、标定文件。

## 1. 命令在哪

怎么烧、怎么接线、敲什么命令，都在这个文件夹的 [`README.md`](README.md) 里。没有硬件时先照 [`../0_virtual/README.md`](../0_virtual/README.md) 在电脑上练一遍，命令是同一套。

## 2. M55 的 `main.c`：对照原例程逐段看

原例程做的事：UART0 收到一个字符，在中断里打印出来，再发回去。
现在做的事：UART0 接 PC，UART1、7、3、4、5 接 5 块 M7C，中断只负责把收到的字节存起来，分发交给 `hub.c`。

### 2.1 时钟
""")

add("原文：\n\n" + orig("""
    /* Switch SCLK clock source to APLL0 and Enable APLL0 220MHz clock */
    CLK_SetBusClock(CLK_SCLKSEL_SCLKSEL_APLL0, CLK_APLLCTL_APLLSRC_HXT, FREQ_220MHZ);

    /* Update System Core Clock */
    SystemCoreClockUpdate();

    /* Debug UART clock setting */
    SetDebugUartCLK();
"""))
add("现在：\n\n" + cut(FW + "main.c", "The 24 MHz crystal (HXT) clocks", "CLK_EnableModuleClock(GPIOI_MODULE);"))
add("""备注：
- 系统时钟那一行和原文相同（220 MHz）。
- 原文只给 UART0 一个串口开时钟（`SetDebugUartCLK()`）。现在每个用到的 UART 都要两行：`CLK_SetModuleClock` 选时钟来源，`CLK_EnableModuleClock` 打开时钟。外设不开时钟就不工作。
- 时钟来源选 HXT（板上的 24 MHz 晶振）。24 MHz ÷ 24 正好是 1 Mbps，没有误差。
- UART6 那两行包在 `#if (HUB_BUS_MASK & 0x20u)` 里：手腕关着的时候这两行不参加编译。
- GPIOB、C、D、E、I 的时钟是给引脚和 LED 用的（用到哪个口就开哪个口）。
- 板 1 用的是 UART7：它接的 J7.7 / J7.8 两个脚，芯片只给了 UART7 这一个串口功能。

### 2.2 引脚
""")
add("原文：\n\n" + orig("""
    /* Set PB multi-function pins for Debug UART RXD and TXD */
    SetDebugUartMFP();
"""))
add("现在：\n\n" + cut(FW + "main.c", "/* Pins. To move a UART", "GPIO_SetPullCtl(PI, BIT13, GPIO_PUSEL_PULL_UP);"))
add("""备注：
- 一个引脚可以当普通 IO，也可以当 UART、SPI 等，这叫“多功能引脚”。`SET_UART1_RXD_PB6()` 的意思是：把 PB6 这个脚设成 UART1 的接收脚。
- 原文的 `SetDebugUartMFP()` 里面做的就是 `SET_UART0_RXD_PB12()` 和 `SET_UART0_TXD_PB13()`，现在直接写出来。
- 要换脚，只改对应那一路的两行。能用的名字在 BSP 的 `Library\\StdDriver\\inc\\sys.h` 里。
- 最后几行给每个 RX 脚加上拉。串口线空闲时是高电平；RX 脚什么都不接会悬空，随机跳变会被当成数据。加了上拉，没接线的那一路就安静。

### 2.3 打开 UART、开中断
""")
add("原文：\n\n" + orig("""
    /* Init Debug UART for printf */
    InitDebugUart();                 /* 里面是 UART_Open(DEBUG_PORT, 115200); */
    ...
    /* Enable UART RDA and THRE interrupt */
    NVIC_EnableIRQ(DEBUG_PORT_IRQn);
    UART_EnableInt(DEBUG_PORT, (UART_INTEN_RDAIEN_Msk | UART_INTEN_THREIEN_Msk));
"""))
add("现在：\n\n" + cut(FW + "main.c", "static void uart_start(") + "\n\n调用它的地方：\n\n"
    + cut(FW + "main.c", "    hub_init();", "#endif"))
add("""备注：
- 原文只开一个串口，现在把“打开一个串口”写成函数 `uart_start`，调用 6 次（手腕开了就是 7 次）。
- 波特率由 `main.c` 开头的两个数决定：`PC_BAUD`（PC 这一段，115200，和调试串口原来的速度一样）和 `BUS_BAUD`（M7C 这一段，1000000）。
- 原文开了两种中断：RDA（收到数据）和 THRE（可以发下一个字节）。现在：
  - 保留 RDA，但改成硬件缓冲里攒够 8 个字节才中断一次（`RFITL_8BYTES`）。1 Mbps 时每个字节只有 10 微秒，每字节中断一次太频繁。
  - 新加 RXTO（接收超时）：不满 8 个字节但线上已经安静了 40 个位的时间，也中断一次。这样一包的最后几个字节不会卡在缓冲里。
  - 去掉 THRE：发送改成在主循环里直接写（`UART_Write`），不用中断。

### 2.4 中断函数
""")
add("原文：\n\n" + orig("""
NVT_ITCM void DEBUG_PORT_IRQHandler(void)
{
    UART_TEST_HANDLE();
}

void UART_TEST_HANDLE()
{
    uint8_t u8InChar = 0xFF;

    if (UART_GET_INT_FLAG(DEBUG_PORT, UART_INTSTS_RDAINT_Msk))
    {
        printf("\\nInput:");
        while (UART_IS_RX_READY(DEBUG_PORT))
        {
            u8InChar = UART_READ(DEBUG_PORT);
            printf("%c ", u8InChar);
            ...
            if (g_u32comRbytes < RXBUFSIZE)
            {
                g_u8RecData[g_u32comRtail] = u8InChar;
                g_u32comRtail = (g_u32comRtail == (RXBUFSIZE - 1)) ? 0 : (g_u32comRtail + 1);
                g_u32comRbytes++;
            }
        }
    }
    ...
}
"""))
add("现在：\n\n" + cut(FW + "main.c", "static void uart_rx_isr(", "#endif"))
add("""备注：
- 思路和原文一样：中断里把硬件缓冲读空，放进一个环形缓冲（数组 + 头尾两个下标，写到末尾绕回开头）。
- 原文在中断里 `printf`，现在去掉了。原因有两个：`printf` 很慢，1 Mbps 下会丢字节；`printf` 输出走的就是 UART0，而 UART0 现在是 PC 通信口，打印的字会混进数据里。**这个程序里任何地方都不能用 `printf`。**
- 原文 1 个串口 1 个缓冲。现在 7 个缓冲（`s_ring[0..5]` = 板 0–5，`s_ring[6]` = PC），7 个中断函数都调用同一个 `uart_rx_isr`，只是传进去的串口和缓冲不同。
- 缓冲满了或硬件报溢出时，`lost` 加 1。这个数会在 `status` 里显示（`lost` 那一列），不是 0 就说明丢过字节。
- 函数名 `UART1_IRQHandler` 这些是固定的：BSP 的启动文件里规定了“UART1 的中断来了就跳到叫这个名字的函数”。

### 2.5 主循环
""")
add("原文：\n\n" + orig("""
    while (g_bWait);          /* 什么都不做，等中断里收到字符 '0' */
"""))
add("现在：\n\n" + cut(FW + "main.c", "    while (1) {"))
add("""备注：
- 核心只有一行 `hub_poll();`：让 `hub.c` 把各个缓冲里的字节取出来处理。它不等待，没有数据就立刻返回，所以要放在 `while (1)` 里不停地调用。
- 其余是两个灯：绿灯每 500 ms 翻转一次，表示程序在跑；有包经过时黄灯亮。灯是低电平点亮，所以 `PD6 = 0` 是亮。

### 2.6 `hub.c` 向 `main.c` 要的 6 个函数

`hub.c` 里没有任何硬件相关的代码。它需要收发字节时，调用下面这几个函数，由 `main.c` 提供：
""")
add(cut(FW + "main.c", "static int ring_get(", through="uint16_t hub_port_rx_lost("))
add("""备注：
- `..._getc` = 从环形缓冲取一个字节，没有就返回 -1。
- `..._write` = 发送，直接用 BSP 的 `UART_Write`。
- 这样分开的好处：`hub.c` 可以原封不动地在电脑上编译运行（`m55_hub/0_virtual/tests/hub_host_test.c` 提供了一套假的这 6 个函数），所以分发逻辑在没有板子的情况下已经测过。

## 3. `hub.c`：分发逻辑（全新）

### 3.1 一帧长什么样

```
[板号] [FF FF FD 00] [ID] [长度低] [长度高] [……长度个字节，最后 2 个是 CRC……]
  1       4 字节       1      1        1
```

板号后面就是一个原样的 Dynamixel 包。CRC 是校验码，用来发现传输中出错的字节。

### 3.2 怎么从一串字节里切出一帧
""")
add(cut(FW + "hub.c", "/* Can the bytes held so far still be the start of a frame? */"))
add("""备注：每来一个字节就问一次“到目前为止还像不像一帧的开头”。
- PC 这一路（`has_ch` = 1）：第 1 个字节必须是合法板号（0–5 或 `F0`）。
- 接着 4 个字节必须是 `FF FF FD 00`。
- 收到长度字段后，长度必须在合理范围内。
""")
add(cut(FW + "hub.c", "static uint16_t parser_feed("))
add("""备注：
- 不像一帧开头时，丢掉最前面 1 个字节，再判断，直到像为止。丢掉的字节数记在 `junk` 里。所以中间插了噪声，或者只收到半包，M55 会自己找到下一包的开头。
- 收够“帧头 + 长度字段说的字节数”就返回这一包的大小，表示一包齐了。

### 3.3 PC 来的包怎么处理
""")
add(cut(FW + "hub.c", "uint8_t ch = s_pc.buf[0];", "            s_pc.n = 0;"))
add("""备注：一包齐了以后，按顺序判断：
1. CRC 不对：不转发，`pc_bad_crc` 加 1。
2. 板号是 `F0`：这是问 M55 自己的，回答版本号和计数（`answer_self`）。
3. 板号对应的板是开着的：**去掉板号，把包原样从那一路 UART 发出去**。这一句 `hub_port_bus_write(ch, pkt, total);` 就是“分发”。
4. 板关着（手腕）：丢掉。

### 3.4 M7C 回来的包怎么处理
""")
add(cut(FW + "hub.c", "            uint8_t head = ch;", "            p->n = 0;"))
add("""备注：从第 `ch` 路 UART 收齐一包，**先发 1 个字节的板号，再发这一包**给 PC。这就是“回包带板号”。CRC 不对的包也照样转给 PC（让 PC 的 SDK 自己判断），只是 `bad_crc` 加 1。

### 3.5 半包超时
""")
add(cut(FW + "hub.c", "/* Drop a half-received packet when the sender has gone quiet. */"))
add("""备注：收了半包以后 5 ms 没有新字节，就把这半包丢掉。否则下一包的开头会被接在这半包后面。

### 3.6 总循环
""")
add(cut(FW + "hub.c", "void hub_poll(void)"))
add("""备注：先处理 PC 来的，再依次处理开着的每一路。`(HUB_BUS_MASK >> ch) & 1u` 的意思是：取掩码的第 `ch` 位，1 = 这块板开着。

## 4. `hub.h` 里的开关
""")
add(cut(FW + "hub.h", "#define HUB_VERSION", "#define HUB_GAP_MS"))
add("""备注：
- `HUB_BUS_MASK` 是一个 6 位的二进制数，每一位管一块板。`0x1F` = 二进制 `011111` = 板 0–4 开、板 5 关。`0x3F` = `111111` = 全开。
- 以后启用手腕：这里改成 `0x3F`，重新编译烧录；`buses.yaml` 里去掉 `wrist_cmc` 那行的 `#`。

## 5. 放进 TxRx 工程：工程里改了什么

不新建工程。用已经能编译、能下载的 TxRx 工程，把 `firmware/M55_Hub6/` 里的 4 个文件放进它的文件夹：

| 文件 | 放进去以后 | 在 Keil 里要做的 |
|---|---|---|
| `main.c` | 代替原来的 `main.c`（原来的先改名留底） | 不用做，工程里本来就有 `main.c` |
| `hub.c` | 新文件 | 右键 User 组 → Add Existing Files to Group 'User'... → 选它 |
| `hub.h`、`hub_port.h` | 新文件 | 不用做，和 `main.c` 在同一个文件夹，编译器自己找得到 |

加完 `hub.c` 以后，Keil 在工程文件的 User 组里多记了这一段，整个工程的改动只有这一处：

```xml
            <File>
              <FileName>hub.c</FileName>
              <FileType>1</FileType>
              <FilePath>..\\hub.c</FilePath>
            </File>
```

备注：
- 芯片型号、编译选项、库文件（`clk.c`、`sys.c`、`gpio.c`、`uart.c`、`retarget.c`）、烧录设置都没有动，所以下载和原来一样。
- `main.c` 用到的库函数都在工程原有的这几个库文件里，不需要再加库文件。
- 忘了加 `hub.c`，编译会报 `Undefined symbol hub_init`。
- 备用：`firmware/replace_TxRx_main/main.c` 是把这 4 个文件拼成一个，只替换 `main.c`，工程里什么都不加。
- `firmware/M55_Hub6/Keil/` 里另有一个独立工程（例程工程复制后改名、加 `hub.c`），没有在 Keil 里打开过，不建议用。

## 6. PC 端 `multibus_client.py`：唯一被改的旧文件

在开头的 `logger = logging.getLogger(__name__)` 后面加了这 10 行，别的地方没有动：
""")
add(cut("tools/orca/multibus/multibus_client.py", "# --- m55hub begin ---", "# --- m55hub end ---"))
add("""备注：
- 意思是：如果旁边有 `m55hub.py`，就导入它并调用 `install()`；没有就什么也不做。
- 所以不放 `m55hub.py` 时，行为和 11 月的版本完全一样，原来 6 个 COM 口的用法不受影响。

## 7. PC 端 `m55hub.py`：把一块板变成一个“虚拟串口”

官方的 DynamixelSDK 只会对着一个串口收发。现在 5 块板共用一个 COM 口，所以在中间加一层：SDK 以为自己打开了 5 个串口，实际上都走同一个 COM，发的时候加板号，收的时候按板号分开。

端口名的写法：
""")
add(cut(PC + "m55hub.py", "def parse_port(", "    return ch, device.strip()"))
add("""备注：`m55:3@COM7` = M55 在 COM7 上，要找的是板 3。

发和收：
""")
add(cut(PC + "m55hub.py", "    def write(self, data) -> int:", "        return self._link.available(self.channel)"))
add("""备注：
- `write`：SDK 写进来的字节先切成完整的包，每包前面加上这块板的板号，再从真正的串口发出去（`self._link.send`）。
- `read` / `in_waiting`：只给出属于这块板的应答。

按板号分开的地方：
""")
add(cut(PC + "m55hub.py", "    def pump(self) -> None:", "                    self._rx[ch] += packet"))
add("""备注：从真正的串口读出所有字节，用和 `hub.c` 相同的规则切成帧，按帧头的板号放进各自的缓冲 `self._rx[ch]`。

接到 SDK 上的地方：
""")
add(cut(PC + "m55hub.py", "def install() -> None:", "    serial.Serial = Serial"))
add("""备注：SDK 打开串口时调用的是 `serial.Serial(端口名)`。`install()` 之后，端口名以 `m55:` 开头的走上面的虚拟串口，其它端口名（`COM5` 这种）走原来的真串口，完全不受影响。

## 8. 关掉手腕涉及的 4 处

| 文件 | 位置 | 内容 |
|---|---|---|
| `hub.h` | `HUB_BUS_MASK` | `0x1F`，板 5 关 |
| `hub.c` | `poll_pc`、`hub_poll` | 发给板 5 的包丢掉；不读板 5 的 UART |
| `main.c` | 4 处 `#if (HUB_BUS_MASK & 0x20u)` | 手腕关着时不开 UART6 的时钟、引脚、中断 |
| `buses_m55.yaml` | `wrist_cmc` 那一行 | 用 `#` 注释掉 |

`buses_m55.yaml` 现在的内容：
""")
add(cut(PC + "buses_m55.yaml", "buses:", "# wrist_cmc:", lang="yaml"))
add("""
orca_core 启动时会提示 1 号（手腕）和 10 号（拇指根部，和手腕在同一块板上）电机没有应答，并把它们排除，其余 15 个正常工作。
""")

out = os.path.join(ROOT, "m55_hub", "1_phase1_pc_control", "改了哪里_文件说明.md")
with open(out, "w", encoding="utf-8", newline="\n") as handle:
    handle.write("\n\n".join(part.strip("\n") for part in DOC) + "\n")
print("wrote", out)


# ------------------------------------------------------------------------------
# Phase 2 against phase 1
# ------------------------------------------------------------------------------

DIFF_NAMES = ["第一阶段", "第二阶段"]


def diff(one, two, context=2):
    """Unified diff of one phase's file against the next phase's, as a code block."""
    a = open(os.path.join(ROOT, one), encoding="utf-8").read().split("\n")
    b = open(os.path.join(ROOT, two), encoding="utf-8").read().split("\n")
    lines = list(difflib.unified_diff(a, b, DIFF_NAMES[0], DIFF_NAMES[1], n=context, lineterm=""))
    return "```diff\n" + "\n".join(lines) + "\n```"


DOC = []
add = DOC.append

add("""# 第二阶段比第一阶段多改了哪里

这份文档由 `tools/gen_m55_changes_doc.py` 生成。下面的对比是把两个阶段的文件直接逐行比出来的：`-` 开头是第一阶段的原文，`+` 开头是第二阶段新加或改成的，没有符号的是没变的上下文。

## 0. 全貌

第二阶段的固件 = 第一阶段的固件 + 一个“动作播放器”。电脑控手的那条路一行逻辑都没变。

```
                 第一阶段已有                         第二阶段新增
PC ──USB──→ hub.c 看板号分发 ──UART──→ M7C     motion.c 动作播放器
                    ↑                              │ 按键 BTN0 / BTN1 触发
                    └──── 自己生成 Dynamixel 包 ────┘ （和 PC 的包走同一个出口）
```

| 文件 | 相对第一阶段 | 内容 |
|---|---|---|
| `firmware/M55_Hub6_P2/motion.c`、`motion.h` | **新增** | 动作播放器：存姿势表、读当前位置、分小步走过去 |
| `firmware/M55_Hub6_P2/hub.c` | 改动 | 把发给 M55 自己的命令交给 motion；动作进行时挡住 PC 的包 |
| `firmware/M55_Hub6_P2/hub.h` | 改动 | 版本号 2 → 3；多一个计数 `pc_busy` |
| `firmware/M55_Hub6_P2/main.c` | 改动 | 两个按键（消抖），黄灯在动作时也亮 |
| `firmware/M55_Hub6_P2/hub_port.h` | 没变 | |
| `firmware/M55_Hub6_P2/pose_table.h` | **新增**（12-14） | 编进固件的姿势表。仓库里这份是空的（没有表）；用 `m55_poses.py make-header` 生成你这只手的那份来替换。`hub.c` 开机时把它读进来，走和下载相同的检查 |
| 你的 TxRx 工程（Keil） | 再加 1 个文件 | User 组里加 `motion.c`（第 5 节） |
| `pc/m55_poses.py` | **新增** | PC 端：用 orca_core 的标定算出姿势表，下载到 M55；也能从命令行“按按键” |
| 第一阶段的 `pc/m55hub.py` | 加了几行 | 认识状态应答里多出来的 7 个字节；多一个 `command()` 函数。第一阶段固件照常能用 |

**没有动的**：M7C 的固件、orca_core、标定文件、`buses.yaml`。

## 1. `motion.h`：动作播放器的全部规则（新文件）

一次动作分 4 步，任何一步不满足就一个电机都不动，并记下原因：

```
按键 / PC 命令
   │
   ▼
① 等 PC 安静      PC 连续 20 ms 没给 M7C 发包才开始；等 500 ms 还不安静 → 放弃（错误 2）
   │
   ▼
② 读控制模式      向每块板发一次 Sync Read（地址 11）；50 ms 内有舵机没回答 → 放弃（错误 3）
   │              和表里记的模式不一样 → 放弃（错误 7）
   ▼
③ 读当前位置      再发一次 Sync Read（地址 132）；有舵机没回答 → 放弃（错误 3）
   │              整圈修正：位置比标定的低端还低 512 以上 → 这个电机的目标全部减 4096；
   │                        比高端还高 512 以上 → 加 4096（和 orca_core 连接时的规则相同）
   │              修正后位置仍在标定范围外 → 放弃（错误 6）
   ▼
④ 分小步走过去    写电流上限 → 写“目标 = 当前位置” → 开力矩 → 每 20 ms 发一步目标位置，默认 1 秒走完
   │
   ▼
 完成，回到空闲
```

除了按键和 PC 的命令，M55 不会给 M7C 发任何包。上电以后什么都不发。

表的格式：`SET_MOTORS` 每个电机 13 字节 = 板号、ID、电流上限 2 字节、控制模式 1 字节、标定低端 4 字节、标定高端 4 字节。电流上限为 0、低端不低于高端、姿势的目标离标定范围超过 512 的表，M55 拒收。

②、③ 期间 PC 发给 M7C 的包会被 M55 丢掉并计数（`pc_busy`），舵机的应答由 M55 自己收下，不转给 PC。

时间、姿势编号、命令、状态、错误码都在这里：
""")
add(cut(FW2 + "motion.h", "#define MOTION_MAX_MOTORS", "#define MOTION_ERR_MODE"))
add("""
按键规则（`motion.c` 的 `motion_button`）：
""")
add(cut(FW2 + "motion.c", "uint8_t motion_button("))
add("""
- BTN0：手不在“握拳”就握拳，已经握拳就张开。
- BTN1：手不在“捏”就捏，已经捏就张开。
- 姿势表存在 M55 的内存（RAM）里，M55 复位或断电后要重新下载一次。

按键滤波和上电保护（`motion.c` 的 `motion_button_sample`）：
""")
add(cut(FW2 + "motion.c", "int motion_button_sample("))
add("""
整圈修正（`motion.c` 的 `work_out_shifts`）：
""")
add(cut(FW2 + "motion.c", "static int work_out_shifts("))
add("""

## 2. `hub.h`
""")
add(diff(FW + "hub.h", FW2 + "hub.h"))
add("""
## 3. `hub.c`

备注：

- `answer_self`：第一阶段只认 ping（问状态）。现在别的指令交给 `motion_command`，应答里的错误字节就是结果（0 = 接受）。
- 状态应答在最后多了 7 个字节：动作状态 5 个 + `pc_busy` 2 个。
- `poll_pc`：动作占着总线时，PC 发给 M7C 的包不转发，只计数。
- `poll_bus`：M7C 回来的包先问 motion “是不是你要的”，是就不转给 PC。
- `hub_poll` 末尾多调一次 `motion_poll`，动作就是在这里一步一步往前走的。
""")
add(diff(FW + "hub.c", FW2 + "hub.c"))
add("""
## 4. `main.c`

备注：

- 按键是板上的 BTN0（PI11）、BTN1（PH1），按下 = 低电平。
- 消抖在 `motion.c` 的 `motion_button_sample()` 里，`main.c` 只把引脚电平传进去：每 10 ms 看一次，连续 3 次都是按下才算按了一下，一直按着只算一次。
- 上电保护：必须先看到按键松开（连续 10 次），之后的按下才算；上电后第 1 秒内不算。按键从上电起就一直是低电平（按着、卡住、引脚接错）时永远不触发。
- 黄灯：有包经过时亮，动作进行时也亮。
""")
add(diff(FW + "main.c", FW2 + "main.c"))
add("""
## 5. 放进 TxRx 工程：比第一阶段多加一个 `motion.c`

把 `firmware/M55_Hub6_P2/` 里的 6 个文件复制到 TxRx 工程的文件夹（覆盖第一阶段的同名文件），然后在 Keil 里右键 User 组 → Add Existing Files to Group 'User'... → 选 `motion.c`。`hub.c` 第一阶段已经加过。

| 文件 | 相对第一阶段 | 在 Keil 里要做的 |
|---|---|---|
| `main.c`、`hub.c`、`hub.h` | 内容更新 | 不用做 |
| `hub_port.h` | 没变 | 不用做 |
| `motion.c` | 新文件 | 加进 User 组 |
| `motion.h` | 新文件 | 不用做 |
| `pose_table.h` | 新文件 | 不用做（复制到 `main.c` 旁边即可） |

加完以后工程文件里多出来的就是这一段（忘了加会报 `Undefined symbol motion_poll`）：
""")
one = open(os.path.join(ROOT, FW + "Keil/M55_Hub6.uvprojx"), encoding="utf-8").read().split("\n")
two = open(os.path.join(ROOT, FW2 + "Keil/M55_Hub6_P2.uvprojx"), encoding="utf-8").read() \
    .replace("M55_Hub6_P2", "M55_Hub6").split("\n")
add("```diff\n" + "\n".join(difflib.unified_diff(one, two, "第一阶段", "第二阶段", n=2, lineterm=""))
    + "\n```")
add("""
## 6. PC 端 `m55_poses.py`（新文件）

姿势怎么算出来的（`compute_table`），用的是 orca_core 自己的两步：比例 → 关节角 → 电机角，再换成舵机的原始位置值（一圈 4096 格）：
""")
add(cut("m55_hub/2_phase2_buttons/pc/m55_poses.py", "        for name, fractions in FRACTIONS.items():",
        "                              int(round(float(pair[1]) / POS_SCALE))])"))
add("""
- 姿势的比例数字和 orca_core 自带演示（`demo_poses.yaml`）里的张开、握拳、捏相同。
- 表里的位置是标定时的坐标：orca_core 这一次连接算出的整圈偏移（`_wrap_offsets_dict`）被减掉了。整圈修正由 M55 每次动作前自己做，所以舵机断电再上电后这张表仍然可用。
- 标定的两端（`ends`）、从舵机读回的电流上限和控制模式一起下载，M55 用它们做动作前的检查。
- 这个脚本**不会做标定**：手没有标定文件就直接停下并提示。
- 不在 `buses.yaml` 里的电机、没应答的电机（现在是手腕 1 号和拇指 10 号）自动排除。
""")

out = os.path.join(ROOT, "m55_hub", "2_phase2_buttons", "比第一阶段多改了哪里.md")
with open(out, "w", encoding="utf-8", newline="\n") as handle:
    handle.write("\n\n".join(part.strip("\n") for part in DOC) + "\n")
print("wrote", out)


# ==============================================================================
# Document 3: phase 3 against phase 2
# ==============================================================================

DIFF_NAMES[:] = ["第二阶段", "第三阶段"]


def whole(path):
    text = open(os.path.join(ROOT, path), encoding="utf-8").read().strip("\n")
    return "```c\n" + text + "\n```"


DOC = []
add = DOC.append

add("""# 比第二阶段多改了哪里（原文 + 备注）

这是**第三阶段**（不连电脑也能按键）的改动说明，由 `tools/gen_m55_changes_doc.py` 从仓库里的源文件直接生成。第二阶段的说明看 [`../2_phase2_buttons/比第一阶段多改了哪里.md`](../2_phase2_buttons/比第一阶段多改了哪里.md)。

## 0. 先看全貌

```
第二阶段：姿势表在 M55 的内存里          第三阶段：姿势表另存一份到 M55 的 Flash

  电脑 ──下载──→ [内存]                     电脑 ──下载──→ [内存] ──保存──→ [Flash]
                   │ 断电就没了                              ▲                  │ 断电还在
                   ▼                                         └──── 上电时读回 ──┘
                 按键                                      按键
```

决定“手动不动、怎么动”的代码（`motion.c` 里的检查和走步）和第二阶段是同一份，第三阶段只加行，不改行。测试 `test_phase3_firmware_is_phase2_plus_the_flash_store` 盯着这一条。

| 文件（`firmware/M55_Hub6_P3/`） | 和第二阶段比 | 内容 |
|---|---|---|
| `store.h`、`store.c` | **新文件** | 把姿势表存进 Flash、上电读回、检查 |
| `motion.h`、`motion.c` | 只加行 | 两条新命令（保存、忘掉），把表打包成一块字节、从一块字节读回 |
| `hub_port.h` | 只加行 | 两个硬件函数：读 Flash 页、擦掉再写 Flash 页 |
| `hub.h` | 版本号 3 → 4 | |
| `hub.c` | 加 3 行 | 开机时调 `store_load()`；状态应答多 1 个字节 |
| `main.c` | 只加行 | 用 BSP 的 `fmc.c` 实现那两个硬件函数 |
| `../2_phase2_buttons/pc/m55_poses.py` | 同一个文件 | `download` 之后自动保存；新命令 `save`、`forget` |

**没有动的**：M7C 的固件、orca_core、第一阶段和第二阶段的固件文件夹。

## 1. 规则

| 时刻 | M55 做什么 |
|---|---|
| 上电 | 从 Flash 读出那一块，过 4 道检查，全过才当作姿势表。**不给 M7C 发任何包** |
| 电脑 `download` | 和第二阶段一样进内存；电脑端脚本接着发“保存”，M55 写 Flash、读回来逐字节比对 |
| 按键 | 和第二阶段完全一样：读控制模式、读位置、整圈修正、范围检查，全过才动 |
| 电脑 `forget` | 擦掉 Flash 里的表。内存里的表用到断电为止 |

上电时的 4 道检查，任何一道不过 = 没有姿势表，按键无效，等电脑重新下载：

1. 开头 4 个字节是 `M55T`，版本号是 1。
2. 长度不为 0，也不超过一张表最大能有的长度。
3. CRC-32 对得上（整块里任何一位变了都会对不上）。
4. 表里每一行再走一遍和电脑下载时相同的检查：板号是开着的板、电流上限不为 0、低端低于高端、每个姿势的目标在标定范围附近。

Flash 里那一块的格式：

```
'M' '5' '5' 'T'   标记
1                 这一块的格式版本
0                 没用
长度（2 字节）     后面表的字节数
表                和电脑下载时发的命令相同：[命令号][长度 2 字节][参数] 连着排
CRC-32（4 字节）   前面所有字节的校验
0xFF ...          补到 4 的倍数
```

位置：APROM 第一个区的最后一页（`0x001FE000`，8 KB）。程序从 `0x00100000` 开始，只有二十几 KB，离得很远。

## 2. `store.h`（新文件）
""")
add(whole(FW3 + "store.h"))
add("""
## 3. `store.c`（新文件）
""")
add(whole(FW3 + "store.c"))
add("""
备注：

- `read_block`：读出并检查 Flash 里的那一块（上面的检查 1–3）。
- `store_load`：开机调一次。检查 4 在 `motion_import` 里。
- `store_save`：打包 → 擦页 → 写 → 读回来和刚写的逐字节比对。比对不上就再擦一次，保证不留半截数据，并报错误 8。
- 写 Flash 只发生在电脑发“保存”或“忘掉”命令的时候，动作进行中拒绝。

## 4. `motion.h`
""")
add(diff(FW2 + "motion.h", FW3 + "motion.h"))
add("""
## 5. `motion.c`

备注：

- `motion_export`：把内存里的表写成“电脑下载时发的那几条命令”连在一起。
- `motion_import`：把那一串命令一条一条交给 `set_motors`、`set_pose`，也就是电脑下载时走的同一段检查代码。有一条不过，整张表清空。它不给 M7C 发任何东西。
""")
add(diff(FW2 + "motion.c", FW3 + "motion.c"))
add("""
## 6. `hub_port.h`
""")
add(diff(FW2 + "hub_port.h", FW3 + "hub_port.h"))
add("""
## 7. `hub.h`、`hub.c`

备注：状态应答的最后多 1 个字节：bit0 = Flash 里有一张好的表，bit1 = 这次上电时从 Flash 读出了表。
""")
add(diff(FW2 + "hub.h", FW3 + "hub.h"))
add(diff(FW2 + "hub.c", FW3 + "hub.c"))
add("""
## 8. `main.c`

备注：

- 用的是 BSP 自带的 Flash 驱动 `Library\\StdDriver\\src\\fmc.c`，调用顺序和 BSP 例程 `SampleCode\\StdDriver\\FMC_RW` 相同：解锁 → `FMC_Open` → 允许改 APROM → 擦页 → 一个字一个字写 → 关掉 → 上锁。
- 读用 `FMC_Read`，每个字都看 `g_FMC_i32ErrCode`，出错就当作没有表。
""")
add(diff(FW2 + "main.c", FW3 + "main.c"))
add("""
## 9. 放进 TxRx 工程：比第二阶段多加 `store.c` 和 BSP 的 `fmc.c`

| 文件 | 从哪拿 | 在 Keil 里 |
|---|---|---|
| `main.c`、`hub.c`、`hub.h`、`hub_port.h`、`motion.c`、`motion.h`、`pose_table.h` | `firmware/M55_Hub6_P3/` | 覆盖第二阶段的同名文件，不用再加（`pose_table.h` 已经换成自己那份的话，不要覆盖它） |
| `store.c` | `firmware/M55_Hub6_P3/` | 右键 User 组 → Add Existing Files → `store.c` |
| `store.h` | `firmware/M55_Hub6_P3/` | 复制过去即可 |
| `fmc.c` | BSP 的 `Library\\StdDriver\\src\\` | 右键 Library 组 → Add Existing Files → `fmc.c` |

忘了加的报错：`Undefined symbol store_load` = 没加 `store.c`；`Undefined symbol FMC_Erase` = 没加 `fmc.c`。

## 10. PC 端 `m55_poses.py`（和第二阶段是同一个文件）
""")
add(cut("m55_hub/2_phase2_buttons/pc/m55_poses.py", "def save_table(", "    return 0"))
add("""
- 固件是第三阶段的（状态里有“已保存”那一位），`download` 之后自动保存；不想保存就加 `--no-save`。
- 固件是第二阶段的，脚本打印一行说明这份固件只保存到断电，其它不变。
""")

out = os.path.join(ROOT, "m55_hub", "3_phase3_no_pc", "比第二阶段多改了哪里.md")
with open(out, "w", encoding="utf-8", newline="\n") as handle:
    handle.write("\n\n".join(part.strip("\n") for part in DOC) + "\n")
print("wrote", out)
