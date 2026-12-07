#!/usr/bin/env python3
"""Builds every figure of the paper (print style: white background, serif).
All values come from paper/source/data/*.csv|json and the illustrative-circuit
trace in demo_video/source/common/data/pipeline_trace.json.
"""
import json
import math
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.patches import Circle, FancyBboxPatch, Polygon

plt.rcParams.update({
    "font.family": "Times New Roman", "mathtext.fontset": "stix", "font.size": 8,
    "axes.linewidth": 0.6, "xtick.major.width": 0.5, "ytick.major.width": 0.5,
    "svg.fonttype": "path", "axes.unicode_minus": False, "legend.frameon": False,
})
HERE = os.path.dirname(os.path.abspath(__file__))
PAPER = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(PAPER))
DATA = os.path.join(PAPER, "data")
N = json.load(open(os.path.join(DATA, "paper_numbers.json")))
TRACE = json.load(open(os.path.join(ROOT, "demo_video", "source", "common", "data", "pipeline_trace.json")))
VIZ = TRACE["viz"]
STATS = {r["net"]: r for r in TRACE["net_stats"]}

INK, GREY, LIGHT = "#1a1a1a", "#6b7280", "#d1d5db"
BLUE, TEAL, ORANGE, RED = "#1f4e79", "#0f8b8d", "#d97706", "#c0392b"
COL_W, FULL_W = 3.45, 7.1


def save(fig, name):
    for ext in ("svg", "png"):
        fig.savefig(os.path.join(HERE, name + "." + ext), dpi=300, bbox_inches="tight", pad_inches=0.02)
    plt.close(fig)
    print("wrote", name)


# ============================================================ Fig: pipeline
def fig_pipeline():
    fig, ax = plt.subplots(figsize=(FULL_W, 1.55))
    ax.set_xlim(0, 100); ax.set_ylim(0, 22); ax.axis("off")
    stages = [("1  Analyze", "COP: $P(n)$\nSCOAP: $CC(n)$, depth"),
              ("2  Shortlist", "rare nets:\n$\\min(P,1{-}P)<\\theta$"),
              ("3  Rank", "merge gates ranked\nby $F_2(t)-F_2(v)$"),
              ("4  Solve", "SAT: force $t$, require\nan output change"),
              ("5  Confirm", "simulate the vector;\nkeep if $t$ holds")]
    w, gap, x0, y0, h = 15.6, 2.6, 9.0, 8.0, 9.5
    ax.text(-0.6, y0 + h / 2, "gate-level\nnetlist", ha="left", va="center", fontsize=7.5)
    ax.annotate("", xy=(x0 - 0.3, y0 + h / 2), xytext=(x0 - 2.8, y0 + h / 2), arrowprops=dict(arrowstyle="-|>", lw=0.8, color=INK))
    for i, (nm, sub) in enumerate(stages):
        x = x0 + i * (w + gap)
        ax.add_patch(FancyBboxPatch((x, y0), w, h, boxstyle="round,pad=0,rounding_size=1.2", fc="#eef3f8", ec=BLUE, lw=0.9))
        ax.text(x + w / 2, y0 + h - 2.1, nm, ha="center", va="center", fontsize=8.5, fontweight="bold", color=BLUE)
        ax.text(x + w / 2, y0 + 3.3, sub, ha="center", va="center", fontsize=6.6, color=INK, linespacing=1.15)
        if i < 4:
            ax.annotate("", xy=(x + w + gap - 0.3, y0 + h / 2), xytext=(x + w + 0.3, y0 + h / 2), arrowprops=dict(arrowstyle="-|>", lw=0.8, color=INK))
    xe = x0 + 5 * w + 4 * gap
    ax.annotate("", xy=(xe + 2.6, y0 + h / 2), xytext=(xe + 0.3, y0 + h / 2), arrowprops=dict(arrowstyle="-|>", lw=0.8, color=INK))
    ax.text(xe + 3.0, y0 + h / 2, "test\nvector", ha="left", va="center", fontsize=8)
    # loop for next candidate
    xs, xc = x0 + 3 * (w + gap) + w / 2, x0 + 4 * (w + gap) + w / 2
    ax.plot([xc, xc, xs, xs], [y0, y0 - 3.2, y0 - 3.2, y0 - 0.2], color=GREY, lw=0.7)
    ax.annotate("", xy=(xs, y0 - 0.1), xytext=(xs, y0 - 1.2), arrowprops=dict(arrowstyle="-|>", lw=0.7, color=GREY))
    ax.text((xs + xc) / 2, y0 - 4.7, "UNSAT or check fails: next candidate (budget $k$)", ha="center", va="center", fontsize=7, color=GREY)
    ax.text(x0 + (w + gap) * 0.5 + w / 2, y0 + h + 2.6, "static, one pass, no simulation", ha="center", fontsize=7, color=TEAL, style="italic")
    ax.plot([x0, x0 + 2 * w + gap], [y0 + h + 1.1, y0 + h + 1.1], color=TEAL, lw=0.8)
    ax.text(x0 + 3.5 * (w + gap) + w / 2, y0 + h + 2.6, "one query per ranked candidate", ha="center", fontsize=7, color=TEAL, style="italic")
    ax.plot([x0 + 3 * (w + gap), x0 + 4 * (w + gap) + w], [y0 + h + 1.1, y0 + h + 1.1], color=TEAL, lw=0.8)
    save(fig, "fig_pipeline")


