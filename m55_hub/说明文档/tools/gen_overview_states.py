"""Draw the overview state machine (section 0.1) as SVG + PNG, zh and en.

Run from anywhere:  python gen_overview_states.py
Needs: Google Chrome or Chromium (headless, only for the PNG). Set CHROME=<path> if it is not on PATH.
Output: ../img/00b_系统状态机.svg/.png and ../en/img/00b_system_states.svg/.png
"""
import os
from html import escape

HERE = os.path.dirname(os.path.abspath(__file__))
DOC = os.path.dirname(HERE)
W, H = 1680, 850

LANES = [  # key, y0, y1, fill, header colour
    ("pc", 20, 220, "#F2F7FD", "#3B78C2"),
    ("m55", 220, 500, "#F1F8EF", "#3E8E3A"),
    ("m7c", 500, 620, "#FDF6EC", "#C97A16"),
    ("sv", 620, 740, "#F6F1FB", "#7A4FB0"),
]

TEXT = {
    "zh": {
        "font": "'WenQuanYi Zen Hei', sans-serif",
        "lane": {"pc": ["PC", "（接 PC 时）"], "m55": ["M55M1", "主控板"],
                 "m7c": ["M7C ×5", "转接板"], "sv": ["舵机 ×15", ""]},
        "cal": ["标定", "（量出这只手能动的范围）"],
        "tab": ["位置表", "（把 张开 / 握拳 / 捏 3 个手势", "按标定范围换算成", "15 个舵机各自要转到的角度）"],
        "send": ["发给 M55", "下载位置表", "play · stop · torque-off · status · check"],
        "boot": ["上电读表"],
        "btn": ["按 BTN0 / BTN1", "（不接 PC 时）"],
        "wait": ["等按键或命令"],
        "move": ["检查后", "一步步动手"],
        "cmd": ["执行命令", "torque-off · status · check"],
        "fwd": ["原样转发"],
        "hold": ["转到目标并保持"],
        "l_send": "B  位置表 / 命令", "l_ans": "回答", "l_boot": "上电后",
        "l_btn": "A  按键", "l_go": "按键 / play", "l_done": "做完 / stop",
        "l_cmd": "其他命令", "l_back": "完成",
        "l_ask": "问位置 / 转动指令", "l_ret": "转回", "l_tq": "关力矩 / 读舵机",
        "l_bus": ["LS +", "TTL 半双工"], "l_pos": "当前位置",
        "lg": ["起点", "发出", "回答", "人的操作"],
        "order": "编号：P1→P3 准备（接 PC，做一次）   1→5 动一次手的顺序（3a 动手 / 3b 其他命令）   A / B 两种触发：A 按键，B PC 命令",
        "out": ("img", "00b_系统状态机"),
    },
    "en": {
        "font": "'DejaVu Sans', sans-serif",
        "lane": {"pc": ["PC", "(when connected)"], "m55": ["M55M1", "main board"],
                 "m7c": ["M7C ×5", "adapter boards"], "sv": ["Servos ×15", ""]},
        "cal": ["Calibrate", "(measure this hand's range)"],
        "tab": ["Position table", "(open / grasp / pinch, converted", "with the calibrated range into the", "angle each of the 15 servos turns to)"],
        "send": ["Send to M55", "download table", "play · stop · torque-off · status · check"],
        "boot": ["Power on, load table"],
        "btn": ["Press BTN0 / BTN1", "(no PC)"],
        "wait": ["Wait for button", "or command"],
        "move": ["Check, then", "move step by step"],
        "cmd": ["Run command", "torque-off · status · check"],
        "fwd": ["Pass through"],
        "hold": ["Go to target and hold"],
        "l_send": "B  table / command", "l_ans": "answer", "l_boot": "after power-on",
        "l_btn": "A  button", "l_go": "button / play", "l_done": "done / stop",
        "l_cmd": "other commands", "l_back": "done",
        "l_ask": "ask position / move", "l_ret": "passed back", "l_tq": "torque off / read servos",
        "l_bus": ["LS +", "TTL half-duplex"], "l_pos": "current position",
        "lg": ["start", "request", "answer", "done by a person"],
        "order": "Numbers: P1→P3 prepare (with PC, once)   1→5 order of one move (3a move / 3b other commands)   A / B two triggers: A button, B PC command",
        "out": ("en/img", "00b_system_states"),
    },
}

