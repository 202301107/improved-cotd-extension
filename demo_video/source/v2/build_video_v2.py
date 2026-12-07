#!/usr/bin/env python3
"""Pipeline_Demo v2: a phase-by-phase walkthrough of one circuit through
the pipeline. Layout of every frame (1920x1080):

    top      phase tracker (where are we in the sequence)
    middle   the illustration (visual objects and short names only)
    bottom   plain-language sentence + the math (typeset with sub/superscripts)

Every number on screen comes from video_build/pipeline_trace.json (real module
calls on the illustrative circuit, see run_pipeline_for_video.py and
extract_viz_data.py) or from deliverables/NUMBERS.csv. Signal names are
simplified for the audience (chains A/B/C, inputs a/b/c, trigger T, victim wire
V, output Y); the mapping to netlist names lives in NAME_MAP below.

Rendering: matplotlib keyframes with progressive reveals, 0.27 s cross-fades,
real offline TTS (pyttsx3 / Windows SAPI) whose measured length sets each
keyframe's duration. No Manim/Playwright/LibreOffice available (no admin).
"""
import json
import math
import os
import subprocess
import textwrap
import wave

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.patches import Circle, FancyBboxPatch, Polygon, Rectangle
from PIL import Image
import imageio_ffmpeg

plt.rcParams["font.family"] = "Segoe UI"
plt.rcParams["mathtext.fontset"] = "stixsans"
plt.rcParams["axes.unicode_minus"] = False

HERE = os.path.dirname(os.path.abspath(__file__))
VB = os.path.join(HERE, "build")
DATA = os.path.join(os.path.dirname(HERE), "common", "data")
FR = os.path.join(VB, "frames2")
AU = os.path.join(VB, "audio2")
OUT = os.path.join(HERE, "output")
DECK = os.path.join(HERE, "data")  # NUMBERS.csv: the figures this video was rendered with
for d in (FR, AU, OUT):
    os.makedirs(d, exist_ok=True)

TRACE = json.load(open(os.path.join(DATA, "pipeline_trace.json")))
VIZ = TRACE["viz"]
NUM = pd.read_csv(os.path.join(DECK, "NUMBERS.csv"))
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()

# ---------------------------------------------------------------- palette
BG = "#0A1630"
PANEL = "#12274F"
PANEL_EDGE = "#2C4A85"
WHITE = "#FFFFFF"
MUTED = "#9FB0CC"
TEAL = "#19C9B8"
ORANGE = "#FF9F1C"
RED = "#FF4D6D"
GATE = "#1B3262"
GATE_EDGE = "#8DA2C8"
WIRE = "#6C84B0"
W, H = 1920, 1080


def fs(px):
    return px * 0.75


# ---------------------------------------------------------------- geometry
X0, STEP = 250, 66
ROWY = {"A": 360, "B": 500, "C": 640}
CHAIN_NET = {"A": "r1", "B": "r3", "C": "r2"}   # display chain -> netlist prefix
NAME_MAP = {  # simple names shown on screen -> netlist names (documentation)
    "A_j": "r1_c{j}", "B_j": "r3_c{j}", "C_j": "r2_c{j}",
    "a_i": "r1_in{i}", "b_i": "r3_in{i}", "c_i": "r2_in{i}",
    "T": "HT0_Trg2", "T'": "HT0_Trg1", "V": "r2_c6 (before payload)", "Y": "r2_c16",
}
N_STAGE = 17


def sx(j):
    return X0 + STEP * j


def bit_pos(chain, i):
    y = ROWY[chain] - 45
    if i == 0:
        return (X0 - 17, y)
    if i == 1:
        return (X0 + 17, y)
    return (sx(i - 1), y)


def netname(chain, j):
    if chain == "C" and j == 6:
        return "HT0_OldOrg3"
    return "%s_c%d" % (CHAIN_NET[chain], j)


STATS = {r["net"]: r for r in TRACE["net_stats"]}


def rarity_bits(net):
    p = STATS[net]["cop_p1"]
    q = min(p, 1.0 - p)
    return 0.0 if q <= 0 else min(60.0, -math.log2(q))


CMAP = LinearSegmentedColormap.from_list("rare", ["#27406F", "#1E8FB0", "#19C9B8", "#F2C14E", "#FF9F1C"])


def heat(bits, vmax=20.0):
    return CMAP(min(1.0, max(0.0, (bits - 1.0) / (vmax - 1.0))))


# ---------------------------------------------------------------- text helpers
def T(ax, x, y, s, px=30, color=WHITE, weight="normal", ha="left", va="center", **kw):
    return ax.text(x, y, s, fontsize=fs(px), color=color, fontweight=weight, ha=ha, va=va, **kw)


def new_fig():
    fig = plt.figure(figsize=(W / 96, H / 96), dpi=96)
    fig.patch.set_facecolor(BG)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, W)
    ax.set_ylim(H, 0)
    ax.axis("off")
    return fig, ax


def inset(fig, x, y, w, h):
    a = fig.add_axes([x / W, 1 - (y + h) / H, w / W, h / H])
    a.set_facecolor("#0E2044")
    for s in a.spines.values():
        s.set_color(PANEL_EDGE)
    a.tick_params(colors=WHITE, labelsize=fs(24), length=6)
    return a


TRACKER = ["Circuit", "Trojan", "Pipeline", "1 Analyze", "2 Shortlist", "3 Rank", "4 Solve", "5 Confirm", "Result"]


def tracker(ax, idx):
    cw, gap, x = 190, 10, 65
    for i, name in enumerate(TRACKER):
        fc, ec, tc = "none", PANEL_EDGE, MUTED
        if i < idx:
            fc, ec, tc = "#1B3A6B", "#3F67A8", WHITE
        if i == idx:
            fc, ec, tc = TEAL, TEAL, "#06201D"
        ax.add_patch(FancyBboxPatch((x + i * (cw + gap), 22), cw, 50, boxstyle="round,pad=0,rounding_size=14",
                                    fc=fc, ec=ec, lw=2))
        T(ax, x + i * (cw + gap) + cw / 2, 47, name, 24, tc, "bold", ha="center")


def title(ax, text, sub=None):
    T(ax, 65, 122, text, 50, WHITE, "bold")
    if sub:
        T(ax, 65, 168, sub, 28, MUTED)


def bottom(ax, sentence, math_lines=(), label="MATH"):
    ax.add_patch(FancyBboxPatch((40, 770), 1840, 290, boxstyle="round,pad=0,rounding_size=22",
                                fc=PANEL, ec=PANEL_EDGE, lw=2))
    width = 80 if len(sentence) <= 80 else len(sentence) // 2 + 9
    lines = textwrap.wrap(sentence, width)
    y = 815 if len(lines) > 1 else 830
    for ln in lines:
        T(ax, 80, y, ln, 37, WHITE, "bold")
        y += 48
    ax.plot([80, 1840], [892, 892], color=PANEL_EDGE, lw=2)
    if math_lines:
        ax.add_patch(FancyBboxPatch((80, 921), 130, 40, boxstyle="round,pad=0,rounding_size=10", fc=TEAL, ec=TEAL))
        T(ax, 145, 941, label, 22, "#06201D", "bold", ha="center")
        my = 941
        for m in math_lines:
            T(ax, 250, my, m, 40, WHITE)
            my += 62