# ============================================================ Fig: running example
X0, STEP, NS = 250, 66, 17
ROWY = {"A": 110, "B": 250, "C": 390}
CH = {"A": "r1", "B": "r3", "C": "r2"}
T1, T2 = (1580, 170), (1700, 242)
PAY_X = X0 + STEP * 6.5
CMAP = LinearSegmentedColormap.from_list("r", ["#f3f6fa", "#b9d7ea", "#5aa9c9", "#f0b24a", "#d97706"])


def sx(j): return X0 + STEP * j


def bits_of(net):
    p = STATS[net]["cop_p1"]; q = min(p, 1 - p)
    return 0 if q <= 0 else min(60.0, -math.log2(q))


def heat(b): return CMAP(min(1.0, max(0.0, (b - 1) / 19.0)))


def netname(ch, j):
    return "HT0_OldOrg3" if (ch == "C" and j == 6) else "%s_c%d" % (CH[ch], j)


def and_gate(ax, cx, cy, s=1.0, fc="white", ec=INK, lw=0.7, z=3):
    w, h = 18 * s, 15 * s
    th = np.linspace(-math.pi / 2, math.pi / 2, 20)
    pts = [(cx - w, cy - h), (cx, cy - h)] + [(cx + h * math.cos(t), cy + h * math.sin(t)) for t in th] + [(cx - w, cy + h)]
    ax.add_patch(Polygon(pts, closed=True, fc=fc, ec=ec, lw=lw, zorder=z))


def wire(ax, pts, color=GREY, lw=0.7, z=1):
    xs, ys = zip(*pts); ax.plot(xs, ys, color=color, lw=lw, zorder=z, solid_capstyle="round")


def bitpos(ch, i):
    y = ROWY[ch] - 45
    return (X0 - 17, y) if i == 0 else (X0 + 17, y) if i == 1 else (sx(i - 1), y)


