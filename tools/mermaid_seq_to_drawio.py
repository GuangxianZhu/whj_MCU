"""Convert the mermaid sequence diagrams in Markdown files to draw.io files.

One .drawio file per Markdown file, one page per diagram (page name = the
nearest "## " heading above it). Messages are glued to the lifelines, so
dragging a lifeline sideways drags its arrows along.

Usage:
    python tools/mermaid_seq_to_drawio.py docs/时序图/机器手通信时序图.md [more.md ...]

Supported mermaid subset: participant/actor (with "as" alias), autonumber,
->> -->> -) --) -> -->, Note over/left of/right of, loop/alt/else/opt/par/and/
rect/end. A flowchart LR block of plain "A[...] -->|label| B[...]" edges is
also converted (boxes in a row).
"""
from __future__ import annotations

import html
import os
import re
import sys
import zlib  # noqa: F401  (kept uncompressed on purpose: easier to diff)

ROW = 16            # height of one text line
MSG_GAP = 14        # space below a message arrow
TOP = 40            # y of lifeline boxes
HEAD_H = 46         # participant box height
MIN_SPACING = 170


def text_width(s: str) -> float:
    w = 0.0
    for ch in s:
        w += 12.5 if ord(ch) > 0x2E80 else 6.6
    return w


def lines_of(label: str) -> list[str]:
    return re.split(r"<br\s*/?>", label)


def label_w(label: str) -> float:
    return max(text_width(x) for x in lines_of(label))


def esc(label: str) -> str:
    parts = [html.escape(p, quote=False) for p in lines_of(label)]
    return html.escape("<br>".join(parts), quote=True)


ARROWS = [  # longest first
    ("-->>", "reply"), ("--)", "async_dashed"), ("->>", "sync"),
    ("-)", "async"), ("-->", "reply_open"), ("->", "plain"),
]
MSG_RE = re.compile(r"^(\w+)\s*(-->>|--\)|->>|-\)|-->|->)\s*(\w+)\s*:\s*(.*)$")


class Diagram:
    def __init__(self, name: str):
        self.name = name
        self.parts: list[tuple[str, str, bool]] = []  # id, label, actor
        self.cells: list[str] = []
        self.back: list[str] = []   # drawn first (frames/rect fills)
        self.n = 0

    def nid(self) -> str:
        self.n += 1
        return f"c{self.n}"


