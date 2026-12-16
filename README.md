# whj_MCU

**[打开 ORCA v2 整机在线演示](https://guangxianzhu.github.io/whj_MCU/#pc)** · 在同一张 3D 工作台上操作电脑、3.5 寸 OLED 和机械手。点 OLED 上的「握拳」，看指令经 M55M1 和五块 M7C 驱动 15 个虚拟舵机。可回放收发帧，点击字节查看含义和位序。

**[手部结构](https://guangxianzhu.github.io/whj_MCU/#detail-view)** · 用「透视 / 剖切 / 爆炸图」查看线轮和牵引线，点「单轴试转」跟踪一个虚拟电机。Windows 本地版双击 [Start-Hand-Demo.bat](Start-Hand-Demo.bat)。[使用说明和模型来源](m55_hub/0_virtual/README.md)

KM1M7C 通过 TXB0104 和 74LVC2G241 控制 XL330 舵机的通信实验。

```
PC ──USB── KM1M7C (3.3V IO) ⇄ TXB0104 (3.3V↔5V) ⇄ 74LVC2G241 (5V, TX/RX 合成 DATA) ⇄ XL330
```

## 从这里开始

换新对话继续做时，先让 Claude 读 [`HANDOFF.md`](HANDOFF.md)。

**现在的任务（腱绳手指）先看 [`docs/路线图_腱绳手指.md`](docs/路线图_腱绳手指.md)**：要懂的概念、流程、每一步对应哪个文件、哪些文件已经可以不看。


1. **硬件**：[`docs/breadboard/README.md`](docs/breadboard/README.md)。电路图、按实际面包板画的布局、逐根接线清单、上电前检查、物料、排查表。交互版是 [`docs/breadboard/xl330_breadboard.html`](docs/breadboard/xl330_breadboard.html)，下载后用浏览器打开，可以逐根打勾、点一行高亮对应的线。
2. **软件**：[`firmware/README.md`](firmware/README.md)。DYNAMIXEL Protocol 2.0 驱动，移植到 KM1M7C 只需实现 5 个函数（DIR 引脚和 UART），附第一次通信测试流程和电脑上可跑的单元测试。
3. **排查**：先做 [`docs/breadboard/快速检查.md`](docs/breadboard/快速检查.md)（4 步 18 项，不用改程序，交互版 [`快速检查.html`](docs/breadboard/快速检查.html)），拔掉 S7 做一次回环测完整条通路，不通过时才逐段定位。要更细地查再看下面两份。
   通信有问题时看 [`docs/breadboard/通信全面检查.md`](docs/breadboard/通信全面检查.md)，从断电目视、通断、静态电压、发送和接收通路到固件逐项测，每项写了应该值和不对时的原因。交互版 [`通信全面检查.html`](docs/breadboard/通信全面检查.html) 可以填入读数自动判断。
   分级版 [`docs/breadboard/分级检查.md`](docs/breadboard/分级检查.md)（交互版 [`分级检查.html`](docs/breadboard/分级检查.html)）：先只测 MCU，再依次加上 TXB0104、241、舵机，每一级用短线做回环自测，每项写了目的。
4. **核对**：改过接线后运行 `python tools/check_wiring.py`，它会把接线清单还原成网络，再和电路图逐个网络比对（漏接、短路、插错孔、正负接反都能查出）。说明见 [`docs/breadboard/README.md`](docs/breadboard/README.md#自动核对)。

5. **两个舵机**：[`docs/两个舵机.md`](docs/两个舵机.md)。接第二个 XL330 前的调研（电流、ID、Sync Write/Read）、电源怎么改、给第二个舵机改 ID 的步骤、两个一起接上后的测试（每一步要发的 HEX 包和应该看到的结果）。包用 `python tools/dxl_packet.py` 生成，例如 `python tools/dxl_packet.py sync-goal 1:1024 2:3072`；收到的应答用 `python tools/dxl_packet.py parse "…"` 解读。

6. **爆炸图**：[`docs/exploded/xl330_exploded.html`](docs/exploded/xl330_exploded.html)。three.js 做的 3D 爆炸图：整套接线可以拆开、装回，面包板底下的金属簧片、两块转接板里的芯片、舵机内部（电机、齿轮组、控制板、磁编码器）都能单独点开看说明；“信号”可以播放 ping 包从 MCU 走到舵机、应答再走回来，同时显示 241 两个门的开关。Windows 上双击根目录的 `Start-Exploded-View.bat`：先检查 main 有没有更新（git pull），再用浏览器打开页面。页面从 CDN 加载 three.js，需要联网。

7. **避坑课**：[`docs/course/orca_pitfall_course.html`](docs/course/orca_pitfall_course.html)。用这个仓库的真实问题做教材的嵌入式课程，10 关、约 40 小时，由浅入深：量电压 → 地线 → TXEN 时序 → 时间账 → 中断竞争 → 故障可见 → 机械安全 → 六块 M7C → 工程纪律。每关有新人和资深做法的对照、原理、可以拖动的小实验、选择题和要在实物上完成的任务。Windows 上双击根目录的 `Start-Course.bat`：先检查 main 有没有更新（git pull），再用浏览器打开。单文件，不联网也能用；学习进度存在浏览器里。

8. **英文汇报稿**：[`docs/汇报_英文讲稿.md`](docs/汇报_英文讲稿.md)。给美国领导口头汇报 ORCA 手进度用的 3 分钟讲稿、8 个可能被追问的问题和回答，以及按“实体 + 传感器”两部分介绍时的句子。

9. **机器手场景选型**：[`docs/usecase/机器手场景选型.html`](docs/usecase/机器手场景选型.html)。自研 MCU（电机控制 + 端侧 AI）用在灵巧手上时，先做哪个应用场景：8 个场景横向打分，3 个推荐方向（易碎物抓取防滑、数据采集手、3C 小件装配）纵向拆解，30–40 N 指尖力约束的量级分析，方案里的漏洞和下一步。下载后用浏览器打开。日语 Markdown 版（给日本同事看，GitHub 上直接显示）：[`docs/usecase/ロボットハンド_ユースケース選定.md`](docs/usecase/ロボットハンド_ユースケース選定.md)。

10. **新架构通信分析**：[`docs/新架构_M55M1/通信问题分析与路线.md`](docs/新架构_M55M1/通信问题分析与路线.md)。从“PC → 6 × KM1M7C 透明桥 → 舵机”换成“PC 上位机 → M55M1 主控 → 6 × KM1M7C → 舵机”时的 14 个关键问题（三段新链路、SPI/I2C/CAN-FD 取舍、传感器修正指令的接口）和分四期的执行路线。明天汇报用的一页：[`汇报_待确认问题.md`](docs/新架构_M55M1/汇报_待确认问题.md)。

11. **RoboNext 2026 参观表**：[`docs/展会/RoboNext2026_参观表.md`](docs/展会/RoboNext2026_参观表.md)。12/3、12/4 两天的分钟级行程（15:10 离场），每项有星级、展位号、出展公司、关注重点、要问的问题和记录栏；后面是灵巧手和力觉/触觉传感器的对比表，回来后填。

12. **通信时序图**：[`docs/时序图/机器手通信时序图.md`](docs/时序图/机器手通信时序图.md)。PC → 6 × M7C → 转接电路 → 舵机的 UML 时序图（シーケンス図），实线 = 请求、虚线 = 应答：一次总线事务的字节和 TXEN 时序、启动、初始化、6 块板的控制周期、超时、断开，每一步标了函数、指令包和时间。15 分钟讲解稿（给领导讲用）：[`docs/时序图/15分钟讲解稿.md`](docs/时序图/15分钟讲解稿.md)。可编辑的 draw.io 版在同一文件夹（`.drawio`，每张图一页；改了 Markdown 后用 `python tools/mermaid_seq_to_drawio.py docs/时序图/*.md` 重新生成）。标定和预紧（`calibrate.py`、`tension.py`）的时序图：[`docs/时序图/标定与预紧时序图.md`](docs/时序图/标定与预紧时序图.md)。PDF 版在 `docs/时序图/pdf/`。英文版（Markdown、drawio、PDF）在 `docs/时序图/en/`。演示程序（`main_demo.py` 张开 → 握拳 → 捏取）的时序图：[`docs/时序图/演示_张开闭合抓取时序图.md`](docs/时序图/演示_张开闭合抓取时序图.md)。

13. **AI 触觉芯片 3D 演示**：[`docs/tactile/ai_tactile_chip_demo.html`](docs/tactile/ai_tactile_chip_demo.html)（直接双击用 Edge/Chrome 打开即可，three.js 已打包在文件里，断网也能用；双击根目录 `Start-AI-Tactile-Demo.bat` 会先更新再打开）。他山科技指尖触觉传感器（TS-F）里的「数模混合 AI 触觉芯片」是什么：零件认识、爆炸图、普通做法和 AI 芯片做法的数据量对比、芯片内部 5 个模块（模拟前端、ADC、脉冲神经网络、权重存储、I2C/UART）和脉冲放电记录、「训练出来的」是哪部分。右上角切换中文 / 日本語 / English，网址末尾加 `#ja`、`#en` 直接打开对应语言。芯片内部布局、数据量、MCU 负荷为示意。配套讲解：[`docs/tactile/SNN原理与应用.md`](docs/tactile/SNN原理与应用.md)（脉冲神经网络的漏水桶原理、阈值和累积的例子、历史、用途和局限）。

14. **RoboNext 2026 展会备忘录**：[`docs/展会/展会备忘录.md`](docs/展会/展会备忘录.md)。逐家记录 15 个展位（灵巧手、关节模组、力觉/触觉传感器、气动软手、视觉控制）：现场看到的、规格、照片，以及对机器手 MCU 方案的意义。开头有白话词典、力觉传感器装在哪里的图解，以及力觉/触觉传感器对比表（尺寸、安装、输出信号、MCU 接口）。展商分类：[`docs/展会/展商分类.html`](docs/展会/展商分类.html)（291 家按 14 类分，下载后用浏览器打开），原始数据 [`展商分类_data.txt`](docs/展会/展商分类_data.txt)。

15. **RoboNext 2026 出展者分析（发表用）**：[`docs/展会/RoboNext2026_出展者分析.html`](docs/展会/RoboNext2026_出展者分析.html)（下载后用浏览器打开，默认日语，右上角切换中文）。先列现场的 6 个直观感受，再用官方出展者数据验证；出展标签按国家的统计、按和半导体的关系分类（附公司名，去过的展位标红）、现场重点 2 家（他山、FingerVision）、现在的主流和未来 3–5 年的苗头、Q&A（五指手 vs 夹爪等）、下一步。

## 目录

```
docs/breadboard/   接线文档、交互页面、电路图和布局图
docs/exploded/     3D 爆炸图页面（three.js，单文件）
docs/course/       嵌入式避坑课（单文件 HTML，10 关）
docs/展会/         展会参观表、展会备忘录（照片在 img/）、展商分类、出展者分析（发表用）
docs/tactile/      AI 触觉芯片 3D 演示（three.js，单文件，三语）、SNN 原理讲解
docs/usecase/      机器手应用场景选型报告（中文 HTML、日语 Markdown）
docs/新架构_M55M1/  新架构（M55M1 主控 + 6 × KM1M7C）通信问题分析和执行路线
firmware/dxl/      驱动（dxl.c / dxl.h）、硬件接口（dxl_port.h）、测试流程（dxl_example.c，两个舵机 dxl_example2.c）
firmware/bridge/   PC ↔ 舵机转发固件（按包转发、自动切 DIR、请求队列）和要填 TODO 的模板
firmware/test/     电脑上运行的测试（驱动、转发固件）
tools/             组包和解读工具 dxl_packet.py，接线核对脚本 check_wiring.py，检查表的数据 full_check_data.py、staged_check_data.py、quick_check_data.py
```

14. **M55M1 6 路分发**：[`m55_hub/`](m55_hub/README.md)。PC 用一个 COM 口连 M55M1，M55M1 按帧头的板号（0–5）把 Dynamixel 包分发到 6 块 M7C，应答带板号送回。按阶段分四个文件夹，每个文件夹有自己的上手说明（直接敲命令）：[`0_virtual/`](m55_hub/0_virtual/README.md) 没有硬件时用电脑里的假 M55 + 假 M7C + 假舵机把命令练一遍；[`1_phase1_pc_control/`](m55_hub/1_phase1_pc_control/README.md) 第一阶段，电脑（orca_core）经 M55 控制手，含固件 Keil 工程、测试脚本、[改了哪里（原例程原文 + 备注）](m55_hub/1_phase1_pc_control/改了哪里_文件说明.md)；[`2_phase2_buttons/`](m55_hub/2_phase2_buttons/README.md) 第二阶段，按 M55 板上的按键，手自己张开 / 握拳 / 捏，含固件、姿势表下载工具、[比第一阶段多改了哪里](m55_hub/2_phase2_buttons/比第一阶段多改了哪里.md)；[`3_phase3_no_pc/`](m55_hub/3_phase3_no_pc/README.md) 第三阶段，姿势表存进 M55 的 Flash，上电不连电脑就能按键，含固件、[比第二阶段多改了哪里](m55_hub/3_phase3_no_pc/比第二阶段多改了哪里.md)。计划和日程：[`docs/新架构_M55M1/6路分发_周三前.md`](docs/新架构_M55M1/6路分发_周三前.md)。
