# 0 虚拟：没有硬件，在电脑上先练一遍

## 3D 仿真台

**[直接打开 GitHub Pages 在线演示](https://guangxianzhu.github.io/whj_MCU/)**。浏览器首次加载需要下载 Python 运行时和模型。用支持 WebGL 2 的 Chrome 或 Edge 即可。Windows 本地版双击根目录的 [Start-Hand-Demo.bat](../../Start-Hand-Demo.bat)，已有 Python 3.9+ 和 pyserial 时可离线运行。也可以在本目录执行 `python web_demo.py`，关闭终端或按 Ctrl+C 停止。

### [上位机与整机](https://guangxianzhu.github.io/whj_MCU/#pc)

1. 进入场景后，电脑会读取 B0 上 ID 8 的寄存器 132。点「回放」逐帧看 PC 发出请求、M55 去掉通道前缀转发、舵机应答、M55 补回前缀。橙色表示发出，青色表示返回。点击十六进制字节可看字段和 8N1 位序。回放只查看通信记录，不重新执行动作。
2. 点「OLED」拉近镜头，直接点模型上的「握拳」，再点「整机」看手指和线轮。也可操作侧边同一块屏幕的放大视图。「设置」可调动作时长和教学速度。「监视」显示 15 个电机的位置，点一行发送该板的同步读取。
3. 试用「扫描 ID」，再模拟 B3 断电并重扫。此时应有 12 个电机应答。读取 B3 的 ID 15 可观察三次超时。恢复供电后重试。扫描通过表示发现了舵机，需根据列表判断是否齐全。
4. 点「下载姿势表」查看一条 A0 和四条 A1，再发送「播放姿势」。主控收到 A2 后独立插值，网页上位机每 50 ms 虚拟时间查询一次状态。切换到「手部结构」仍是同一只手。

[上位机适配器](web_host.py) 调用项目里的 `hub_test.py`、`m55_poses.py` 和 `m55hub.py`，通过内存向 SimHub 收发协议包。终端展示等效命令或函数调用，网页不启动外部进程、不连接 TCP 或实体串口。电脑和 OLED 显示的实时位置取自模拟器寄存器快照，线缆光点表示通信方向，具体帧以回放为准。OLED 按有效对角线 88.9 mm、480 × 320 横屏设计。电脑、板卡、屏幕外壳、接线和触控为教学示意，未适配实体屏驱动。

### [手部结构](https://guangxianzhu.github.io/whj_MCU/#detail-view)

1. 点「自动演示」循环握拳、张开、捏取、张开。拖动模型旋转，滚轮缩放。点舵机表的一行，查看对应手指和三个舵机 ID。
2. 切到「指令教学」，勾选「首帧暂停」，点「握拳」。首个时刻已包括 PLAY 和第一次读板。用「下一步」推进到下次收发，左右箭头只回看已捕获的帧。点任一十六进制字节查看字段解释、8N1 位序和整帧理论线时。PC 帧开头额外的 F0 是通道号，CRC 从 FF FF FD 00 开始。
3. 对比「动作时长」和「教学速度」。前者改变 PLAY 指令的毫秒数和插值步数，后者只改变虚拟时间推进速度。BTN0、BTN1 按固件固定 1 秒。默认 1 秒握拳用 50 步，含读板与准备共 1090 ms、307 帧。模拟器即时应答，时间不等于真机实测。
4. 在「模拟器调试」断开 B3，再按 BTN0。可看到 B3 读模式重试，恢复供电后重新发送动作。释放力矩会中止动作，下一次动作会重新使能力矩。

### 跟踪一个电机和一对牵引线

1. 默认「透视」显示内部。点线轮、舵机位置数值或左侧下拉框选中一个电机，例如 ID 8（食指近端）。选择「只显示选中电机的牵引线」可隐藏其余线对。剖切滑块改变外壳切面，爆炸图滑块改变装配间距。
2. 点「单轴试转」。页面发 A1，临时姿势 04 只改变选定 ID 的目标，其余轴用当前位置，再发 A2。仍执行原有的读板、模式和范围检查、力矩开启、20 ms 插值与 Sync Write。点「单轴回位」回到 2048。勾选「指令教学」里的「首帧暂停」能逐步对照这些帧。
3. 116 是本步的目标位置，132 是当前位置。原模拟器在开启力矩时立即跟随，两者通常一样。线轮角度只由 132 决定，按 `(位置 − 2048) × 360° / 4096` 换算。橙色 A 与蓝色 B 的白标反向移动。收放量按 `半径 × 转角（弧度）` 计算，从 2048 到 3000 约转 83.67°，每根线相对零位收或放 13.49 mm。暂停或停止后白标和线轮停在最后一次读数。
4. [ORCA 装配数据](https://github.com/orcahand/orca_ui/tree/a1b9607b2dd621296662bf01780a10452891bd5c/frontend/src/components/assembly)采用 [MIT 许可](web/model/ORCA-UI-LICENSE.txt)。运行 `python pack_drives.py orca_ui仓库目录` 从指定版本提取左手电机中心、线轮轴心、线对编号、腕部和掌部通道。线轮半径取自 spoolPaths.json 的 9.24 mm。装配数据的前臂参考中心与 MJCF 相差约 20 mm，已整体沿 X 对齐。电机壳体与线轮用简化几何，指内导向点跟随关节，爆炸状态下拉开的连线只用于显示连接关系。未计算绳索张力、弹性、摩擦或打滑。B5 的 ID 1、10 仅显示安装位置，不参与动作。

### 模型尺寸与仿真边界

- 模型取自 [ORCA 官方左手 v2](https://github.com/orcahand/orcahand_description/tree/78580a550c30cf03e3d984380227eeeca4d06b26/v2/models)（[MIT](web/model/ORCA-LICENSE.txt)）。[pack_orca.py](pack_orca.py) 读取 MJCF 层级、关节轴、限位和 26 个可视 STL，保留三角面和毫米坐标。复现时将官方仓库切到脚本内指定的提交，再执行 `python pack_orca.py 官方仓库目录`。浏览器对材质重新配色，并校正原左手模型侧面字标的镜像。
- 按关节零位的可视网格测量，含前臂的轴对齐包围盒约为 120.1 × 333.1 × 161.4 mm（X、Y、Z，Y 为高度），掌部组件约为 91.9 × 100.1 × 38.0 mm。食指、中指、无名指、小指的 MCP 到 PIP 轴心间距依次约为 37.0、40.0、40.0、31.0 mm。这些是数字模型尺寸。
- 两个版本均由 [web_sim.py](web_sim.py) 调用原来的 [SimHub](sim_hub.py)、[虚拟舵机](dxl_sim.py) 和 [DEMO_TABLE](../2_phase2_buttons/pc/m55_poses.py)。页面读 132 寄存器的位置，以 2048、2600、3000 为演示关键点映射到关节角度。捏取对齐官方 MJCF 的食指、拇指尖。B5 关闭，腕和拇指 CMC 固定。无真实腱绳标定、碰撞或力学计算，不连接任何串口。网页和原有 TCP 菜单各用独立实例。
- 在线版用 [Pyodide 0.27.7](https://github.com/pyodide/pyodide/tree/0.27.7)（[MPL 2.0](web/vendor/PYODIDE-LICENSE.txt)）在浏览器 Worker 内运行 Python。渲染用 [Three.js r167](https://github.com/mrdoob/three.js/tree/r167)（[MIT](web/vendor/LICENSE)）。发布由 [GitHub Actions](../../.github/workflows/hand-demo.yml) 构建，只打包页面、运行时与七个仿真相关 Python 模块。回归测试执行 `python tests/test_web_sim.py`。

## 命令行模拟器

```
窗口 1（一直开着）                          窗口 2（敲命令）
┌─────────────────────────────┐           ┌──────────────────────────┐
│ python sim_hub.py           │ ←──TCP──→ │ hub_test.py / m55_poses.py│
│ 假 M55 + 5 块假 M7C + 15 个假舵机 │           │ 和周一用的是同一个脚本     │
│ 舵机位置一变就打印一行        │           └──────────────────────────┘
└─────────────────────────────┘
```

周一在真板上敲的命令和这里一样，只是去掉 `--port socket://127.0.0.1:7655`：真板的 COM 号脚本自己找。

## 最省事：双击 `Start-Virtual.bat`

双击这个文件夹里的 **`Start-Virtual.bat`**。它会自动更新代码、装好 pyserial，然后弹出两个窗口：

- 一个是假的 M55（窗口标题 `Pretend M55M1 - servo positions`），舵机位置一变就打印一行；
- 一个是菜单，输入数字或字母再按回车。

| 输入 | 做什么 | 对应下面哪一步 |
|---|---|---|
| `1` `2` `3` `4` | 第一阶段：status、scan、stress、loopback | 第 2 步 |
| `5` | 第二阶段：把演示用的姿势表下载进 M55（先做这个） | 第 3 步 |
| `6` `7` | 按一下 BTN0（握拳 / 张开）、BTN1（捏 / 张开） | 第 3 步 |
| `8` `9` | 动作状态；关力矩 | 第 3 步 |
| `A` | 板 3 断电，再试 `2`、`5`、`6` | 第 4 步 |
| `B` | M55 复位（姿势表丢失），再试 `6` | 第 4 步 |
| `C` | 换成第一阶段固件，再试 `8` | 第 4 步 |
| `D` | 换成第三阶段固件（姿势表断电不丢），再试 `5`：下载以后会自动保存 | [第三阶段](../3_phase3_no_pc/README.md) |
| `P` | 断电再上电。第三阶段固件下再试 `8`、`6`：不用重新下载 | 同上 |
| `F` | 擦掉保存的姿势表，再试 `P`、`6`：表没了 | 同上 |
| `N` | 恢复正常 | |
| `Q` | 退出，假 M55 的窗口一起关掉 | |

每选一项，菜单会先打印它替你敲的那条命令（`> python ...`），周一在真板上手敲的就是这一条，去掉 `--port ...` 那一段。

假 M55 窗口里一行的样子：`[21:58:03] ON  | b0 2257 2257 2257 | b1 ...`，`ON` / `off` 是力矩，`b0` 后面 3 个数是板 0 上 3 个舵机的位置（2048 = 中间）。

下面是不用 bat、自己敲命令的做法，内容相同。

## 准备（只做一次）

```bat
git pull
pip install pyserial
```

## 第 1 步：启动假的 M55（窗口 1）

```bat
cd m55_hub\0_virtual
python sim_hub.py
```

看到这些就对了，窗口留着别关：

```
Pretend M55M1 hub (phase 2 firmware) listening on socket://127.0.0.1:7655
  board 0: servo IDs [7, 8, 9]  [ok]
  board 1: servo IDs [2, 6, 17]  [ok]
  board 2: servo IDs [3, 4, 5]  [ok]
  board 3: servo IDs [14, 15, 16]  [ok]
  board 4: servo IDs [11, 12, 13]  [ok]
  board 5: servo IDs [1, 10]  [switched OFF in the firmware]
Leave this window open. Ctrl+C to stop.
```

## 第 2 步：练第一阶段（窗口 2）

```bat
cd m55_hub\1_phase1_pc_control\pc
python hub_test.py --port socket://127.0.0.1:7655 status
python hub_test.py --port socket://127.0.0.1:7655 scan
python hub_test.py --port socket://127.0.0.1:7655 stress
```

| 命令 | 问的是什么 | 应该看到 |
|---|---|---|
| `status` | M55 活着吗，转发了多少包 | `[ OK ] status: hub firmware version 3, boards switched on: [0, 1, 2, 3, 4]` |
| `scan` | 每块 M7C 后面有哪些舵机 | 5 行 `board n (UARTx): [...]`，`[ OK ] scan: 15 servos found` |
| `stress` | 所有舵机连读 1000 轮 | `failed reads 0` |

每条命令最后一行都是 `RESULT: PASS` 或 `RESULT: FAIL`。

回环测试（周一用杜邦线把 TX、RX 短接的那一步）：窗口 1 按 Ctrl+C 停掉，改成带 `--loopback` 启动。

```bat
rem 窗口 1
python sim_hub.py --loopback

rem 窗口 2
python hub_test.py --port socket://127.0.0.1:7655 loopback
```

应该看到 5 行 `[ OK ] loopback board n (UARTx): 100/100 came back unchanged`。做完把窗口 1 换回不带 `--loopback` 的。

## 第 3 步：练第二阶段（窗口 2）

```bat
cd m55_hub\2_phase2_buttons\pc
python m55_poses.py download --demo --port socket://127.0.0.1:7655
python m55_poses.py button 0 --port socket://127.0.0.1:7655
python m55_poses.py button 0 --port socket://127.0.0.1:7655
python m55_poses.py button 1 --port socket://127.0.0.1:7655
python m55_poses.py status --port socket://127.0.0.1:7655
```

| 命令 | 相当于 | 窗口 1 里看到 |
|---|---|---|
| `download --demo` | 把姿势表存进 M55 | 没变化 |
| `button 0` 第 1 次 | 按一下 BTN0：握拳 | 所有舵机从 2048 一步步走到 3000 |
| `button 0` 第 2 次 | 再按一下 BTN0：张开 | 走回 2048 |
| `button 1` | 按一下 BTN1：捏 | 板 0 和板 4 的舵机走到 2600，其余不动 |

`--demo` 的数字是给模拟器编的，只允许发给 `socket://` 端口。真手上用的是 `download <config.yaml>`，位置由 orca_core 按你的标定算出来。

## 第 4 步：故意弄坏，认一认报错

| 怎么弄坏 | 敲什么 | 会看到 |
|---|---|---|
| 一块 M7C 没电：窗口 1 用 `python sim_hub.py --dead 3` | `hub_test.py ... scan` | `board 3 (UART4): nothing answers` |
| 同上 | `m55_poses.py download --demo ...` 再 `button 0 ...` | `STOP: ... board 3 did not answer the control mode read (asked 3 times); nothing was moved`（有一块板不回答，整只手都不动，报错里写着是哪块板） |
| 没下载姿势表就按键（重启窗口 1 后直接按） | `m55_poses.py button 0 ...` | `STOP: no table: motors or this pose were never downloaded` |
| 第一阶段的固件没有动作播放器：窗口 1 用 `python sim_hub.py --phase 1` | `m55_poses.py status ...` | `[FAIL] the M55M1 did not answer (or its firmware has no motion player).` |

## 和周一的对应关系

| 这里 | 周一 |
|---|---|
| 窗口 1 的 `sim_hub.py` | 真的 M55M1 + M7C + 手 |
| `--port socket://127.0.0.1:7655` | 不写 `--port`（自动找 M55 的 COM 口） |
| `sim_hub.py --loopback` | 杜邦线把每路 TX、RX 短接 |
| `download --demo` | `download <config.yaml>` |
| `m55_poses.py button 0` | 用手按板上的 BTN0（命令行这条在真板上也能用） |
| 窗口 1 打印的舵机位置 | 手真的在动 |

模拟器的应答是瞬间的，`stress` 打印的毫秒数不代表真机速度。

## 可选：自动测试

```bat
pip install pytest dynamixel-sdk
cd m55_hub\0_virtual
python -m pytest tests\test_m55hub.py -q -p no:cacheprovider
```

电脑上有 C 编译器（gcc 或 clang）时，会把两个阶段固件的 `hub.c`、`motion.c` 编出来和模拟器逐字节对比；没有编译器时这部分自动跳过。`tests\test_orca_through_hub.py` 要在装了 orca_core（并且已经按第一阶段 README 的 F 步复制了 2 个文件）的环境里运行。

## `sim_hub.py` 的选项

| 选项 | 作用 |
|---|---|
| `--phase 1` | 假装烧的是第一阶段固件（默认 2） |
| `--loopback` | 假装每路 UART 的 TX、RX 短接 |
| `--dead 3` | 板 3 不回答（可以写多次） |
| `--all-boards` | 把板 5（手腕）也打开 |
| `--delay-ms 2` | 每次应答晚 2 ms |
| `--quiet` | 不打印舵机位置 |
| `--tcp 7655` | 换一个 TCP 端口 |