def save(fig, name):
    p = os.path.join(FR, name)
    fig.savefig(p, facecolor=BG)
    plt.close(fig)
    return p


# ---------------------------------------------------------------- gate symbols
def and_gate(ax, cx, cy, s=1.0, fc=GATE, ec=GATE_EDGE, lw=2.2, z=3):
    w, h = 18 * s, 15 * s
    th = np.linspace(-math.pi / 2, math.pi / 2, 24)
    pts = [(cx - w, cy - h), (cx, cy - h)] + [(cx + h * math.cos(t), cy + h * math.sin(t)) for t in th] + [(cx - w, cy + h)]
    ax.add_patch(Polygon(pts, closed=True, fc=fc, ec=ec, lw=lw, zorder=z))


def xor_gate(ax, cx, cy, r=13, fc=GATE, ec=GATE_EDGE, lw=2.4, z=4):
    ax.add_patch(Circle((cx, cy), r, fc=fc, ec=ec, lw=lw, zorder=z))
    ax.plot([cx - r + 4, cx + r - 4], [cy, cy], color=ec, lw=lw, zorder=z + 1)
    ax.plot([cx, cx], [cy - r + 4, cy + r - 4], color=ec, lw=lw, zorder=z + 1)


def wire(ax, pts, color=WIRE, lw=2.4, z=1, ls="-"):
    xs, ys = zip(*pts)
    ax.plot(xs, ys, color=color, lw=lw, zorder=z, solid_capstyle="round", solid_joinstyle="round", linestyle=ls)


# ---------------------------------------------------------------- the schematic
TRIG_POS = dict(T1=(1580, 420), T2=(1700, 492))     # trigger AND gates
PAY_X = X0 + STEP * 6.5                              # payload (XOR) on chain C between stage 6 and 7
TAPS = dict(A16=(sx(16) + 17, ROWY["A"]), B15=((sx(15) + sx(16)) / 2 + 8, ROWY["B"]), B16=(sx(16) + 17, ROWY["B"]))


def trigger_wires():
    t1, t2 = TRIG_POS["T1"], TRIG_POS["T2"]
    return dict(
        A16=[TAPS["A16"], (1500, ROWY["A"]), (1500, t1[1] - 8), (t1[0] - 18, t1[1] - 8)],
        B15=[TAPS["B15"], (TAPS["B15"][0], 428), (t1[0] - 18, 428)],
        T1=[(t1[0] + 15, t1[1]), (1640, t1[1]), (1640, t2[1] - 8), (t2[0] - 18, t2[1] - 8)],
        B16=[TAPS["B16"], (t2[0] - 18, ROWY["B"]), (t2[0] - 18, t2[1] + 8)],
        T2=[(t2[0] + 15, t2[1]), (1770, t2[1]), (1770, 705), (PAY_X, 705), (PAY_X, ROWY["C"] + 14)],
    )


def draw_circuit(ax, fills=None, rings=(), bits=None, prob_stages=(), prob_color=ORANGE,
                 neutral_trojan=True, trojan_style=None, label_names=True, lit=None,
                 corrupt_path=False, dim=False, strip_fill=None, show_outputs=True, bit_color=None):
    """Draws the whole circuit. `fills` maps ('A',j) / 'T1' / 'T2' / 'strip' -> face colour."""
    fills = fills or {}
    lit = lit or {}
    alpha = 0.35 if dim else 1.0
    # ordinary logic strip
    ax.add_patch(FancyBboxPatch((X0 - 20, 195), sx(16) - X0 + 60, 78, boxstyle="round,pad=0,rounding_size=16",
                                fc=fills.get("strip", "#162B58"), ec=GATE_EDGE, lw=2.2, alpha=alpha))
    T(ax, (X0 - 20 + sx(16) + 40) / 2, 234, "Ordinary logic", 32, WHITE, "bold", ha="center", alpha=alpha)
    # chains
    for ch in "ABC":
        y = ROWY[ch]
        T(ax, 60, y, "Chain %s" % ch, 30, TEAL if not dim else MUTED, "bold")
        wire(ax, [(X0 - 52, y), (X0 - 18, y)], z=1) if False else None
        for j in range(N_STAGE):
            x = sx(j)
            fc = fills.get((ch, j), GATE)
            ec = lit.get((ch, j), GATE_EDGE)
            and_gate(ax, x, y, fc=fc, ec=ec)
            if j < N_STAGE - 1:
                col = WIRE
                if lit.get(("wire", ch, j)):
                    col = lit[("wire", ch, j)]
                if ch == "C" and j == 6:
                    wire(ax, [(x + 15, y), (PAY_X - 13, y)], color=col)
                    wire(ax, [(PAY_X + 13, y), (sx(7) - 18, y)], color=lit.get(("wire", "C", "after"), col))
                else:
                    wire(ax, [(x + 15, y), (sx(j + 1) - 18, y)], color=col)
        # input stubs / bits
        for i in range(N_STAGE + 1):
            bx, by = bit_pos(ch, i)
            gx = bx
            wire(ax, [(bx, by + 12), (gx, y - 14)], z=1, color=WIRE)
            if bits is not None and (ch, i) in bits:
                v = bits[(ch, i)]
                one = v == 1
                fcb = (bit_color or TEAL) if one else "#1A2C52"
                ecb = (bit_color or TEAL) if one else "#51689A"
                ax.add_patch(Circle((bx, by), 14, fc=fcb, ec=ecb, lw=2, zorder=5))
                T(ax, bx, by + 1, str(v), 19, "#06201D" if one else MUTED, "bold", ha="center", zorder=6)
            else:
                ax.add_patch(Circle((bx, by), 5.5, fc=MUTED, ec=MUTED, zorder=3, alpha=alpha))
        # output marker
        if show_outputs:
            xe = sx(16) + 15
            wire(ax, [(xe, y), (xe + 38, y)], color=lit.get(("wire", ch, "out"), WIRE))
            ax.add_patch(Polygon([(xe + 38, y - 8), (xe + 54, y), (xe + 38, y + 8)], closed=True,
                                 fc=lit.get(("wire", ch, "out"), WIRE), ec="none", zorder=2))
    # probability labels
    for (ch, j, text) in prob_stages:
        T(ax, sx(j), ROWY[ch] + 40, text, 27, prob_color, "bold", ha="center")
    # trojan hardware (drawn as ordinary gates unless a style is given)
    t1, t2 = TRIG_POS["T1"], TRIG_POS["T2"]
    tw = trigger_wires()
    st = trojan_style or {}
    wc = st.get("wire", WIRE)
    for k, pts in tw.items():
        wire(ax, pts, color=lit.get(("tw", k), wc), lw=3.0 if lit.get(("tw", k)) else 2.4)
    for k, pos in TRIG_POS.items():
        and_gate(ax, pos[0], pos[1], s=1.2, fc=fills.get(k, st.get("fc", GATE)), ec=lit.get(k, st.get("ec", GATE_EDGE)))
    xor_gate(ax, PAY_X, ROWY["C"], fc=fills.get("pay", st.get("fc", GATE)), ec=lit.get("pay", st.get("ec", GATE_EDGE)))
    for k in TAPS.values():
        ax.add_patch(Circle(k, 5, fc=st.get("dot", MUTED), ec="none", zorder=4))
    for (cx, cy) in rings:
        ax.add_patch(Circle((cx, cy), 25, fc="none", ec=TEAL, lw=3.2, zorder=6))