def parse_seq(src: str, name: str) -> str:
    d = Diagram(name)
    lines = [l.strip() for l in src.splitlines() if l.strip()]
    assert lines[0].startswith("sequenceDiagram")
    body = lines[1:]
    autonum = False
    # participants
    for l in body:
        m = re.match(r"^(participant|actor)\s+(\w+)(?:\s+as\s+(.*))?$", l)
        if m:
            d.parts.append((m.group(2), m.group(3) or m.group(2), m.group(1) == "actor"))
        if l == "autonumber":
            autonum = True
    ids = [p[0] for p in d.parts]
    # implicit participants
    for l in body:
        m = MSG_RE.match(l)
        if m:
            for k in (m.group(1), m.group(3)):
                if k not in ids:
                    ids.append(k)
                    d.parts.append((k, k, False))
    idx = {p: i for i, p in enumerate(ids)}

    # spacing between neighbours: widest message label spanning that gap
    n = len(ids)
    gap = [MIN_SPACING] * max(n - 1, 1)
    for p in d.parts:
        i = idx[p[0]]
        need = label_w(p[2] if False else p[1]) + 30
        if i < n - 1:
            gap[i] = max(gap[i], need / 2 + 40)
        if i > 0:
            gap[i - 1] = max(gap[i - 1], need / 2 + 40)
    for l in body:
        m = MSG_RE.match(l)
        if not m:
            continue
        a, b = sorted((idx[m.group(1)], idx[m.group(3)]))
        if a == b:
            continue
        w = label_w(m.group(4)) + 40
        span = sum(gap[a:b])
        if w > span:
            extra = (w - span) / (b - a)
            for k in range(a, b):
                gap[k] += extra
    xs = [60.0]
    for g in gap[: n - 1]:
        xs.append(xs[-1] + g)
    X = {p: xs[idx[p]] for p in ids}
    head_w = {p[0]: max(110, label_w(p[1]) + 24) for p in d.parts}

    y = TOP + HEAD_H + 30
    msgs = []        # (src, dst, y, label, kind)
    stack = []       # open frames
    counter = 0

    def add_bbox(x1, x2, y1, y2):
        for f in stack:
            b = f["bbox"]
            b[0] = min(b[0], x1); b[1] = max(b[1], x2)
            b[2] = min(b[2], y1); b[3] = max(b[3], y2)

    def note_box(targets, where, text):
        nonlocal y
        nl = len(lines_of(text))
        h = nl * ROW + 12
        w = max(label_w(text) + 20, 90)
        if where == "over":
            xa = min(X[t] for t in targets); xb = max(X[t] for t in targets)
            if xa == xb:
                x1 = xa - w / 2
            else:
                x1 = xa - 30; w = max(w, xb - xa + 60)
        elif where == "right":
            x1 = X[targets[0]] + 15
        else:
            x1 = X[targets[0]] - 15 - w
        cid = d.nid()
        d.cells.append(
            f'<mxCell id="{cid}" value="{esc(text)}" style="rounded=0;whiteSpace=wrap;html=1;'
            f'fillColor=#fff2cc;strokeColor=#d6b656;fontSize=11;" vertex="1" parent="1">'
            f'<mxGeometry x="{x1:.0f}" y="{y:.0f}" width="{w:.0f}" height="{h}" as="geometry"/></mxCell>')
        add_bbox(x1, x1 + w, y, y + h)
        y += h + 12

    for l in body:
        if l.startswith(("participant", "actor")) or l == "autonumber":
            continue
        m = MSG_RE.match(l)
        if m:
            s, arrow, t, text = m.groups()
            if autonum:
                counter += 1
                text = f"{counter}. {text}"
            kind = dict(ARROWS)[arrow]
            nl = len(lines_of(text))
            y += nl * ROW
            if s == t:
                msgs.append((s, t, y, text, kind))
                add_bbox(X[s], X[s] + 50 + label_w(text), y - nl * ROW, y + 24)
                y += 24 + MSG_GAP
            else:
                msgs.append((s, t, y, text, kind))
                add_bbox(min(X[s], X[t]), max(X[s], X[t]), y - nl * ROW, y)
                y += MSG_GAP
            continue
        m = re.match(r"^Note\s+(over|right of|left of)\s+([\w\s,]+?)\s*:\s*(.*)$", l)
        if m:
            where = m.group(1).split()[0]
            targets = [t.strip() for t in m.group(2).split(",")]
            note_box(targets, where, m.group(3))
            continue
        m = re.match(r"^(loop|alt|opt|par|rect|critical|break)\b\s*(.*)$", l)
        if m:
            kind, cond = m.group(1), m.group(2)
            stack.append({"kind": kind, "cond": cond, "y0": y,
                          "bbox": [1e9, -1e9, y, y], "seps": []})
            y += 0 if kind == "rect" else 30
            continue
        m = re.match(r"^(else|and)\b\s*(.*)$", l)
        if m:
            y += 6
            stack[-1]["seps"].append((y, m.group(2)))
            y += 22
            continue
        if l == "end":
            f = stack.pop()
            b = f["bbox"]
            pad = 14
            x1, x2 = b[0] - pad, b[1] + pad
            if x1 > x2:  # empty frame
                x1, x2 = xs[0] - 40, xs[-1] + 40
            y0, y1 = f["y0"], y + 4
            cid = d.nid()
            if f["kind"] == "rect":
                m2 = re.match(r"rgba?\((\d+),\s*(\d+),\s*(\d+)", f["cond"])
                col = "#%02x%02x%02x" % tuple(int(v) for v in m2.groups()) if m2 else "#eeeeee"
                d.back.append(
                    f'<mxCell id="{cid}" value="" style="rounded=0;whiteSpace=wrap;html=1;'
                    f'fillColor={col};strokeColor=none;" vertex="1" parent="1">'
                    f'<mxGeometry x="{x1:.0f}" y="{y0:.0f}" width="{x2-x1:.0f}" height="{y1-y0:.0f}" as="geometry"/></mxCell>')
            else:
                d.back.append(
                    f'<mxCell id="{cid}" value="{f["kind"]}" style="shape=umlFrame;whiteSpace=wrap;html=1;'
                    f'pointerEvents=0;width=50;height=22;fontSize=11;fontStyle=1;fillColor=none;strokeColor=#666666;" '
                    f'vertex="1" parent="1"><mxGeometry x="{x1:.0f}" y="{y0:.0f}" width="{x2-x1:.0f}" '
                    f'height="{y1-y0:.0f}" as="geometry"/></mxCell>')
                if f["cond"]:
                    cid2 = d.nid()
                    d.cells.append(
                        f'<mxCell id="{cid2}" value="[{esc(f["cond"])}]" style="text;html=1;align=left;'
                        f'verticalAlign=middle;fontSize=11;" vertex="1" parent="1">'
                        f'<mxGeometry x="{x1+56:.0f}" y="{y0:.0f}" width="{max(label_w(f["cond"])+30, 60):.0f}" '
                        f'height="22" as="geometry"/></mxCell>')
                for sy, stext in f["seps"]:
                    cid3 = d.nid()
                    d.cells.append(
                        f'<mxCell id="{cid3}" value="" style="endArrow=none;dashed=1;html=1;strokeColor=#666666;" '
                        f'edge="1" parent="1"><mxGeometry relative="1" as="geometry">'
                        f'<mxPoint x="{x1:.0f}" y="{sy:.0f}" as="sourcePoint"/>'
                        f'<mxPoint x="{x2:.0f}" y="{sy:.0f}" as="targetPoint"/></mxGeometry></mxCell>')
                    if stext:
                        cid4 = d.nid()
                        d.cells.append(
                            f'<mxCell id="{cid4}" value="[{esc(stext)}]" style="text;html=1;align=left;'
                            f'fontSize=11;" vertex="1" parent="1"><mxGeometry x="{x1+8:.0f}" y="{sy+2:.0f}" '
                            f'width="{label_w(stext)+30:.0f}" height="20" as="geometry"/></mxCell>')
            for g in stack:  # parent frames contain this one
                gb = g["bbox"]
                gb[0] = min(gb[0], x1); gb[1] = max(gb[1], x2); gb[3] = max(gb[3], y1)
            y += 14
            continue
        raise ValueError(f"[{name}] unsupported line: {l}")

    bottom = y + 30
    life_ids = {}
    life_cells = []
    for pid, label, actor in d.parts:
        cid = d.nid()
        life_ids[pid] = cid
        w = head_w[pid]
        h = bottom - TOP
        if actor:
            style = ("shape=umlLifeline;perimeter=lifelinePerimeter;whiteSpace=wrap;html=1;container=0;"
                     "dropTarget=0;collapsible=0;recursiveResize=0;outlineConnect=0;portConstraint=eastwest;"
                     "participant=umlActor;verticalAlign=top;labelPosition=center;verticalLabelPosition=bottom;"
                     "align=center;size=40;fontSize=11;")
            w = 40
        else:
            style = ("shape=umlLifeline;perimeter=lifelinePerimeter;whiteSpace=wrap;html=1;container=0;"
                     "dropTarget=0;collapsible=0;recursiveResize=0;outlineConnect=0;portConstraint=eastwest;"
                     f"size={HEAD_H};fillColor=#dae8fc;strokeColor=#6c8ebf;fontSize=11;")
        life_cells.append(
            f'<mxCell id="{cid}" value="{esc(label)}" style="{style}" vertex="1" parent="1">'
            f'<mxGeometry x="{X[pid]-w/2:.0f}" y="{TOP}" width="{w:.0f}" height="{h:.0f}" as="geometry"/></mxCell>')

    edge_cells = []
    for s, t, my, text, kind in msgs:
        cid = d.nid()
        h = bottom - TOP
        fy = (my - TOP) / h
        style = "html=1;verticalAlign=bottom;fontSize=11;labelBackgroundColor=none;"
        if kind in ("reply", "reply_open", "async_dashed"):
            style += "dashed=1;endArrow=open;endSize=8;"
        elif kind == "async":
            style += "endArrow=open;endSize=8;"
        elif kind == "plain":
            style += "endArrow=none;"
        else:
            style += "endArrow=block;endFill=1;"
        if s == t:
            style += "rounded=0;align=left;spacingLeft=6;"
            fy2 = (my + 24 - TOP) / h
            edge_cells.append(
                f'<mxCell id="{cid}" value="{esc(text)}" style="{style}exitX=0.5;exitY={fy:.5f};'
                f'entryX=0.5;entryY={fy2:.5f};" edge="1" parent="1" source="{life_ids[s]}" target="{life_ids[t]}">'
                f'<mxGeometry relative="1" as="geometry"><Array as="points">'
                f'<mxPoint x="{X[s]+40:.0f}" y="{my:.0f}"/><mxPoint x="{X[s]+40:.0f}" y="{my+24:.0f}"/>'
                f'</Array></mxGeometry></mxCell>')
        else:
            edge_cells.append(
                f'<mxCell id="{cid}" value="{esc(text)}" style="{style}exitX=0.5;exitY={fy:.5f};'
                f'entryX=0.5;entryY={fy:.5f};" edge="1" parent="1" source="{life_ids[s]}" target="{life_ids[t]}">'
                f'<mxGeometry relative="1" as="geometry"/></mxCell>')

    cells = d.back + life_cells + d.cells + edge_cells
    return shift_right(cells)