def circuit(ax, fills=None, bits=None, trig_col=GREY, path=False, pay_col=INK):
    fills = fills or {}
    for ch in "ABC":
        y = ROWY[ch]
        ax.text(150, y, "Chain %s" % ch, ha="right", va="center", fontsize=8, fontweight="bold")
        for j in range(NS):
            red = path and ch == "C" and j >= 7
            and_gate(ax, sx(j), y, fc=fills.get((ch, j), "white"), ec=RED if red else INK, lw=1.0 if red else 0.7)
            if j < NS - 1:
                c = RED if (path and ch == "C" and j >= 7) else GREY
                if ch == "C" and j == 6:
                    wire(ax, [(sx(j) + 15, y), (PAY_X - 13, y)])
                    wire(ax, [(PAY_X + 13, y), (sx(7) - 18, y)], color=RED if path else GREY, lw=1.1 if path else 0.7)
                else:
                    wire(ax, [(sx(j) + 15, y), (sx(j + 1) - 18, y)], color=c, lw=1.1 if c == RED else 0.7)
        for i in range(NS + 1):
            bx, by = bitpos(ch, i)
            wire(ax, [(bx, by + 11), (bx, y - 14)])
            if bits and (ch, i) in bits:
                v = bits[(ch, i)]
                ax.add_patch(Circle((bx, by), 13, fc=TEAL if v else "white", ec=TEAL if v else GREY, lw=0.6, zorder=5))
                ax.text(bx, by + 1, str(v), ha="center", va="center", fontsize=5.5, color="white" if v else GREY, fontweight="bold", zorder=6)
            else:
                ax.add_patch(Circle((bx, by), 4, fc=GREY, ec="none", zorder=3))
        xe = sx(16) + 15
        oc = RED if (path and ch == "C") else GREY
        wire(ax, [(xe, y), (xe + 36, y)], color=oc, lw=1.1 if oc == RED else 0.7)
        ax.add_patch(Polygon([(xe + 36, y - 7), (xe + 50, y), (xe + 36, y + 7)], closed=True, fc=oc, ec="none"))
    tA, tB15, tB16 = (sx(16) + 17, ROWY["A"]), ((sx(15) + sx(16)) / 2 + 8, ROWY["B"]), (sx(16) + 17, ROWY["B"])
    lw = 1.1 if trig_col != GREY else 0.7
    wire(ax, [tA, (1500, ROWY["A"]), (1500, T1[1] - 8), (T1[0] - 18, T1[1] - 8)], trig_col, lw)
    wire(ax, [tB15, (tB15[0], 178), (T1[0] - 18, 178)], trig_col, lw)
    wire(ax, [(T1[0] + 15, T1[1]), (1640, T1[1]), (1640, T2[1] - 8), (T2[0] - 18, T2[1] - 8)], trig_col, lw)
    wire(ax, [tB16, (T2[0] - 18, ROWY["B"]), (T2[0] - 18, T2[1] + 8)], trig_col, lw)
    wire(ax, [(T2[0] + 15, T2[1]), (1770, T2[1]), (1770, 455), (PAY_X, 455), (PAY_X, ROWY["C"] + 13)], trig_col, lw)
    for k, pos in (("T1", T1), ("T2", T2)):
        and_gate(ax, pos[0], pos[1], s=1.2, fc=fills.get(k, "white"), ec=trig_col if trig_col != GREY else INK, lw=1.0)
    ax.add_patch(Circle((PAY_X, ROWY["C"]), 13, fc=fills.get("pay", "white"), ec=pay_col, lw=1.0, zorder=4))
    ax.plot([PAY_X - 8, PAY_X + 8], [ROWY["C"]] * 2, color=pay_col, lw=0.9, zorder=5)
    ax.plot([PAY_X] * 2, [ROWY["C"] - 8, ROWY["C"] + 8], color=pay_col, lw=0.9, zorder=5)
    for p in (tA, tB15, tB16):
        ax.add_patch(Circle(p, 4, fc=trig_col, ec="none", zorder=4))