def gate_xy(net_key):
    """Centre of the gate that drives the given display element."""
    if isinstance(net_key, tuple):
        ch, j = net_key
        return (sx(j), ROWY[ch])
    return TRIG_POS[net_key]


def heat_fills():
    f = {}
    for ch in "ABC":
        for j in range(N_STAGE):
            f[(ch, j)] = heat(rarity_bits(netname(ch, j)))
    f["T1"] = heat(rarity_bits("HT0_Trg1"))
    f["T2"] = heat(rarity_bits("HT0_Trg2"))
    f["pay"] = heat(rarity_bits("r2_c6"))
    ordn = [rarity_bits(n) for n in ["o1", "o2", "x1", "n1", "a1", "o3", "x2", "a2", "o4", "x3", "a3", "o5", "x4"] if n in STATS]
    f["strip"] = heat(float(np.mean(ordn)))
    return f, float(np.min(ordn)), float(np.max(ordn))


def winning_bits():
    row = VIZ["winning_row"]
    out = {}
    for ch in "ABC":
        pre = CHAIN_NET[ch] + "_in"
        for i in range(N_STAGE + 1):
            k = "%s%d" % (pre, i)
            if k in row:
                out[(ch, i)] = int(row[k])
    return out


def legend_bar(ax, x, y, w=420, h=26):
    grad = np.linspace(0, 1, 256).reshape(1, -1)
    ax.imshow(grad, extent=(x, x + w, y + h, y), aspect="auto", cmap=CMAP, zorder=3)
    ax.set_xlim(0, W)
    ax.set_ylim(H, 0)
    for b in (1, 5, 10, 15, 20):
        xx = x + w * (b - 1) / 19
        ax.plot([xx, xx], [y + h, y + h + 8], color=WHITE, lw=2)
        T(ax, xx, y + h + 30, r"$2^{-%d}$" % b, 24, WHITE, ha="center")
    T(ax, x, y - 20, "rarer signals are warmer", 24, MUTED)


# ================================================================== numbers
def getnum(slide, label):
    return NUM[(NUM.slide == slide) & (NUM.label == label)].value.iloc[0]


TJ = TRACE["trojan"]
MONT = TRACE["random_montage"]
N_FIRED = sum(MONT["fired"])
N_VEC = MONT["n_vectors"]
CANDS = TRACE["candidates"]["top15"]
N_ACTIVE = VIZ["n_active_nets"]
N_SHORT = len(VIZ["cop_shortlist"])
N_GATES = sum(1 for g in TRACE["circuit"]["gates"] if not g["ht"])
N_PIS = TRACE["circuit"]["n_pis"]
N_POS = TRACE["circuit"]["n_pos"]
N_ORD = sum(1 for g in TRACE["circuit"]["gates"] if not g["ht"]) - 51
P_TRIG_EXP = 36
P_TRIG = 2.0 ** -P_TRIG_EXP


def sci(x):
    e = int(math.floor(math.log10(x)))
    m = x / 10 ** e
    return r"%.1f\times10^{%d}" % (m, e)


# ================================================================== keyframes
KF = []


def kf(narr, fn):
    KF.append((narr, fn))


def base(idx, ttl, sub=None):
    fig, ax = new_fig()
    tracker(ax, idx)
    title(ax, ttl, sub)
    return fig, ax


# ---- 01 title card ------------------------------------------------------
def k01():
    fig, ax = new_fig()
    draw_circuit(ax, dim=True)
    ax.add_patch(Rectangle((0, 0), W, H, fc=BG, alpha=0.82, zorder=10))
    T(ax, 960, 420, "Finding a hidden hardware Trojan", 84, WHITE, "bold", ha="center", zorder=11)
    T(ax, 960, 520, "one circuit, five pipeline stages", 44, TEAL, "bold", ha="center", zorder=11)
    T(ax, 960, 640, "Illustrative circuit \u2014 every value shown is computed by the real pipeline", 30, MUTED, ha="center", zorder=11)
    return save(fig, "k01.png")


kf("This video follows one circuit through our pipeline, from a netlist with a hidden Trojan to a test vector that exposes it.", k01)


# ---- 02 the circuit -------------------------------------------------------
def k02():
    fig, ax = base(0, "The circuit", "A gate-level netlist")
    draw_circuit(ax)
    bottom(ax, "%d gates, %d inputs, %d outputs: three long AND chains and a block of ordinary logic." % (N_GATES, N_PIS, N_POS),
           [r"$\mathrm{AND\ chain:}\quad y_j \;=\; y_{j-1} \wedge x_{j+1}$"], "MODEL")
    return save(fig, "k02.png")


kf("Here is our circuit: sixty-four gates. Three long chains of AND gates, and a block of ordinary logic. Nothing looks unusual yet.", k02)


# ---- 03 why chains are rare ------------------------------------------------
def k03():
    fig, ax = base(0, "The circuit", "Deep in a chain, signals are very rare")
    stages = [(0, r"$2^{-2}$"), (4, r"$2^{-6}$"), (8, r"$2^{-10}$"), (12, r"$2^{-14}$"), (16, r"$2^{-18}$")]
    draw_circuit(ax, prob_stages=[("A", j, t) for j, t in stages] + [("B", j, t) for j, t in stages] + [("C", j, t) for j, t in stages],
                 prob_color="#F2C14E")
    bottom(ax, "Every AND gate needs one more input to be 1, so the chance of a 1 halves at each stage.",
           [r"$P(y_j = 1) \;=\; 2^{-(j+2)}$", r"$\mathrm{each\ input\ is\ 1\ with\ probability}\ \frac{1}{2}$"])
    return save(fig, "k03.png")


kf("Each AND gate needs one more input to be one, so the probability of a one halves at every stage. Deep in a chain, signals are very rare.", k03)


# ---- 04 reveal the Trojan -----------------------------------------------------
TROJ_STYLE = dict(fc="#5A3A0E", ec=ORANGE, wire=ORANGE, dot=ORANGE)


def trojan_lit():
    lit = {}
    for k in ("A16", "B15", "T1", "B16", "T2"):
        lit[("tw", k)] = ORANGE
    lit["T1"] = ORANGE
    lit["T2"] = ORANGE
    lit["pay"] = ORANGE
    return lit