def shift_right(cells: list[str], margin: float = 20) -> list[str]:
    """Move everything right so nothing starts left of ``margin``."""
    pat = re.compile(r'(<mxGeometry x="|<mxPoint x=")(-?[\d.]+)')
    xs = [float(m.group(2)) for c in cells for m in pat.finditer(c)]
    dx = margin - min(xs) if xs and min(xs) < margin else 0
    if not dx:
        return cells
    return [pat.sub(lambda m: f"{m.group(1)}{float(m.group(2)) + dx:.0f}", c) for c in cells]


def parse_flow(src: str) -> list[str]:
    """flowchart LR with A["..."] -->|label| B["..."] edges, laid out in a row."""
    nodes: dict[str, str] = {}
    edges = []
    for l in src.splitlines()[1:]:
        l = l.strip()
        m = re.match(r'^(\w+)(?:\["(.*?)"\])?\s*-->\|"?(.*?)"?\|\s*(\w+)(?:\["(.*?)"\])?$', l)
        if not m:
            continue
        a, al, lab, b, bl = m.groups()
        if al:
            nodes[a] = al
        if bl:
            nodes[b] = bl
        nodes.setdefault(a, a); nodes.setdefault(b, b)
        edges.append((a, b, lab))
    cells, ids, x = [], {}, 40
    for i, (k, lab) in enumerate(nodes.items()):
        w = max(label_w(lab) + 30, 140)
        h = len(lines_of(lab)) * ROW + 24
        cid = f"f{i}"
        ids[k] = cid
        cells.append(
            f'<mxCell id="{cid}" value="{esc(lab)}" style="rounded=1;whiteSpace=wrap;html=1;'
            f'fillColor=#dae8fc;strokeColor=#6c8ebf;fontSize=11;" vertex="1" parent="1">'
            f'<mxGeometry x="{x:.0f}" y="60" width="{w:.0f}" height="{h}" as="geometry"/></mxCell>')
        x += w + 150
    for j, (a, b, lab) in enumerate(edges):
        cells.append(
            f'<mxCell id="e{j}" value="{esc(lab)}" style="endArrow=block;endFill=1;html=1;fontSize=11;'
            f'labelBackgroundColor=#ffffff;" edge="1" parent="1" source="{ids[a]}" target="{ids[b]}">'
            f'<mxGeometry relative="1" as="geometry"/></mxCell>')
    return cells


