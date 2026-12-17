# 交接说明（给新对话的 Claude 看）

新对话开头让 Claude 先读这个文件：仓库 `GuangxianZhu/whj_MCU`，`main` 分支，根目录 `HANDOFF.md`。

## 项目是什么

XL330 舵机通信的教学实验，面包板实物已经接好。信号链：

```
PC ──USB── KM1M7C（Nuvoton，3.3V IO）⇄ TXB0104（Adafruit 1875 模块，3.3V↔5V）⇄ SN74LVC2G241（5V，TX/RX 合成 DATA）⇄ XL330
```

- 用户是面包板初学者，搞嵌入式，用 Keil 写 MCU 程序，**不太会写程序**，希望改动越少越好。
- 交流用中文；用户喜欢选择题式的提问，不喜欢开放式打字。
- 用户习惯：做完就“推送 / 合并到 main”。用户说“另建文件”时就新建文件，不要覆盖旧的。

## 硬件要点（已在实物上确认）

- 面包板：28 列，只用下半块。每列槽下方 A–F 一组、槽上方 G–L 一组。V1 = 外部 5V（+ 靠里，− 靠外），**所有 GND（外部电源、MCU、241、TXB）都接 V1 −，V3 整条不用**。
- 记号：“6下” = 第 6 列槽下方任一孔，“6上” = 槽上方；“红 4下，黑 V1 −” = 万用表红笔点 4下、黑笔点 V1 −。
- 241 转接板在第 6–9 列（G、F 行，1 脚在 6F）。TXB 模块在第 14–19 列：E 行 LV A1 A2 A3 A4 OE（LV 在 14E，OE 在 19E），G 行 HV B1 B2 B3 B4 GND（HV 在 14G）。
- 通道分配：A1/B1 = DIR，A2/B2 = RX，A3/B3 = TX；A4、OE 不接（模块上有 OE 10k 上拉和 LV/HV 0.1µF）；B4 接 GND。
- DATA 是第 4 列槽下方，舵机排针 2B = GND、3B = VDD、4B = DATA。
- 电阻：R1 = 10k（DATA 上拉，4G ↔ 4F）；R2 = 100k（RX 上拉，14K ↔ 16K）；R3 = 100k（DIR 下拉，6B ↔ 9B）。
  **踩过的坑 2（2026-10-20）**：GND 原来分在 V1 −（外部电源、舵机）和 V3 −（MCU、241、TXB，用 P1 连通）两条轨上。现象：应答不正常，发送时 RX 线上也有波形（回显）；只有把逻辑分析仪的 GND 和探头（夹在 15上 = TXB B1）都接上才正常。用户把所有 GND 都改到 V1 − 后解决。接线清单已改：去掉 P1，M2 → V1N:B，P8 → 11A ↔ V1N:C，P9 → 19K ↔ V1N:K，C4 移到 V1 的 F 行。
  - 用户实测：**两种改法单独都能解决**：①GND 全部改到 V1 −；②在 B1（15上）接电容到地。解释：毛刺来自地线（两条轨只靠 P1 一根长线连通，241 和舵机的地之间有电压波动），DIR 是 TXB 弱驱动（约 4kΩ），241 的 1OE 被毛刺拉低 → 发送时接收通路打开 → 回显。①去掉根源，②在末端滤掉；逻辑分析仪探头 + GND 夹子的作用和②一样。
  - **保留①**。B1 上的电容：如果是 104（0.1µF）建议拿掉（TXB 最多带 70pF）；22～47pF（220/330/470）可以留着。用户还没回答用的是哪个。
  - 根本原因还没确认，最可疑的是 **V3 轨在中间（G 和 F 之间）断开**：原来 M2（V3N:A）、P8（V3N:C）在下半段，P9（V3N:K）、P1（V3N:L）在上半段，断开的话 MCU 和 241 的地只能经电脑 USB（逻辑分析仪）连到外部电源的地。确认方法（断电）：蜂鸣 V3 − 的 L 行 ↔ A 行；再查 P1 线本身（弯折时是否时断时通）和触点电阻（V1N:A ↔ V3N:L < 1Ω）。
  **踩过的坑**：R3 曾插成 10k，DIR = 1 时 B1 只有约 3.5V（TXB 输出内部串约 4kΩ，TI 要求外接上下拉 ≥ 50kΩ）。换成 100k 后实测 4.77V，正常。
- 接线编号（S1–S9、P1–P11、M1–M2、R1–R3、C2/C4/C5）和孔位全部在 `docs/breadboard/README.md` 的接线清单里；`python tools/check_wiring.py` 可核对接线清单和电路图是否一致。

## 现在的状态

