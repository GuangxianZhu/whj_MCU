# M55M1 六路分发：四个文件夹

**给别人看的说明（功能、通信和数据格式、时序图、PC 操作、软件位置）：[说明文档/M55M1六路分发_说明.md](说明文档/M55M1六路分发_说明.md)**，PDF 在 [说明文档/pdf/](说明文档/pdf/)，draw.io 在 [说明文档/M55M1六路分发_时序图.drawio](说明文档/M55M1六路分发_时序图.drawio)。英文版：[说明文档/en/M55M1_6way_Hub_Guide.md](说明文档/en/M55M1_6way_Hub_Guide.md)（PDF、drawio 在同一文件夹）。

**[打开上位机与整机在线演示](https://guangxianzhu.github.io/whj_MCU/#pc)**。在同一场景操作 3.5 寸 OLED、观察 ORCA v2 左手动作、回看 PC 和板卡之间的收发帧。切换到「手部结构 → 指令教学」可暂停、单步、检查寄存器、CRC 和 UART 位序。[本地启动和操作说明](0_virtual/README.md)

## 现在做到哪了（12-15）

| 阶段 | 状态 |
|---|---|
| 第一阶段：电脑经 M55 控手 | 真手上通过（12-14） |
| 第二阶段：按 M55 板上的按键，表编进固件，断电再上电不开电脑软件 | 真手上验收通过（12-15） |
| 第三阶段：表存进 M55 的 Flash，换表不用 Keil | **没做，以后做**。从哪开始见 [`3_phase3_no_pc/README.md`](3_phase3_no_pc/README.md) 开头 |

## 12-15（周二）接着做：还剩这 6 步

**12-15 上午：6 步全部做完，第二阶段验收通过**（表用 `--mirror --trim 7:-10` 编进固件；全部断电再上电，电脑上什么都不运行，按键能动）。重新拉线或重新标定以后怎么做：`2_phase2_buttons/README.md` 的 B3。下面是当时的步骤，留作记录。

12-14 的进度：第一阶段通过；第二阶段在真手上能动，方向用 `--mirror` 改对了（表还只在 M55 内存里，没固定进固件）。

**硬件**：和 12-14 一样，5 块 M7C、舵机 12 V、M55 用 USB 接电脑。

| 步 | 做什么 | 命令或操作 | 过关标准 |
|---|---|---|---|
| 1 | 更新 | `git pull` | — |
| 2 | 上电后把表发进内存 | `python m55_poses.py status`（刚上电是 `motors in table: 0`，正常：固件里还没有表）→ `python m55_poses.py download --from-file --mirror` → 再 `status` | `motors in table: 15` |
| 3 | 体检，试方向 | `python m55_poses.py check --mirror`，再依次 `play open --ms 3000`、`play grasp --ms 3000`、`play open --ms 3000`、`play pinch --ms 3000` | `[ OK ] READY`；张开握拳方向对，四指之间有指缝，拇指正常 |
| 4 | 把表固定进固件 | `python m55_poses.py make-header --mirror` → 把 `pc\pose_table.h` 复制到 Keil 工程里 `main.c` 旁边（替换）→ Project → Rebuild all target files → Flash → Download。找对文件夹：在 Keil 里右键点 `main.c` 的标签页 → Open Containing Folder | 0 Error |
| 5 | 确认编进去了 | **不要**运行 download，先 `python m55_poses.py status`，再 `python m55_poses.py play open --ms 3000` | `motors in table: 15`（还是 0 = `pose_table.h` 没放对文件夹）；手张开 |
| 6 | 验收 | 全部断电再上电，电脑上什么都不运行。按 BTN0、再按；按 BTN1、再按 | 握拳 / 张开；捏 / 张开 |

第 3 步不对时：只有拇指不对、指缝没有、或别的现象，告诉 Claude 是哪一种，先不要做第 4 步。

某根手指偏了一点：用 `--trim` 微调（`2_phase2_buttons/README.md` 的“微调某个关节”）。用了 `--trim` 以后，第 2 步的 `download` 和第 4 步的 `make-header` 后面都要带上同样的 `--mirror --trim ...`。

顺带要回答的两件事：

- `torque-off` 以后食指第二指节还发硬：第 2 步 `check` 的表里，7、8、9 号的 `torque` 一列是 `on` 还是 `off`。
- 如果又出现 `board N did not answer ...`：不要断电，马上再跑一次 `check --mirror`，记下 N 和 `Lines to the boards` 里不是 0 的那一行。

第三阶段没做，以后做（见下面“第三阶段没做，以后做”）。命令都在 `m55_hub\2_phase2_buttons\pc\` 里运行，详细说明在 [`2_phase2_buttons/README.md`](2_phase2_buttons/README.md)。

```
            ┌──────── 0_virtual：这一段全部用电脑假装 ────────┐
PC ──USB──→ │ M55M1 ──UART×5──→ M7C × 5 ──→ 15 个舵机        │
            └────────────────────────────────────────────────┘
 │               │
 │               ├─ 1_phase1_pc_control：M55 只做分发，动作全在 PC（orca_core）
 │               ├─ 2_phase2_buttons  ：M55 多一个动作播放器，按板上的键就张开 / 握拳 / 捏
 │               └─ 3_phase3_no_pc    ：姿势表存进 M55 的 Flash，上电不连电脑就能按键
 │
 └─ 电脑上敲的命令几个文件夹通用，只有端口不同：
      虚拟  --port socket://127.0.0.1:7655
      真板  不用写端口，脚本自己找 M55 的 COM 口
```

| 文件夹 | 什么时候用 | 需要什么 | 做完得到什么 |
|---|---|---|---|
| [`0_virtual/`](0_virtual/README.md) | 现在，在家 | 只要一台电脑 | 双击 `Start-Virtual.bat`，把周一要敲的命令、要看的输出先练一遍 |
| [`1_phase1_pc_control/`](1_phase1_pc_control/README.md) | 周一、周二 | M55M1、M7C、杜邦线、手 | 第一阶段：电脑（orca_core）经 M55 控制手 |
| [`2_phase2_buttons/`](2_phase2_buttons/README.md) | 第一阶段通过以后 | 同上 | 第二阶段：按 M55 板上的按键，手自己做动作 |

| [`3_phase3_no_pc/`](3_phase3_no_pc/README.md) | 第二阶段在真机上通过以后（周三之后也行） | 同上 + 一个 USB 充电器 | 第三阶段：标定和下载用一次电脑，之后上电直接按键 |

顺序：**0 → 1 → 2 → 3**。后一个阶段的固件包含前面阶段的全部功能，所以烧了第二、第三阶段的固件，电脑控手照样能用。

**第三阶段没做，以后做。** 现在用的是第二阶段：姿势表编进固件（`2_phase2_buttons` 的 B2 步），断电表也在，上电不开电脑软件按键就能动。第三阶段多出来的只有下表最后一列。

| | 断电后表还在吗 | 换表的办法 |
|---|---|---|
| 第二阶段固件 + 表编进固件 | 在 | 重新 `make-header`，Keil 重烧 |
| 第三阶段固件 | 在 | 电脑发一条命令存进 Flash，不用 Keil |

验收：全部断电再上电，电脑上什么都不运行，按 BTN0 握拳、再按张开，按 BTN1 捏、再按张开。

## 手会不会自己乱动

| 问题 | 回答 |
|---|---|
| 上电以后会不会自己动 | 不会。只有按键或电脑的命令才会让 M55 给电机发指令；上电时按键是按着的不算 |
| 按键以后会不会乱动 | 每次动之前，M55 先读每个电机的控制模式和位置，和下载时记下的标定对不上就一个电机都不动 |
| 和用 orca_core 控制有什么不同 | 控制模式、电流上限、整圈修正、位置范围这 4 件事按 orca_core 的规则做；对照表在 [`2_phase2_buttons/README.md`](2_phase2_buttons/README.md) 的“M55 动之前检查什么” |
| 这些在真机上验证过吗 | 没有，只在模拟器里和 orca_core 对比过。第一次在真机上动，手边不放东西，手放在舵机电源开关上 |

## 上电顺序

3.3 V（M55、M7C）和舵机电源，谁先开都可以。

| 问题 | 回答 |
|---|---|
| 先开了舵机电源，后开 3.3 V，会坏吗 | 电平转换芯片 TXB0104 的规格书写明两路电源先上哪一路都可以；只上了一路时它的输出是断开的，不会往没电的一侧灌电 |
| 这时手会动吗 | 不会。舵机刚上电时力矩是关的，没有收到指令不会动；M55 上电后也不会自己发指令 |
| 顺序反了以后怎么确认没事 | `python hub_test.py status`，再 `python hub_test.py scan`，15 个舵机都在就是正常 |
| 断电后要重做什么 | 表编进固件的（B2 步）不用重做。用串口下载的表存在 M55 内存里，M55 断过电就再跑一次 `python m55_poses.py download --from-file`（这只手要加 `--mirror`） |

## 日程

硬件链路（PC → M55 → M7C → 3 个电机，一路）12-11 已在真机上确认。

**12-14 上午改计划：两个阶段都在周一做完。** 进度：**第一阶段 12-14 中午已在真手上全部通过**（A–F，orca_core 经 M55 控手）。第二、三阶段的固件用同一张引脚表，接线不用动。

| 周一 | 做什么 | 照着哪里做 | 过关标准 | 手会动吗 |
|---|---|---|---|---|
| 上午剩下的 | 接 1 块 M7C，再接到 5 块；压力测试 | `1_phase1_pc_control` D、E | `scan` 15 个舵机；`stress` 的 `failed reads 0` | 不会 |
| 午饭前后 | orca_core 经 M55 控手 | 同上 F | 张开闭合正常 = 第一阶段完成 | 会 |
| 下午 | 烧第二阶段固件；下载姿势表；命令行慢速播放 | `2_phase2_buttons` A–C | 4 个姿势都对 | 会 |
| 下午 | 按板上的 BTN0、BTN1 | 同上 C | 按一下做一次 = 第二阶段完成 | 会 |

第二阶段接线和第一阶段完全相同，不用动线，只换固件。下面是原来的日程，留作对照。

| 时间 | 做什么 | 照着哪里做 | 过关标准 |
|---|---|---|---|
| 今晚（家） | 在电脑上把两个阶段的命令练一遍 | `0_virtual` 第 1–4 步 | 输出和 README 里写的一致 |
| 周一一到公司 | 6 路各用哪两个脚，发给我（12-14 已完成，三份固件已更新） | — | 引脚表见 `1_phase1_pc_control` 的 C 步 |
| 周一上午 | 烧第一阶段固件；M55 报到；5 路回环；接上周五已通的那块 M7C | `1_phase1_pc_control` A–D | `status`、`loopback` 通过，`scan` 看到那 3 个舵机 |
| 周一下午 | 接到 5 块；压力测试；orca_core 经 M55 控手 | 同上 E、F | 15 个舵机，`failed reads 0`，张开闭合正常 = 第一阶段完成 |
| 周二上午 | 烧第二阶段固件；下载姿势表；命令行慢速播放 | `2_phase2_buttons` A–C | 4 个姿势都对 |
| 周二下午 | 按板上的 BTN0、BTN1 | 同上 C | 按一下做一次 = 第二阶段完成 |
| 周三 | 缓冲、演示。第三阶段这次没做，以后做 | `3_phase3_no_pc` A–C | — |

## 每个文件夹里有什么

```
m55_hub/
├─ 说明文档/                     给别人看的说明：md、drawio、PDF、图片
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
    └─ pc/m55_poses.py           把姿势表下载到 M55；命令行“按按键”（第三阶段也用它）
└─ 3_phase3_no_pc/
    ├─ README.md                 第三阶段照着做
    ├─ 比第二阶段多改了哪里.md     和第二阶段逐行对比
    └─ firmware/M55_Hub6_P3/     固件：第二阶段的文件 + store.c、store.h（另外要把 BSP 的 fmc.c 加进工程）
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
| 三个阶段的固件核心（`hub.c`、`motion.c`、`store.c`） | 在电脑上编译运行，和模拟器逐字节一致 |
| 三个阶段的固件整体（含 `main.c`）对着 Nuvoton 官方 BSP | ARM GCC 编译、链接通过 |
| PC 端工具、orca_core 整只手、第二阶段下载和按键 | 在模拟器上通过 |
| 第二阶段：舵机断电再上电（读数差一整圈）后按键 | 在模拟器上和重新连接的 orca_core 对比，终点和电流上限相同 |
| 第二阶段：控制模式不对、位置在标定范围外、舵机不回答、上电时按键是按下状态 | 在模拟器上确认一个电机都不动 |
| 第三阶段：保存、断电、读回、按键；Flash 里每个字节各弄坏一位；写失败、读失败 | 在模拟器上通过：坏的表全部被拒绝，上电不发任何指令 |
| 单文件版 `main.c`（替换 TxRx 工程用，只有第一、第二阶段有） | 只用例程工程原有的那几个库文件，ARM GCC 编译链接通过，clang 语法检查通过；**没有在 Keil 里编译过** |
| 独立的 Keil 工程（不建议用） | **没有在 Keil 里打开过** |
| 真板上：引脚、中断收数、按键、舵机断电再上电后按键 | 12-14、12-15 在真手上通过（第一、第二阶段） |
| 真板上：第三阶段的固件、Flash 读写、Keil 工程里加 `fmc.c` | **没有验证**（第三阶段还没做） |

手腕那一路（板 5，舵机 1 和 10）现在关着，启用方法见第一阶段的 README。