def convert(md_path: str, out_path: str) -> int:
    text = open(md_path, encoding="utf-8").read()
    pages = []
    heading = os.path.splitext(os.path.basename(md_path))[0]
    used = {}
    for m in re.finditer(r"^## ([^\n]*)$|^```mermaid\n(.*?)^```", text, re.M | re.S):
        if m.group(1):
            heading = m.group(1).strip()
            continue
        src = m.group(2)
        name = heading
        used[name] = used.get(name, 0) + 1
        if used[name] > 1:
            name = f"{name} ({used[name]})"
        first = src.strip().splitlines()[0]
        if first.startswith("sequenceDiagram"):
            cells = parse_seq(src, name)
        elif first.startswith("flowchart"):
            cells = parse_flow(src)
        else:
            continue
        pages.append((name, cells))
    out = ['<mxfile host="drawio" version="24.7.17">']
    for i, (name, cells) in enumerate(pages):
        out.append(f'<diagram id="p{i}" name="{html.escape(name, quote=True)}">'
                   '<mxGraphModel dx="1400" dy="900" grid="1" gridSize="10" guides="1" tooltips="1" '
                   'connect="1" arrows="1" fold="1" page="0" pageScale="1" math="0" shadow="0">'
                   '<root><mxCell id="0"/><mxCell id="1" parent="0"/>')
        out.extend(cells)
        out.append("</root></mxGraphModel></diagram>")
    out.append("</mxfile>")
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(out))
    return len(pages)


if __name__ == "__main__":
    for path in sys.argv[1:]:
        dst = os.path.splitext(path)[0] + ".drawio"
        print(f"{dst}: {convert(path, dst)} pages")
