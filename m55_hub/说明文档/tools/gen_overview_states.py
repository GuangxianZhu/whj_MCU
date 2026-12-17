"""Draw the two overview state machines of section 0.1 (with PC / no PC) as SVG + PNG, zh and en.

Run from anywhere:  python gen_overview_states.py
Needs: Google Chrome or Chromium (headless, only for the PNG). Set CHROME=<path> if it is not on PATH.
Output (zh): ../img/00b_接PC.svg/.png, ../img/00c_不接PC.svg/.png
Output (en): ../en/img/00b_with_pc.svg/.png, ../en/img/00c_no_pc.svg/.png
Also puts both figures as editable pages "0.1 ..." at the front of the two sequence .drawio files
(run it again after regenerating those files with tools/mermaid_seq_to_drawio.py).
"""
import os
import shutil
import subprocess
import tempfile
from html import escape

HERE = os.path.dirname(os.path.abspath(__file__))
DOC = os.path.dirname(HERE)

COL = {  # lane key: (lane fill, header colour)
    "pc": ("#F2F7FD", "#3B78C2"),
    "op": ("#F2F7FD", "#3B78C2"),
    "m55": ("#F1F8EF", "#3E8E3A"),
    "m7c": ("#FDF6EC", "#C97A16"),
    "sv": ("#F6F1FB", "#7A4FB0"),
    "pre": ("#F4F4F4", "#888888"),
}
FONT = {"zh": "'WenQuanYi Zen Hei', sans-serif", "en": "'DejaVu Sans', sans-serif"}


