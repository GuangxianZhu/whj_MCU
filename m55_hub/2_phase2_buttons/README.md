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

BTN0、BTN1 是 M55M1 板上丝印写着 BTN0、BTN1 的两个小按键（RESET 是复位，不是它们）。命令行的 `python m55_poses.py button 0`、`button 1` 和按这两个键是同一件事。

按键是“切换”：做什么取决于手现在在哪个姿势（命令行的 `play`、`button` 也算在内）。

| 手现在 | 按 BTN0 | 按 BTN1 |
|---|---|---|
| 张开、中立、刚上电 | 握拳 | 捏 |
| 握拳 | 张开 | 捏：食指从 85–90 % 松到 70–75 %，中指、无名指、小指松开到 15–30 % |
| 捏 | 握拳 | 张开 |

所以按 BTN1 看到食指张开有两种正常情况：手原来在“捏”（这次是回到张开），或者手原来在“握拳”（这次是换成捏，食指只松一点，另外三指松开很多）。

“捏”用的是 orca_core 演示里的 pinch：食指弯到 70–75 %，拇指 3 个电机到 40–75 %。拇指根部的 10 号电机在手腕那块板上，现在不接，所以拇指不会完全对到食指上。

这一阶段的固件 = 第一阶段的固件 + 动作播放器。电脑控手照样能用，M7C 的固件不改，标定留在 PC。

## 每次照着做的流程（固件和姿势表都烧好以后）

**硬件**：5 块 M7C 和舵机接好，舵机 12 V 电源，M55 用 USB 接电脑。

```
 ① 上电（3.3 V 和 12 V 谁先都行），等 3 秒
        │
        ▼
 ② 停掉 orca_core 的程序，关掉串口助手（COM 口只能一个程序用）
        │
        ▼
 ③ python m55_poses.py status ──── 要看到 motors in table: 15
        │
        ▼
 ④ python m55_poses.py check ───── 要看到 [ OK ] READY
        │                          （只读，不会让手动）
        ▼
 ⑤ python m55_poses.py play open --ms 3000      手放在 12 V 开关上
        │
        ▼
 ⑥ play grasp --ms 3000 → play open --ms 3000 → play pinch --ms 3000
        │
        ▼
 ⑦ 按板上的 BTN0、BTN1
        │
        ▼
 ⑧ 结束：python m55_poses.py torque-off（手放松），再断电
```

卡在哪一步，照这张表做：

| 卡在 | 看到 | 做法 |
|---|---|---|
| ③ | `the M55M1 did not answer` | USB 线、COM 口被别的程序占着（②）、M55 没上电 |
| ③ | `motors in table: 0` | 固件里没有姿势表。做 B2（把表编进固件），或运行 `download --from-file` |
| ④ | `... does not answer` | 那块板的 12 V 没开或线松了。`python hub_test.py scan` 看那块板的 3 个 ID 在不在 |
| ④ | `... is in control mode ...` | 用 orca_core 连一次这只手（它会把控制模式设好），再回到 ③ |
| ④ | `OUT OF RANGE`，原因是 `outside its calibrated range ... no whole number of turns fits` | 放松的手指顶在了标定尽头的外面（真手 12-15：拇指左右摆的关节）。用手把那根手指摆回中间，再跑一次 `check`。摆回中间还是这样，才是标定对不上，告诉 Claude |
| ④ | `... whole turns away ...` | 把这一行原样发给 Claude |
| ④ | `[WARN] ... hardware error` | 那个舵机过载保护了。12 V 断电，等 3 秒再上电，回到 ③ |
| ⑤⑥⑦ | `nothing was moved` | 回到 ④ 再跑一次 `check`，它会写出是哪个电机挡住了 |
| ⑤⑥⑦ | `busy: a move is already running` | 上一个动作还没做完，等它完再按 |

`nothing was moved` 的意思：动之前的检查有一项没过，M55 一个舵机都没有写，手保持原样。这是保护，不是故障。