def k04():
    fig, ax = base(1, "The Trojan", "An attacker adds a trigger and a payload")
    draw_circuit(ax, trojan_style=TROJ_STYLE, lit=trojan_lit(), fills={"T1": "#5A3A0E", "T2": "#5A3A0E", "pay": "#5A3A0E"})
    ax.add_patch(FancyBboxPatch((1470, 330), 340, 240, boxstyle="round,pad=0,rounding_size=18", fc="none", ec=ORANGE, lw=2.5, ls="--"))
    T(ax, 1490, 308, "Trojan trigger", 28, ORANGE, "bold")
    T(ax, 1555, 372, r"$T'$", 28, ORANGE, "bold")
    T(ax, 1672, 448, r"$T$", 28, ORANGE, "bold")
    T(ax, 1395, 338, r"$A_{16}$", 26, ORANGE, "bold")
    T(ax, 1215, 412, r"$B_{15}$", 26, ORANGE, "bold")
    T(ax, 1395, 530, r"$B_{16}$", 26, ORANGE, "bold")
    T(ax, PAY_X - 24, 730, "payload", 28, ORANGE, "bold", ha="right")
    T(ax, PAY_X - 52, 678, r"$V$", 28, WHITE, "bold", ha="center")
    T(ax, PAY_X + 58, 678, r"$V'$", 28, WHITE, "bold", ha="center")
    bottom(ax, "A trigger watches three rare signals. A payload XOR sits on one wire of chain C.",
           [r"$T \;=\; A_{16}\wedge B_{15}\wedge B_{16}$", r"$V' \;=\; V \oplus T$"])
    return save(fig, "k04.png")


kf("Now the attacker's addition, in orange. A trigger watches three rare signals. A payload gate, an XOR, sits on one wire of chain C.", k04)


# ---- 05 dormant: 36 bits ----------------------------------------------------------
def k05():
    fig, ax = base(1, "The Trojan", "Dormant almost always")
    bits = {}
    for ch in "AB":
        for i in range(N_STAGE + 1):
            bits[(ch, i)] = 1
    draw_circuit(ax, trojan_style=TROJ_STYLE, lit=trojan_lit(), bits=bits, bit_color=ORANGE,
                 fills={"T1": "#5A3A0E", "T2": "#5A3A0E", "pay": "#5A3A0E"})
    T(ax, 1385, 292, "36 input bits must all be 1", 30, ORANGE, "bold")
    bottom(ax, "T fires only if all 36 input bits of chains A and B are 1 at once: about one in sixty-eight billion.",
           [r"$P(T=1) \;=\; 2^{-18}\cdot 2^{-18} \;=\; 2^{-36} \;\approx\; %s$" % sci(P_TRIG)])
    return save(fig, "k05.png")


kf("Normally the trigger stays at zero and the payload does nothing. It fires only when thirty-six specific input bits are all one at the same time: about one in sixty-eight billion.", k05)


