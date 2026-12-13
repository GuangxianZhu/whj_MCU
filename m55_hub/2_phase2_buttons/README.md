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
| `firmware/M55_Hub6_P2/` | **用这个**：第一阶段的文件 + `motion.c`、`motion.h` + `main.c` 里的按键，复制进 TxRx 工程 |
| `firmware/replace_TxRx_main/main.c` | 备用：同样的代码拼成一个文件，只替换 TxRx 工程的 `main.c` |
| `pc/m55_poses.py` | 把姿势表下载到 M55；也能从命令行播放动作、“按按键” |
| `比第一阶段多改了哪里.md` | 和第一阶段的文件逐行对比 + 备注 |

没有硬件时先在 [`../0_virtual/README.md`](../0_virtual/README.md) 第 3 步练一遍。

## `m55_poses.py` 是什么

文件名 = **m55**（那块板）+ **poses**（英语“姿势”的复数）。它是第二阶段在电脑上用的唯一一个程序。

```
  第一阶段：hub_test.py    检查 电脑 ↔ M55 ↔ M7C 通不通
  第二阶段：m55_poses.py   把姿势表发给 M55，并指挥它播放
```

写法：`python m55_poses.py` 后面跟一个词，告诉它干什么。

| 后面跟的词 | 干什么 | 用在哪一步 |
|---|---|---|
| `download <config.yaml>` | 算出姿势表，发给 M55 | B |
| `play grasp` | 让 M55 播放“握拳”。`open` 张开、`pinch` 捏、`neutral` 中立同理 | C |
| `button 0` | 当作按了一下 BTN0（`button 1` = BTN1），不用伸手按板子 | C |
| `status` | 问 M55 现在什么状态 | 随时 |
| `stop` | 动作中途停下 | 随时 |
| `torque-off` | 关力矩，手变软 | 随时 |

- 只有 `download <config.yaml>` 需要在 orca_core 的环境里运行，其它的有 Python 和 pyserial 就行。

## 前提

第一阶段的清单 A–F 已经通过：orca_core 经 M55 能正常控制手，手有标定文件（`calibration.yaml`）。

## 步骤

### A. 烧第二阶段的固件

**硬件**：PC（Keil + BSP）+ M55M1 + USB 线。第 3 步之后的 `scan` 需要 5 块 M7C、整只手和舵机电源都接着（第一阶段 E 的状态）。

和第一阶段同一个做法，还是那个 TxRx 工程。

**做法 1（推荐）：把分开的文件加进 TxRx 工程**

1. 把 `firmware\M55_Hub6_P2\` 里的 6 个文件复制到 TxRx 工程的文件夹，覆盖第一阶段的同名文件：`main.c`、`hub.c`、`hub.h`、`hub_port.h`、`motion.c`、`motion.h`。想留第一阶段的版本，先把那个文件夹整个复制一份到别处。
2. Keil 的 Project 窗口里，在 **User** 组上点右键 → **Add Existing Files to Group 'User'...** → 选 `motion.c` → Add → Close。`hub.c` 第一阶段已经加过，不用再加。
3. Rebuild，Download（F8）。绿灯每秒闪一次 = 程序在跑。

编译时看到 `Undefined symbol motion_poll` = `motion.c` 没加进工程。

**做法 2（备用）：单文件版，只换 `main.c`**

把 `firmware\replace_TxRx_main\main.c` 复制过去当 `main.c`，并在 Project 窗口里把 `hub.c` 从工程中移除（右键 → Remove）。分发、动作播放器、按键都在这一个文件里。

**做法 3（不建议）：独立工程** `firmware\M55_Hub6_P2\Keil\M55_Hub6_P2.uvprojx`，没有在 Keil 里打开过。

```bat
cd m55_hub\1_phase1_pc_control\pc
python hub_test.py status
```

通过：`hub firmware version 3`。再跑一次 `scan`，结果应该和第一阶段一样。

PC ↔ M55 这一段默认 115200，和第一阶段一样。第一阶段如果把 `PC_BAUD` 提到了 1 Mbps，这里的 `main.c` 也要改，并在运行下面的命令前执行 `set M55HUB_BAUD=1000000`。动作本身由 M55 以 1 Mbps 直接发给 M7C，快慢和 PC 这一段的速度无关。

### B. 下载姿势表（在 orca_core 的环境里运行）

**硬件**：PC + M55M1 + 5 块 M7C + 整只手 + 舵机电源（第一阶段 F 的状态）。PC 上要有 orca_core 环境和这只手的标定文件。

```bat
cd m55_hub\2_phase2_buttons\pc
python m55_poses.py download C:\你的路径\config.yaml
```

**一句话**：让电脑替 M55 写一张“小抄”，发给 M55 存着。之后按按键，M55 照着小抄让手动。你只需要运行上面这一条命令，下面 3 件事是它自己做的。

为什么要有这一步：按键在 M55 上，M55 要知道“握拳时每个电机该转到哪”。这些数字每只手都不一样（取决于这只手的标定），只有电脑上的 orca_core 会算。所以由电脑算一次，把结果发给 M55。

```
  电脑（orca_core + 标定文件）               M55M1                    手
  ─────────────────────────                  ─────                    ──
  ① 连上手，让电机进入待命 ─────────────────────────────────────→  电机通电顶住，手变硬，不移动
  ② 算出小抄（姿势表）
  ③ 把小抄发过去 ─────────────────────────→  存进内存
                                              （之后按 BTN0 / BTN1，
                                                M55 照小抄发指令） ──→  手动
