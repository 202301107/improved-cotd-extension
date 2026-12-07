#!/usr/bin/env python3
"""Generates paper/source/gen.typ: every number quoted in the paper's prose (dict V)
and every results table, formatted from the data. The paper source imports
this file; no result number is typed by hand in paper.typ.
(The literature table's numbers are transcribed from the cited papers and are
kept in LIT below with their source.)
"""
import json
import os

import numpy as np
import pandas as pd

import make_numbers as MN

HERE = os.path.dirname(os.path.abspath(__file__))
PAPER = os.path.dirname(HERE)
m, N = MN.m, MN.N
SEALED = MN.SEALED
NAMES = {"trit2": "TRIT-S1", "trit3": "TRIT-S2", "trit4": "TRIT-S3", "trit_comb": "TRIT-D", "trusthub": "Trust-Hub"}


def pct(col, k, g):
    return "%.1f" % (100.0 * MN.hit(g[col], k).mean())


def rnd(g, k):
    vals = [np.mean([1.0 if (x is not None and x <= k) else 0.0 for x in (l or [None])]) for l in g.rand]
    return "%.1f" % (100.0 * float(np.mean(vals)))


s = m[m.population.isin(SEALED)]
V = {}
V["n_sealed"] = str(len(s)); V["n_ext"] = str(len(m))
for tag, g in (("s", s), ("e", m)):
    for arm, col in (("cop", "exposed_at"), ("sim", "gsim_exposed_at"), ("ss", "ss_exposed_at"), ("copsm", "cop_exposed_at"), ("plain", "a_at")):
        for k in (1, 10, 20, 100):
            V["%s_%s_%d" % (tag, arm, k)] = pct(col, k, g)
    V[tag + "_plain_all"] = pct("a_at", 10 ** 9, g)
    V[tag + "_plain_vec"] = "%.0f" % g.a_n.mean()
    V[tag + "_rand_10"] = rnd(g, 10)
    V[tag + "_rand_all"] = "%.2f" % (100 * float(np.mean([np.mean([1.0 if x is not None else 0.0 for x in (l or [None])]) for l in g.rand])))
    V[tag + "_n_cop_10"] = str(int(MN.hit(g.exposed_at, 10).sum()))
    V[tag + "_n_cop_100"] = str(int(MN.hit(g.exposed_at, 100).sum()))
V["s_cop_median"] = "%.0f" % s.exposed_at.dropna().median()
V["s_list_cop"] = "%.0f" % s.cop_list.mean(); V["s_list_sim"] = "%.0f" % s.gsim_list.mean()
V["s_jaccard"] = "%.2f" % (s.overlap / (s.cop_list + s.gsim_list - s.overlap)).mean()
V["e_capture_cop"] = "%.0f" % (100 * m.trigger_in_cop_list.mean()); V["e_capture_sim"] = "%.0f" % (100 * m.trigger_in_gsim_list.mean())
V["e_capture_ss"] = "%.1f" % N["ss_capture"]["external"]; V["e_ss_nets"] = "{:,.0f}".format(N["ss_capture"]["mean_ss_nets"])
V["e_list_cop"] = "%.0f" % m.cop_list.mean()
V["ratio_vectors"] = "%.0f" % (s.a_n.mean() / 10.0)
mc = N["mcnemar_at10"]
for tag in ("sealed", "external"):
    for k, v in mc[tag].items():
        V["mc_%s_%s" % (tag[0], k)] = "%d vs. %d" % (v[0], v[1])
        V["p_%s_%s" % (tag[0], k)] = ("< 0.001" if v[2] < 0.001 else "= %.2f" % v[2] if v[2] >= 0.01 else "= %.3f" % v[2])
c = N["ceiling"]
act = c["exposed"] + c["rescuable"] + c["payload_masked"] + c["undetermined"]
V.update(c_total=str(c["total"]), c_exposed=str(c["exposed"]), c_resc=str(c["rescuable"]), c_imp=str(c["impossible"]),
         c_dead=str(c["dead_trigger"]), c_masked=str(c["payload_masked"]), c_undet=str(c["undetermined"]),
         c_exposed_pct="%.1f" % (100 * c["exposed"] / c["total"]), c_imp_pct="%.1f" % (100 * c["impossible"] / c["total"]),
         c_resc_pct="%.1f" % (100 * c["rescuable"] / c["total"]), c_act=str(act),
         c_exp_of_act="%.1f" % (100 * c["exposed"] / act), c_with_tp_of_act="%.1f" % (100 * (c["exposed"] + c["rescuable"]) / act),
         dft10="%d of %d" % tuple(N["dft_pooled"]["10"]), dft10_pct="%.1f" % (100 * N["dft_pooled"]["10"][0] / N["dft_pooled"]["10"][1]),
         dft5_pct="%.1f" % (100 * N["dft_pooled"]["5"][0] / N["dft_pooled"]["5"][1]))