`check` 的表怎么看：每个电机一行，0 % = 标定的低端，100 % = 高端。`now` 是现在的位置，后面几列是每个姿势要去的位置。`The hand is now nearest to the pose: ...` 是现在的手最像哪个姿势。

`torque` 一列是每个舵机现在有没有带力矩（`on` = 在用力保持位置，`off` = 放松）。`torque-off` 以后某个关节还是掰不动：先看这一列。是 `on`，再发一次 `torque-off`；是 `off`，电机没有在用力，硬是机械上的原因（舵机减速比大，断电时本来就不容易反推；腱绳预紧太紧或卡住会更硬），和别的手指同一个关节对比一下手感。

`Lines to the boards` 是 M55 上电以来每条线的出错计数（坏包、杂字节、丢字节、这次体检里没回答的次数）。全是 0 才是干净的线；某块板的数字一次比一次大，就是那块板的 3 根线或地线松了、受干扰。

有时好有时坏的时候（比如 `open` 正常、接着 `grasp` 报某块板没回答）：出错以后**不要断电**，马上跑一次 `check`，看是哪块板的数字不是 0。

| 现象 | 判断 |
|---|---|
| 手摊平放着，`check` 说最像 `open` | 方向是对的 |
| `play open` 时手指往里收了一点 | `open` 是 orca_core 演示里的 open_hand：四指在量程的 10–15 % 处，拇指在 70–85 % 处，不是完全伸直。看方向用 `grasp`：`grasp` 要比 `open` 握得紧 |
| `grasp` 反而比 `open` 张得开 | 方向反了，照下面“方向反了”做 |

### 方向反了（`open` 握拳、`grasp` 张开）

M55 走的位置就是 orca_core 按 `config.yaml` 和标定算出来的位置（模拟器里逐个电机对过）。`open` 反而握拳，最可能的原因是这只手的关节方向和 `config.yaml` 里写的相反；这样的话用 orca_core 的 `main_demo.py` 也会是反的。真手上还没确认。

先确认，再改：

```bat
python m55_poses.py torque-off
```

用手把手指摆成张开，然后：

```bat
python m55_poses.py check
```

| `The hand is now nearest to the pose:` | 意思 | 做法 |
|---|---|---|
| `grasp` | 表和手是反的 | 做下面 3 步 |
| `open` | 表是对的 | 不要镜像，把 `check` 的结果发给 Claude |

```bat
python m55_poses.py make-header --mirror
```

1. 上面这条命令生成镜像过的 `pose_table.h`（弯曲关节的每个姿势在该电机自己的标定范围里对调：离低端多远，改成离高端多远。位置不会超出标定范围）。命令会打印哪些电机对调了、哪些没动。
2. 把 `pose_table.h` 复制到 Keil 工程里盖掉原来的，Rebuild，Download。
3. 手摆成张开，运行 `python m55_poses.py check --mirror`，这次要显示最像 `open`。然后 `play open --ms 3000`。

用串口下载的做法（不编进固件）：`python m55_poses.py download --from-file --mirror`。

重烧以后方向还是反的：先用上面这条串口下载的命令试（不用 Keil，表直接进 M55 的内存，M55 断电前有效），再 `play open --ms 3000`。这样张开了，就说明镜像是对的，只是新的 `pose_table.h` 没有编进固件：确认它盖掉的是 Keil 工程里 `main.c` 旁边的那一个，再用 Rebuild（不是 Build）。

`--mirror` 对调哪些电机：

| 写法 | 对调 | 不动 |
|---|---|---|
| `--mirror` | 弯曲的关节：mcp、pip、dip（8、9、17、2、4、3、15、16、12、11 号） | 左右分开 / 并拢的关节 abd（7、6、5、14、13 号） |
| `--mirror all` | 全部 15 个 | 无 |
| `--mirror 8,9,17` | 只有写出来的这几个电机号 | 其余 |

`--mirror` 写在命令的最后。真手上的结果（12-14）：`--mirror all` 之后张开握拳方向对了，但四指并得很紧、指缝没了，所以默认改成只对调弯曲的关节。拇指看起来不对时，把 13 号加进去或拿出来试：`--mirror 2,3,4,8,9,11,12,13,15,16,17`。