```

小抄（姿势表）长这样：一行一个电机，一格一个数字 = 那个电机在那个姿势下该转到的位置。

```
  board  motor  current      open    grasp    pinch  neutral
      0      7      300      2048     3000     2600     2200
      0      8      300      2048     3000     2600     2200
      0      9      300      2048     3000     2600     2200
      1      6      300      2048     3000     2048     2200
      ……（一共 15 行）
```

上面是模拟器里的示例数字。真手上每一行的数字都不一样。读法：板 0 的 7 号电机，握拳（grasp）时转到 3000。位置数字每变化 4096 = 电机转一整圈，所以 2048 到 3000 大约是转了 84 度。

| 步 | 它做了什么 | 你会看到 |
|---|---|---|
| ① | 连上手，把电机设成待命状态 | 手变硬、掰不动，**但不会移动** |
| ② | 用标定文件把 4 个姿势（张开、握拳、捏、中立）换算成每个电机的位置数字 | 没有动静 |
| ③ | 把表发给 M55，同时存一份到 `pc\m55_poses_saved.json` | 屏幕打印这张表 |

这里出现的词：

| 词 | 意思 |
|---|---|
| 姿势 | 手的一个固定形状，比如握拳 |
| 姿势表 | 上面那张小抄 |
| 开力矩 | 电机通电顶住。手变硬，用手掰不动。不等于移动 |
| 控制模式 | 电机按哪种方式听指令。这里用“走到指定位置，但力气不超过上限”这一种 |
| 电流上限 | 电机最多用多大力气。电流越大力越大。表里的 `current` 列 |
| 标定文件 | `config.yaml` 旁边的 `calibration.yaml`，记录这只手每个关节能转的范围 |

通过：打印出上面那样的表（15 行），最后一行是

```
motion: idle; motors in table: 15; poses loaded: ['open', 'grasp', 'pinch', 'neutral']; hand is at: unknown; last result: ok
```

= M55 现在空闲，表里有 15 个电机，4 个姿势都收到了。`hand is at: unknown` = 还没播过动作，M55 不知道手现在是哪个姿势，正常。

规则：

- 这只手必须已经标定过。没有标定文件时脚本直接停下（`STOP: this hand has no complete calibration`），它不会自己去标定。
- 姿势表存在 M55 的内存里，M55 复位或断电就没了。这时运行 `python m55_poses.py download --from-file`，把存下来的那份再发一遍，不需要 orca_core。
- 重新标定过这只手以后，要重新运行一次 `download <config.yaml>`。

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

M55 的 COM 号不用填，脚本自己找（和第一阶段 B 步同一个办法）；想指定就加 `--port COM7`。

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
| `the M55M1 did not answer (or its firmware has no motion player)` | 烧的还是第一阶段的固件 |
| `no table: motors or this pose were never downloaded` | M55 复位过。运行 `download --from-file` |
| `a servo did not answer the position read; nothing was moved` | 有一块 M7C 或舵机没电 / 没接。用第一阶段的 `hub_test.py scan` 找是哪一块 |
| 按键没反应，命令行的 `button 0` 正常 | 按键的引脚和板子不一致，告诉我 |
| 姿势方向不对或幅度不对 | 把 `download` 打印的那张表发给我 |

## 没在真机上验证的

按键引脚（BTN0 = PI11，BTN1 = PH1，按下为低电平）、动作的实际时间、舵机上电后不经过 orca_core 直接按键是否能动（舵机的控制模式存在舵机里，电流上限和力矩由 M55 每次动作前写）。