ab = N["ablation_ext"]
V.update(ab_n=str(ab["n"]), ab_plain="%.1f" % ab["plain"], ab_rank="%.1f" % ab["ranking"], ab_obj="%.1f" % ab["objective"], ab_both="%.1f" % ab["both"])
r = N["repro"]
V.update(rp_fpr="%.2f" % r["fpr_ss"], rp_fpr_p="%.2f" % r["fpr_ss_paper"], rp_final="%.2f" % r["fpr_final"], rp_final_p="%.2f" % r["fpr_final_paper"])
ex = json.load(open(os.path.join(os.path.dirname(os.path.dirname(PAPER)), "demo_video", "source", "common", "data", "pipeline_trace.json")))
rk = ex["viz"]["ranked"][0]
V.update(ex_short=str(len(ex["viz"]["cop_shortlist"])), ex_nets=str(ex["viz"]["n_active_nets"]), ex_f2t="%.1f" % rk["f2_t"], ex_f2v="%.1f" % rk["f2_v"],
         ex_contrast="%.1f" % rk["contrast"], ex_rand="%d" % sum(ex["random_montage"]["fired"]), ex_randn=str(ex["random_montage"]["n_vectors"]))

# ---- timing ---------------------------------------------------------------
T = None
tb = os.path.join(PAPER, "data", "timing_budget10.csv")
if os.path.exists(tb):
    t = pd.read_csv(tb)
    if len(t) == 352:
        T = t
        for a in ("cop", "gsim"):
            t[a + "_total"] = t.t_prepare + t[a + "_t_fe"] + t[a + "_t_rank"] + t[a + "_t_search"]
        ts = t[t.population.isin(SEALED)]
        V.update(t_fe_cop="%.3f" % ts.cop_t_fe.mean(), t_fe_sim="%.2f" % ts.gsim_t_fe.mean(), t_fe_x="%.0f" % (ts.gsim_t_fe.mean() / ts.cop_t_fe.mean()),
                 t_prep="%.2f" % ts.t_prepare.mean(), t_rank="%.3f" % ts.cop_t_rank.mean(),
                 t_sat_cop="%.2f" % ts.cop_t_search.mean(), t_sat_sim="%.2f" % ts.gsim_t_search.mean(),
                 t_tot_cop="%.2f" % ts.cop_total.mean(), t_tot_sim="%.2f" % ts.gsim_total.mean(),
                 t_tot_x="%.2f" % (ts.gsim_total.mean() / ts.cop_total.mean()), t_save="%.0f" % (100 * (1 - ts.cop_total.mean() / ts.gsim_total.mean())),
                 t_med_cop="%.2f" % ts.cop_total.median(), t_med_sim="%.2f" % ts.gsim_total.median(), t_max_cop="%.1f" % ts.cop_total.max(),
                 t_exp_cop="%.2f" % ts.cop_total[ts.cop_exposed_at.notna()].mean(), t_exp_sim="%.2f" % ts.gsim_total[ts.gsim_exposed_at.notna()].mean(),
                 t_static="%.2f" % (ts.t_prepare + ts.cop_t_fe + ts.cop_t_rank).mean(),
                 t10_cop="%.1f" % (100 * MN.hit(ts.cop_exposed_at, 10).mean()), t10_sim="%.1f" % (100 * MN.hit(ts.gsim_exposed_at, 10).mean()))
sw = N.get("fe_sweep", {})
if "s35932" in sw:
    V.update(sw_host="s35932", sw_cop="%.3f" % sw["s35932"]["cop"], sw_2048="%.2f" % sw["s35932"]["2048"], sw_32768="%.1f" % sw["s35932"]["32768"],
             sw_x32768="%.0f" % (sw["s35932"]["32768"] / sw["s35932"]["cop"]))


def tq(x):
    return "[" + str(x) + "]"


out = ["// AUTO-GENERATED by analysis/make_tables.py -- do not edit by hand.\n"]
out.append("#let V = (\n" + "".join('  %s: "%s",\n' % (k, v) for k, v in sorted(V.items())) + ")\n")