### 微调某个关节（`--trim`）

姿势大体对、某一根手指偏了一点时用。写法是 `电机号:百分比`，百分比按这个电机的标定范围算，`+` 往高端，`-` 往低端，所有姿势一起挪。位置到了标定的尽头就停，不会出范围。

```bat
python m55_poses.py download --from-file --mirror --trim 7:+10
python m55_poses.py play open --ms 3000
```

| 要调的 | 电机号 |
|---|---|
| 食指左右（偏拇指 / 偏中指） | 7 |
| 中指、无名指、小指左右 | 6、5、14 |
| 拇指左右 | 13 |

往哪边是 `+`：先看 `python m55_poses.py check --mirror` 表里这个电机 `open` 那一列。想让它少偏一点（往中间回），`open` 是小数字（比如 10 %）就用 `+`，是大数字（比如 90 %）就用 `-`。方向试反了就把符号换过来。一次改 5–10，多个电机用逗号：`--trim 7:+10,13:-5`。

满意以后，`make-header` 要带上同样的两个开关，表才会原样进固件：`python m55_poses.py make-header --mirror --trim 7:+10`。`check` 也带上，显示的才是调过的位置。

哪个电机是哪个关节：新做的表（`download <config.yaml>`）里存了关节名；12-14 之前存的表没有，脚本按 orca_core v2 左手的电机号来认。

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

- 这条命令要在平时跑 orca 脚本的那个环境里敲。平时用 `uv run` 的话，在 orca_core 文件夹里写成 `uv run python <whj_MCU>\m55_hub\2_phase2_buttons\pc\m55_poses.py download <config.yaml 的路径>`。
- `m55_poses.py` 要用到 `m55hub.py`。保持仓库的文件夹结构就能自己找到；想把 `m55_poses.py` 复制到别的文件夹用，就把 `1_phase1_pc_control\pc\m55hub.py` 也复制到它旁边。
- 第一阶段 F 步对 orca_core 的改动（`m55hub.py`、`multibus_client.py` 的 5 行、`buses.yaml`）保持原样，第二阶段不用再改 orca_core。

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
  board  motor  mode  current      low     high      open    grasp    pinch  neutral
      0      7     3      300     1900     3200      2048     3000     2600     2200
      0      8     3      300     1900     3200      2048     3000     2600     2200
      0      9     3      300     1900     3200      2048     3000     2600     2200
      1      6     3      300     1900     3200      2048     3000     2048     2200
      ……（一共 15 行）
```

上面是模拟器里的示例数字。真手上每一行的数字都不一样。读法：板 0 的 7 号电机，握拳（grasp）时转到 3000。位置数字每变化 4096 = 电机转一整圈，所以 2048 到 3000 大约是转了 84 度。

| 列 | 意思 | M55 拿它做什么 |
|---|---|---|
| `mode` | orca_core 给这个电机设的控制模式（真手上是 5） | 动之前核对，不一样就不动 |
| `current` | orca_core 设的电流上限（力气上限） | 每次动之前写给电机 |
| `low`、`high` | 标定出来的两个尽头的位置 | 动之前核对电机在不在这个范围里 |
| `open` 等 4 列 | 每个姿势的目标位置 | 按键时走过去 |

| 步 | 它做了什么 | 你会看到 |
|---|---|---|
| ① | 连上手，把电机设成待命状态（控制模式、电流上限、开力矩） | 手变硬、掰不动，**但不会移动** |
| ② | 用标定文件把 4 个姿势（张开、握拳、捏、中立）换算成每个电机的位置数字 | 没有动静 |
| ③ | 从电机读回控制模式和电流上限，把表发给 M55，同时存一份到 `pc\m55_poses_saved.json` | 屏幕打印这张表 |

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
- 姿势表存在 M55 的内存里，M55 复位或断电就没了。这时运行 `python m55_poses.py download --from-file`，把存下来的那份再发一遍，不需要 orca_core。舵机断过电也可以用这条命令，见下面“M55 动之前检查什么”。
- 重新标定过这只手以后，要重新运行一次 `download <config.yaml>`。
- 表里有电机读不回电流上限或控制模式、电流上限是 0、姿势的位置离标定范围很远时，脚本停下，什么都不发给 M55。

### M55 动之前检查什么

目标：按键的效果和用 orca_core 控制完全一样，条件不对就一个电机都不动。

```
  按键 / play 命令
        │
        ▼
  ① 等电脑安静 ──────────── 500 ms 还在发 ──→ 不动
        │
        ▼
  ② 读每个电机的控制模式 ── 有电机没回答 ──→ 不动
        │  （一块板一块板地问，每次隔 5 ms；没回答再问，最多 3 次）
        │                 └ 和表里不一样 ──→ 不动
        ▼
  ③ 读每个电机现在的位置 ── 有电机没回答 ──→ 不动
        │  （同上，一块板一块板地问）
        │                 └ 不在标定范围里 ─→ 不动
        ▼
  ④ 写电流上限
  ⑤ 写“目标 = 现在的位置”
  ⑥ 开力矩（电机顶住，原地不动）
  ⑦ 每 20 ms 走一小步，直到目标