class Fig:
    def __init__(self, w, h, lang):
        self.w, self.h, self.lang = w, h, lang
        self.o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
                  f'font-family="{FONT[lang]}" font-size="15" fill="#222">',
                  '<defs>'
                  '<marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse">'
                  '<path d="M0,0 L10,5 L0,10 z" fill="#333"/></marker>'
                  '<marker id="d" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse">'
                  '<path d="M0,1 L9,5 L0,9" fill="none" stroke="#666" stroke-width="1.6"/></marker>'
                  '<filter id="s" x="-10%" y="-10%" width="120%" height="130%"><feDropShadow dx="0" dy="1.5" stdDeviation="1.5" flood-opacity="0.18"/></filter>'
                  '</defs>',
                  f'<rect width="{w}" height="{h}" fill="#fff"/>']
        self.cells = []  # draw.io cells, same geometry as the SVG

    # ---- draw.io helpers
    def _v(self, value, style, x, y, w, h):
        self.cells.append(f'<mxCell id="c{len(self.cells) + 2}" value="{escape(value, quote=True)}" style="{style}" '
                          f'vertex="1" parent="1"><mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>')

    def _e(self, pts, dashed):
        style = ("endArrow=open;endFill=0;dashed=1;strokeColor=#666666;strokeWidth=1.6;html=1;rounded=0;" if dashed
                 else "endArrow=block;endFill=1;strokeColor=#333333;strokeWidth=1.8;html=1;rounded=0;")
        (x0, y0), (x1, y1) = pts[0], pts[-1]
        mid = "".join(f'<mxPoint x="{x}" y="{y}"/>' for x, y in pts[1:-1])
        arr = f'<Array as="points">{mid}</Array>' if mid else ''
        self.cells.append(f'<mxCell id="c{len(self.cells) + 2}" value="" style="{style}" edge="1" parent="1">'
                          f'<mxGeometry relative="1" as="geometry"><mxPoint x="{x0}" y="{y0}" as="sourcePoint"/>'
                          f'<mxPoint x="{x1}" y="{y1}" as="targetPoint"/>{arr}</mxGeometry></mxCell>')

    def text(self, x, y, s, anchor="start", size=14, color="#333333"):
        self.o.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" text-anchor="{anchor}" xml:space="preserve">{escape(s)}</text>')
        w = max(40, int(len(s) * size * 0.75))
        x0 = {"start": x, "middle": x - w / 2, "end": x - w}[anchor]
        al = {"start": "left", "middle": "center", "end": "right"}[anchor]
        self._v(s, f"text;html=1;align={al};verticalAlign=middle;fontSize={size};fontColor={color};labelBackgroundColor=#ffffff;", x0, y - size, w, size + 6)

    def drawio_page(self, pid, name):
        return (f'<diagram id="{pid}" name="{escape(name, quote=True)}"><mxGraphModel dx="1400" dy="900" grid="1" gridSize="10" '
                f'guides="1" tooltips="1" connect="1" arrows="1" fold="1" page="0" pageScale="1" math="0" shadow="0">'
                f'<root><mxCell id="0"/><mxCell id="1" parent="0"/>\n' + "\n".join(self.cells) + '\n</root></mxGraphModel></diagram>')

    def lane(self, key, y0, y1, title, sub=""):
        fill, head = COL[key]
        o = self.o
        o.append(f'<rect x="20" y="{y0}" width="{self.w-40}" height="{y1-y0}" fill="{fill}" stroke="#c8c8c8"/>')
        o.append(f'<rect x="20" y="{y0}" width="130" height="{y1-y0}" fill="{head}"/>')
        my = (y0 + y1) / 2
        o.append(f'<text x="85" y="{my - (6 if sub else -6)}" text-anchor="middle" fill="#fff" font-size="18" font-weight="bold">{escape(title)}</text>')
        if sub:
            o.append(f'<text x="85" y="{my + 16}" text-anchor="middle" fill="#fff" font-size="13">{escape(sub)}</text>')
        self._v("", f"rounded=0;whiteSpace=wrap;html=1;fillColor={fill};strokeColor=#c8c8c8;", 20, y0, self.w - 40, y1 - y0)
        hv = f"<b>{escape(title)}</b>" + (f"<br><span style='font-size:12px'>{escape(sub)}</span>" if sub else "")
        self._v(hv, f"rounded=0;whiteSpace=wrap;html=1;fillColor={head};strokeColor=none;fontColor=#ffffff;fontSize=17;", 20, y0, 130, y1 - y0)

    def box(self, cx, cy, w, h, lane, lines, badge=None, dashed=False):
        o = self.o
        col = COL[lane][1]
        dash = ' stroke-dasharray="6 4"' if dashed else ''
        fill = "#FFFDF4" if dashed and lane != "pre" else ("#FAFAFA" if lane == "pre" else "#fff")
        o.append(f'<rect x="{cx-w/2}" y="{cy-h/2}" width="{w}" height="{h}" rx="12" fill="{fill}" stroke="{col}" stroke-width="2"{dash} filter="url(#s)"/>')
        if badge:
            bx, by = cx - w / 2 + 2, cy - h / 2 + 2
            o.append(f'<circle cx="{bx}" cy="{by}" r="14" fill="{col}" stroke="#fff" stroke-width="2"/>')
            o.append(f'<text x="{bx}" y="{by + 5}" text-anchor="middle" fill="#fff" font-size="13" font-weight="bold">{escape(badge)}</text>')
        hv = f"<b>{escape(lines[0])}</b>" + "".join(f"<br><span style='font-size:12px;color:#444444'>{escape(x)}</span>" for x in lines[1:])
        self._v(hv, f"rounded=1;arcSize=18;whiteSpace=wrap;html=1;fillColor={fill};strokeColor={col};strokeWidth=2;fontSize=15;"
                + ("dashed=1;" if dashed else "") + "shadow=1;", cx - w / 2, cy - h / 2, w, h)
        if badge:
            self._v(f"<b>{escape(badge)}</b>", f"ellipse;whiteSpace=wrap;html=1;fillColor={col};strokeColor=#ffffff;strokeWidth=2;fontColor=#ffffff;fontSize=12;",
                    cx - w / 2 + 2 - 14, cy - h / 2 + 2 - 14, 28, 28)
        step = 20
        y = cy - (len(lines) - 1) * step / 2 + 5
        for i, s in enumerate(lines):
            if i == 0:
                o.append(f'<text x="{cx}" y="{y}" text-anchor="middle" font-weight="bold" font-size="16">{escape(s)}</text>')
            else:
                o.append(f'<text x="{cx}" y="{y}" text-anchor="middle" font-size="13" fill="#444">{escape(s)}</text>')
            y += step

    def arrow(self, pts, dashed=False):
        self._e(pts, dashed)
        d = " ".join(f"{x},{y}" for x, y in pts)
        if dashed:
            self.o.append(f'<polyline points="{d}" fill="none" stroke="#666" stroke-width="1.6" stroke-dasharray="6 4" marker-end="url(#d)"/>')
        else:
            self.o.append(f'<polyline points="{d}" fill="none" stroke="#333" stroke-width="1.8" marker-end="url(#a)"/>')

    def label(self, x, y, text, anchor="middle"):
        for i, s in enumerate(text if isinstance(text, list) else [text]):
            w = max(40, int(len(s) * 13 * 0.75))
            x0 = {"start": x, "middle": x - w / 2, "end": x - w}[anchor]
            al = {"start": "left", "middle": "center", "end": "right"}[anchor]
            self._v(s, f"text;html=1;align={al};verticalAlign=middle;fontSize=12;fontColor=#333333;labelBackgroundColor=#ffffff;", x0, y + i * 17 - 13, w, 18)
            self.o.append(f'<text x="{x}" y="{y + i*17}" text-anchor="{anchor}" font-size="13" fill="#333" '
                          f'stroke="#fff" stroke-width="4" paint-order="stroke">{escape(s)}</text>')

    def start(self, x, y):
        self.o.append(f'<circle cx="{x}" cy="{y}" r="9" fill="#222"/>')
        self._v("", "ellipse;html=1;fillColor=#222222;strokeColor=none;", x - 9, y - 9, 18, 18)

    def legend(self, y, items, order):
        self.start(40, y)
        self.text(56, y + 5, items[0])
        self.arrow([(150, y), (200, y)])
        self.text(210, y + 5, items[1])
        self.arrow([(300, y), (350, y)], dashed=True)
        self.text(360, y + 5, items[2])
        self.o.append(f'<rect x="450" y="{y-12}" width="44" height="24" rx="6" fill="#FFFDF4" stroke="#3E8E3A" stroke-width="2" stroke-dasharray="6 4"/>')
        self._v("", "rounded=1;html=1;fillColor=#FFFDF4;strokeColor=#3E8E3A;strokeWidth=2;dashed=1;", 450, y - 12, 44, 24)
        self.text(504, y + 5, items[3])
        self.text(30, y + 40, order)

    def done(self):
        return "\n".join(self.o + ["</svg>"])


