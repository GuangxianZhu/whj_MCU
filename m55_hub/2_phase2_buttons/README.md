# 2 第二阶段：按 M55 板上的按键，手自己做动作

```
  只做一次（PC 在场）                         之后（PC 可以不管）
┌──────────────────────────┐            ┌─────────────────────────────┐
│ PC：orca_core 用标定算出   │  下载姿势表 │ M55：按键 → 动作播放器        │
│ 张开 / 握拳 / 捏 / 中立     │ ─────────→ │  ① 等 PC 安静                │ ──UART──→ M7C → 舵机
│ 每个电机的目标位置          │            │  ② 读每个舵机现在的位置        │
└──────────────────────────┘            │  ③ 每 20 ms 走一小步，1 秒到位 │
                                        └─────────────────────────────┘
```

| 按键 | 按一下 | 再按一下 |
|---|---|---|
| BTN0 | 握拳 | 张开 |
| BTN1 | 捏 | 张开 |

这一阶段的固件 = 第一阶段的固件 + 动作播放器。电脑控手照样能用，M7C 的固件不改，标定留在 PC。

## orca_core 的哪一部分搬进了 M55

搬的是“执行动作”那一段，“算位置”那一段留在 PC。

| orca_core 做一次“握拳”要干的事 | 第二阶段谁来做 |
|---|---|
| ① 读标定文件，知道每个电机的行程 | PC（不搬） |
| ② 姿势 → 关节角 → 电机目标位置（换算） | PC（不搬），只算一次，结果下载给 M55 |
| ③ 设控制模式 | PC（不搬），这个设置存在舵机里 |
| ④ 写电流上限、开力矩 | **M55** |
| ⑤ 读舵机现在的位置 | **M55** |
| ⑥ 从现在的位置分成很多小步，每 20 ms 发一步 | **M55** |
| ⑦ 什么时候做哪个动作 | **M55 的按键**（原来是 PC 上的脚本） |

- 搬的是功能，orca_core 的代码一行没动。④⑤⑥ 是 M55 上用 C 重新写的（`motion.c`）。
- M55 只会姿势表里的 4 个固定姿势（张开、握拳、捏、中立）。任意姿势、标定仍然要 PC 的 orca_core。
- 下一块要搬的是 ②（标定结果和换算也放进 M55），那样 PC 才能完全拿掉。

| 这个文件夹里 | 内容 |
|---|---|
| `firmware/replace_TxRx_main/main.c` | **用这个**：单文件版固件，直接替换 TxRx 工程里的 `main.c` |
| `firmware/M55_Hub6_P2/` | 同样的固件分成几个文件：第一阶段的文件 + `motion.c`、`motion.h` + `main.c` 里的按键，带独立的 Keil 工程（备用） |
| `pc/m55_poses.py` | 把姿势表下载到 M55；也能从命令行播放动作、“按按键” |
| `比第一阶段多改了哪里.md` | 和第一阶段的文件逐行对比 + 备注 |

没有硬件时先在 [`../0_virtual/README.md`](../0_virtual/README.md) 第 3 步练一遍。

## 前提

第一阶段的清单 A–F 已经通过：orca_core 经 M55 能正常控制手，手有标定文件（`calibration.yaml`）。

## 步骤

### A. 烧第二阶段的固件

**硬件**：PC（Keil + BSP）+ M55M1 + USB 线。第 3 步之后的 `scan` 需要 5 块 M7C、整只手和舵机电源都接着（第一阶段 E 的状态）。

和第一阶段同一个做法，还是那个 TxRx 工程，只换 `main.c`：

1. 把工程文件夹里现在的 `main.c`（第一阶段的）改名留底，比如 `main_第一阶段.c`。
2. 把这里的 `firmware\replace_TxRx_main\main.c` 复制进去，名字还是 `main.c`。
3. Keil 里 Rebuild，Download（F8）。绿灯每秒闪一次 = 程序在跑。

这个 `main.c` 是单文件版，分发、动作播放器、按键都在里面，不用往工程里加 `motion.c`。