# ---- Table: populations -----------------------------------------------------
rows = []
desc = {"trit2": ("TRIT-TC", "c2670, c3540", "sealed"), "trit3": ("TRIT-TC @cruz2018trit", "8 ISCAS hosts", "sealed"),
        "trit4": ("TRIT-TC @cruz2018trit", "8 ISCAS hosts", "sealed"), "trit_comb": ("TRIT-TC @cruz2018trit", "6 ISCAS hosts", "development"),
        "trusthub": ("Trust-Hub @shakya2017benchmarking", "s35932, s38417, s38584, RS232", "development")}
for p in ["trit2", "trit3", "trit4", "trit_comb", "trusthub"]:
    g = m[m.population == p]
    rows.append("  [%s], [%s], [%d], [%s--%s], [%s],\n" % (NAMES[p], desc[p][1], len(g), "{:,}".format(g.n_gates.min()), "{:,}".format(g.n_gates.max()), desc[p][2]))
out.append("#let tab_pops = table(\n  columns: 5, align: (left, left, right, right, left), stroke: none, inset: (x: 4pt, y: 2.5pt),\n  table.hline(),\n"
           "  table.header([*Set*], [*Host circuits*], [*n*], [*Gates*], [*Status*]),\n  table.hline(stroke: 0.5pt),\n" + "".join(rows) + "  table.hline(),\n)\n")

# ---- Table: main results --------------------------------------------------
def mrow(label, g, bold=False):
    cells = [label, str(len(g)), rnd(g, 10), pct("a_at", 10, g), "%s (%.0f)" % (pct("a_at", 10 ** 9, g), g.a_n.mean()),
             pct("ss_exposed_at", 10, g), pct("gsim_exposed_at", 10, g), pct("cop_exposed_at", 10, g), pct("exposed_at", 10, g),
             pct("ss_exposed_at", 100, g), pct("gsim_exposed_at", 100, g), pct("exposed_at", 100, g)]
    if bold:
        cells = ["*%s*" % x for x in cells]
    return "  " + ", ".join(tq(x) for x in cells) + ",\n"


body = "".join(mrow(NAMES[p], m[m.population == p]) for p in SEALED)
body += "  table.hline(stroke: 0.3pt),\n" + mrow("Sealed total", s, bold=True) + "  table.hline(stroke: 0.3pt),\n"
body += "".join(mrow(NAMES[p], m[m.population == p]) for p in ["trit_comb", "trusthub"])
out.append("#let tab_main = table(\n  columns: 12, align: (left, right, right, right, right, right, right, right, right, right, right, right), stroke: none, inset: (x: 3.2pt, y: 2.5pt),\n  table.hline(),\n"
           "  table.header(table.cell(rowspan: 2, align: bottom)[*Set*], table.cell(rowspan: 2, align: bottom)[*n*], table.cell(colspan: 7, align: center)[*Exposed within $k = 10$ (%)*], table.cell(colspan: 3, align: center)[*Within $k = 100$ (%)*],\n"
           "    table.hline(start: 2, end: 9, stroke: 0.3pt), table.hline(start: 9, end: 12, stroke: 0.3pt),\n"
           "    [Random], [Unranked], [Unranked,\\ all vectors#super[a]], [SCOAP set#super[b]], [Simul.], [Analytic,\\ size-matched], [*Analytic*#super[b]], [SCOAP set#super[b]], [Simul.], [*Analytic*#super[b]]),\n"
           "  table.hline(stroke: 0.5pt),\n" + body + "  table.hline(),\n)\n")