T = {
    "zh": {
        "lg": ["起点", "发出", "回答", "人的操作"],
        "pc": ("PC", "（接 PC 时）"), "op": ("操作者", ""), "m55": ("M55M1", "主控板"),
        "m7c": ("M7C ×5", "转接板"), "sv": ("舵机 ×15", ""),
        # figure 1
        "cal": ["标定", "（量出这只手能动的范围）"],
        "tab": ["位置表", "（把 张开 / 握拳 / 捏 3 个手势", "按标定范围换算成", "15 个舵机各自要转到的角度）"],
        "send": ["发命令给 M55", "download（下载位置表，断电就没）", "play · stop · torque-off · status · check"],
        "keil": ["编进固件（给图 2 用）", "make-header → pose_table.h → Keil 烧录"],
        "boot1": ["上电", "读出固件里的表（若有）"],
        "wait1": ["等命令"],
        "move": ["检查后", "一步步动手"],
        "play": ["play：动手", "先检查，再一步步", "转到位置表的角度"],
        "cmd": ["其他命令（手不动）", "download 收表 · status 查状态", "check 读全部舵机 · stop 停止 · torque-off 断力"],
        "fwd": ["原样转发"],
        "hold": ["转到目标并保持"],
        "f1": {"cmd": "命令", "ans": "回答", "boot": "上电后", "play": "play", "done": "做完 / stop",
               "other": "其他命令", "back": "完成", "ask": ["问位置 /", "转动指令"], "ret": "转回",
               "tq": "关力矩 / 读舵机", "bus": ["LS +", "TTL 半双工"], "pos": "当前位置"},
        "o1": "编号：1→3 PC 准备并发命令（3b 编进固件，给图 2 用）   4→7 M55 收到命令后的顺序（5a play 动手 / 5b 其他命令，手不动）",
        # figure 2
        "pre": ["前提", "位置表已编进 M55 固件", "（pose_table.h，做法见图 1 的 3b）"],
        "btn": ["按 BTN0 / BTN1", "BTN0：握拳 ⇄ 张开", "BTN1：捏 ⇄ 张开"],
        "boot2": ["上电读表"],
        "wait2": ["等按键"],
        "f2": {"boot": "上电后", "btn": "A  按键", "go": "按键后", "done": "做完 / 异常停",
               "ask": ["问位置 /", "转动指令"], "ret": "转回", "bus": ["LS +", "TTL 半双工"], "pos": "当前位置"},
        "o2": "编号：1→5 按一次键的顺序，做完回到 2 等下一次按键   A 触发：按板上按键   不需要 PC",
        "out": ("img", "00b_接PC", "00c_不接PC"),
    },
    "en": {
        "lg": ["start", "request", "answer", "done by a person"],
        "pc": ("PC", "(when connected)"), "op": ("Operator", ""), "m55": ("M55M1", "main board"),
        "m7c": ("M7C ×5", "adapter boards"), "sv": ("Servos ×15", ""),
        "cal": ["Calibrate", "(measure this hand's range)"],
        "tab": ["Position table", "(open / grasp / pinch, converted", "with the calibrated range into the", "angle each of the 15 servos turns to)"],
        "send": ["Send commands to M55", "download (table, lost at power-off)", "play · stop · torque-off · status · check"],
        "keil": ["Build into firmware (for fig. 2)", "make-header → pose_table.h → Keil flash"],
        "boot1": ["Power on", "load the built-in table (if any)"],
        "wait1": ["Wait for command"],
        "move": ["Check, then", "move step by step"],
        "play": ["play: move the hand", "check, then step by step", "to the table angles"],
        "cmd": ["Other commands (no motion)", "download table · status · check (read all servos)", "stop · torque-off (servos go slack)"],
        "fwd": ["Pass through"],
        "hold": ["Go to target and hold"],
        "f1": {"cmd": "command", "ans": "answer", "boot": "after power-on", "play": "play", "done": "done / stop",
               "other": "other commands", "back": "done", "ask": ["ask position /", "move"], "ret": "passed back",
               "tq": "torque off / read servos", "bus": ["LS +", "TTL half-duplex"], "pos": "current position"},
        "o1": "Numbers: 1→3 the PC prepares and sends commands (3b builds the table into the firmware, for fig. 2)   4→7 what the M55 does with a command (5a play moves the hand / 5b other commands, hand does not move)",
        "pre": ["Precondition", "table built into the M55 firmware", "(pose_table.h, see 3b in fig. 1)"],
        "btn": ["Press BTN0 / BTN1", "BTN0: grasp ⇄ open", "BTN1: pinch ⇄ open"],
        "boot2": ["Power on, load table"],
        "wait2": ["Wait for button"],
        "f2": {"boot": "after power-on", "btn": "A  button", "go": "button pressed", "done": "done / fault stop",
               "ask": ["ask position /", "move"], "ret": "passed back", "bus": ["LS +", "TTL half-duplex"], "pos": "current position"},
        "o2": "Numbers: 1→5 order for one button press, then back to 2 for the next press   A trigger: a board button   no PC needed",
        "out": ("en/img", "00b_with_pc", "00c_no_pc"),
    },
}