- **一个 XL330 已经驱动成功**（用户 2026-10-20 告知）。
- **12V XC330-T288 经 U2D2 Power Hub 供电、M7C 面包板通信成功**（用户 2026-10-21 告知）。
- 用户原来的程序：一个手动切换 DIR（1/0）的口，PC 串口助手用 HEX 手动发数据。**2026-10-26 用户更正：之前所有舵机通信测试（XL330、经 PHB 的 XC330、三个舵机）用的都是用户自己写的固件**（KM1M7C UART5 ⇄ UART2 透传，GPIO 控制 TXEN）；`firmware/bridge/` 没在实物上用过。TXEN 是怎么切回 0 的（TC 标志 / 缓冲区空 / 延时）还没问到。
- **2026-10-26 用户告知：ORCA 手已经装好，领导要求明天测试、让手动起来。** 明天的一页纸步骤 `docs/明天测试_ORCA手.md`：**先用 U2D2（官方接法）不用 KM1M7**，`Start-ORCA.bat` 填 U2D2 的 COM、57600；扫描 → 单舵机 → 预紧 → 标定（重复 2–3 次）→ 中立 → 演示。用户的固件在用户电脑上，Claude 没见过。用户确认：U2D2 在手边、舵机 ID 已设好 1–17、版本 v2.0。用户确认舵机波特率是 57600（和 KM1M7 固件一致，以后换 KM1M7 不用改舵机）。明天第 0 步：U2D2 的 FTDI Latency Timer 改 1 ms。**用户选择明天用官方命令（不用 `Start-ORCA.bat`，那个 bat 没在 Windows 上跑过）**，`docs/明天测试_ORCA手.md` 已改成官方命令版：`cd orca_core`、`set CFG=orca_core\models\v2\orcahand-right\config.yaml`，然后 scan → check_motor --wrist / --motor-id 2 → tension → calibrate（重复）→ neutral → examples\main_demo.py。
- **2026-10-26 用户要一根一根装腱绳、逐个检查**：文档“一根一根装腱绳”一节——通信线只接 ID 1 + 正在装的那个（tension.py 会转所有在线的手指舵机，缺席的跳过）；每个关节：扫描 → check_motor → tension → `calibrate.py --joints <名>` → 再 tension + calibrate → manual_control；17 行进度表。**用户 2026-10-26 确认是左手**：文档已全部改成 `orcahand-left`，左手 ID↔关节（食指 MCP 8 / PIP 9 / abd 7，中指 MCP 17 / PIP 2 / abd 6，无名指 MCP 4 / PIP 3 / abd 5，小指 MCP 15 / PIP 16 / abd 14，拇指 CMC 10 / abd 13 / MCP 12 / DIP 11，手腕 1）。
- 已写好转发固件 `firmware/bridge/`（按包转发 PC 的数据、自动切 DIR、应答原样回 PC），用户要把 `bridge_main_template.c` 里的 TODO 换成 KM1M7C 的 SDK 调用（两个 UART、DIR GPIO、SysTick）。用户提供 SDK 例程或现有 UART 代码时，可以帮他填。
- GND 全部接 V1 − 以后，一个舵机的通信恢复稳定（2026-10-20）。
- **下一步（2026-10-23 起）：接两个 XC330**，按 `docs/两个XC330.md`：先单独把新舵机改成 ID 2（推荐 U2D2 + Wizard 改地址 7；也可用 M7C 发 HEX），再两个挂到 PHB（菊花链或都插 PHB），做 T1–T11 测试。电源问题已由 PHB 解决（舵机电流不走面包板），面包板、固件、`dxl_example2.c` 都不用改。原来的 `docs/两个舵机.md` 是按 5V XL330 写的，电源部分不再适用。用户还没开始做。
- **2026-10-21 新方向**：用户要换成 12V 的 XC330，配 U2D2 Power Hub Board（PHB）。方案在 `docs/XC330_12V接入方案.md`：工作一 PC → U2D2 → PHB → XC330（Dynamixel Wizard 确认）；工作二拔掉 U2D2，M7C 面包板电路按现状一根不改，PHB 来的 3P 线只接 GND（第 2 列）和 DATA（第 4 列），**VDD 12V 不接面包板**。XC330-T181/T288 规格 6.5–12.0V（推荐 11.1V），型号 1210（`BA 04`）/ 1220（`C4 04`）；协议、ID、波特率、常用地址和 XL330 一样，固件不用改。**用户 2026-10-21 告知：工作一、工作二都已通过，和文档描述一致，没有意外**——M7C 面包板（电路未改）经 PHB 驱动 12V XC330-T288 成功，Torque 开关、转 90° 回 90° 正常。逐步操作在 `docs/XC330_一步一步.md`（含 5V/12V 共存的安全说明、6.5 步的 Torque/90° 数据包）。5V 外部电源现在只给逻辑供电（不到 10mA），限流建议 100mA；以后再用 XL330 时要调回 2A 以上。
- **2026-10-23 用户也想试 XC430-T240BB-T**：方案 `docs/加XC430.md`。电压 6.5–14.8V（推荐 12V）、型号 1080（`38 04`）、12V 堵转 1.4A，地址和协议同 XC330，作为 ID 3 加入；三个最坏约 3.2A，建议每个舵机直接插 PHB（菊花链第一根线会扛全部电流，JST EH 约 3A），适配器 4A 以上。固件示例 `firmware/dxl/dxl_example3.c`（三个舵机，`dxl_example2.c` 未改）；`tools/dxl_packet.py parse` 现在会打印型号名。建议顺序：先单独试 XC430 并改 ID 3 → 两个 XC330 → 三个一起。用户还没开始做。
- **2026-10-23 用户告知：XC430 确认完成，三个一起都没问题。** 新任务：**一根手指，3 个 XC330 弯曲成抓东西的样子**，方案 `docs/一根手指.md`（由 `tools/gen_finger_doc.py` 生成，改 ID/角度改脚本开头再运行 `python tools/gen_finger_doc.py .`）。用户的选择：先在桌上模拟（还没有手指结构）；3 个都是弯曲关节；**手指舵机 ID 是 0、1、2（用户告知），按 ID 0 根部 MCP、1 中间 PIP、2 指尖 DIP 对应（这个顺序是 Claude 的假设，用户没说）**；XC430 留给手腕，目前 ID 3，不冲突；控制方式：串口助手发 HEX。要点：Drive Mode（地址 10）= 4 时间型曲线，Profile Velocity 112 = 1000 ms、Profile Acceleration 108 = 300 ms，三个关节同时到达；手势（张开 2048/2048/2048、半握、握紧 3072/3072/2731、钩、从根部卷到指尖）都是一个 Sync Write。时间型曲线的 ms 含义还没在实物上验证（文档第 5 步有验证方法和速度型备用做法）。以后装实物：位置限制 48/52、电流限制的位置控制（模式 5）。用户还没开始做。
- **2026-10-23 新增：ID 3 = 第 4 个 XC330，装在手指尖，舵盘孔上绑腱绳拉手指弯曲**（用户告知；用户估计要拉 3–10 cm）。确认方案 `docs/腱绳收紧确认.md`（`tools/gen_tendon_doc.py` 生成）：模式 5（电流限制位置控制），Goal Current 60→150→300 mA 限力；手动/小电流找刚拉直点 P0，每 +128 记位置/电流/线长/手指角度，定 P_tight、P_loose，循环 10 次查重复性、滑线、温度、报错。已指出：舵盘孔是曲柄，最大行程约 2r（r=1 cm 约 2 cm），3–10 cm 需要卷线轮；腱绳确认时 ID 0/1/2 要关扭矩以免互相顶；手腕 XC430 原来也是 ID 3，同总线时要改 ID 或拔掉。用户还没开始做。
- **2026-10-25 用户说看文件看不懂、很乱，要先补基础。** 讲了三层（通信 ✅ / 机械 / 控制）、5 个概念和流程后，**用户选定 B 方案：手指全部腱绳驱动，每个关节两根线，一根收紧一根舒展**。路线图（先看这一页）：`docs/路线图_腱绳手指.md`。按“一个舵机一个关节、两根线反向绕同一个卷线轮”理解，**用户还没确认这个理解**，也还没回答卷线轮、关节滑轮半径、各关节用哪个 ID。下一步：单关节试验台（ID 3 + 卷线轮 + 两根线）。`一根手指.md` 是直驱版，只作手势/时间型曲线参考；`腱绳收紧确认.md` 是单线版，之后要改成双线（预紧、回差）。给用户讲东西时：先讲全貌和概念、少堆文件，用户是初学者。
- **2026-10-25 用户确认：一个舵机带两根线（反向绕同一个卷线轮）；卷线轮已有；单关节试验台先用 ID 3。** 阶段 1 操作文档 `docs/阶段1_单关节试验台.md`（`tools/gen_stage1_doc.py` 生成，82 个包都校验过 CRC）：量 r_s、r_j 算传动比 → 断电手转查机械 → 模式 5 + Goal Current 60 mA → 扭矩关用手扳读 P_open/P_close（定方向，必要时 Drive Mode=1 反向）→ T0～T4 小步动 → 调预紧/查空转 → 限力抓海绵 60/100/150 mA → 来回 10 次 → 第 9 步数据表。用户把 P_open、P_close 发来时，替他生成 T0～T4 的包。`腱绳收紧确认.md`（单线版）已标为被代替。还在等用户做阶段 1。
- **2026-10-26 调研 ORCA Hand（`orcahand/orca_core`，MIT）**：总结在 `docs/ORCA软件调研.md`。ORCA v2 用的就是 XC330-T288-T、每关节一个舵机两根线、模式 5，和 B 方案同结构。可用：撞限位自动标定（m = m_min + ρ(θ−θ_min)）、预紧判断（行程变短/电流偏高 = 太紧）、XC330 电流参考（默认 300 mA）、手势用 ROM 百分比。给了 A/B/C 三个方向。
- **2026-10-26 用户告知：也有 17 个电机，手腕和手指买的和 ORCA 一样，用 KM1M7C 当 U2D2。** 主线改为直接跑 orca_core：根目录 `Start-ORCA.bat`（更新仓库 → 下载/更新 orca_core 到 `tools/orca/orca_core` → uv 环境 → 首次生成 `tools/orca/my_hand/config.yaml` → 菜单：扫描/设 ID/预紧/标定/中立/手动）；配置由 `tools/orca/make_config.py` 写死 `port`、`motor_type`、`baudrate`（= 固件舵机侧波特率，USB 虚拟串口不管波特率）。转发固件 `bridge.h` 缓冲区已加大（MAX_PACKET 320、PC_RX 1024、REPLY 1024）以容纳 17 舵机的包。57600 下 17 舵机 Sync Read 约 70 ms，离 SDK 超时约 96 ms 偏紧；以后改 1 Mbps。说明在 `docs/ORCA软件调研.md` 第 3 节。还没在实物上试；用户还没说零件是 v2.0 还是 v2.1；ID 要按 ORCA 改成 1–17。
- **2026-10-26 用户告知：安装方式（机械、腱绳、手腕）也和 ORCA 一样。** 调研了 orca_core 全部脚本和网页控制台 `orca_ui`，按设定类/控制类整理在 `docs/ORCA软件调研.md` 第 4 节；`Start-ORCA.bat` 菜单扩成 1–8 设定、11–20 控制、W 网页控制台（`orca-ui --config`）；新增示例 `tools/orca/finger_wrist_example.py`（只核对过 API，没运行过）。手腕是 XC430、模式 4、皮带、无电流控制。
- **2026-10-26 用户告知：自己写了透传固件并在自己电脑上试成功**——KM1M7C 上 UART5（PC）⇄ UART2（舵机），GPIO 控制 TXEN，逐字节透传（不是 `firmware/bridge/`）。要点：菜单 2 会把舵机 Return Delay（地址 9）设成 20 µs，TXEN 必须在最后停止位后 20 µs 内回 0（用 TC 标志）；两方向都转；UART5/UART2 同波特率。说明在 `docs/ORCA软件调研.md` 第 3 节。只接 1 个舵机自检时 ID 要是 1 或 17。
- **2026-10-30 orca_core 代码导读**：`docs/orca_core代码导读_左手v2.0.md`（对照 orca_core `e7a8540`）——每个文件干什么、怎么用、左手 v2.0 的 6 个注意点。源码确认的坑：①不写 config 路径时 U2D2 上会按**右手**加载；②`hardware_version` 无官方板时会在终端问，输 21 会让左手拇指 MCP(12)/DIP(11) 反转；③v2.0 没有行程基准、标定只一遍、全部 300 mA，`guided_tension.py` 拒绝运行；④`neutral/zero/main_demo/stress_test/record_angles` 找不到 calibration.yaml 会**自动完整标定**（中指 ABD 没修好前别跑）。`make_config.py` 新增 `--hw`（默认 2），`Start-ORCA.bat` 首次运行默认 left、问版本号（默认 2）。
- **2026-11-03 用户告知：ORCA 左手 v2.0 已于 10-30（周五）装好，腱绳已装，第 1 次标定已做；下一步预紧。手势没问题以后把 U2D2 换成 KM1M7C。**（2026-11-04 用户确认：中指 ABD 脱出的腱绳**已修好、重新装了**。）步骤文档 `docs/下一步_预紧到换KM1M7C.md`：①预紧+再标定，重复到收敛；②手势验收 G1–G5；③U2D2 基准（菜单 B）；④换 KM1M7C（K0–K8，坑：config 必须写死 57600，否则自动探测会误判 1M，SDK 超时约 38 ms < 实际 62 ms；Return Delay 和 TXEN 要用 TC 标志）；⑤可选 1 Mbps。新工具：`tools/orca/compare_travel.py`（读 calibration.yaml 的 `motor_travel_measured`，和上一轮、同类手指比，存 `travel_history/`；菜单 6 标定后自动运行，菜单 T 单独看）、`tools/orca/bus_timing.py`（只读：打印 Return Delay、200 次全读耗时和失败数；菜单 B）。推荐用户现在就改用 `my_hand` config（U2D2 的 COM），换 KM1M7C 时只改 COM。两个脚本都没在实物上跑过（compare_travel 用假数据测过）。
- **2026-11-04 用户告知：预紧已完成，中立（neutral）和零位（zero）都测过、没有问题。** 下一步：手势验收 G2（关节滑块）、G3/G4（两个演示），然后 U2D2 基准（菜单 B）、换 KM1M7C。预紧后做了几轮再标定，用户没说。
- **2026-11-04 下午用户告知：预紧后的再标定完成（用户回答“完成了”），手的动作（手势）也测试完了，没有问题；接下来换 M7C（KM1M7C）。** 一页纸 `docs/换M7C_一页纸.md`（官方命令版）：①U2D2 还插着时跑 `bus_timing.py` 记基准和 Return Delay；②`make_config.py . --side left --port COMx --baud 57600 --hw 2` 生成 `tools/orca/my_hand/config.yaml`，复制官方路径下的 `calibration.yaml` 过去；③关 12V 换线（3P 只接 GND/DATA）；④K1–K8。用户的透传固件 TXEN 怎么切（TC/TXE/延时）还没问到。
- **2026-11-04 16:00 用户告知：KM1M7C 连接成功，用它控制手也成功。** 改动是用户在自己电脑上用另一个账号的 Claude 做的，本仓库里没有那些改动；用户说明天告诉改了什么。补到 `docs/换M7C_一页纸.md` 末尾的“实际改动”一节，相关文件也要同步（`make_config.py`、`Start-ORCA.bat`、固件说明等）。U2D2 基准（bus_timing）有没有做、Return Delay 的值、固件 TXEN 怎么切，都还不知道。
- **2026-11-05 新任务：6 块 M7C 控制手。** 用户更正后的分法：**一根手指 3 个电机用一块 M7C**；拇指 4 个分 3 + 1，多出的 1 个和手腕合用一块，共 6 块。调研在 `docs/六块M7C方案调研.md`：推荐先做方案 A（6 个 COM，透传固件不改，ID 和标定不改，电脑端写 `MultiBusClient` 并行收发）。还没动手；等用户回答目的、M7C 怎么连电脑、拇指分哪个电机、11-04 实际改动。
- **2026-11-10 用户想成长为资深嵌入式工程师**，要了一份以本仓库的坑为教材的课程：`docs/course/orca_pitfall_course.html`（`Start-Course.bat`）。用户做课程任务时可能会来问；任务清单在每关末尾。
- **2026-11-11 多总线电脑端软件写好了（只在假电机上测过，没上机）。** 当前一步：**2 块 M7C 各控制一根手指**（食指 7/8/9、中指 6/17/2），最终 6 块。用户确认：舵机总线**已经是 1 Mbps**；两块板烧了同一份 1 Mbps 透传固件，插电脑是两个不同的 COM。用户选了**做法 A：直接改 orca_core**（不要 bat、不要启动脚本），对照 orca_core `48a38564`：新增 `orca_core/hardware/multibus_client.py`（`MultiBusClient`，N 个官方 `DynamixelClient` 合成一个）；`orca_core/hardware_hand.py` 加 3 处共 17 行（`_create_motor_client`、`_trial_probe`、`connect`，都用 `# --- multibus begin/end ---` 包着）；新增 `tests/test_multibus_client.py`（31 个测试）。用法：`config.yaml` 写 `port: multibus`，旁边放 `buses.yaml`（哪些 ID 归哪条总线，不写 COM 号，启动时按 ping 到的 ID 认 COM，对不上拒绝启动）。默认轮流，`parallel: true` 才开线程。文件和说明都在 `tools/orca/multibus/`（`改动说明.md` 先看；`multibus.patch` 可 `git apply`）。验证过：31 个新测试全过（含真 `OrcaHand` 类 + 6 条假总线标定和移动）；`tools/orca/bus_timing.py` 不改即可经多总线跑；补丁能打在干净的 `48a38564` 上。**没验证**：真实串口上的自动认 COM（M7C 的虚拟串口有没有 USB VID 不知道，没有的话在 `buses.yaml` 里写死 `port:`）、1 Mbps 实测一轮时间、和 11-04 那次本地改动是否冲突。**没做**：一条总线掉线时其余手指一起停的策略；`Start-ORCA.bat` 每次拉 orca_core 最新版，和这份补丁会冲突，用户现在用官方命令、不用这个 bat。用户是初学者，问过“补丁是什么”“文件在哪”，讲解要用大白话。下一步：用户在公司电脑上先 `git status` 看 orca_core 有没有本地改动，打补丁，跑 31 个测试，再按 `bus_timing.py` → `manual_control.py` 的顺序上机。
- **2026-11-15 复查多总线软件，准备 11-16/17 上机（两块 M7C 两根手指必须完成）。** 用户描述的接法：**一块电源板（PHB）**只给两根手指的舵机供 VDD、GND；两条 DATA 各自直接接两块 M7C 的 TTL 电路。复查做了什么：①写了**串口字节层的 Dynamixel 模拟器**（`tests/test_multibus_wire_level.py`，11 个测试），让官方真正的 `DynamixelClient` + DynamixelSDK 经 `MultiBusClient`、`OrcaHand` 跑通，没查出代码错误；②发现并处理的风险：用户公司电脑的 orca_core 很可能是 `e7a8540`（10-26 到 11-10 之间 main 没有别的提交），于是在 `f311073`、`e7a8540`、`12b4db9`、`48a3856` 四个版本上都验证了补丁能打上、47 个测试全过（两个测试原来依赖新版才有的东西，已改成兼容）；③`buses.yaml` 写错（Tab、非 UTF-8）和写死的 COM 写反，现在有明确提示；④新增只读接线检查 `check_buses.py`（不依赖补丁，ping 每个 USB 串口上的 ID 1–17，能认出“两条 DATA 经电源板连在一起”）、两指开合演示 `two_finger_demo.py`（没有标定就拒绝运行）；⑤用假电机测了两根手指时的标定（带/不带 `--fingers`，其余手指的标定值不变）、预紧、开合。**硬件上最要紧的一点**：PHB 的各个 TTL 口共用 DATA（推断，依据是 10 月“工作一”U2D2 和舵机插在 PHB 不同口上能通信），所以电源板到手指的线只能留 GND、VDD。上机步骤写在 `tools/orca/multibus/上机清单.md`（第一次上机建议把 COM 号写死在 `buses.yaml`）。**仍未验证**：真实 USB 串口上的一切；模拟器是瞬时应答，不含时序、回显。用户没要 bat（这个项目里他明确说过不想用 bat，用官方命令）。下一步：等用户上机结果；之后是 6 块板和“一块掉线全部停下”的保护。
- **2026-11-29 机器手应用场景选型**：用户在规划自研 MCU（电机控制，以后带端侧 AI）用于机器手，问先做哪个 use case。报告 `docs/usecase/机器手场景选型.html`。推荐：主推易碎/软物抓取 + 防滑，当前主流是数据采集/遥操作手，后期 3C 小件装配；排除汽车总装。待用户确认：30–40 N 是峰值还是持续值；机器手定位为参考设计 + SDK，不直接卖整手。
- **2026-11-16 上机当天。** 用户手动改好了 orca_core（复制 3 个文件 + `hardware_hand.py` 3 段），**47 个测试全过**。随后出了硬件事故：**一块 TTL 电路的 5V 线碰到了电源板的 12V**（当时 12V 和 USB 都通着；只有一块电路；之后 M7C 的 COM 口还在，但控制不了手；5V 的来源用户不确定）。判断：那块电路上的 74LVC2G241（VCC 绝对最大 6.5V）和 TXB0104（B 侧 1.65–5.5V）按损坏处理、直接换；舵机、M7C 串口脚、外部 5V 电源、另一块电路是否共用 5V 都要测。排查步骤写在 `tools/orca/multibus/故障排查_5V碰到12V.md`（用好电路或 U2D2 交叉验证舵机；M7C 做 TX-RX 回环；没有备用芯片时用 U2D2 顶替坏电路先把软件跑通）。真机上的多总线软件**仍未跑过**。用户新加的表达偏好：回答直接给结论，不用“不是……而是……”，不堆限定语。
- **2026-11-16 晚补充（修板计划）。** 用户补充的事实：TTL 电路**已经焊在万能板上**（不是面包板了）；TXB0104 模块和 241 转接板**都插在排母上**；M7C 和万能板之间是**可拔的杜邦线**；两样芯片**都有备用件**；目前**只有一块 TTL 板在用**；事故是舵机 3 针线**中间那根 VDD** 接到了板上（板上 2 号针连着 5V）；舵机用 U2D2 测过正常，MCU 确认正常；公司有示波器和逻辑分析仪，但用户**只想用万用表**。据此写了 `tools/orca/multibus/明天照着做.md`（一份文档从修板做到两指开合，全部按芯片脚名指位置，命令用 `%WHJ%`、`%CFG%`、`%COM1%` 变量可直接复制）：A 改安全（去掉 3 针线中间那根）→ B 空板量电源 → C 换上两片新芯片做静态检查 → D 用 `tx_test.py` 持续发全 0、万用表看 DATA 平均电压下降来验证发送通路 → E 接回舵机单总线验证 → F 两根手指多总线。新增 `tx_test.py`。用户不想自己再查资料，要的是能直接照做的步骤；讲占位符（`<whj_MCU>`）时他不明白，以后命令尽量给能直接复制的形式。
- **2026-11-29 新架构通信分析**：用户要从“PC → USB → 6 × KM1M7C 透明桥 → TTL → Dynamixel”换成“PC 上位机（只发手势、显示状态）→ USB → 上层主控（用户语音说 “M5 M1 / M55 M1”，**按 Nuvoton M55M1 假设，待确认**）→ SPI 或 I2C → 6 × KM1M7C → TTL → Dynamixel”，以后 KM1M7C 接传感器、根据传感器修正指令。分析在 `docs/新架构_M55M1/通信问题分析与路线.md`：最大漏洞是 orca_core 的标定/换算/手势要搬家（P0）；一次只换一段；①期 M55M1 用 UART 连 KM1M7C（透传固件不改），PC 的 `MultiBusClient` 只换传输层（帧带通道号）；长期板内 SPI、分散到手指用 CAN-FD，不建议 I2C 做主链路；传感器用“目标 + 包络”、KM1M7C 重新组包，不在包上打补丁，先改电流上限。等用户回答第 6 节 Q1–Q5（KM1M7C 放哪、M55M1 用什么板、主控型号、传感器类型、标定在哪做）。
- **2026-11-30 RoboNext 2026 参观表**：`docs/展会/RoboNext2026_参观表.md`。展位号 A＝6号馆A区、B＝6号馆B区、C＝4号馆、D＝5号馆。用户 12/3、12/4 去，每天 15:10 必须离场。表里的记录栏和对比表由用户现场填写。
- **2026-12-06 RoboNext 2026 展会备忘录**：`docs/展会/展会备忘录.md`（照片 `docs/展会/img/NN_公司/`，展商分类 `展商分类.html`）。每家分「现场记录」（用户原话）和「补充」（公开资料），用户追问的内容写成「补充：…（12/6 追问）」放在对应展位下。用户要求：全文白话、先给图，新术语加进开头的白话词典。推到这里的版本去掉了名片上的个人联系方式，照片已去掉元数据。
- **2026-12-07 RoboNext 2026 出展者分析（发表用）**：`docs/展会/RoboNext2026_出展者分析.html`，单文件 HTML，日语默认、中文切换（`data-lang`）。文字两种语言都要改。数字以 `展商分类_data.txt`（291 家，每家一类）和官方出展标签（301 条，多选）为准。MinebeaMitsumi 归传感器，Alps Alpine 归半导体・电子元件。KPI 里不写「0 家 MCU 厂商」。公开版不写公司内部信息。
- **2026-11-30 通信时序图**：`docs/时序图/机器手通信时序图.md`（mermaid sequenceDiagram，按 orca_core `48a3856` + `tools/orca/multibus/` + 用户透传固件的描述画）。指出 3 个问题：1 Mbps 下 TXEN 的 20 µs 窗口只有 2 字节时间；SDK 超时 34 ms 在 `parallel: false` 时会拖慢所有手指；演示步长 = sleep 20 ms + 6 块板写入时间。
- **2026-11-30 演示时序图**：`docs/时序图/演示_张开闭合抓取时序图.md`，按 orca_core 官方 `examples/main_demo.py`（open_hand → power_grasp → pinch → 中立，8 步 × 20 ms，3 轮）画；用户说的“手打开关闭抓的 code”按这个理解，若指 `two_finger_demo.py` 再补。指出：姿势之间不等到位、没标定会自动撞限位、掉线不停。
- **2026-12-01 标定与预紧时序图**：`docs/时序图/标定与预紧时序图.md`（+ 英文、drawio、PDF）。源码确认（`48a3856` 和 `e7a8540` 相同）：标定时手指按电机上限 910 mA 驱动（不是 300 mA），预紧保持阶段电流上限也放开到 910 mA。
- **2026-12-12 M55M1 6 路分发（周三 12-16 必须在真机上跑通）。** 用户已在公司跑通 M55 一路透传（那份代码在公司电脑，Claude 没见过）；周末在家只有电脑。用户的回答：M55 板 = NuMaker-M55M1（在公司）；PC 经板载调试器的虚拟串口（UART0）连 M55；Keil；引脚由 Claude 选。已做：帧格式 `[板号][原样 Dynamixel 包]`（板号 0–5，`F0` = M55 自己，两个方向相同）；固件 `firmware/m55_hub/M55_Hub6/`（`hub.c` 不含硬件，`main.c` 用 BSP StdDriver：UART0 = PC，UART1–6 = 板 0–5，引脚都在 Arduino 排针上，中断收数进环形缓冲，PC_BAUD/BUS_BAUD 默认 1 Mbps）；PC 端 `tools/m55hub/`（`m55hub.py` 把端口名 `m55:<板号>@<COM>` 变成给 DynamixelSDK 用的虚拟串口，`sim_hub.py` 假 M55 + 假 M7C + 假舵机，`hub_test.py` status/loopback/scan/stress）；`multibus_client.py` 加了 10 行钩子（`# --- m55hub begin/end ---`），`multibus.patch` 已重新生成（四个 orca_core 版本都能打）；`Start-M55Hub-Test.bat`。计划和周一联调清单：`docs/新架构_M55M1/6路分发_周三前.md`。验证过：`hub.c` 电脑测试 + 和 Python 模型 20 组随机数据逐字节一致；`main.c` 用 arm-none-eabi-gcc 对官方 BSP 编译链接通过；DynamixelSDK 和 orca_core 整只手（6 板 17 舵机）经模拟器通过。**没验证**：Keil 工程没在 Keil 里打开过；真板上的引脚、Nu-Link 虚拟串口能否 1 Mbps（不行就 `PC_BAUD` 115200 + `M55HUB_BAUD=115200`）、bat 没在 Windows 上跑过。下一步：等用户周一的 status/loopback/scan/stress 结果；之后才是把 PC 的控制逻辑搬进 M55。
- **2026-12-13 用户确认的分工和两个阶段。** M55 的固件由 Claude 改，M7C 不动；M55 ↔ M7C 是 UART；用户那一路透传是从 BSP 的 `SampleCode\StdDriver\UART_TxRxFunction` 改的；目前只打通 1 块 M7C。手腕那一路由别人开发，先关掉：`hub.h` 的 `HUB_BUS_MASK` 默认 `0x1F`（板 5 关，固件不碰 UART6 和 D4/D5），`buses_m55.yaml` 里 `wrist_cmc` 注释掉，模拟器默认也是 5 块板（`--all-boards` 全开），状态应答（固件版本 2）带开关掩码，`hub_test.py` 自动跳过关着的板。ID 10（拇指 CMC）在 Claude 假设的分法里和手腕同板，所以也暂时不动（等用户确认）。第一阶段 = PC 的 orca_core 控制手（现有代码）；第二阶段 = 张开/闭合/捏的动作放到下位机，PC 界面点一下按钮做一次动作。用户原话是“放在 m7c 端”，和“M7C 不动”矛盾，已问用户是不是指 M55，**等回答，第二阶段还没写代码**。
- **2026-12-13 晚 用户的回答和新要求。** 用户不想用 bat，要直接敲命令；要“改了哪里”的文件说明（原文 + 备注）：`docs/新架构_M55M1/改了哪里_文件说明.md`，由 `tools/gen_m55_changes_doc.py .` 从源文件截取生成，**改了 `main.c`、`hub.c`、`m55hub.py` 后要重新运行它**。第二阶段确认：动作放在 **M55** 上（“m7c 端”是口误）；拇指先只动 3 个电机（ID 10 不动）；触发方式选的是 **M55 板上的实体按键**（NuMaker-M55M1 有 BTN0 = PI11、BTN1 = PH1，低电平有效）。
- **2026-12-13 夜 按阶段分文件夹，第二阶段已写。** 用户要求分成三个文件夹，全部搬到 `m55_hub/`：`0_virtual/`（`sim_hub.py`、`dxl_sim.py`、`tests/`）、`1_phase1_pc_control/`（`firmware/M55_Hub6/` 固件版本 2，`pc/` 里 `m55hub.py`、`hub_test.py`、`buses_m55.yaml`）、`2_phase2_buttons/`（`firmware/M55_Hub6_P2/` 固件版本 3 = 第一阶段 + `motion.c/h` + 按键，`pc/m55_poses.py`）。旧路径 `firmware/m55_hub/`、`tools/m55hub/` 不再存在。规则：每个文件夹的 `README.md` 是上手步骤，命令直接敲，不依赖 bat；两个阶段的固件是两份独立的文件夹，改 `hub.c` 的分发逻辑时两份都要改；`sim_hub.py` 的 `HubCore`/`Motion` 要和两份固件逐字节一致（`--phase 1|2`），改固件后跑 `python -m pytest m55_hub/0_virtual/tests/test_m55hub.py -q -p no:cacheprovider`；改了固件或 `m55_poses.py` 后运行 `python tools/gen_m55_changes_doc.py .`，它生成 `1_phase1_pc_control/改了哪里_文件说明.md` 和 `2_phase2_buttons/比第一阶段多改了哪里.md`；改了 `pc/m55hub.py` 后重新生成 `tools/orca/multibus/multibus.patch`；`m55_poses.py download --demo` 只允许发给 `socket://` 端口。虚拟文件夹有一键入口 `0_virtual/Start-Virtual.bat`（用户要求）：bat 只做更新和装 pyserial，菜单逻辑全在 `virtual_menu.py`，改菜单改 Python，不改 bat。第二阶段：BTN0 握拳/张开，BTN1 捏/张开；PC 用 orca_core 的标定算出姿势表下载到 M55（存在 RAM），命令 `0xA0`–`0xA5` 发给板号 `F0`。用户说明：硬件链路 PC → M55 → M7C → 3 个电机（一路）12-11 已在真机确认；用户周一会告诉那一路用的 UART 和引脚，届时更新 `main.c` 的引脚表和两个 README。日程：周一第一阶段，周二第二阶段，周三缓冲。用户确认的速度：PC ↔ M55（调试器虚拟串口）115200，舵机一侧 1 Mbps；`PC_BAUD`（两份 `main.c`）和 `m55hub.py` 的 `DEFAULT_BAUD` 必须相同，现在都是 115200。README 里每一步开头写一行“硬件”，不要另加硬件总表（用户要求）。烧录方式（用户要求）：不新建工程，用用户已有的 TxRx 工程；`main.c` 保持干净（只放硬件部分），推荐做法是把 `M55_Hub6*/` 里分开的 `.c`/`.h` 复制进 TxRx 工程并在 Keil 的 User 组里加 `hub.c`（第二阶段再加 `motion.c`）；每个阶段的 `firmware/replace_TxRx_main/main.c` 是备用的单文件版，由 `python tools/gen_m55_single_main.py .` 从分开的文件拼出来，**改了 `M55_Hub6*/` 里任何 `.c`/`.h` 后都要重新运行**，不要直接改单文件版；两个阶段的静态函数不能重名。COM 口自动识别（用户要求）：端口写 `auto`（`buses_m55.yaml` 里是 `m55:N@auto`，`hub_test.py`、`m55_poses.py` 的 `--port` 默认 `auto`），`m55hub.find_hub()` 向每个 USB 串口发一次状态询问，回答的就是 M55；环境变量 `M55HUB_PORT` 优先。`pc/setup_orca.py <config.yaml>` 一条命令完成 F 步的三处替换并留底，`--undo` 换回 6 COM 口的 `buses.yaml`。解释过的步骤和规则同步写进对应文件夹的 README（用户要求）。**两个阶段的固件都没上过真机，Keil 工程没在 Keil 里打开过。**
- **2026-12-14 第二阶段固件：动作前检查（用户要求和 orca_core 一样、上电不能乱动）。** 规则：`SET_MOTORS`（`0xA0`）每个电机 13 字节 `[板号, ID, 电流 2 字节, 控制模式, 低端 int32, 高端 int32]`；电流为 0 或低端 ≥ 高端拒收；`SET_POSE` 的目标超出 `[低端-512, 高端+512]` 拒收。一次动作的顺序：等 PC 安静 → 读控制模式（地址 11）并和表核对 → 读位置（132）→ 整圈修正 → 写电流上限 → 写“目标 = 当前位置” → 开力矩 → 每 20 ms 走一步。整圈修正的规则与 orca_core 的 `_compute_wrap_offsets_dict` 相同：位置低于低端 512 以上 = 目标减 4096，高于高端 512 以上 = 目标加 4096；修正后仍在范围外则不动。错误码 6 = 位置在标定范围外，7 = 控制模式不符。姿势表里的位置是标定坐标：`m55_poses.py` 把 orca_core 当次连接的整圈偏移减掉，并把标定的两端（`limits`）和读回的控制模式（`modes`）一起下载；读不回电流或模式时不下载。按键滤波在 `motion.c` 的 `motion_button_sample()`：先看到松开才算按下，上电 1 秒内不算；`main.c` 只把引脚电平传进去。除按键和 PC 命令外，M55 不向 M7C 发任何包。`dxl_sim.py` 的假舵机开力矩时直接跳到表里的目标位置（按最坏情况）。改这些规则时 `motion.c` 和 `sim_hub.py` 的 `Motion` 一起改；`0_virtual/tests/test_orca_through_hub.py` 里“断电后 M55 和 orca_core 走到同一位置”的测试必须通过（在 orca_core 环境里跑）。
- **2026-12-14 第三阶段：姿势表存进 M55 的 Flash（用户要求：只有标定用电脑，平时不连电脑）。** 文件夹 `m55_hub/3_phase3_no_pc/`：`firmware/M55_Hub6_P3/`（固件版本 4 = 第二阶段的 6 个文件 + `store.c`、`store.h`；工程里另加 BSP 的 `Library\StdDriver\src\fmc.c`）、`README.md`、`比第二阶段多改了哪里.md`（由 `tools/gen_m55_changes_doc.py` 生成）。没有单文件版，没有独立 Keil 工程。规则：第三阶段的 `motion.c`、`motion.h`、`hub.c`、`hub.h`、`hub_port.h`、`main.c` 相对第二阶段只加行不改行（测试 `test_phase3_firmware_is_phase2_plus_the_flash_store` 检查；允许不同的行列在测试里），所以改第二阶段的这些文件时把同样的改动抄进第三阶段。命令 `0xA6` 保存、`0xA7` 忘掉，错误码 8 = Flash 写不进去；状态应答末尾多 1 字节（bit0 Flash 里有好表，bit1 本次上电从 Flash 读出了表）。Flash 位置：APROM 第一区最后一页 `0x001FE000`；格式 `M55T`、版本 1、0、长度 2 字节、表、CRC-32，表 = `motion_export()` 的输出（下载命令原样连排）。上电读回必须过：标记、长度、CRC、`motion_import()`（逐条走 `set_motors`/`set_pose` 的检查）；任何一项不过 = 没有表。读回不向 M7C 发包。保存 = 擦页、写、读回逐字节比对，比对失败再擦一次。`m55_poses.py`（第二、第三阶段共用，在 `2_phase2_buttons/pc/`）：固件版本 ≥ 4 时 `download` 之后自动保存，`--no-save` 不保存，另有 `save`、`forget`。模拟器：`sim_hub.py --phase 3`，Flash 页是文件（`--flash-file` 或环境变量 `M55SIM_FLASH`，默认 `0_virtual/sim_flash.bin`，不进仓库），`SimHub.power_cycle()` = 断电再上电；菜单 `D` / `P` / `F`。`hub_host_test.c` 的脚本命令 `Z` `F` `X` `D` 只在版本 ≥ 4 时有。用户先做第一、第二阶段，第三阶段在第二阶段真机通过之后做。**Flash 读写没有在真板上运行过。**
- **2026-12-14 M55 引脚表（用户报的实际接线）。** 板 0 = UART1（TX D1 = PB3，RX A0 = PB6）；板 1 = **UART7**（TX J7.7 = PE3，RX J7.8 = PE2）；板 2 = UART3（TX D3 = PC10，RX D2 = PC9）；板 3 = UART4（TX D9 = PI12，RX D8 = PI13）；板 4 = UART5（TX J7.3 = PE7，RX J7.4 = PE6；当天上午由 D7 / D6 改来）；板 5 = UART6（TX D5 = PC12，RX D4 = PC11，关着）。“板号 n = UART(n+1)”作废，以这张表为准。改引脚要改的地方：三份 `main.c`（表头注释、`s_bus_uart[]`、中断函数名、UART 时钟、GPIO 时钟、`SET_UARTn_*`、RX 上拉、`uart_start`）、`pc/hub_test.py` 的 `BOARD_WIRING`、第一阶段 README 的 C 步表、`buses_m55.yaml` 的注释；改完运行两个生成脚本。
- **2026-12-14 姿势表可以编进固件（用户要求：放进 Keil 工程一起下载，不走串口下载）。** 规则：`m55_poses.py make-header` 把 `m55_poses_saved.json` 生成 `pose_table.h`（字节 = 下载命令 `[指令][长度 2 字节][参数]` 依次排列，和 `motion_export()` 的输出相同）；第二、三阶段固件文件夹里各有一份空的 `pose_table.h`（`POSE_TABLE_LEN 0`），两份必须相同；`hub_init()` 在 `motion_init()` 之后、`store_load()` 之前调用 `motion_import()`；第二阶段的 `motion.c/h` 因此也有 `motion_import()`，文字与第三阶段相同；第三阶段 Flash 里的表优先；单文件版用 `__has_include("pose_table.h")` 自动取旁边的头文件；模拟器 `HubCore(..., builtin=字节)`。
- **2026-12-14 第二/第三阶段固件：移动前的两轮读取（真手上 `play` 报舵机没回答、`scan` 正常之后改的）。** 规则：M55 一次只问一块板（板号从小到大），收齐这块板的回答后隔 `MOTION_GAP_MS`（5 ms）才发下一包；一块板 `MOTION_READ_MS`（50 ms）内没答齐就再问，最多 `MOTION_READ_TRIES`（3）次，还不行就整只手不动；报错码 `0x10 + 板号` = 控制模式读取没回答，`0x20 + 板号` = 位置读取没回答，报错码 3 只有旧固件会报；写入（电流、目标、力矩）仍然 5 块板一起发，两次写入间隔 20 ms；改这部分时 `motion.c/h` 两份、`sim_hub.py` 的 `Motion`、`m55hub.py` 的 `MOTION_ERRORS` 一起改，再重新生成单文件版、改动说明和 `multibus.patch`。第二阶段固件 12-14 在真手上通过。
- **2026-12-14 `m55_poses.py check`（用户要求一个固定流程，真手上经常 `nothing was moved`）。** 规则：`check` 只读不写，用保存的 `m55_poses_saved.json` 对每个舵机读控制模式、位置、硬件错误，按固件同一条规则判断会不会动；`judge_position()` 必须和 `motion.c` 的 `work_out_shifts()` 一致，改一边就改另一边；`--demo` 只给 `socket://` 端口；固定流程写在 `2_phase2_buttons/README.md` 的“每次照着做的流程”，流程有变就改那里。
- **2026-12-14 `--mirror`（用户在真手上看到 `open` 握拳、`grasp` 张开）。** 规则：`m55_poses.py` 的 `make-header`、`check`、`download` 加 `--mirror` = 姿势位置在该电机标定范围内对调（`low + high - 位置`）；不带值 = 只对调弯曲关节（关节名不以 `_abd` 结尾的电机），`--mirror all` = 全部，`--mirror 8,9,17` = 指定电机号；关节名取表里的 `joints`，旧表没有时按 `V2_LEFT_JOINTS`（orca_core v2 左手的电机号）；真手 12-14 的结果：全部对调后方向对但四指并紧，所以默认只对调弯曲关节；保存的 `m55_poses_saved.json` 永远是 orca_core 算出来的原表，不存镜像后的；固件不知道镜像，只收到表。先用 `check`（手摆成张开）确认最像 `grasp` 再用。原因（配置方向和手相反）是推断，用户未确认 orca_core 的 `main_demo.py` 方向。
- **2026-12-15 `--trim`（用户要把食指往中指那边挪一点）。** 规则：`m55_poses.py` 的 `make-header`、`check`、`download` 加 `--trim 电机号:百分比[,…]` = 该电机每个姿势挪标定范围的这个百分比（`+` 往高端），到尽头就停，超过 50 拒绝；先 `--mirror` 后 `--trim`；保存的 `m55_poses_saved.json` 不变，调整只在命令行上，所以 `download` 和 `make-header` 要带同样的开关；头文件注释里写明 MIRRORED / TRIMMED。
- **2026-12-17 M55 hub 说明文档（给领导，中文）。** `m55_hub/说明文档/`：`M55M1六路分发_说明.md`（功能、M55 ↔ M7C 接线和帧格式、`F0` 命令表、状态回答字节表、错误码、超时重试、7 张 mermaid 时序图、PC 命令、软件位置和烧录）、`M55M1六路分发_时序图.drawio`（由 `tools/mermaid_seq_to_drawio.py` 从 3.x 节的时序图生成，页名 = `## 3.x` 标题）、`pdf/M55M1六路分发_说明.pdf`、`img/*.png`（mermaid-cli 渲染，PDF 用这些图）。规则：固件的命令、错误码、超时值、引脚改了以后同步改这份说明并重新生成 PNG、drawio、PDF；公开仓库里不写公司名和内部来源；第三阶段没做要如实写。英文版在 `m55_hub/说明文档/en/`（`M55M1_6way_Hub_Guide.md`、`M55M1_6way_Hub_Sequence.drawio`、`pdf/`、`img/`），内容和中文版一一对应，改一份就同步改另一份；mermaid 的 Note 里不能写分号。第 8 节是和 11-30 旧架构（PC 直连 6 块 M7C，`docs/时序图/机器手通信时序图.md` 图 4）的对比，旧图原样搬过来，不改。0.1 节两张系统状态机（接 PC 时 / 不接 PC 时，横向泳道图）不是 mermaid：改 `m55_hub/说明文档/tools/gen_overview_states.py` 里的文字和坐标，运行它生成中英文 SVG 和 PNG（需要 Chrome），并把两张图作为可编辑页「0.1 …」放到中英文时序图 drawio 的最前面（用 mermaid_seq_to_drawio.py 重新生成 drawio 后要再运行一次）；文档里只讲 open / grasp / pinch 3 个姿势。
- **2026-12-15 第二阶段在真手上验收通过**（表编进固件，全部断电再上电、电脑上不运行任何程序，BTN0/BTN1 能动）。这只手的表要用 `--mirror --trim 7:-10` 生成（`trim` 的数字以用户最后用的为准）。第三阶段没做，以后做；状态和起步写在 `m55_hub/README.md` 开头和 `m55_hub/3_phase3_no_pc/README.md` 开头，第三阶段固件和 Flash 读写没有在真板上运行过，做的时候 `download` 带同一串 `--mirror`/`--trim`。重新拉线或重新标定以后的做法：`m55_hub/2_phase2_buttons/README.md` 的 B3；规则：运行过 tension 就标定整只手，没运行 tension、只动了一根手指的线才只标定那根手指；标定后到新表烧进固件之前不按板上的按键。
- 以后：根据传感器数据更新指令包（设计在 `firmware/应用通信流程.md` 第 6 节，用 `bridge_submit()`）。