# ---- Table: runtime ---------------------------------------------------------
if T is not None:
    def trow(label, g, bold=False):
        cells = [label, "%.2f" % g.t_prepare.mean(), "%.3f" % g.cop_t_fe.mean(), "%.2f" % g.gsim_t_fe.mean(), "%.2f" % g.cop_t_search.mean(), "%.2f" % g.gsim_t_search.mean(),
                 "%.2f" % g.cop_total.mean(), "%.2f" % g.gsim_total.mean(), "%.0f" % (100 * (1 - g.cop_total.mean() / g.gsim_total.mean()))]
        if bold:
            cells = ["*%s*" % x for x in cells]
        return "  " + ", ".join(tq(x) for x in cells) + ",\n"
    body = "".join(trow(NAMES[p], T[T.population == p]) for p in SEALED)
    body += "  table.hline(stroke: 0.3pt),\n" + trow("Sealed total", T[T.population.isin(SEALED)], bold=True) + "  table.hline(stroke: 0.3pt),\n"
    body += "".join(trow(NAMES[p], T[T.population == p]) for p in ["trit_comb", "trusthub"])
    out.append("#let tab_time = table(\n  columns: 9, align: (left, right, right, right, right, right, right, right, right), stroke: none, inset: (x: 3pt, y: 2.5pt),\n  table.hline(),\n"
               "  table.header(table.cell(rowspan: 2, align: bottom)[*Set*], table.cell(rowspan: 2, align: bottom)[*SCOAP,\\ levels*], table.cell(colspan: 2, align: center)[*Shortlist*], table.cell(colspan: 2, align: center)[*SAT*], table.cell(colspan: 2, align: center)[*Total*], table.cell(rowspan: 2, align: bottom)[*Saved\\ (%)*],\n"
               "    table.hline(start: 2, end: 8, stroke: 0.3pt), [Anal.], [Sim.], [Anal.], [Sim.], [Anal.], [Sim.]),\n  table.hline(stroke: 0.5pt),\n" + body + "  table.hline(),\n)\n")

    # ---- Table: literature (reported) vs ours, shared hosts ----------------
    # MERO test length / time and TARMAC time: Lyu & Mishra, TCAD 2021, Table I.  TGRL time: Pan & Mishra, ASP-DAC 2021, Table 2.
    LIT = {"c2670": (6820, 1268, 257, 74), "c5315": (9232, 4396, 682, 126), "c6288": (5044, 596, 638, 108),
           "s13207": (44534, 15047, 5417, 1328), "s15850": (39101, 17000, 11337, 1204), "s35932": (4047, 49616, 1947, 4092)}
    ts = T[T.population.isin(SEALED)]
    body = ""
    for h, (ml, mt, tt, gt) in LIT.items():
        g = ts[ts.circuit == h]
        body += "  [%s], [%s], [%s], [%s], [%s], [%s], [%.2f], [%.2f],\n" % (h, "{:,}".format(ml), "{:,}".format(mt), "{:,}".format(tt), "{:,}".format(gt), "$<= 10$",
                                                                    g.cop_total.mean(), (g.t_prepare + g.cop_t_fe + g.cop_t_rank).mean())
    out.append("#let tab_lit = table(\n  columns: 8, align: (left, right, right, right, right, right, right, right), stroke: none, inset: (x: 2pt, y: 2.5pt),\n  table.hline(),\n"
               "  table.header(table.cell(rowspan: 2, align: bottom)[*Host*], table.cell(colspan: 2, align: center)[*MERO#super[a]*], [*TARMAC#super[a]*], [*TGRL#super[b]*], table.cell(colspan: 3, align: center)[*This work#super[c]*],\n"
               "    table.hline(start: 1, end: 3, stroke: 0.3pt), table.hline(start: 5, end: 8, stroke: 0.3pt), [vectors], [time (s)], [time (s)], [time (s)], [vectors], [time (s)], [static (s)]),\n"
               "  table.hline(stroke: 0.5pt),\n" + body + "  table.hline(),\n)\n")
    V2 = {}
    # per-host exposure for the text
    for h in LIT:
        g = s[s.circuit == h]
        V2["h_%s_cop" % h] = pct("exposed_at", 10, g)
    out.append("#let VH = (\n" + "".join('  %s: "%s",\n' % (k, v) for k, v in V2.items()) + ")\n")
else:
    out.append("#let tab_time = [timing pending]\n#let tab_lit = [timing pending]\n#let VH = (:)\n")

# ---- Table: per host --------------------------------------------------------
body = ""
for h, g in sorted(s.groupby("circuit"), key=lambda kv: kv[1].n_gates.mean()):
    body += "  [%s], [%d], [%s], [%s], [%s], [%s], [%s],\n" % (h, len(g), "{:,}".format(int(round(g.n_gates.mean()))), pct("ss_exposed_at", 10, g), pct("gsim_exposed_at", 10, g), pct("exposed_at", 10, g), pct("exposed_at", 100, g))
out.append("#let tab_host = table(\n  columns: 7, align: (left, right, right, right, right, right, right), stroke: none, inset: (x: 3.5pt, y: 2.5pt),\n  table.hline(),\n"
           "  table.header([*Host*], [*n*], [*Gates*], [*SCOAP set*], [*Simul.*], [*Analytic*], [*Analytic,\\ $k = 100$*]),\n  table.hline(stroke: 0.5pt),\n" + body + "  table.hline(),\n)\n")

open(os.path.join(PAPER, "gen.typ"), "w", encoding="utf-8").write("\n".join(out))
json.dump(V, open(os.path.join(PAPER, "data", "paper_values.json"), "w"), indent=1, sort_keys=True)
print("wrote gen.typ with", len(V), "values; timing:", T is not None)
for k in sorted(V):
    print("  %-22s %s" % (k, V[k]))