```

| 检查 | orca_core 是怎么做的 | M55 怎么做 |
|---|---|---|
| 上电 | 不发任何指令，等你运行脚本 | 不发任何指令，等按键或命令。上电后第 1 秒内的按键不算 |
| 控制模式 | 每次连接时重新设一遍 | 每次动之前读出来核对，不一样就不动（M55 不改舵机的设置） |
| 电流上限 | 每次连接时写一遍 | 每次动之前写一遍，数值是下载时从电机读回来的那个 |
| 整圈修正 | 每次连接时读位置，离标定范围超过 1/8 圈就按差一整圈处理 | 每次动之前读位置，用同一条规则 |
| 位置范围 | 姿势限制在关节行程以内 | 目标位置离标定范围超过 1/8 圈的表拒收；电机现在的位置修正后仍在范围外就不动 |
| 开力矩 | 先开力矩，再发位置 | 先写“目标 = 现在的位置”，再开力矩，再走 |

整圈修正是什么：舵机只在通电时记得自己转了几圈。断电再上电后，同一个角度读出来可能比标定时多 4096 或少 4096。

```
  标定时：这个电机的范围 3800 .. 5200，握拳目标 5000
  断电再上电：电机没动，但读数从 4500 变成 404（少了一整圈 4096）
  orca_core 和 M55 的做法：发现 404 比 3800 低了不止 512，判定“少了一圈”，
                          握拳目标改成 5000 - 4096 = 904
```

按键卡住、按着上电、引脚接错导致一直是低电平时，M55 不认为有人按键：必须先看到按键松开，之后的按下才算。

### B2. 另一种办法：把姿势表编进固件，用 Keil 一起下载（不走串口下载）

**硬件**：做表时和 B 相同；编译下载时只要 PC + M55M1 + USB 线。

```
 B 步的做法：  电脑算表 ──串口──→ M55 内存          M55 断电就没了，要重发
 B2 的做法：   电脑算表 ─→ pose_table.h ─→ Keil 编译 ─→ Download      表在固件里，上电就有
```

| 步 | 做什么 | 命令或操作 |
|---|---|---|
| 1 | 算表（只做一次，要 orca_core 和整只手） | `python m55_poses.py download <config.yaml 的路径>`。它先把表存成 `pc\m55_poses_saved.json` 再去找 M55，所以就算最后显示 M55 没应答，存下来的表也是好的 |
| 2 | 把表变成头文件（不需要 M55，不需要 orca_core） | `python m55_poses.py make-header`，在 `pc\` 里生成 `pose_table.h` |
| 3 | 放进工程 | 把这个 `pose_table.h` 复制到 TxRx 文件夹（`main.c` 旁边），覆盖原来那个空的。它是 `.h`，不用加进 Keil 工程 |
| 4 | 编译下载 | Rebuild，Download |
| 5 | 确认 | `python m55_poses.py status`，应该直接看到 `motors in table: 15; poses loaded: ['open', 'grasp', 'pinch', 'neutral']`，没有下载过也有 |

之后 M55 每次上电表都在，按 BTN0、BTN1 就能动，不用电脑。

```
 电脑上的脚本                    Keil 工程文件夹                 M55 板子