def fig_with_pc(lang):
    t = T[lang]
    L = t["f1"]
    f = Fig(1760, 850, lang)
    f.lane("pc", 20, 260, *t["pc"])
    f.lane("m55", 260, 500, *t["m55"])
    f.lane("m7c", 500, 620, *t["m7c"])
    f.lane("sv", 620, 740, *t["sv"])
    # PC: 1 calibrate -> 2 table -> 3 send / 3b keil
    f.box(325, 140, 230, 70, "pc", t["cal"], "1")
    f.box(600, 140, 280, 120, "pc", t["tab"], "2")
    f.box(940, 95, 350, 90, "pc", t["send"], "3")
    f.box(940, 210, 350, 56, "pc", t["keil"], "3b", dashed=True)
    f.start(178, 140)
    f.arrow([(187, 140), (210, 140)])
    f.arrow([(440, 140), (460, 140)])
    f.arrow([(740, 110), (765, 110)])
    f.arrow([(740, 170), (752, 170), (752, 210), (765, 210)])
    # M55
    f.box(325, 380, 230, 64, "m55", t["boot1"])
    f.box(1100, 380, 200, 64, "m55", t["wait1"], "4")
    f.box(1400, 355, 210, 76, "m55", t["play"], "5a")
    f.box(1400, 452, 360, 76, "m55", t["cmd"], "5b")
    f.start(178, 380)
    f.arrow([(187, 380), (210, 380)])
    f.arrow([(440, 380), (1000, 380)])
    f.label(700, 372, L["boot"])
    # PC <-> M55
    f.arrow([(1115, 75), (1140, 75), (1140, 348)])
    f.label(1132, 300, L["cmd"], "end")
    f.arrow([(1170, 348), (1170, 115), (1115, 115)], dashed=True)
    f.label(1178, 300, L["ans"], "start")
    # M55 internal
    f.arrow([(1200, 360), (1295, 360)])
    f.label(1247, 352, L["play"])
    f.arrow([(1295, 382), (1200, 382)])
    f.label(1247, 400, L["done"])
    f.arrow([(1080, 412), (1080, 440), (1220, 440)])
    f.label(1150, 434, L["other"])
    f.arrow([(1220, 470), (1040, 470), (1040, 412)])
    f.label(1130, 488, L["back"])
    # M55 <-> M7C <-> servos
    f.box(1620, 560, 170, 50, "m7c", t["fwd"], "6")
    f.box(1620, 680, 220, 50, "sv", t["hold"], "7")
    f.arrow([(1505, 360), (1600, 360), (1600, 535)])
    f.label(1552, 335, L["ask"])
    f.arrow([(1640, 535), (1640, 382), (1505, 382)], dashed=True)
    f.label(1648, 460, L["ret"], "start")
    f.arrow([(1580, 452), (1588, 452), (1588, 535)])
    f.label(1580, 522, L["tq"], "end")
    f.arrow([(1600, 585), (1600, 655)])
    f.label(1592, 612, L["bus"], "end")
    f.arrow([(1640, 655), (1640, 585)], dashed=True)
    f.label(1648, 625, L["pos"], "start")
    f.legend(780, t["lg"], t["o1"])
    return f