另一种做法（分开的 `.c`、`.h` 加进 TxRx 工程，二选一）：把 `firmware\M55_Hub6_P2\` 里的 `main.c`、`hub.c`、`hub.h`、`hub_port.h`、`motion.c`、`motion.h` 这 6 个文件复制到 TxRx 工程的文件夹里；Keil 的 Project 窗口里在 **User** 组上点右键 → **Add Existing Files to Group 'User'...** → 选 `hub.c` 和 `motion.c`（第一阶段已经加过 `hub.c` 就只加 `motion.c`）→ Add → Close；Rebuild，Download。

备用做法（独立工程）：`firmware\M55_Hub6_P2` 整个文件夹复制到 BSP 的 `SampleCode\StdDriver\` 下面，打开 `M55_Hub6_P2\Keil\M55_Hub6_P2.uvprojx`。这个工程没有在 Keil 里打开过。

```bat
cd m55_hub\1_phase1_pc_control\pc
python hub_test.py --port COM7 status
```

通过：`hub firmware version 3`。再跑一次 `scan`，结果应该和第一阶段一样。

PC ↔ M55 这一段默认 115200，和第一阶段一样。第一阶段如果把 `PC_BAUD` 提到了 1 Mbps，这里的 `main.c` 也要改，并在运行下面的命令前执行 `set M55HUB_BAUD=1000000`。动作本身由 M55 以 1 Mbps 直接发给 M7C，快慢和 PC 这一段的速度无关。

### B. 下载姿势表（在 orca_core 的环境里运行）

**硬件**：PC + M55M1 + 5 块 M7C + 整只手 + 舵机电源（第一阶段 F 的状态）。PC 上要有 orca_core 环境和这只手的标定文件。

```bat
cd m55_hub\2_phase2_buttons\pc
python m55_poses.py download C:\你的路径\config.yaml
```

这一步做的事：

1. 用 orca_core 连上手，按官方脚本同样的方式开力矩、设控制模式和电流上限。**手会上力，但不会移动。**
2. 用你的标定把 4 个姿势（张开、握拳、捏、中立）算成每个电机的目标位置。
3. 断开 orca_core，把表发给 M55，并存一份到 `pc\m55_poses_saved.json`。

通过：打印一张表（每行一个电机：板号、ID、电流、4 个姿势的位置），最后一行 `motion: idle; motors in table: 15; poses loaded: ['open', 'grasp', 'pinch', 'neutral']`。

手没有标定文件时脚本直接停下（`STOP: this hand has no complete calibration`），它不会自己去标定。

### C. 先用命令行试，再按按键

**硬件**：和 B 相同。按键是 M55M1 板上的 BTN0、BTN1。

第一次让手动，手边不要放东西，准备好随时断电。

```bat
python m55_poses.py play open --ms 3000
python m55_poses.py play grasp --ms 3000
python m55_poses.py play open --ms 3000
python m55_poses.py play pinch --ms 3000
python m55_poses.py play open
```

`--ms 3000` = 用 3 秒走完（默认 1 秒）。姿势正常以后，按板上的 BTN0、BTN1，或者：

```bat
python m55_poses.py button 0
python m55_poses.py button 1
```

黄灯在动作进行时亮。

### 其它命令

| 命令 | 作用 |
|---|---|
| `python m55_poses.py status` | 现在是什么状态、表里有几个电机、上一次的结果 |
| `python m55_poses.py stop` | 停止走步，舵机保持在当前位置 |
| `python m55_poses.py torque-off` | 关力矩，手放松 |
| `python m55_poses.py download --from-file` | M55 复位或断电后，把上次存的表再发一遍（不需要 orca_core） |

端口默认用下载时存下来的那个，要换就加 `--port COM7`。

## 规则

| 情况 | M55 怎么做 |
|---|---|
| 动作进行中 PC 给 M7C 发包 | 丢掉并计数（`status` 里的 `pc_busy`），动作结束后恢复转发 |
| 按键时 PC 正在连续控制手 | 等 PC 安静 20 ms；等 500 ms 还不安静就放弃，报 `the PC kept talking to the boards` |
| 读位置时有舵机 50 ms 内没回答 | 整只手都不动，报 `a servo did not answer the position read` |
| 动作进行中又按键 | 忽略，报 `busy` |
| M55 复位或断电 | 姿势表丢失（存在内存里），按键无效，重新 `download --from-file` |
| 手腕（1 号）、拇指 10 号 | 不在表里，不动 |

orca_core 的程序和按键不要同时用：要用按键时先把 orca_core 的程序停掉。

## 不过时

| 看到 | 原因和做法 |
|---|---|
| `the M55M1 did not answer (or its firmware has no motion player)` | 烧的还是第一阶段的固件，或 COM 号不对 |
| `no table: motors or this pose were never downloaded` | M55 复位过。运行 `download --from-file` |
| `a servo did not answer the position read; nothing was moved` | 有一块 M7C 或舵机没电 / 没接。用第一阶段的 `hub_test.py --port COM7 scan` 找是哪一块 |
| 按键没反应，命令行的 `button 0` 正常 | 按键的引脚和板子不一致，告诉我 |
| 姿势方向不对或幅度不对 | 把 `download` 打印的那张表发给我 |

## 没在真机上验证的

按键引脚（BTN0 = PI11，BTN1 = PH1，按下为低电平）、动作的实际时间、舵机上电后不经过 orca_core 直接按键是否能动（舵机的控制模式存在舵机里，电流上限和力矩由 M55 每次动作前写）。