┌──────────────────┐  复制     ┌──────────────────┐ Rebuild  ┌─────────┐
│ make-header 生成  │ ───────→ │ main.c           │ ───────→ │ 固件里   │
│ pose_table.h     │  盖掉旧的 │ pose_table.h ←新 │ Download │ 带着表   │
│（在 pc 文件夹里） │          │                  │          │         │
└──────────────────┘          └──────────────────┘          └─────────┘
```

Keil 里：Project → Rebuild all target files（要 0 Error），再 Flash → Download（F8）。

这只手方向和 orca_core 配置相反，第 2 步要写成 `python m55_poses.py make-header --mirror`（见前面“方向反了”）。

确认表真的编进去了：Download 以后 M55 重启，内存里串口下载的表已经清掉，这时**不要**运行 download，先 `python m55_poses.py status`：`motors in table: 15` = 表在固件里；`motors in table: 0` = 第 3 步没盖对文件夹（在 Keil 里右键点 `main.c` 的标签页 → Open Containing Folder，弹出来的就是要放的文件夹）。再 `python m55_poses.py play open --ms 3000` 看动作。

规则：

- 仓库里的 `pose_table.h` 是空的（没有表）。不换它，固件和原来一样，等串口下载。
- 表属于这一只手、这一次标定。重新标定以后重做第 1–4 步。换了一只手也要重做，不能把这份固件烧给别的手用。
- 安全检查和串口下载完全相同：开机读表时走同样的检查，不合格的表不用；读表不给电机发任何东西；每次动之前照样核对控制模式和位置，不符合就不动。
- 开机后又用串口下载了一张表，就用新下载的，直到断电；再上电回到编进去的那张。
- 以后从仓库更新固件文件时，不要让仓库里空的 `pose_table.h` 把你自己的那份覆盖掉。
- 单文件版（`replace_TxRx_main\main.c`）也认：把生成的 `pose_table.h` 放在它旁边就会被编进去。

### B3. 重新拉线（tension）或重新标定以后

**硬件**：和 B 相同（整只手、舵机 12 V、M55 用 USB 接电脑）。

固件不用改，只有姿势表要重做。

标定哪些手指：

| 做了什么 | 标定 |
|---|---|
| 跑过 tension（`tension.py`） | 整只手：`python scripts/calibrate.py <config.yaml>`，不加 `--fingers`。tension 会把所有手指的线都重新收紧，每根手指的松紧都可能变（真手 12-15：只标定了拇指，之后中指 pip 走不到位） |
| 没跑 tension，只动了一根手指的线 | 只标定那根手指：加 `--fingers 手指名` |

| 步 | 做什么 | 命令或操作 |
|---|---|---|
| 1 | 备份 | 把 `config.yaml` 旁边的 `calibration.yaml`、`pc\m55_poses_saved.json`、Keil 工程里的 `pose_table.h` 复制到一个新文件夹 |
| 2 | 拉线 | orca_core 的 `scripts/tension.py`，和平时一样 |
| 3 | 标定 | 跑过 tension：`python scripts/calibrate.py <config.yaml>`（整只手）。只动了一根手指：后面加 `--fingers index`（`thumb` / `index` / `middle` / `ring` / `pinky`；没写到的手指保留原来的标定） |
| 4 | 重新算表，发进 M55 | `python m55_poses.py download <config.yaml> --mirror --trim 7:-10`（开关用这只手现在的） |
| 5 | 确认方向 | `python m55_poses.py torque-off`，手摆成张开，`python m55_poses.py check --mirror --trim 7:-10`，要显示最像 `open`；再 `play open --ms 3000`、`play grasp --ms 3000` |
| 6 | 固定进固件 | `python m55_poses.py make-header --mirror --trim 7:-10` → 复制 `pose_table.h` → Rebuild → Download → 不运行 download，`status` 要是 `motors in table: 15` |

第 2 步（tension）和第 3 步（标定）用什么：

| | 用什么 |
|---|---|
| **硬件** | 和平时一样，不用改接线：整只手、5 块 M7C、舵机 12 V 开着、M55 用 USB 接电脑 |
| M55 里的固件 | 就用现在这份第二阶段的固件，不用换。它空闲时把电脑的指令原样转给舵机 |
| **软件** | 第一阶段 F 步装好的那套 orca_core（`hardware` 里有 `m55hub.py`，`buses.yaml` 是 5 行 `m55:N@auto`）。在 orca_core 的环境里运行 `python scripts/tension.py <config.yaml>`，然后 `python scripts/calibrate.py <config.yaml> --fingers ...` |
| 不要同时开的 | `m55_poses.py`、`hub_test.py`、串口助手：COM 口只能一个程序用 |
| 不要碰的 | tension 和标定进行中不要按板上的 BTN0、BTN1（按了 M55 会自己发动作，电脑的指令这段时间被丢掉） |

tension 运行时：先 `Winding tendons taut...`（电机把线收紧），再 `Holding motors for manual tensioning`（电机带着力保持住，这时用手调线），调完按 **Ctrl+C**，电机放松。整只手的电机都会带力，手指别夹在里面。

第 3 步写哪根手指，看松的是几号电机的线：

| 电机号 | 手指 | 第 3 步写 |
|---|---|---|
| 13、12、11 | 拇指（13 左右摆，12、11 弯曲） | `--fingers thumb` |
| 7、8、9 | 食指（7 左右摆，8、9 弯曲） | `--fingers index` |
| 6、17、2 | 中指 | `--fingers middle` |
| 5、4、3 | 无名指 | `--fingers ring` |
| 14、15、16 | 小指 | `--fingers pinky` |

10 号（拇指根部）和 1 号（手腕）没接，orca_core 自己跳过。

某个关节走到一半停住、用手帮它到位以后又能保持：电机的力有上限（表里的 `current`），路上的阻力超过了它。先重新标定那根手指；标定后还是这样，就是那根线太紧或卡住，要在机械上调。

规则：

- 第 3 步做完到第 6 步烧完之前，不要按板上的 BTN0、BTN1：固件里还是旧标定的表。第 4 步的 `download` 发进内存的新表会盖住它，直到 M55 断电。
- 线重新拉紧以后，那根手指的旧标定不能再用；备份只对没动过的手指有用。
- 第 5 步如果不加 `--mirror` 才显示最像 `open`，说明这次标定以后方向不反了，后面的命令都去掉 `--mirror`。
- 标定经过 M55 这条路在真手上跑过（12-14 第一阶段时）。tension 经过 M55 还没跑过，走的是同一条路。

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
| `python m55_poses.py check` | 只读：现在按键手会不会动；不会动时写出是哪个电机、为什么。还列出现在的位置和每个姿势的位置（%） |
| `python m55_poses.py stop` | 停止走步，舵机保持在当前位置 |
| `python m55_poses.py torque-off` | 关力矩，手放松 |
| `python m55_poses.py download --from-file` | M55 复位或断电后，把上次存的表再发一遍（不需要 orca_core） |
| `python m55_poses.py make-header` | 把上次存的表生成 `pose_table.h`，用来编进固件（B2 步；不需要 M55） |
| 上面三条命令后面加 `--trim 7:+10` | 微调：7 号电机每个姿势都往高端挪标定范围的 10 %（见“微调某个关节”） |
| 上面三条命令后面加 `--mirror`（`check`、`download`、`make-header`） | 手的方向和 orca_core 配置相反时用：弯曲关节的每个姿势在电机的标定范围里对调（`--mirror all` = 全部关节） |

M55 的 COM 号不用填，脚本自己找（和第一阶段 B 步同一个办法）；想指定就加 `--port COM7`。

## 规则

| 情况 | M55 怎么做 |
|---|---|
| 动作进行中 PC 给 M7C 发包 | 丢掉并计数（`status` 里的 `pc_busy`），动作结束后恢复转发 |
| 按键时 PC 正在连续控制手 | 等 PC 安静 20 ms；等 500 ms 还不安静就放弃，报 `the PC kept talking to the boards` |
| 读控制模式或位置时，某块板 50 ms 内没回答齐（M55 会对这块板问 3 次） | 整只手都不动，报 `board N did not answer the control mode read`（第一轮读）或 `board N did not answer the position read`（第二轮读），N 是板号 |
| 有舵机的控制模式和下载时不一样 | 整只手都不动，报 `a servo is not in the control mode of the table` |
| 有电机的位置在标定范围以外（整圈修正之后） | 整只手都不动，报 `a motor is outside its calibrated range` |
| 舵机断电再上电，读数差了一整圈 | M55 自己修正，照常动作，终点和 orca_core 相同 |
| 上电时按键是按下状态，或上电后 1 秒内 | 不算按键 |
| 动作进行中又按键 | 忽略，报 `busy` |
| M55 复位或断电 | 姿势表丢失（存在内存里），按键无效，重新 `download --from-file` |
| 手腕（1 号）、拇指 10 号 | 不在表里，不动 |

orca_core 的程序和按键不要同时用：要用按键时先把 orca_core 的程序停掉。

## 不过时

| 看到 | 原因和做法 |
|---|---|
| `the M55M1 did not answer (or its firmware has no motion player)` | 烧的还是第一阶段的固件 |
| `no table: motors or this pose were never downloaded` | M55 复位过。运行 `download --from-file` |
| `board N did not answer the control mode read (asked 3 times); nothing was moved`，或 `board N did not answer the position read ...` | 板 N 那一路的 M7C 或舵机没电 / 没接 / 少一个舵机。用第一阶段的 `hub_test.py scan` 看板 N 上是不是 3 个 ID 都在 |
| `a servo did not answer the position read; nothing was moved`（不带板号） | M55 里还是 12-14 下午之前的旧固件。重新 `git pull`，换新的 `main.c` 再 Rebuild、Download |
| `a servo is not in the control mode of the table; nothing was moved` | 下载以后有程序改过舵机的控制模式（比如跑过标定）。重新运行 `download <config.yaml>` |
| `a motor is outside its calibrated range; nothing was moved` | 先运行 `python m55_poses.py check` 看是哪个电机。最常见：放松时那根手指顶在了尽头外面，用手摆回中间再试。摆回中间还不行，才是电机的位置和标定对不上，原因有：腱绳脱了、电机被拆装过、标定是别的手的。用 orca_core 检查，必要时重新标定，再 `download <config.yaml>` |
| `download refused: bad command` | 电脑端脚本和 M55 固件不是同一版。两边都更新到仓库最新 |
| 按键没反应，命令行的 `button 0` 正常 | 按键的引脚和板子不一致，告诉我 |
| 姿势方向不对或幅度不对 | 运行 `python m55_poses.py check`，把打印的表发给我 |

## 没在真机上验证的

按键引脚（BTN0 = PI11，BTN1 = PH1，按下为低电平）、动作的实际时间、舵机上电后不经过 orca_core 直接按键是否能动（舵机的控制模式存在舵机里，电流上限和力矩由 M55 每次动作前写）、真舵机断电再上电后读数的变化是否和上面写的一致（不一致时 M55 会报位置在范围外并且不动）。

模拟器里验证过的：舵机“断电再上电”读数差一整圈以后，M55 按键走到的位置和重新连接的 orca_core 要去的位置相同（差 1 个单位以内），电流上限相同，中途没有绕路。测试在 `0_virtual/tests/test_orca_through_hub.py`。