def fig_example():
    fig, axes = plt.subplots(2, 1, figsize=(FULL_W, 4.05))
    for ax in axes:
        ax.set_xlim(60, 1850); ax.set_ylim(480, 30); ax.axis("off"); ax.set_aspect("equal")
    # (a) COP heat + Trojan labels
    ax = axes[0]
    f = {(ch, j): heat(bits_of(netname(ch, j))) for ch in "ABC" for j in range(NS)}
    f["T1"], f["T2"], f["pay"] = heat(bits_of("HT0_Trg1")), heat(bits_of("HT0_Trg2")), heat(bits_of("r2_c6"))
    circuit(ax, fills=f, trig_col=ORANGE, pay_col=ORANGE)
    ax.add_patch(FancyBboxPatch((1470, 85), 340, 225, boxstyle="round,pad=0,rounding_size=14", fc="none", ec=ORANGE, lw=0.8, ls="--"))
    ax.text(1640, 68, "Trojan trigger", ha="center", fontsize=7.5, color=ORANGE, fontweight="bold")
    ax.text(1555, 128, "$T'$", fontsize=8, color=ORANGE); ax.text(1672, 200, "$T$", fontsize=8, color=ORANGE)
    ax.text(1400, 92, "$A_{16}$", fontsize=7.5, color=ORANGE); ax.text(1330, 166, "$B_{15}$", fontsize=7.5, color=ORANGE)
    ax.text(1400, 285, "$B_{16}$", fontsize=7.5, color=ORANGE)
    ax.text(PAY_X - 50, 432, "$V$", fontsize=8, ha="center"); ax.text(PAY_X + 56, 432, "$V'$", fontsize=8, ha="center")
    ax.text(PAY_X - 20, 472, "payload $V' = V \\oplus T$", fontsize=7.5, color=ORANGE, ha="right")
    for j, t in ((0, "$2^{-2}$"), (8, "$2^{-10}$"), (16, "$2^{-18}$")):
        ax.text(sx(j), ROWY["A"] + 40, t, ha="center", fontsize=7, color=INK)
    # colour bar
    gx, gy, gw = 1420, 395, 330
    ax.imshow(np.linspace(0, 1, 200).reshape(1, -1), extent=(gx, gx + gw, gy + 18, gy), aspect="auto", cmap=CMAP, zorder=3)
    ax.set_xlim(60, 1850); ax.set_ylim(480, 30)
    for b in (1, 10, 20):
        ax.text(gx + gw * (b - 1) / 19, gy + 46, "$2^{-%d}$" % b, ha="center", fontsize=6.5)
    ax.text(gx + gw / 2, gy - 12, "COP rarity $\\min(P, 1-P)$", ha="center", fontsize=6.5)
    ax.text(70, 40, "(a)", fontsize=9, fontweight="bold")
    # (b) solver vector + corruption path
    ax = axes[1]
    row = VIZ["winning_row"]
    bits = {(ch, i): int(row["%s_in%d" % (CH[ch], i)]) for ch in "ABC" for i in range(NS + 1) if "%s_in%d" % (CH[ch], i) in row}
    circuit(ax, bits=bits, trig_col=ORANGE, path=True, pay_col=RED)
    og = VIZ["outputs"]["r2_c16"]
    ax.text(PAY_X - 66, 442, "$V=%d$" % VIZ["victim_golden"], fontsize=8, ha="center")
    ax.text(PAY_X + 78, 442, "$V'=%d$" % VIZ["victim_infected"], fontsize=8, ha="center", color=RED)
    ax.text(1395, 375, "$Y$", fontsize=8, color=RED)
    ax.text(1440, 372, "Trojan-free: $Y=%d$" % og["golden"], fontsize=7.5, va="center")
    ax.text(1440, 412, "infected: $Y=%d$" % og["infected"], fontsize=7.5, va="center", color=RED)
    ax.text(1640, 68, "$A_{16}=B_{15}=B_{16}=1 \\Rightarrow T=1$", ha="center", fontsize=7.5, color=ORANGE)
    ax.text(70, 40, "(b)", fontsize=9, fontweight="bold")
    fig.subplots_adjust(hspace=0.02)
    save(fig, "fig_example")


# ============================================================ Fig: exposure vs budget
def fig_budget():
    s = N["sealed"]
    ks = [1, 5, 10, 20, 50, 100]
    fig, ax = plt.subplots(figsize=(COL_W, 2.25))
    series = [("cop", "analytic + rank + SAT (ours)", TEAL, "o", "-"), ("gsim", "simulation + rank + SAT", BLUE, "s", "--"),
              ("ss", "SCOAP set + rank + SAT", ORANGE, "^", "-."), ("plain", "rare-net ATPG, unranked", GREY, "D", ":"),
              ("random", "random vectors", RED, "x", ":")]
    for key, lab, col, mk, ls in series:
        ax.plot(ks, [s[key][str(k)] for k in ks], color=col, marker=mk, ms=3.5, lw=1.1, ls=ls, label=lab)
    ax.set_xscale("log"); ax.set_xticks(ks); ax.set_xticklabels([str(k) for k in ks]); ax.minorticks_off()
    ax.set_xlabel("budget $k$ (candidates tried / vectors applied)"); ax.set_ylabel("Trojans exposed (%)")
    ax.set_ylim(-1.5, 62); ax.set_yticks([0, 10, 20, 30, 40, 50]); ax.grid(axis="y", color=LIGHT, lw=0.4)
    ax.legend(loc="upper center", ncol=2, fontsize=6.3, handlelength=2.4, labelspacing=0.25, columnspacing=1.0, borderaxespad=0.2)
    save(fig, "fig_budget")