# state boxes: key -> (cx, cy, w, h, lane colour key, dashed)
BADGE = {"cal": "P1", "tab": "P2", "send": "P3", "boot": "1", "wait": "2", "move": "3a",
         "cmd": "3b", "fwd": "4", "hold": "5", "btn": "A"}

BOX = {
    "cal": (325, 120, 230, 70, "pc", False),
    "tab": (600, 120, 280, 120, "pc", False),
    "send": (930, 120, 300, 90, "pc", False),
    "boot": (320, 330, 220, 56, "m55", False),
    "btn": (600, 440, 220, 64, "m55", True),
    "wait": (900, 330, 220, 64, "m55", False),
    "move": (1230, 330, 210, 64, "m55", False),
    "cmd": (1230, 440, 250, 64, "m55", False),
    "fwd": (1490, 560, 170, 50, "m7c", False),
    "hold": (1490, 680, 220, 50, "sv", False),
}


def lane_colour(k):
    return [l for l in LANES if l[0] == k][0][4]


def svg(lang):
    t = TEXT[lang]
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
         f'font-family="{t["font"]}" font-size="15" fill="#222">',
         '<defs>'
         '<marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse">'
         '<path d="M0,0 L10,5 L0,10 z" fill="#333"/></marker>'
         '<marker id="d" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse">'
         '<path d="M0,1 L9,5 L0,9" fill="none" stroke="#666" stroke-width="1.6"/></marker>'
         '<filter id="s" x="-10%" y="-10%" width="120%" height="130%"><feDropShadow dx="0" dy="1.5" stdDeviation="1.5" flood-opacity="0.18"/></filter>'
         '</defs>',
         f'<rect width="{W}" height="{H}" fill="#fff"/>']
    # lanes
    for k, y0, y1, fill, head in LANES:
        o.append(f'<rect x="20" y="{y0}" width="{W-40}" height="{y1-y0}" fill="{fill}" stroke="#c8c8c8"/>')
        o.append(f'<rect x="20" y="{y0}" width="130" height="{y1-y0}" fill="{head}"/>')
        a, b = t["lane"][k]
        my = (y0 + y1) / 2
        o.append(f'<text x="85" y="{my - (6 if b else -6)}" text-anchor="middle" fill="#fff" font-size="18" font-weight="bold">{escape(a)}</text>')
        if b:
            o.append(f'<text x="85" y="{my + 16}" text-anchor="middle" fill="#fff" font-size="13">{escape(b)}</text>')

    def box(key):
        cx, cy, w, h, lk, dashed = BOX[key]
        lines = t[key]
        col = lane_colour(lk)
        dash = ' stroke-dasharray="6 4"' if dashed else ''
        fill = "#FFFDF4" if dashed else "#fff"
        o.append(f'<rect x="{cx-w/2}" y="{cy-h/2}" width="{w}" height="{h}" rx="12" fill="{fill}" stroke="{col}" stroke-width="2"{dash} filter="url(#s)"/>')
        bx, by = cx - w / 2 + 2, cy - h / 2 + 2
        o.append(f'<circle cx="{bx}" cy="{by}" r="14" fill="{col}" stroke="#fff" stroke-width="2"/>')
        o.append(f'<text x="{bx}" y="{by + 5}" text-anchor="middle" fill="#fff" font-size="13" font-weight="bold">{BADGE[key]}</text>')
        n = len(lines)
        step = 20
        y = cy - (n - 1) * step / 2 + 5
        for i, s in enumerate(lines):
            if i == 0:
                o.append(f'<text x="{cx}" y="{y}" text-anchor="middle" font-weight="bold" font-size="16">{escape(s)}</text>')
            else:
                o.append(f'<text x="{cx}" y="{y}" text-anchor="middle" font-size="13" fill="#444">{escape(s)}</text>')
            y += step

    def arrow(pts, dashed=False):
        d = " ".join(f"{x},{y}" for x, y in pts)
        if dashed:
            o.append(f'<polyline points="{d}" fill="none" stroke="#666" stroke-width="1.6" stroke-dasharray="6 4" marker-end="url(#d)"/>')
        else:
            o.append(f'<polyline points="{d}" fill="none" stroke="#333" stroke-width="1.8" marker-end="url(#a)"/>')

    def label(x, y, s, anchor="middle", lines=None):
        for i, s2 in enumerate(lines or [s]):
            o.append(f'<text x="{x}" y="{y + i*17}" text-anchor="{anchor}" font-size="13" fill="#333" '
                     f'stroke="#fff" stroke-width="4" paint-order="stroke">{escape(s2)}</text>')

    def start(x, y):
        o.append(f'<circle cx="{x}" cy="{y}" r="9" fill="#222"/>')

    for k in BOX:
        box(k)
    # PC lane
    start(178, 120)
    arrow([(187, 120), (210, 120)])
    arrow([(440, 120), (460, 120)])
    arrow([(740, 120), (780, 120)])
    # PC <-> M55
    arrow([(880, 165), (880, 298)])
    label(872, 240, t["l_send"], "end")
    arrow([(950, 298), (950, 165)], dashed=True)
    label(958, 240, t["l_ans"], "start")
    # M55 lane
    start(178, 330)
    arrow([(187, 330), (210, 330)])
    arrow([(430, 330), (790, 330)])
    label(590, 322, t["l_boot"])
    arrow([(710, 440), (830, 440), (830, 362)])
    label(770, 432, t["l_btn"])
    arrow([(1010, 320), (1125, 320)])
    label(1067, 312, t["l_go"])
    arrow([(1125, 342), (1010, 342)])
    label(1067, 360, t["l_done"])
    arrow([(970, 362), (970, 430), (1105, 430)])
    label(1037, 424, t["l_cmd"])
    arrow([(1105, 452), (930, 452), (930, 362)])
    label(1017, 470, t["l_back"])
    # M55 <-> M7C
    arrow([(1335, 320), (1470, 320), (1470, 535)])
    label(1408, 312, t["l_ask"])
    arrow([(1510, 535), (1510, 342), (1335, 342)], dashed=True)
    label(1518, 450, t["l_ret"], "start")
    arrow([(1355, 440), (1440, 440), (1440, 535)])
    label(1432, 522, t["l_tq"], "end")
    # M7C <-> servos
    arrow([(1470, 585), (1470, 655)])
    label(1462, 612, None, "end", t["l_bus"])
    arrow([(1510, 655), (1510, 585)], dashed=True)
    label(1518, 625, t["l_pos"], "start")
    # legend
    lg = t["lg"]
    y = 780
    o.append(f'<circle cx="40" cy="{y}" r="8" fill="#222"/>')
    o.append(f'<text x="56" y="{y+5}" font-size="14">{escape(lg[0])}</text>')
    arrow([(150, y), (200, y)])
    o.append(f'<text x="210" y="{y+5}" font-size="14">{escape(lg[1])}</text>')
    arrow([(300, y), (350, y)], dashed=True)
    o.append(f'<text x="360" y="{y+5}" font-size="14">{escape(lg[2])}</text>')
    o.append(f'<rect x="450" y="{y-12}" width="44" height="24" rx="6" fill="#FFFDF4" stroke="#3E8E3A" stroke-width="2" stroke-dasharray="6 4"/>')
    o.append(f'<text x="504" y="{y+5}" font-size="14">{escape(lg[3])}</text>')
    o.append(f'<text x="30" y="{y+40}" font-size="14" fill="#333" xml:space="preserve">{escape(t["order"])}</text>')
    o.append("</svg>")
    return "\n".join(o)


def main():
    import shutil, subprocess, tempfile
    chrome = os.environ.get("CHROME") or shutil.which("google-chrome") or shutil.which("chromium") or "chrome"
    for lang, t in TEXT.items():
        sub, name = t["out"]
        base = os.path.join(DOC, sub, name)
        s = svg(lang)
        open(base + ".svg", "w", encoding="utf-8").write(s)
        with tempfile.TemporaryDirectory() as d:
            html = os.path.join(d, "x.html")
            open(html, "w", encoding="utf-8").write(
                f"<html><head><meta charset='utf-8'></head><body style='margin:0'>{s}</body></html>")
            subprocess.run([chrome, "--headless", "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
                            f"--window-size={W},{H}", "--force-device-scale-factor=2",
                            f"--screenshot={base}.png", "file://" + html], check=True, capture_output=True)
        print("wrote", base + ".png")


if __name__ == "__main__":
    main()
