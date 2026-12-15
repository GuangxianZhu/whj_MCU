# 3 第三阶段：不连电脑，上电就能按键

```
第二阶段：姿势表在 M55 的内存里            第三阶段：再存一份到 M55 的 Flash

  电脑 ──下载──→ [内存]                      电脑 ──下载──→ [内存] ──保存──→ [Flash]
                   │ 断电就没了                               ▲                  │ 断电还在
                   ▼                                          └──── 上电时读回 ──┘
                 按键                                       按键
```

Flash = M55 里断电不丢的存储，程序本身也存在那里。

| 做什么 | 需要电脑吗 |
|---|---|
| 标定这只手 | 要（orca_core） |
| 标定以后下载并保存一次姿势表 | 要 |
| 平时上电、按键做动作 | **不要** |
| 重新标定过、换了手、想改姿势 | 要，重新下载一次 |

这一阶段的固件 = 第二阶段的固件 + “把姿势表存进 Flash”。电脑控手、按键、动作前的全部检查都和第二阶段相同。

**状态（12-15）：这一阶段还没在真板上做，留到以后。** 第二阶段已经在真手上验收通过，前提满足，以后从下面的 A 步开始就行。

以后开始做时记住三条：

| 事 | 怎么做 |
|---|---|
| 先更新 | `git pull` |
| 这只手的表要带方向和微调参数 | B 步的 `download` 后面加上第二阶段最后成功时用的那串，例如 `--mirror --trim 7:-10` |
| 不想做了、想回到现在的状态 | 重新烧第二阶段的固件（带 `pose_table.h` 的那份），和现在完全一样 |

这一阶段在真板上从没运行过的部分：Flash 的读写、Keil 工程里加 `fmc.c`。

## 上电以后手会不会自己动

不会。M55 只有两种情况会给电机发指令：有人按了按键，或电脑发了命令。

| 时刻 | M55 做什么 | 给电机发指令吗 |
|---|---|---|
| 上电 | 从 Flash 读出姿势表，检查 4 遍（见下） | 不发 |
| 上电后一直没人按键 | 等着 | 不发 |
| 上电时按键是按着的、卡住的，或引脚接错一直是低电平 | 不算按键 | 不发 |
| 按了一下按键 | 先做第二阶段那一套检查（控制模式、位置范围、整圈修正），全过才动 | 检查不过就不发 |

Flash 里的表要过 4 道检查才会被使用，任何一道不过 = 当作没有姿势表，按键无效：

1. 开头的标记和版本号对。
2. 长度合理。
3. 校验码（CRC-32）对得上。表里任何一位变了都会对不上。
4. 表里每一行再走一遍电脑下载时的检查：电流上限不为 0、标定范围正常、每个姿势的目标在标定范围附近。

动作前的检查和 orca_core 的逐条对照，在 [`../2_phase2_buttons/README.md`](../2_phase2_buttons/README.md) 的“M55 动之前检查什么”。

| 这个文件夹里 | 内容 |
|---|---|
| `firmware/M55_Hub6_P3/` | 固件：第二阶段的 6 个文件 + `store.c`、`store.h` |
| `比第二阶段多改了哪里.md` | 和第二阶段的文件逐行对比 + 备注 |

电脑端的工具还是第二阶段的 [`../2_phase2_buttons/pc/m55_poses.py`](../2_phase2_buttons/pc/m55_poses.py)，没有新脚本。

没有硬件时先在模拟器里练：运行 `0_virtual\Start-Virtual.bat`，依次按 `D`（换成第三阶段固件）、`5`（下载，会自动保存）、`P`（断电再上电）、`6`（按 BTN0，不用再下载）。

## 前提

第二阶段的 A–C 已经在真机上通过：下载过姿势表，4 个姿势和两个按键都正常。

## 步骤

### A. 烧第三阶段的固件

**硬件**：PC（Keil + BSP）+ M55M1 + USB 线。

还是那个 TxRx 工程，比第二阶段多加 2 个文件。