## 仓库里有什么

| 路径 | 内容 |
|---|---|
| `docs/breadboard/README.md` | 电路图、面包板布局、逐根接线清单、模块内部图、物料、上电前检查（由 scratchpad 的 gen_readme.py 从页面数据生成） |
| `docs/breadboard/xl330_breadboard.html` | 交互版接线页面（同一份数据，`window.__XL330.STAGES`） |
| `docs/breadboard/快速检查.md/.html` | **推荐先用**：4 步 18 项，手动切 DIR，不用改程序 |
| `docs/breadboard/分级检查.md/.html` | 80 项：MCU → +TXB → +241 → +舵机，每项有目的，静态电平用跳线 |
| `docs/breadboard/通信全面检查.md/.html` | 86 项全面版 |
| `docs/course/orca_pitfall_course.html` | **嵌入式避坑课**（单文件 HTML，10 关约 40 小时，对照提交 `62519f2`）：每关一个本仓库的真实问题 + 新人/资深对照 + 小实验 + 任务；根目录 `Start-Course.bat` 先 git pull main 再打开。课程里指出的 4 个隐患是读代码推出来的，**还没改代码、没在实物上复现**：①`dxl.c` 的 `& 0x7F` 屏蔽了 Alert 位；②`bridge.c` 环形缓冲溢出没有计数器；③`bridge_submit()` 不能在中断里调用（和 `bridge_poll()` 抢 `s_q_count`）；④实物上跑的透传固件不在仓库里。在线版 https://claude.ai/artifact/3jmsdiLZqCqMuCicgxhEMP |
| `docs/exploded/xl330_exploded.html` | three.js 3D 爆炸图（单文件，CDN 加载 three@0.169.0）：整套接线 + 舵机内部（示意）+ TX/RX 信号流动画；根目录 `Start-Exploded-View.bat` 先 git pull main 再打开。接线数据 `WIRES` 抄自 `xl330_breadboard.html`，改接线时两边一起改 |
| `tools/check_wiring.py` | 接线网络核对（`--selftest` 自测） |
| `tools/*_check_data.py` | 三份检查表的数据源（生成 md 和页面 JSON） |
| `firmware/dxl/` | Protocol 2.0 驱动 `dxl.c/.h`、硬件接口 `dxl_port.h`、示例 `dxl_example.c`、测试程序 `dxl_bench.c`（'A' DIR=0、'B' DIR=1、'L' 回环、'S' 舵机） |
| `firmware/应用通信流程.md` | 用户要照着写的转发固件设计：按包转发 PC 的数据、请求队列、总线事务，以后加传感器作为第二个指令来源 |
| `firmware/流程图.md` | 固件流程图（mermaid）：main()、dxl_txrx()、PC 转发 + 自动切 DIR |
| `firmware/bridge/` | 转发固件：`bridge.c/.h`、`bridge_port.h`（PC 写和毫秒时钟两个函数）、`bridge_main_template.c`（填 TODO 的模板）；测试 `firmware/test/bridge_test.c` |
| `firmware/dxl/dxl_example2.c` | 两个舵机的示例（Sync Write / Sync Read） |
| `docs/两个XC330.md` | **现在用这份**：两个 XC330（12V + PHB）的改 ID 两种方法、接法、T1–T11 测试包、风险 |
| `docs/一根手指.md` | **当前任务**：3 个 XC330（ID 0/1/2）一根手指，时间型曲线、认方向、手势 HEX 包（张开/半握/握紧/钩/卷）、以后装实物的位置限制和电流控制 |
| `Start-ORCA.bat`、`tools/orca/make_config.py` | 用 KM1M7C 跑 orca_core 的一键启动和配置生成 |
| `tools/orca/multibus/` | **当前任务**：多块 M7C 的电脑端软件。**`明天照着做.md` 先看**（11-17 用：修 TTL 板 → 单总线验证 → 两指多总线，一份到底）；`上机清单.md`（11-15 版，接线检查和逐步命令）；`故障排查_5V碰到12V.md`（事故分析记录）；`tx_test.py`（万用表验证发送通路）；`改动说明.md`（改了哪里、手动改法、`buses.yaml` 写法、报错对照、证据）；`multibus.patch`（orca_core `f311073`–`48a3856` 都能打）；`multibus_client.py`、两个测试文件（假电机 36 个 + 真驱动模拟串口 11 个）；`check_buses.py`（只读接线检查）；`two_finger_demo.py`（两指开合）；`buses.yaml`（两根手指版） |
| `docs/多总线PC软件设计.md` | 多总线的最初设计稿（三个方向的取舍、四类调用、掉线策略）；开头的更新框写了哪些已被 `改动说明.md` 取代 |
| `m55_hub/`（`0_virtual/`、`1_phase1_pc_control/`、`2_phase2_buttons/`）、`Start-M55Hub-Test.bat` | **当前任务**：M55M1 6 路分发，按阶段分文件夹；先看 `m55_hub/README.md`；给别人看的总说明在 `m55_hub/说明文档/` |
| `docs/新架构_M55M1/通信问题分析与路线.md` | **新方向**：M55M1 主控 + 6 × KM1M7C 的 14 个关键问题、链路取舍、命令块/状态块草案、四期路线 |
| `docs/六块M7C方案调研.md` | **当前任务**：6 块 M7C / 6 条总线的分组、时间账、三个方向、硬件和软件改动、实施顺序 |
| `docs/换M7C_一页纸.md` | U2D2 换 M7C（已完成）：U2D2 → M7C 的四步（基准、config、换线、K1–K8），官方命令版 |
| `docs/下一步_预紧到换KM1M7C.md` | **当前**：预紧原理和操作、收敛判断、手势验收、U2D2 基准、换 KM1M7C 的坑和小步验收 |
| `tools/orca/compare_travel.py`、`tools/orca/bus_timing.py` | 标定轮次行程对比（菜单 6/T）；总线测速和 Return Delay（菜单 B） |
| `docs/orca_core代码导读_左手v2.0.md` | orca_core 每个文件的作用、左手 v2.0 用法和注意点（版本号、自动标定、波特率、Windows） |
| `docs/ORCA软件调研.md` | ORCA Hand 软件里能借用的部分（标定、预紧、参数、手势），三个使用方向 |
| `docs/阶段1_单关节试验台.md` | **当前**：ID 3 单关节、一个舵机两根线的 9 步操作和数据表 |
| `tools/gen_stage1_doc.py` | 生成上面这份 |
| `docs/路线图_腱绳手指.md` | **先看这一页**：腱绳手指 B 方案的概念、流程、文件对照 |
| `docs/ID3_左右转.md` | ID 3 用位置模式左转右转的 HEX 包（先看动作，再做腱绳确认） |
| `docs/腱绳收紧确认.md` | ID 3 指尖 XC330 腱绳：模式 5 限力、找 P0、逐步收紧记表、反复测试、Goal Position 表 |
| `tools/gen_tendon_doc.py` | 生成上面这份 |
| `tools/gen_finger_doc.py` | 生成 `docs/一根手指.md`（所有包由 dxl_packet.py 算） |
| `docs/加XC430.md` | 加 XC430-T240BB-T（ID 3）：和 XC330 的差异、三种做法、电源和插线方式、U1–U9 测试包 |
| `firmware/dxl/dxl_example3.c` | 三个舵机（ID 1/2/3）的固件示例，打印型号名 |
| `docs/两个舵机.md` | 接第二个舵机的调研、电源、改 ID 步骤、测试 T1–T8 |
| `docs/XC330_一步一步.md` | 工作一/工作二逐步操作：每步做什么、应该看到什么、不对怎么办；开头是 5V 和 12V 共存的安全说明 |
| `docs/XC330_12V接入方案.md` | 换 12V XC330 + U2D2 PHB 的两步方案、上电前检查、风险清单；在线文档版 https://claude.ai/artifact/AKvfTH3vZYcGBR34J9DmCg |
| `tools/dxl_packet.py` | 生成任意包的 HEX（`ping 2`、`setid 1 2`、`sync-goal 1:1024 2:3072` …）和解读应答（`parse "…"`）；`selftest` 对照 e-Manual 例子 |
| `firmware/test/host_test.c` | 电脑上跑的驱动测试：`cc -std=c99 -I../dxl ../dxl/dxl.c host_test.c && ./a.out` |