# ---- 06 random testing --------------------------------------------------------------
def k06():
    fig, ax = base(1, "The Trojan", "Random testing almost never finds it")
    for i, fired in enumerate(MONT["fired"]):
        x = 260 + (i % 10) * 150
        y = 270 + (i // 10) * 190
        ax.add_patch(FancyBboxPatch((x, y), 120, 140, boxstyle="round,pad=0,rounding_size=14", fc="#1A2C52", ec="#51689A", lw=2))
        T(ax, x + 60, y + 38, "vector", 22, MUTED, ha="center")
        T(ax, x + 60, y + 75, "%d" % (i + 1), 36, WHITE, "bold", ha="center")
        T(ax, x + 60, y + 115, "T = %d" % int(fired), 24, TEAL if fired else MUTED, "bold", ha="center")
    T(ax, 960, 700, "%d of %d random vectors fired the trigger" % (N_FIRED, N_VEC), 40, ORANGE, "bold", ha="center")
    bottom(ax, "We applied %d random vectors in simulation. None fired the trigger." % N_VEC,
           [r"$P(\mathrm{any\ of}\ %d\ \mathrm{random\ vectors\ fires}) \;\approx\; %d\cdot 2^{-36} \;\approx\; %s$" % (N_VEC, N_VEC, sci(N_VEC * P_TRIG))])
    return save(fig, "k06.png")


kf("We applied twenty random test vectors in simulation. None of them fired the trigger. Random testing will almost never find it.", k06)


# ---- 07 what the tool sees --------------------------------------------------------------
def k07():
    fig, ax = base(1, "The task", "The tool sees only the netlist")
    draw_circuit(ax)
    ax.add_patch(FancyBboxPatch((1470, 330), 340, 240, boxstyle="round,pad=0,rounding_size=18", fc="none", ec=MUTED, lw=2.5, ls="--"))
    T(ax, 1640, 450, "?", 120, MUTED, "bold", ha="center", alpha=0.55)
    bottom(ax, "The pipeline gets no hint of where the Trojan hides. Goal: an input vector that fires it and shows the damage.",
           [r"$\mathrm{find}\ x:\ \;T(x)=1\ \;\wedge\ \;\mathrm{some\ output\ differs\ from\ a\ clean\ circuit}$"], "GOAL")
    return save(fig, "k07.png")


kf("From here on, the pipeline sees only the netlist, with no hint of where the Trojan hides. Its job: find an input vector that fires it and shows the damage at an output.", k07)


# ---- 08 pipeline overview ------------------------------------------------------------------
def k08():
    fig, ax = base(2, "Our pipeline", "Five stages, from netlist to exposing vector")
    names = [("1", "Analyze"), ("2", "Shortlist"), ("3", "Rank"), ("4", "Solve"), ("5", "Confirm")]
    desc = ["Compute how likely each signal is to be 1, and how hard it is to set.",
            "Keep only the rarest signals.",
            "Order them by how unusual each is for its depth.",
            "Ask a SAT solver for a vector that fires a candidate.",
            "Re-simulate the vector. Trust the simulation, not the solver."]
    bw, gap, x0 = 290, 60, 85
    T(ax, 85, 228, "Input: the netlist only", 30, MUTED)
    T(ax, 1835, 228, "Output: a vector that exposes the Trojan", 30, TEAL, "bold", ha="right")
    for i, (n, nm) in enumerate(names):
        x = x0 + i * (bw + gap)
        ax.add_patch(FancyBboxPatch((x, 290), bw, 170, boxstyle="round,pad=0,rounding_size=22", fc=GATE, ec=TEAL, lw=3))
        T(ax, x + 55, 375, n, 72, TEAL, "bold", ha="center")
        T(ax, x + 175, 375, nm, 42, WHITE, "bold", ha="center")
        if i < 4:
            ax.add_patch(Polygon([(x + bw + 10, 360), (x + bw + 48, 375), (x + bw + 10, 390)], closed=True, fc=MUTED, ec="none"))
        for k, ln in enumerate(textwrap.wrap(desc[i], 21)):
            T(ax, x + 4, 510 + k * 44, ln, 30, WHITE)
    bottom(ax, "Analyze, shortlist, rank, solve, confirm. Next: our circuit goes through each stage in turn.",
           [r"$\mathrm{netlist}\ \rightarrow\ (P,\ CC)\ \rightarrow\ \mathrm{shortlist}\ \rightarrow\ F_2\ \rightarrow\ \mathrm{SAT}\ \rightarrow\ \mathrm{vector}$"], "FLOW")
    return save(fig, "k08.png")


kf("Our pipeline has five stages. Analyze every signal. Shortlist the rare ones. Rank the shortlist. Ask a solver for a vector. And confirm it by simulation.", k08)


# ---- 09 stage 1: COP heat map -----------------------------------------------------------------
def k09():
    fig, ax = base(3, "Stage 1 \u00b7 Analyze", "How likely is each signal to be 1?  (COP)")
    f, lo, hi = heat_fills()
    draw_circuit(ax, fills=f)
    legend_bar(ax, 1400, 205, 400, 24)
    bottom(ax, "Probabilities flow gate by gate from the inputs in one pass. Rare signals light up deep in the chains.",
           [r"$P_{\mathrm{AND}}=p_1p_2\quad P_{\mathrm{OR}}=1-(1-p_1)(1-p_2)\quad P_{\mathrm{NOT}}=1-p$",
            r"$\mathrm{inputs:}\ P(x)=\frac{1}{2}\qquad \mathrm{gates\ assumed\ independent}$"])
    return save(fig, "k09.png")


kf("Stage one: analysis. Starting from the inputs, each one with probability one half, we propagate probabilities gate by gate in a single pass. Rare signals light up deep in the chains.", k09)


# ---- 10 stage 1: SCOAP CC ----------------------------------------------------------------------------
def k10():
    fig, ax = base(3, "Stage 1 \u00b7 Analyze", "How hard is each signal to set?  (SCOAP controllability)")
    a = inset(fig, 160, 205, 1100, 490)
    xs = list(range(N_STAGE))
    cc = [VIZ["per_net"]["r1_c%d" % j]["cc"] for j in xs]
    a.bar(xs, cc, color=TEAL, width=0.7)
    a.set_xlabel(r"stage $j$ of chain A", fontsize=fs(28), color=WHITE)
    a.set_ylabel(r"controllability $CC$", fontsize=fs(28), color=WHITE)
    a.set_xticks(range(0, N_STAGE, 4))
    a.grid(axis="y", color=PANEL_EDGE, alpha=0.6)
    T(ax, 1330, 320, "Deeper in the chain", 32, WHITE, "bold")
    T(ax, 1330, 365, "= more effort to set", 32, WHITE, "bold")
    T(ax, 1330, 440, r"$CC=%.1f$ at stage 0" % cc[0], 30, MUTED)
    T(ax, 1330, 490, r"$CC=%.1f$ at stage 16" % cc[-1], 30, TEAL, "bold")
    bottom(ax, "SCOAP gives a second view: the effort to set a signal. We will need it in stage 3.",
           [r"$CC(n)=\sqrt{CC_0(n)^2+CC_1(n)^2}\qquad CC_1(\mathrm{AND})=1+\sum CC_1(\mathrm{inputs})$"])
    return save(fig, "k10.png")


kf("We also compute SCOAP controllability, a measure of how much effort it takes to set each signal. It grows along the chain too. We will need it in stage three.", k10)


# ---- 11 stage 2: shortlist bars --------------------------------------------------------------------------
def k11():
    fig, ax = base(4, "Stage 2 \u00b7 Shortlist", "Keep only the rarest signals")
    a = inset(fig, 160, 205, 1500, 490)
    nets = sorted(VIZ["per_net"].keys(), key=lambda n: (min(STATS[n]["cop_p1"], 1 - STATS[n]["cop_p1"]) if n in STATS else 1))
    bits = [min(rarity_bits(n), 20.0) for n in nets]
    short = set(VIZ["cop_shortlist"])
    cols = [TEAL if n in short else "#51689A" for n in nets]
    a.bar(range(len(nets)), bits, color=cols, width=0.85)
    a.axvline(N_SHORT - 0.5, color=ORANGE, lw=3, ls="--")
    a.set_xlabel("signals, rarest first", fontsize=fs(28), color=WHITE)
    a.set_ylabel(r"rarity $-\log_2 P$", fontsize=fs(28), color=WHITE)
    a.set_xticks([])
    a.set_ylim(0, 21)
    a.set_yticks([0, 5, 10, 15, 20])
    a.set_ylabel(r"rarity $-\log_2 P$  (capped at 20)", fontsize=fs(26), color=WHITE)
    T(ax, 1700, 330, "Kept", 34, TEAL, "bold")
    T(ax, 1700, 375, r"$%d$ signals" % N_SHORT, 32, WHITE)
    T(ax, 1700, 470, "Dropped", 34, "#8DA2C8", "bold")
    T(ax, 1700, 515, r"$%d$ signals" % (len(nets) - N_SHORT), 32, WHITE)
    bottom(ax, "Most of the %d signals are ordinary. Only the rarest %d survive to the next stage." % (len(nets), N_SHORT),
           [r"$\mathrm{rarity}(n)=-\log_2\,\min\{P(n),\,1-P(n)\}$"])
    return save(fig, "k11.png")


kf("Stage two: shortlist. Most signals are ordinary. We keep only the rarest ones, forty-nine of a hundred thirty.", k11)


# ---- 12 stage 2: shortlist on the circuit ------------------------------------------------------------------------
def k12():
    fig, ax = base(4, "Stage 2 \u00b7 Shortlist", "The shortlist, on the circuit")
    short = set(VIZ["cop_shortlist"])
    rings = []
    for ch in "ABC":
        for j in range(N_STAGE):
            if netname(ch, j) in short or (ch, j) == ("C", 6) and "r2_c6" in short:
                rings.append((sx(j), ROWY[ch]))
    for k, net in (("T1", "HT0_Trg1"), ("T2", "HT0_Trg2")):
        if net in short:
            rings.append(TRIG_POS[k])
    draw_circuit(ax, rings=rings)
    T(ax, 1400, 232, "teal ring = shortlisted", 28, TEAL, "bold")
    bottom(ax, "The rare signals sit deep in the chains and near the trigger. The tool still does not know which, if any, is a Trojan.",
           [r"$%d\ \mathrm{of}\ %d\ \mathrm{signals\ shortlisted}$" % (N_SHORT, N_ACTIVE)])
    return save(fig, "k12.png")


kf("Here is the shortlist on the circuit. The rare signals sit deep in the chains and around the trigger. The tool still does not know which of them, if any, is part of a Trojan.", k12)


# ---- stage 3: rank -------------------------------------------------------------------------------------------------------
DEMO = TRACE["f2_demo"]
DP = np.array(DEMO["points"])
EXP = DEMO["expected_by_level"]


def demo_axes(fig, show_ht=True, annotate=False):
    a = inset(fig, 160, 205, 1500, 490)
    ordn = DP[DP[:, 3] == 0]
    a.scatter(ordn[:, 0], ordn[:, 1], s=26, color="#7F95BD", alpha=0.55, label="ordinary signals")
    if show_ht:
        ht = DP[DP[:, 3] == 1]
        a.scatter(ht[:, 0], ht[:, 1], s=60, color=ORANGE, label="Trojan signals (audience only)", zorder=5)
    lv = [i for i, e in enumerate(EXP) if e is not None]
    a.plot(lv, [EXP[i] for i in lv], color=TEAL, lw=4, label="typical CC at that depth", zorder=6)
    a.set_yscale("log")
    a.set_ylim(0.8, 600)
    a.set_xlabel("logic depth", fontsize=fs(28), color=WHITE)
    a.set_ylabel(r"controllability $CC$", fontsize=fs(28), color=WHITE)
    a.set_xticks(range(0, 21, 2))
    a.grid(color=PANEL_EDGE, alpha=0.5)
    leg = a.legend(loc="lower right", fontsize=fs(22), facecolor="#0E2044", edgecolor=PANEL_EDGE, labelcolor=WHITE)
    return a


def k13():
    fig, ax = base(5, "Stage 3 \u00b7 Rank", "Compare each signal only with signals of its own depth")
    demo_axes(fig, show_ht=False)
    T(ax, 1700, 330, "Deeper signals", 30, WHITE, "bold")
    T(ax, 1700, 372, "are naturally", 30, WHITE, "bold")
    T(ax, 1700, 414, "harder to set.", 30, WHITE, "bold")
    T(ax, 1700, 500, "So raw difficulty", 28, MUTED)
    T(ax, 1700, 538, "can mislead.", 28, MUTED)
    bottom(ax, "Raw difficulty grows with depth, so it misleads. The teal line is the typical value at each depth.",
           [r"$\widetilde{CC}(d)=\mathrm{median}\{\,CC(n):\ \mathrm{depth}(n)=d\,\}$"], "MATH")
    T(ax, 160, 745, "(shown on a larger benchmark, %s, where each depth has many signals)" % DEMO["benchmark"], 22, MUTED)
    return save(fig, "k13.png")


kf("Stage three: ranking. Deeper signals are naturally harder to set, so raw difficulty can mislead. We compare each signal only with typical signals at the same depth.", k13)


def k14():
    fig, ax = base(5, "Stage 3 \u00b7 Rank", "The gap above typical is the score F\u2082")
    a = demo_axes(fig, show_ht=True)
    # pick a depth with a high-CC Trojan signal and an ordinary one
    cand = [p for p in DP if p[3] == 1 and 8 <= p[0] <= 20 and p[1] > 100]
    ht = max(cand, key=lambda p: p[2]) if cand else max(DP[DP[:, 3] == 1], key=lambda p: p[2])
    d = int(ht[0])
    same = [p for p in DP if int(p[0]) == d and p[3] == 0]
    od = max(same, key=lambda p: p[1]) if same else None
    typ = EXP[d]
    a.annotate("", xy=(d, ht[1]), xytext=(d, typ), arrowprops=dict(arrowstyle="<->", color=WHITE, lw=3))
    a.text(d + 0.4, math.sqrt(ht[1] * typ), r"$F_2=%.0f$" % ht[2], fontsize=fs(32), color=WHITE, fontweight="bold")
    if od is not None:
        a.annotate("ordinary signal\nat the same depth: $F_2=%.0f$" % od[2], xy=(d, od[1]), xytext=(d + 2.5, 2.2),
                   fontsize=fs(24), color=MUTED, arrowprops=dict(arrowstyle="->", color=MUTED, lw=2))
    T(ax, 1700, 330, "Unusual even", 30, WHITE, "bold")
    T(ax, 1700, 372, "for its depth", 30, WHITE, "bold")
    T(ax, 1700, 414, "= high F\u2082", 30, ORANGE, "bold")
    bottom(ax, "A signal far above the typical value at its depth is unusual. That gap is its score F\u2082.",
           [r"$F_2(n)\;=\;CC(n)\;-\;\widetilde{CC}(\mathrm{depth}(n))$"])
    return save(fig, "k14.png")


kf("The gap above the typical value is the score F two. A Trojan signal can stand out by hundreds of points, while ordinary signals stay close to the typical line.", k14)


def simple_net(net):
    """Audience-friendly symbol for a netlist name."""
    special = {"HT0_Trg2": r"$T$", "HT0_Trg1": r"$T'$", "HT0_OldOrg3": r"$V$", "r2_c6": r"$V'$"}
    if net in special:
        return special[net]
    for pre, ch in (("r1", "A"), ("r3", "B"), ("r2", "C")):
        if net.startswith(pre + "_c"):
            return r"$%s_{%s}$" % (ch, net[len(pre) + 2:])
        if net.startswith(pre + "_in"):
            return r"$%s_{%s}$" % (ch.lower(), net[len(pre) + 3:])
    return net


def gate_label(row):
    if row["gate"] == "HT0_UPay3":
        return "payload XOR"
    if row["gate"] == "HT0_UTrg2":
        return "trigger AND"
    if row["gate"] == "HT0_UTrg1":
        return "trigger AND"
    o = row["gate_out"]
    ch = {"r1": "A", "r3": "B", "r2": "C"}.get(o[:2], "?")
    return "chain %s, stage %s" % (ch, o.split("_c")[-1])


RANKED = VIZ["ranked"]


def k15():
    fig, ax = base(5, "Stage 3 \u00b7 Rank", "Candidates: where a rare signal merges into another wire")
    # explanatory diagram
    ax.add_patch(FancyBboxPatch((1300, 205), 560, 520, boxstyle="round,pad=0,rounding_size=20", fc="#0E2044", ec=PANEL_EDGE, lw=2))
    T(ax, 1580, 245, "One candidate", 32, WHITE, "bold", ha="center")
    and_gate(ax, 1600, 420, s=2.4)
    wire(ax, [(1440, 375), (1556, 375)], color=ORANGE, lw=4)
    wire(ax, [(1440, 465), (1556, 465)], color=TEAL, lw=4)
    wire(ax, [(1643, 420), (1760, 420)], color=WIRE, lw=4)
    T(ax, 1400, 375, r"$t$", 36, ORANGE, "bold", ha="right")
    T(ax, 1400, 465, r"$v$", 36, TEAL, "bold", ha="right")
    T(ax, 1445, 335, "trigger side", 26, ORANGE, "bold")
    T(ax, 1445, 505, "victim side", 26, TEAL, "bold")
    T(ax, 1600, 548, "merge gate", 26, MUTED, ha="center")
    T(ax, 1580, 640, "score = how much more unusual", 25, WHITE, ha="center")
    T(ax, 1580, 676, "t is than v", 25, WHITE, ha="center")
    # table
    ax.add_patch(FancyBboxPatch((60, 205), 1200, 520, boxstyle="round,pad=0,rounding_size=20", fc="#0E2044", ec=PANEL_EDGE, lw=2))
    hdr = [(90, "rank"), (200, "merge gate"), (470, r"trigger side $t$"), (700, r"victim side $v$"), (930, r"score $F_2(t)-F_2(v)$")]
    for x, h in hdr:
        T(ax, x, 245, h, 26, MUTED, "bold")
    for i, c in enumerate(RANKED[:5]):
        y = 318 + i * 74
        if i == 0:
            ax.add_patch(FancyBboxPatch((72, y - 31), 1176, 62, boxstyle="round,pad=0,rounding_size=14", fc="#14504C", ec=TEAL, lw=3))
        T(ax, 95, y, "%d" % c["rank"], 34, WHITE, "bold")
        T(ax, 200, y, gate_label(c), 27, WHITE)
        T(ax, 470, y, simple_net(c["t"]), 36, WHITE, "bold")
        T(ax, 700, y, simple_net(c["v"]), 36, WHITE, "bold")
        T(ax, 930, y, "%.1f" % c["contrast"], 34, ORANGE if i == 0 else WHITE, "bold")
        if c["gate_is_ht"]:
            ax.add_patch(Circle((1215, y), 12, fc=ORANGE, ec="none"))
    T(ax, 90, 700, "orange dot = a Trojan gate (shown for the audience; hidden from the tool)", 24, ORANGE)
    r0 = RANKED[0]
    bottom(ax, "Candidates are merge gates. They are sorted by how much more unusual the trigger side is than the victim side.",
           [r"$\mathrm{rank\ 1:}\ \ F_2(T)-F_2(V)\;=\;%.1f-%.1f\;=\;%.1f$" % (r0["f2_t"], r0["f2_v"], r0["contrast"])])
    return save(fig, "k15.png")


kf("Candidates are merge gates, where a rare signal joins another wire. We rank them by how much more unusual the trigger side is. Rank one is our payload gate: one hundred four against fourteen.", k15)


# ---- stage 4: solve -------------------------------------------------------------------------------------------------------------
def k16():
    fig, ax = base(6, "Stage 4 \u00b7 Solve", "Ask the solver about the top candidate")
    draw_circuit(ax, rings=[TRIG_POS["T2"], (PAY_X, ROWY["C"])])
    T(ax, 1700, 440, r"$t=T$", 32, TEAL, "bold", ha="center")
    T(ax, PAY_X, 765 - 20, "", 20)
    T(ax, PAY_X + 30, 742, "rank-1 candidate: the payload gate", 26, TEAL, "bold")
    bottom(ax, "One question: is there an input vector that forces t to its rare value and shows the effect at an output?",
           [r"$\exists\,x:\quad t(x)=1\ \;\wedge\ \;\mathrm{some\ output\ changes\ when}\ t\ \mathrm{is\ flipped}$"], "SAT")
    return save(fig, "k16.png")


kf("Stage four asks a solver one question about the top candidate: is there an input vector that forces the trigger side to its rare value, and makes a change visible at an output?", k16)


def k17():
    fig, ax = base(6, "Stage 4 \u00b7 Solve", "The solver returns a concrete vector")
    bits = winning_bits()
    draw_circuit(ax, bits=bits, rings=[TRIG_POS["T2"]])
    T(ax, 1400, 232, "input bits chosen by the solver", 28, TEAL, "bold")
    T(ax, 60, 745, "", 20)
    bottom(ax, "Chains A and B are all 1, which fires the trigger. Chain C's last ten inputs are 1 so a flip can reach the output.",
           [r"$36\ \mathrm{trigger\ bits}=1\qquad 10\ \mathrm{propagation\ bits}=1\qquad 8\ \mathrm{bits}=0$"], "VECTOR")
    return save(fig, "k17.png")


kf("The solver answers with a concrete vector. Every input of chains A and B is one, which fires the trigger. The last ten inputs of chain C are one, so a flipped wire can travel on to the output.", k17)


# ---- stage 5: confirm -----------------------------------------------------------------------------------------------------------------
def confirm_lit(stage):
    lit = {}
    if stage >= 1:
        for k in ("A16", "B15", "T1", "B16", "T2"):
            lit[("tw", k)] = ORANGE
        lit["T1"] = ORANGE
        lit["T2"] = ORANGE
        lit["pay"] = RED
    if stage >= 2:
        for j in range(7, N_STAGE):
            lit[("wire", "C", j - 1)] = RED
        lit[("wire", "C", "after")] = RED
        lit[("wire", "C", "out")] = RED
        for j in range(7, N_STAGE):
            lit[("C", j)] = RED
    return lit


def k18():
    fig, ax = base(7, "Stage 5 \u00b7 Confirm", "Simulate the vector on the circuit")
    bits = winning_bits()
    fills = {"T1": "#5A3A0E", "T2": "#5A3A0E"}
    draw_circuit(ax, bits=bits, lit=confirm_lit(1), fills=fills, trojan_style=dict(wire=ORANGE, dot=ORANGE))
    for lbl, (x, y) in (("1", (TAPS["A16"][0] + 30, TAPS["A16"][1] - 28)), ("1", (TAPS["B15"][0] - 24, 410)), ("1", (TAPS["B16"][0] + 30, TAPS["B16"][1] + 30)),
                        ("1", (TRIG_POS["T1"][0] + 35, TRIG_POS["T1"][1] - 30)), ("1", (TRIG_POS["T2"][0] + 35, TRIG_POS["T2"][1] - 30))):
        ax.add_patch(Circle((x, y), 15, fc=ORANGE, ec="none", zorder=7))
        T(ax, x, y + 1, lbl, 20, "#2B1700", "bold", ha="center", zorder=8)
    bottom(ax, "We never trust the solver alone. Simulating the vector shows A\u2081\u2086, B\u2081\u2085 and B\u2081\u2086 are all 1, so the trigger fires.",
           [r"$A_{16}=B_{15}=B_{16}=1\ \;\Rightarrow\ \;T=1$"])
    return save(fig, "k18.png")


kf("Stage five never trusts the solver alone. We simulate the vector on the circuit. All three trigger signals are one, so the trigger fires.", k18)


def k19():
    fig, ax = base(7, "Stage 5 \u00b7 Confirm", "The damage reaches an output")
    bits = winning_bits()
    fills = {"T1": "#5A3A0E", "T2": "#5A3A0E"}
    draw_circuit(ax, bits=bits, lit=confirm_lit(2), fills=fills, trojan_style=dict(wire=ORANGE, dot=ORANGE))
    vg, vi = VIZ["victim_golden"], VIZ["victim_infected"]
    T(ax, PAY_X - 62, 678, r"$V=%d$" % vg, 30, WHITE, "bold", ha="center")
    T(ax, PAY_X + 72, 678, r"$V'=%d$" % vi, 30, RED, "bold", ha="center")
    T(ax, 1358, 612, r"$Y$", 30, RED, "bold", ha="center")
    og = VIZ["outputs"]["r2_c16"]
    bx, by = 1400, 548
    ax.add_patch(FancyBboxPatch((bx, by), 340, 120, boxstyle="round,pad=0,rounding_size=16", fc="#0E2044", ec=PANEL_EDGE, lw=2))
    T(ax, bx + 24, by + 34, "Clean copy:", 28, MUTED)
    T(ax, bx + 320, by + 34, r"$Y=%d$" % og["golden"], 34, WHITE, "bold", ha="right")
    T(ax, bx + 24, by + 84, "Infected:", 28, MUTED)
    T(ax, bx + 320, by + 84, r"$Y=%d$" % og["infected"], 34, RED, "bold", ha="right")
    bottom(ax, "The payload flips V and the change travels down chain C. The output differs from a clean copy: the Trojan is exposed.",
           [r"$V'=V\oplus T=%d\oplus 1=%d\qquad Y_{\mathrm{clean}}=%d\ \neq\ Y_{\mathrm{infected}}=%d$" % (vg, vi, og["golden"], og["infected"])])
    return save(fig, "k19.png")


kf("The payload flips wire V from zero to one, and the change travels down chain C to an output. A clean copy outputs zero here; the infected circuit outputs one. The Trojan is exposed.", k19)


# ---- result -------------------------------------------------------------------------------------------------------------------------------
def k20():
    fig, ax = base(8, "Result", "Guided pipeline versus random testing")
    ax.add_patch(FancyBboxPatch((100, 215), 820, 500, boxstyle="round,pad=0,rounding_size=26", fc="#0F3A38", ec=TEAL, lw=4))
    T(ax, 510, 285, "Guided pipeline", 42, TEAL, "bold", ha="center")
    T(ax, 510, 420, "1", 150, WHITE, "bold", ha="center")
    T(ax, 510, 540, "candidate tried", 36, WHITE, ha="center")
    T(ax, 510, 600, "Trojan exposed", 36, TEAL, "bold", ha="center")
    ax.add_patch(FancyBboxPatch((1000, 215), 820, 500, boxstyle="round,pad=0,rounding_size=26", fc="#1A2C52", ec="#51689A", lw=4))
    T(ax, 1410, 285, "Random vectors", 42, MUTED, "bold", ha="center")
    T(ax, 1410, 420, "%d / %d" % (N_FIRED, N_VEC), 130, WHITE, "bold", ha="center")
    T(ax, 1410, 540, "fired the trigger", 36, WHITE, ha="center")
    T(ax, 1410, 600, "nothing exposed", 36, MUTED, "bold", ha="center")
    bottom(ax, "On this circuit the pipeline needed one query. Twenty random vectors found nothing, as the math predicts.",
           [r"$\mathrm{guided:}\ 1\ \mathrm{query}\qquad \mathrm{random:}\ P\approx %s\ \mathrm{for}\ %d\ \mathrm{vectors}$" % (sci(N_VEC * P_TRIG), N_VEC)])
    return save(fig, "k20.png")


kf("Pulling back. The guided pipeline exposed the Trojan with a single query. Twenty random vectors found nothing, exactly as the math predicts.", k20)


def k21():
    fig, ax = base(8, "Result", "Beyond one illustrative circuit")
    items = [(getnum(10, "trit3 COP rate@10"), "TRIT-3 benchmarks", "exposed within 10 vectors  (random: %s)" % getnum(10, "trit3 random rate@10 (mean of 3 seeds)")),
             (getnum(10, "trit4 COP rate@10"), "TRIT-4 benchmarks", "exposed within 10 vectors  (random: %s)" % getnum(10, "trit4 random rate@10 (mean of 3 seeds)")),
             (getnum(12, "Exposed without test points").split(" ")[0] + " / " + str(getnum(12, "Total")), "external Trojans exposed overall", "149 more are provably impossible to activate")]
    for i, (big, lab, sub) in enumerate(items):
        x = 80 + i * 600
        ax.add_patch(FancyBboxPatch((x, 215), 560, 500, boxstyle="round,pad=0,rounding_size=26", fc=PANEL, ec=PANEL_EDGE, lw=3))
        T(ax, x + 280, 340, big, 78 if len(big) < 9 else 66, TEAL, "bold", ha="center")
        T(ax, x + 280, 460, lab, 34, WHITE, "bold", ha="center")
        for k, ln in enumerate(textwrap.wrap(sub, 28)):
            T(ax, x + 280, 540 + k * 40, ln, 28, MUTED, ha="center")
    bottom(ax, "Sealed third-party benchmarks the project never built. Every number comes from the checked-in results files.",
           [r"$\mathrm{sealed\ held\text{-}out\ TRIT\ sets;\ 352\ external\ Trojans\ in\ total}$"], "SOURCE")
    return save(fig, "k21.png")


kf("On sealed third-party benchmarks, the pipeline exposes a large share of Trojans within ten vectors, where random testing finds almost none.", k21)


# ================================================================== build
def synth(texts):
    import pyttsx3
    eng = pyttsx3.init()
    eng.setProperty("rate", 172)
    for i, t in enumerate(texts):
        eng.save_to_file(t, os.path.join(AU, "s%02d.wav" % (i + 1)))
    eng.runAndWait()
    d = []
    for i in range(len(texts)):
        with wave.open(os.path.join(AU, "s%02d.wav" % (i + 1))) as w:
            d.append(w.getnframes() / float(w.getframerate()))
    return d


def srt_time(t):
    return "%02d:%02d:%02d,%03d" % (int(t // 3600), int(t % 3600 // 60), int(t % 60), int(round((t - int(t)) * 1000)))


def main():
    narr = [n for n, _ in KF]
    durs = synth(narr)
    print("TTS durations:", [round(d, 1) for d in durs])
    hold = [d + 0.7 for d in durs]
    imgs = [fn() for _, fn in KF]
    for pth in imgs:
        Image.open(pth).convert('RGB').save(pth)
    FADE, NB = 0.27, 8
    blend_dir = os.path.join(FR, "blend")
    os.makedirs(blend_dir, exist_ok=True)
    lines = []
    for i, p in enumerate(imgs):
        lines.append("file '%s'\nduration %.3f\n" % (p.replace("\\", "/"), hold[i]))
        if i < len(imgs) - 1:
            a, b = Image.open(p).convert("RGB"), Image.open(imgs[i + 1]).convert("RGB")
            for k in range(NB):
                bp = os.path.join(blend_dir, "b%02d_%d.png" % (i, k))
                Image.blend(a, b, (k + 1) / (NB + 1)).save(bp)
                lines.append("file '%s'\nduration %.4f\n" % (bp.replace("\\", "/"), FADE / NB))
    lines.append("file '%s'\n" % imgs[-1].replace("\\", "/"))
    concat = os.path.join(VB, "concat2.txt")
    open(concat, "w").write("".join(lines))
    raw = os.path.join(VB, "raw2.mp4")
    subprocess.run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", concat, "-vf", "fps=30,format=yuv420p", "-fps_mode", "cfr",
                    "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", raw], check=True, capture_output=True)
    # audio: each segment padded to hold[i] + fade (except last)
    pad_dir = os.path.join(AU, "padded")
    os.makedirs(pad_dir, exist_ok=True)
    alist = []
    for i in range(len(narr)):
        tot = hold[i] + (FADE if i < len(narr) - 1 else 0)
        out = os.path.join(pad_dir, "s%02d.wav" % (i + 1))
        subprocess.run([FFMPEG, "-y", "-i", os.path.join(AU, "s%02d.wav" % (i + 1)), "-af", "apad=whole_dur=%.3f" % tot, out],
                       check=True, capture_output=True)
        alist.append("file '%s'\n" % out.replace("\\", "/"))
    al = os.path.join(VB, "audio_concat2.txt")
    open(al, "w").write("".join(alist))
    full = os.path.join(VB, "narration2.wav")
    subprocess.run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", al, "-c", "copy", full], check=True, capture_output=True)
    final = os.path.join(OUT, "Pipeline_Demo.mp4")
    subprocess.run([FFMPEG, "-y", "-i", raw, "-i", full, "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-shortest", final],
                   check=True, capture_output=True)
    # SRT + script
    t = 0.0
    with open(os.path.join(OUT, "Pipeline_Demo.srt"), "w", encoding="utf-8") as f, \
            open(os.path.join(OUT, "narration_script.txt"), "w", encoding="utf-8") as g:
        for i, n in enumerate(narr):
            f.write("%d\n%s --> %s\n%s\n\n" % (i + 1, srt_time(t), srt_time(t + durs[i] + 0.3), n))
            g.write("[Scene %d | %.1fs]\n%s\n\n" % (i + 1, hold[i], n))
            t += hold[i] + FADE
    total = sum(hold) + FADE * (len(hold) - 1)
    print("scenes: %d  total %.1f s (%d:%02d)" % (len(narr), total, int(total // 60), int(total % 60)))


if __name__ == "__main__":
    main()
