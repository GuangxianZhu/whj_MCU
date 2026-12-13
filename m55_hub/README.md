# M55M1 六路分发：三个文件夹

```
            ┌──────── 0_virtual：这一段全部用电脑假装 ────────┐
PC ──USB──→ │ M55M1 ──UART×5──→ M7C × 5 ──→ 15 个舵机        │
            └────────────────────────────────────────────────┘
 │               │
 │               ├─ 1_phase1_pc_control：M55 只做分发，动作全在 PC（orca_core）
 │               └─ 2_phase2_buttons  ：M55 多一个动作播放器，按板上的键就张开 / 握拳 / 捏
 │
 └─ 电脑上敲的命令三个文件夹通用，只有端口不同：
      虚拟  --port socket://127.0.0.1:7655
      真板  不用写端口，脚本自己找 M55 的 COM 口
```

| 文件夹 | 什么时候用 | 需要什么 | 做完得到什么 |
|---|---|---|---|
| [`0_virtual/`](0_virtual/README.md) | 现在，在家 | 只要一台电脑 | 双击 `Start-Virtual.bat`，把周一要敲的命令、要看的输出先练一遍 |
| [`1_phase1_pc_control/`](1_phase1_pc_control/README.md) | 周一、周二 | M55M1、M7C、杜邦线、手 | 第一阶段：电脑（orca_core）经 M55 控制手 |
| [`2_phase2_buttons/`](2_phase2_buttons/README.md) | 第一阶段通过以后 | 同上 | 第二阶段：按 M55 板上的按键，手自己做动作 |

顺序：**0 → 1 → 2**。第二阶段的固件包含第一阶段的全部功能，所以烧了第二阶段的固件，电脑控手照样能用。

## 日程

硬件链路（PC → M55 → M7C → 3 个电机，一路）12-11 已在真机上确认。

| 时间 | 做什么 | 照着哪里做 | 过关标准 |
|---|---|---|---|
| 今晚（家） | 在电脑上把两个阶段的命令练一遍 | `0_virtual` 第 1–4 步 | 输出和 README 里写的一致 |
| 周一一到公司 | 周五那份程序里 M55 ↔ M7C 用的哪个 UART、哪两个脚，发给我 | — | 我更新固件的引脚表 |
| 周一上午 | 烧第一阶段固件；M55 报到；5 路回环；接上周五已通的那块 M7C | `1_phase1_pc_control` A–D | `status`、`loopback` 通过，`scan` 看到那 3 个舵机 |
| 周一下午 | 接到 5 块；压力测试；orca_core 经 M55 控手 | 同上 E、F | 15 个舵机，`failed reads 0`，张开闭合正常 = 第一阶段完成 |
| 周二上午 | 烧第二阶段固件；下载姿势表；命令行慢速播放 | `2_phase2_buttons` A–C | 4 个姿势都对 |
| 周二下午 | 按板上的 BTN0、BTN1 | 同上 C | 按一下做一次 = 第二阶段完成 |
| 周三 | 缓冲、演示 | — | — |

## 每个文件夹里有什么

```
m55_hub/
├─ 0_virtual/                    假的 M55 + 假的 M7C + 假的舵机
│   ├─ README.md                 在家照着做
│   ├─ Start-Virtual.bat         双击：出菜单，选数字，不用敲命令
│   ├─ virtual_menu.py           菜单本体（bat 启动的就是它）
│   ├─ sim_hub.py                启动它 = 桌上多了一块“M55”
│   ├─ dxl_sim.py                假 M7C、假舵机
│   └─ tests/                    自动测试（固件的 C 代码和模拟器逐字节对比）
├─ 1_phase1_pc_control/
│   ├─ README.md                 周一照着做：烧固件、接线、测试、接 orca_core
│   ├─ 改了哪里_文件说明.md        固件对照原例程逐段说明
│   ├─ firmware/M55_Hub6/        固件：main.c、hub.c、hub.h、hub_port.h，复制进 TxRx 工程（用这个）
│   ├─ firmware/replace_TxRx_main/main.c   备用：同样的代码拼成一个 main.c
│   └─ pc/                       m55hub.py、hub_test.py、buses_m55.yaml
└─ 2_phase2_buttons/
    ├─ README.md                 第二阶段照着做
    ├─ 比第一阶段多改了哪里.md     和第一阶段逐行对比
    ├─ firmware/M55_Hub6_P2/     固件：第一阶段的文件 + motion.c、motion.h（用这个）
    ├─ firmware/replace_TxRx_main/main.c   备用：同样的代码拼成一个 main.c
    └─ pc/m55_poses.py           把姿势表下载到 M55；命令行“按按键”
```

## 电脑上只装一次

```bat
pip install pyserial
```

提示找不到 `python` 或 `pip` 时，把命令里的 `python` 换成 `py`，`pip` 换成 `py -m pip`。

## 两段的速度

| 哪一段 | 速度 |
|---|---|
| PC ↔ M55（调试器的虚拟串口） | 115200 |
| M55 ↔ M7C ↔ 舵机 | 1 Mbps |

## 板号是自动的

帧 = `[板号 1 字节][原样的 Dynamixel 包]`。板号由 PC 端的 `m55hub.py` 按 `buses.yaml` 里“哪些舵机 ID 在哪块板”自动加，M55 回来时自动带上，使用时不用自己填。板号 n 对应 M55 的 UART(n+1)。

## 现在的状态

| 项目 | 状态 |
|---|---|
| 两个阶段的固件核心（`hub.c`、`motion.c`） | 在电脑上编译运行，和模拟器逐字节一致 |
| 两个阶段的固件整体（含 `main.c`）对着 Nuvoton 官方 BSP | ARM GCC 编译、链接通过 |
| PC 端工具、orca_core 整只手、第二阶段下载和按键 | 在模拟器上通过 |
| 第二阶段：舵机断电再上电（读数差一整圈）后按键 | 在模拟器上和重新连接的 orca_core 对比，终点和电流上限相同 |
| 第二阶段：控制模式不对、位置在标定范围外、舵机不回答、上电时按键是按下状态 | 在模拟器上确认一个电机都不动 |
| 单文件版 `main.c`（替换 TxRx 工程用） | 只用例程工程原有的那几个库文件，ARM GCC 编译链接通过，clang 语法检查通过；**没有在 Keil 里编译过** |
| 独立的 Keil 工程（不建议用） | **没有在 Keil 里打开过** |
| 真板上的一切：引脚、中断收数、按键、时间 | **没有验证**，周一验证 |

手腕那一路（板 5，舵机 1 和 10）现在关着，启用方法见第一阶段的 README。