已发布的页面（用户私有链接）：接线页面 https://claude.ai/artifact/4Qn1ReW1PshwLSQkgHGXHQ ，快速检查 https://claude.ai/artifact/8BTS5Sn3S5jwhEpWnFRiHe ，分级检查 https://claude.ai/artifact/3tjyx3psWRoAS3vPzx615M ，全面检查 https://claude.ai/artifact/1fYqJRUWT76FcXKFh7SsPT ，固件流程图 https://claude.ai/artifact/JjVaevA95feM5GqgyKTArE ，应用通信流程 https://claude.ai/artifact/REfWcoEBPBHtqpvm7pciKv 。

## 常用数据包（ID 1，57600 8N1，Protocol 2.0）

| 用途 | 字节 |
|---|---|
| ping | `FF FF FD 00 01 03 00 01 19 4E` |
| 广播 ping | `FF FF FD 00 FE 03 00 01 31 42` |
| LED 亮 / 灭 | `FF FF FD 00 01 06 00 03 41 00 01 CC E6` / `… 41 00 00 C9 66` |
| 广播 LED 亮 / 灭 | `FF FF FD 00 FE 06 00 03 41 00 01 3C 16` / `… 41 00 00 39 96` |
| ID 1 改为 2 / 3 | `FF FF FD 00 01 06 00 03 07 00 02 BD 63` / `… 07 00 03 B8 E3` |
| ping 2 | `FF FF FD 00 02 03 00 01 19 72` |
| Sync Write：ID 1 → 1024，ID 2 → 3072 | `FF FF FD 00 FE 11 00 83 74 00 04 00 01 00 04 00 00 02 00 0C 00 00 13 0C` |
| Torque 开 / 关 | `FF FF FD 00 01 06 00 03 40 00 01 DB 66` / `… 40 00 00 DE E6` |
| Goal Position 2048 / 3072 / 1024（90° = 1024） | `FF FF FD 00 01 09 00 03 74 00 00 08 00 00 42 89` / `… 0C 00 00 11 09` / `… 04 00 00 B2 89` |
| 写入的正常应答（ID 1） | `FF FF FD 00 01 04 00 55 00 A1 0C` |
| Sync Read 两个当前位置 | `FF FF FD 00 FE 09 00 82 84 00 04 00 01 02 CE FA` |

正常 ping 应答：`FF FF FD 00 01 07 00 55 00 B0 04 xx CRC CRC`（14 字节，B0 04 = 型号 1200 / XL330-M288）。新的包用 `python tools/dxl_packet.py …` 生成（和固件 `dxl_crc16` 结果一致），不要手算。

## 已做但还没在实物上验证 / 还没做的

- 两个舵机的软件和计划已经做好（`docs/两个舵机.md`、驱动的 Sync Write/Read），**还没在实物上测**。
- 转发固件 `firmware/bridge/` 只在电脑上测过，**还没在 KM1M7C 上跑**；模板里的 TODO 要用 SDK 填。
- 根据传感器数据控制：只有设计（`firmware/应用通信流程.md` 第 6 节），还没写代码。
- 3D 爆炸图 `docs/exploded/` 的接线已改成 GND 全接 V1 −，只做了语法检查，没在浏览器里看过画面（这边加载不了 three.js CDN）。
- 用户可以选做：用上面的方法确认是不是 V3 轨断开。

## 提交方式

```sh
git checkout -b <branch>  # 改完
git -c user.name="GuangxianZhu" -c user.email="kenzayy267@gmail.com" commit -m "..."
git checkout main && git merge --no-ff <branch> && git push origin main <branch>
```