def fig_no_pc(lang):
    t = T[lang]
    L = t["f2"]
    f = Fig(1620, 760, lang)
    f.lane("op", 20, 170, *t["op"])
    f.lane("m55", 170, 410, *t["m55"])
    f.lane("m7c", 410, 530, *t["m7c"])
    f.lane("sv", 530, 650, *t["sv"])
    f.box(330, 290, 330, 90, "pre", t["pre"], dashed=True)
    f.start(518, 290)
    f.box(660, 290, 220, 56, "m55", t["boot2"], "1")
    f.box(940, 290, 180, 64, "m55", t["wait2"], "2")
    f.box(1250, 290, 200, 64, "m55", t["move"], "3")
    f.box(940, 95, 300, 90, "op", t["btn"], "A", dashed=True)
    f.box(1480, 470, 170, 50, "m7c", t["fwd"], "4")
    f.box(1480, 590, 220, 50, "sv", t["hold"], "5")
    f.arrow([(527, 290), (550, 290)])
    f.arrow([(770, 290), (850, 290)])
    f.label(810, 282, L["boot"])
    f.arrow([(940, 140), (940, 258)])
    f.label(948, 205, L["btn"], "start")
    f.arrow([(1030, 280), (1150, 280)])
    f.label(1090, 272, L["go"])
    f.arrow([(1150, 302), (1030, 302)])
    f.label(1090, 320, L["done"])
    f.arrow([(1350, 280), (1460, 280), (1460, 445)])
    f.label(1405, 246, L["ask"], "middle")
    f.arrow([(1500, 445), (1500, 302), (1350, 302)], dashed=True)
    f.label(1508, 380, L["ret"], "start")
    f.arrow([(1460, 495), (1460, 565)])
    f.label(1452, 522, L["bus"], "end")
    f.arrow([(1500, 565), (1500, 495)], dashed=True)
    f.label(1508, 535, L["pos"], "start")
    f.legend(690, t["lg"], t["o2"])
    return f


def render(svg, base, w, h, chrome):
    open(base + ".svg", "w", encoding="utf-8").write(svg)
    with tempfile.TemporaryDirectory() as d:
        html = os.path.join(d, "x.html")
        open(html, "w", encoding="utf-8").write(
            f"<html><head><meta charset='utf-8'></head><body style='margin:0'>{svg}</body></html>")
        subprocess.run([chrome, "--headless", "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
                        f"--window-size={w},{h}", "--force-device-scale-factor=2",
                        f"--screenshot={base}.png", "file://" + html], check=True, capture_output=True)
    print("wrote", base + ".png")


PAGES = {"zh": ("M55M1六路分发_时序图.drawio", "0.1 图 1：接 PC 时", "0.1 图 2：不接 PC 时"),
         "en": ("en/M55M1_6way_Hub_Sequence.drawio", "0.1 Figure 1: with a PC", "0.1 Figure 2: with no PC")}


def add_drawio_pages(lang, figs):
    """Put the two figures as the first pages of the sequence drawio (replacing older 0.1 pages)."""
    import re
    fn, n1, n2 = PAGES[lang]
    path = os.path.join(DOC, fn)
    s = open(path, encoding="utf-8").read()
    s = re.sub(r'<diagram id="ov\d"[^>]*>.*?</diagram>\n?', "", s, flags=re.S)
    pages = figs[0].drawio_page("ov1", n1) + "\n" + figs[1].drawio_page("ov2", n2) + "\n"
    i = s.index("<diagram ")
    s = s[:i] + pages + s[i:]
    open(path, "w", encoding="utf-8").write(s)
    print("pages added to", path)


def main():
    chrome = os.environ.get("CHROME") or shutil.which("google-chrome") or shutil.which("chromium") or "chrome"
    for lang in T:
        sub, n1, n2 = T[lang]["out"]
        f1, f2 = fig_with_pc(lang), fig_no_pc(lang)
        render(f1.done(), os.path.join(DOC, sub, n1), 1760, 850, chrome)
        render(f2.done(), os.path.join(DOC, sub, n2), 1620, 760, chrome)
        add_drawio_pages(lang, (f1, f2))


if __name__ == "__main__":
    main()