1. 把 `firmware\M55_Hub6_P3\` 里的 8 个文件复制到 TxRx 工程的文件夹，覆盖第二阶段的同名文件：`main.c`、`hub.c`、`hub.h`、`hub_port.h`、`motion.c`、`motion.h`、`store.c`、`store.h`。想留第二阶段的版本，先把那个文件夹整个复制一份到别处。
2. Keil 的 Project 窗口里，在 **User** 组上点右键 → **Add Existing Files to Group 'User'...** → 选 `store.c` → Add → Close。
3. 在 **Library** 组上点右键 → **Add Existing Files to Group 'Library'...** → 走到 BSP 的 `Library\StdDriver\src\` → 选 `fmc.c` → Add → Close。这是 BSP 自带的 Flash 驱动，同一个文件夹里的 `clk.c`、`sys.c`、`uart.c` 工程里已经有了。
4. Rebuild，Download（F8）。绿灯每秒闪一次 = 程序在跑。

| 编译时看到 | 原因 |
|---|---|
| `Undefined symbol store_load` | `store.c` 没加进工程 |
| `Undefined symbol FMC_Erase` | `fmc.c` 没加进工程 |

```bat
cd m55_hub\1_phase1_pc_control\pc
python hub_test.py status
```

通过：`hub firmware version 4`。

### B. 下载并保存姿势表

**硬件**：PC + M55M1 + 5 块 M7C + 整只手 + 舵机电源。

第二阶段下载过、这只手之后没有重新标定过，用存下来的那份就行，不需要 orca_core：

```bat
cd m55_hub\2_phase2_buttons\pc
python m55_poses.py download --from-file
```

重新标定过，或者第一次做，在 orca_core 的环境里运行：

```bat
python m55_poses.py download C:\你的路径\config.yaml
```

通过：和第二阶段一样打印那张表，最后多出两行：

```
Saved in the M55M1: the buttons work after power-on with no PC.
motion: idle; motors in table: 15; poses loaded: ['open', 'grasp', 'pinch', 'neutral']; hand is at: unknown; last result: ok
kept in the M55M1 over power-off: yes
```

`download` 发现固件是第三阶段的，就在下载之后自动保存。只想试一下、不想保存，加 `--no-save`。

### C. 断电测试，由轻到重做 3 次

第一次做 C2、C3 时，手边不要放东西，一只手放在舵机电源的开关上。

```
C1  只有 M55 断电再上电      电脑连着    确认表读回来了
C2  M55 和舵机都断电再上电    电脑连着    确认动作正常，出问题能看到原因
C3  和 C2 相同               电脑不连    最终的用法
```

**C1 硬件**：和 B 相同。舵机电源不动。

1. 按一下 M55 板上的 RESET 键（或拔掉 USB 线再插上）。
2. 等绿灯开始闪，看手：应该一动不动。
3. 运行：

```bat
python m55_poses.py status
```

通过：`motors in table: 15`，最后一行是 `kept in the M55M1 over power-off: yes; the table was read from flash at this power-on`。

4. `python m55_poses.py play open --ms 3000`，慢速张开，正常。

**C2 硬件**：和 B 相同。

1. 关掉舵机电源，拔掉 M55 的 USB 线。等 5 秒。
2. 先开舵机电源，再插 M55 的 USB 线。
3. 看手：一动不动，手是软的（舵机刚上电没有力矩）。
4. 运行：

```bat
python m55_poses.py status
python m55_poses.py play open --ms 3000
python m55_poses.py play grasp --ms 3000
python m55_poses.py play open --ms 3000
```

通过：手慢慢走到张开、握拳、张开，位置和断电前一样。然后按板上的 BTN0、BTN1。

| 看到 | 手会怎样 | 做法 |
|---|---|---|
| `a motor is outside its calibrated range; nothing was moved` | 不动 | 舵机断电后的读数和预期不一样。把 `status` 的输出发给我，先继续用第二阶段的做法 |
| `a servo is not in the control mode of the table; nothing was moved` | 不动 | 同上 |
| `board N did not answer the control mode read (asked 3 times); nothing was moved`（或 `board N did not answer the position read ...`） | 不动 | 舵机电源没开，或开得比 M55 晚太多。再按一次。N 是没回答的板号 |

**C3 硬件**：M55M1 + 5 块 M7C + 整只手 + 舵机电源 + 一个 USB 充电器或充电宝。不要电脑。

1. 全部断电。M55 的 USB 线从电脑上拔下来，插到充电器上（还是板子上原来那个 USB 口）。
2. 先开舵机电源，再给充电器通电。
3. 绿灯闪。等 5 秒，看手：一动不动。
4. 按 BTN0：握拳。再按：张开。按 BTN1：捏。再按：张开。

通过 = 第三阶段完成。

### 其它命令

| 命令 | 作用 |
|---|---|
| `python m55_poses.py status` | 多一行：Flash 里有没有表、这次上电是不是从 Flash 读出来的 |
| `python m55_poses.py save` | 把 M55 内存里现在的表存进 Flash（`download --no-save` 之后用） |
| `python m55_poses.py forget` | 擦掉 Flash 里的表。下次上电以后按键无效，直到重新下载 |

## 规则

| 情况 | 结果 |
|---|---|
| 重新标定过这只手 | 必须重新 `download <config.yaml>`。Flash 里的旧表对应旧的标定 |
| 把这块 M55 接到另一只手上 | 先 `forget`，再用那只手的 `config.yaml` 下载 |
| 重新烧了固件（Keil 的 Download） | Flash 里的表还在不在取决于 Keil 的擦除设置。烧完看 `status`，没有就重新下载 |
| 保存时出错（`the flash of the M55M1 could not be written`） | Flash 里什么都不留，内存里的表照常可用到断电。把输出发给我 |
| 固件改成了 6 块板（`HUB_BUS_MASK 0x3F`）或改回 5 块 | 旧表里有没开的板时会被拒绝，重新下载 |
| 动作进行中发 `save`、`forget` | 拒绝，报 `busy` |

## 没在真机上验证的

- Flash 的读、擦、写（代码按 BSP 例程 `SampleCode\StdDriver\FMC_RW` 的调用顺序写，用 ARM GCC 对着官方 BSP 编译链接通过，没有在板子上运行过）。
- 用充电器给 M55M1 供电时板子能否正常启动。
- 真舵机断电再上电后位置读数的变化。和预期不一样时 M55 会拒绝动作并报原因，不会乱动。
- Keil 里加 `fmc.c` 的那一步。

模拟器里验证过的：保存、断电、读回、按键；Flash 里那一块的每一个字节各弄坏一位，上电后全部被拒绝；写 Flash 失败、写错一位、读失败；断电后舵机读数差一整圈时，M55 按键走到的位置和重新连接的 orca_core 相同。C 代码和模拟器的 Python 模型逐字节一致，包括 Flash 里的内容。