# ============================================================ Fig: front-end time
def fig_time():
    d = pd.read_csv(os.path.join(DATA, "cop_native_external.csv"))
    g = d.groupby("circuit").agg(n_gates=("n_gates", "mean"), t_cop=("t_cop", "median"), t_gsim=("t_gsim", "median"), t_scoap=("t_scoap", "median")).reset_index().sort_values("n_gates")
    fig, axs = plt.subplots(1, 2, figsize=(COL_W, 1.95), gridspec_kw=dict(wspace=0.5))
    ax = axs[0]
    ax.plot(g.n_gates, g.t_gsim, color=BLUE, marker="s", ms=3, lw=0, label="simulation")
    ax.plot(g.n_gates, g.t_cop, color=TEAL, marker="o", ms=3, lw=0, label="analytic")
    ax.set_xscale("log"); ax.set_yscale("log")
    ax.set_xlabel("gates"); ax.set_ylabel("front-end time (s)")
    ax.grid(color=LIGHT, lw=0.4); ax.legend(fontsize=6.5, loc="upper left", handletextpad=0.1, borderaxespad=0.1)
    ax.set_title("(a) vs. circuit size", fontsize=7.5, pad=3)
    ax = axs[1]
    sw = N.get("fe_sweep", {})
    cols = {"s35932": BLUE, "s13207": ORANGE, "c2670": GREY}
    for h, colr in cols.items():
        if h in sw:
            ns = sorted(int(k) for k in sw[h] if k.isdigit())
            ax.plot(ns, [sw[h][str(n)] for n in ns], color=colr, marker="s", ms=2.5, lw=0.9, label=h)
            ax.axhline(sw[h]["cop"], color=colr, lw=0.8, ls=":")
    ax.set_xscale("log", base=2); ax.set_yscale("log")
    ax.set_xlabel("random patterns $N$"); ax.grid(color=LIGHT, lw=0.4)
    ax.legend(fontsize=6.2, loc="upper left", handlelength=1.4, labelspacing=0.2, borderaxespad=0.1)
    ax.set_title("(b) vs. patterns (dotted: COP)", fontsize=7.5, pad=3)
    save(fig, "fig_time")


# ============================================================ Fig: ceiling + test points
def fig_ceiling():
    c = N["ceiling"]; tot = c["total"]
    fig, axs = plt.subplots(1, 2, figsize=(COL_W, 1.7), gridspec_kw=dict(width_ratios=[1.15, 1], wspace=0.45))
    ax = axs[0]
    parts = [("exposed", c["exposed"], TEAL), ("exposable with a test point", c["rescuable"], "#8fd0d1"),
             ("cannot be exposed", c["impossible"], "#c9ced6"), ("undetermined", c["undetermined"], ORANGE)]
    left = 0
    for lab, v, col in parts:
        ax.barh([0], [v], left=left, color=col, edgecolor="white", lw=0.5, height=0.55,
                label="%s: %d (%.1f%%)" % (lab, v, 100.0 * v / tot))
        if v > 20:
            ax.text(left + v / 2, 0, str(v), ha="center", va="center", fontsize=7.5, color=INK)
        left += v
    ax.set_xlim(0, tot); ax.set_ylim(-0.45, 0.45); ax.set_yticks([]); ax.set_xticks([0, 100, 200, 300])
    ax.set_xlabel("external Trojans")
    for sp in ("top", "right", "left"):
        ax.spines[sp].set_visible(False)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.36), fontsize=6.2, handlelength=1.0, labelspacing=0.2, borderaxespad=0)
    ax.set_title("(a) outcome per Trojan", fontsize=7.5, pad=3)
    ax = axs[1]
    ks = sorted(int(k) for k in N["dft_pooled"])
    ax.plot(ks, [100 * N["dft_pooled"][str(k)][0] / N["dft_pooled"][str(k)][1] for k in ks], color=TEAL, marker="o", ms=3, lw=1.1)
    ax.set_xlabel("test points per circuit"); ax.set_ylabel("rescued (%)"); ax.set_ylim(0, 100); ax.set_xticks(ks)
    ax.grid(axis="y", color=LIGHT, lw=0.4); ax.set_title("(b) test points added", fontsize=7.5, pad=3)
    save(fig, "fig_ceiling")


if __name__ == "__main__":
    fig_pipeline(); fig_example(); fig_budget(); fig_ceiling()
    if os.path.exists(os.path.join(DATA, "frontend_vs_patterns.csv")):
        fig_time()
