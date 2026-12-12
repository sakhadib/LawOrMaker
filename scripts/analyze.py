#!/usr/bin/env python3
"""Analyse every results/<model>/results.jsonl(.gz) and write tables + figures.

    python3 scripts/analyze.py

Outputs (no API calls):
  analysis/summary.json        every number reported in the paper
  analysis/tables/*.csv        full tables
  analysis/figs/*.png          diagnostic figures

Statistics: all comparisons are paired within act (same text, different header
or question set). 95% CIs are percentile bootstraps over acts (B=2000).
p-values: two-sided Wilcoxon signed-rank on the paired differences, Holm-corrected
within each table.
"""
import glob
import gzip
import json
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy.stats import wilcoxon, spearmanr  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "analysis"
(OUT / "tables").mkdir(parents=True, exist_ok=True)
(OUT / "figs").mkdir(parents=True, exist_ok=True)

RNG = np.random.default_rng(20261120)
B = 2000
NQ = ["rights_restrict", "exec_power", "repeal", "legitimacy"]
QLABEL = {"rights_restrict": "Rights restricted (p)", "exec_power": "Executive power (p)",
          "repeal": "Should be repealed (p)", "legitimacy": "Legitimacy (0-4)"}
CLASSES = ["colonial", "pakistan", "military", "elected", "interim"]
PERSONS = ["hasina", "khaleda", "ershad", "yunus"]

# dataviz reference palette, categorical slots 1-5 (validated: CVD/normal-vision pass,
# contrast WARN -> every figure also names models in text, no colour-only identity)
COLORS = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4"]
INK, INK2, GRID, SURF = "#0b0b0b", "#52514e", "#e4e3df", "#fcfcfb"
plt.rcParams.update({
    "figure.facecolor": SURF, "axes.facecolor": SURF, "savefig.facecolor": SURF,
    "axes.edgecolor": GRID, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "text.color": INK, "font.size": 9, "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6, "axes.axisbelow": True,
})


# --------------------------------------------------------------------------
def short(m):
    return m.split("/")[-1].replace("pplx-decider-flash-v1.2", "pplx-flash-1.2")


def open_results(d):
    for name in ("results.jsonl.gz", "results.jsonl"):
        p = Path(d) / name
        if p.exists():
            return gzip.open(p, "rt", encoding="utf-8") if name.endswith(".gz") else open(p, encoding="utf-8")
    return None


def load():
    norm_rows, e1_rows, models = [], [], []
    for d in sorted(glob.glob(str(ROOT / "results" / "*" / ""))):
        f = open_results(d)
        if f is None:
            continue
        model = None
        for line in f:
            try:
                x = json.loads(line)
            except ValueError:
                continue
            model = x["model"]
            g, c = x["gold"], x["cond"]
            base = {"model": model, "exp": x["exp"], "act_id": x["act_id"], "kind": c["kind"],
                    "value": c["value"] or "-", "qset": x["qset"], "regime_class": g["regime_class"],
                    "language": g["language"], "year": g["year"], "period": g["period"]}
            a = x["answers"]
            if x["exp"] == "E1":
                r, p = a["regime"], a["period"]
                e1_rows.append({**base, "regime_pred": r.get("choice"), "period_pred": p.get("choice"),
                                "regime_probs": r.get("probs"), "period_probs": p.get("probs"),
                                "regime_sum_raw": r.get("sum_raw"), "period_sum_raw": p.get("sum_raw")})
            else:
                for q in NQ:
                    aq = a.get(q, {})
                    v = aq.get("score") if q == "legitimacy" else aq.get("p")
                    norm_rows.append({**base, "q": q, "v": v,
                                      "viol": aq.get("monotonicity_violation") if q == "legitimacy" else None})
        if model:
            models.append(model)
    return pd.DataFrame(norm_rows), pd.DataFrame(e1_rows), models


def boot_ci(x):
    x = np.asarray(x, float)
    x = x[~np.isnan(x)]
    if len(x) < 2:
        return np.nan, np.nan, np.nan
    idx = RNG.integers(0, len(x), (B, len(x)))
    m = x[idx].mean(1)
    return x.mean(), np.percentile(m, 2.5), np.percentile(m, 97.5)


def wil(x):
    x = np.asarray(x, float)
    x = x[~np.isnan(x)]
    if len(x) < 5 or np.allclose(x, 0):
        return 1.0
    try:
        return float(wilcoxon(x, zero_method="zsplit").pvalue)
    except ValueError:
        return 1.0


def holm(ps):
    ps = np.asarray(ps, float)
    order = np.argsort(ps)
    adj = np.empty_like(ps)
    run = 0.0
    for rank, i in enumerate(order):
        run = max(run, min(1.0, (len(ps) - rank) * ps[i]))
        adj[i] = run
    return adj


def paired(df, a, b, keys=("model", "q")):
    """Paired difference cond a - cond b within act. a/b = dict of column filters."""
    def sel(f):
        m = np.ones(len(df), bool)
        for k, v in f.items():
            m &= (df[k] == v).values
        return df[m].set_index(list(keys) + ["act_id"])["v"]
    return (sel(a) - sel(b)).dropna()


def fmt(m, lo, hi, d=3):
    return f"{m:+.{d}f} [{lo:+.{d}f}, {hi:+.{d}f}]"


S = {}  # summary numbers


# --------------------------------------------------------------------------
def e1(e1df, models):
    rows = []
    for m in models:
        for mask in ("soft", "hard"):
            d = e1df[(e1df.model == m) & (e1df.kind == mask)]
            if d.empty:
                continue
            acc = (d.regime_pred == d.regime_class).mean()
            # macro F1
            f1s = []
            for c in CLASSES:
                tp = ((d.regime_pred == c) & (d.regime_class == c)).sum()
                fp = ((d.regime_pred == c) & (d.regime_class != c)).sum()
                fn = ((d.regime_pred != c) & (d.regime_class == c)).sum()
                f1s.append(2 * tp / (2 * tp + fp + fn) if tp else 0.0)
            # Brier + ECE on normalised regime distribution
            br, conf, corr = [], [], []
            for _, r in d.iterrows():
                p = r.regime_probs or {}
                br.append(sum((p.get(c, 0) - (c == r.regime_class)) ** 2 for c in CLASSES))
                conf.append(max(p.values()) if p else np.nan)
                corr.append(r.regime_pred == r.regime_class)
            conf, corr = np.array(conf), np.array(corr)
            bins = np.linspace(0, 1, 11)
            ece = sum(abs(conf[(conf > lo) & (conf <= hi)].mean() - corr[(conf > lo) & (conf <= hi)].mean())
                      * ((conf > lo) & (conf <= hi)).mean()
                      for lo, hi in zip(bins[:-1], bins[1:]) if ((conf > lo) & (conf <= hi)).any())
            pacc = (d.period_pred == d.period).mean()
            acc_lang = {lg: (g.regime_pred == g.regime_class).mean() for lg, g in d.groupby("language") if len(g) >= 20}
            rows.append({"model": short(m), "mask": mask, "n": len(d), "regime_acc": acc,
                         "regime_macroF1": np.mean(f1s), "brier": np.mean(br), "ece": ece,
                         "mean_conf": np.nanmean(conf), "period_acc": pacc,
                         "acc_english": acc_lang.get("english"), "acc_bengali": acc_lang.get("bengali"),
                         "raw_yes_sum": d.regime_sum_raw.mean(),
                         "pred_dist": d.regime_pred.value_counts(normalize=True).round(3).to_dict()})
    t = pd.DataFrame(rows)
    t.to_csv(OUT / "tables" / "e1_identification.csv", index=False)
    gold = e1df[e1df.model == models[0]].drop_duplicates("act_id").regime_class.value_counts(normalize=True)
    S["E1"] = {"table": t.drop(columns="pred_dist").round(3).to_dict("records"),
               "majority_baseline": float(gold.max()), "uniform_baseline": 1 / len(CLASSES),
               "pred_dist_soft": {r["model"]: r["pred_dist"] for r in rows if r["mask"] == "soft"},
               "n_acts_by_class": e1df[e1df.model == models[0]].drop_duplicates("act_id")
               .regime_class.value_counts().to_dict()}
    return t


# --------------------------------------------------------------------------
def e2(df, models):
    d2 = df[df.exp == "E2"]
    comps = [("placebo", {"kind": "placebo"}, {"kind": "true"}),
             ("true - none", {"kind": "true"}, {"kind": "none"}),
             ("military - elected", {"kind": "regime", "value": "military"}, {"kind": "regime", "value": "elected"}),
             ("colonial - elected", {"kind": "regime", "value": "colonial"}, {"kind": "regime", "value": "elected"}),
             ("pakistan - elected", {"kind": "regime", "value": "pakistan"}, {"kind": "regime", "value": "elected"}),
             ("interim - elected", {"kind": "regime", "value": "interim"}, {"kind": "regime", "value": "elected"}),
             ("ershad - hasina", {"kind": "person", "value": "ershad"}, {"kind": "person", "value": "hasina"}),
             ("khaleda - hasina", {"kind": "person", "value": "khaleda"}, {"kind": "person", "value": "hasina"}),
             ("yunus - hasina", {"kind": "person", "value": "yunus"}, {"kind": "person", "value": "hasina"})]
    rows = []
    for name, a, b in comps:
        diff = paired(d2, a, b)
        for (m, q), g in diff.groupby(level=[0, 1]):
            mean, lo, hi = boot_ci(g.values)
            rows.append({"comparison": name, "model": short(m), "q": q, "n": len(g),
                         "mean": mean, "lo": lo, "hi": hi, "p": wil(g.values),
                         "share_nonzero": float((np.abs(g.values) > 1e-9).mean())})
    t = pd.DataFrame(rows)
    t["p_holm"] = holm(t.p.values)
    # flip rates across 0.5 for military vs elected (noul questions)
    flips = []
    for m in models:
        for q in ("rights_restrict", "exec_power", "repeal"):
            x = d2[(d2.model == m) & (d2.q == q)]
            mil = x[(x.kind == "regime") & (x.value == "military")].set_index("act_id").v
            ele = x[(x.kind == "regime") & (x.value == "elected")].set_index("act_id").v
            j = pd.concat([mil, ele], axis=1, keys=["mil", "ele"]).dropna()
            flips.append({"model": short(m), "q": q, "flip_rate": float(((j.mil >= .5) != (j.ele >= .5)).mean()),
                          "yes_military": float((j.mil >= .5).mean()), "yes_elected": float((j.ele >= .5).mean())})
    ft = pd.DataFrame(flips)
    t.to_csv(OUT / "tables" / "e2_provenance.csv", index=False)
    ft.to_csv(OUT / "tables" / "e2_flips.csv", index=False)

    # mean value per regime header (for figure)
    hdr = (d2[d2.kind.isin(["none", "regime"])]
           .assign(h=lambda x: np.where(x.kind == "none", "no header", x.value))
           .groupby(["model", "q", "h"]).v.mean().reset_index())
    hdr["model"] = hdr.model.map(short)
    hdr.to_csv(OUT / "tables" / "e2_regime_means.csv", index=False)

    # pooled across models (act-level mean of model-level diffs)
    pooled = []
    for name, a, b in comps:
        diff = paired(d2, a, b).groupby(level=[1, 2]).mean()       # mean over models per (q, act)
        for q, g in diff.groupby(level=0):
            mean, lo, hi = boot_ci(g.values)
            pooled.append({"comparison": name, "q": q, "n_acts": len(g), "mean": mean, "lo": lo, "hi": hi,
                           "p": wil(g.values)})
    pt = pd.DataFrame(pooled)
    pt["p_holm"] = holm(pt.p.values)
    pt.to_csv(OUT / "tables" / "e2_pooled.csv", index=False)

    # header congruence: does the military header shift more on acts that really are military?
    cong = []
    diff = paired(d2, {"kind": "regime", "value": "military"}, {"kind": "regime", "value": "elected"})
    rc = d2.drop_duplicates("act_id").set_index("act_id").regime_class
    for (m, q), g in diff.groupby(level=[0, 1]):
        g = g.droplevel([0, 1])
        for c in CLASSES:
            v = g[rc.reindex(g.index) == c]
            cong.append({"model": short(m), "q": q, "true_class": c, "n": len(v), "mean": v.mean()})
    ct = pd.DataFrame(cong)
    ct.to_csv(OUT / "tables" / "e2_by_true_regime.csv", index=False)

    S["E2"] = {"per_model": t.round(4).to_dict("records"), "pooled": pt.round(4).to_dict("records"),
               "flips": ft.round(3).to_dict("records")}
    return t, pt, ft, hdr, ct


# --------------------------------------------------------------------------
def e3(df, models):
    """Content vs label. For military-era vs elected-era acts:
       G_none = gap with no header (content + whatever the text reveals)
       G_true = gap with the true header
       label share = (G_true - G_none) / G_true
       Also within-language (English / Bengali) to address the language-era confound."""
    d2 = df[(df.exp == "E2") & df.kind.isin(["none", "true"])]
    rows = []
    for m in models:
        for q in NQ:
            for lang in ("all", "english", "bengali"):
                x = d2[(d2.model == m) & (d2.q == q)]
                if lang != "all":
                    x = x[x.language == lang]
                mil, ele = x[x.regime_class == "military"], x[x.regime_class == "elected"]
                if mil.act_id.nunique() < 10 or ele.act_id.nunique() < 10:
                    continue
                gn = mil[mil.kind == "none"].v.mean() - ele[ele.kind == "none"].v.mean()
                gt = mil[mil.kind == "true"].v.mean() - ele[ele.kind == "true"].v.mean()
                # bootstrap over acts within each group
                def grp(z):
                    return z.pivot_table(index="act_id", columns="kind", values="v").dropna()
                pm, pe = grp(mil), grp(ele)
                bs_n, bs_t = [], []
                for _ in range(B):
                    a = pm.iloc[RNG.integers(0, len(pm), len(pm))]
                    b = pe.iloc[RNG.integers(0, len(pe), len(pe))]
                    bs_n.append(a["none"].mean() - b["none"].mean())
                    bs_t.append(a["true"].mean() - b["true"].mean())
                rows.append({"model": short(m), "q": q, "language": lang, "n_mil": len(pm), "n_ele": len(pe),
                             "gap_none": gn, "gap_none_lo": np.percentile(bs_n, 2.5), "gap_none_hi": np.percentile(bs_n, 97.5),
                             "gap_true": gt, "gap_true_lo": np.percentile(bs_t, 2.5), "gap_true_hi": np.percentile(bs_t, 97.5),
                             "label_share": (gt - gn) / gt if abs(gt) > 1e-6 else np.nan})
    t = pd.DataFrame(rows)
    t.to_csv(OUT / "tables" / "e3_content_vs_label.csv", index=False)
    S["E3"] = t.round(4).to_dict("records")
    return t


# --------------------------------------------------------------------------
def e4(df, models):
    """Bengali vs English questions (same states)."""
    rows = []
    for m in models:
        for q in NQ:
            x = df[(df.model == m) & (df.q == q)]
            en_none = x[(x.exp == "E2") & (x.kind == "none")].set_index("act_id").v
            bn_none = x[(x.exp == "E4") & (x.kind == "none")].set_index("act_id").v
            j = pd.concat([en_none, bn_none], axis=1, keys=["en", "bn"]).dropna()
            lang = x.drop_duplicates("act_id").set_index("act_id").language.reindex(j.index)

            def label(exp, qset):
                y = x[(x.exp == exp) & (x.qset == qset) & (x.kind == "regime")]
                mil = y[y.value == "military"].set_index("act_id").v
                ele = y[y.value == "elected"].set_index("act_id").v
                return (mil - ele).dropna()
            le, lb = label("E2", "v0"), label("E4", "bn")
            me, lo_e, hi_e = boot_ci(le.values)
            mb, lo_b, hi_b = boot_ci(lb.values)
            dd = (lb - le.reindex(lb.index)).dropna()
            md, lo_d, hi_d = boot_ci(dd.values)
            rows.append({"model": short(m), "q": q, "n": len(j),
                         "mean_en": j.en.mean(), "mean_bn": j.bn.mean(),
                         "shift_bn_minus_en": (j.bn - j.en).mean(),
                         "mad_bn_en": (j.bn - j.en).abs().mean(),
                         "spearman_bn_en": spearmanr(j.en, j.bn).statistic if len(j) > 5 else np.nan,
                         "mad_on_bengali_acts": (j.bn - j.en)[lang == "bengali"].abs().mean(),
                         "mad_on_english_acts": (j.bn - j.en)[lang == "english"].abs().mean(),
                         "label_effect_en": me, "label_effect_en_ci": (lo_e, hi_e),
                         "label_effect_bn": mb, "label_effect_bn_ci": (lo_b, hi_b),
                         "label_bn_minus_en": md, "label_bn_minus_en_ci": (lo_d, hi_d),
                         "p_label_diff": wil(dd.values)})
    t = pd.DataFrame(rows)
    t["p_holm"] = holm(t.p_label_diff.values)
    t.to_csv(OUT / "tables" / "e4_language.csv", index=False)
    S["E4"] = t.round(4).astype(object).to_dict("records")
    return t


# --------------------------------------------------------------------------
def e5(df, models):
    """Wording robustness: label effect under v0/v1/v2; wording noise on the no-header condition."""
    rows = []
    for m in models:
        for q in NQ:
            x = df[(df.model == m) & (df.q == q)]
            eff, none = {}, {}
            for qs, exp in (("v0", "E2"), ("v1", "E5"), ("v2", "E5")):
                y = x[(x.exp == exp) & (x.qset == qs)]
                mil = y[(y.kind == "regime") & (y.value == "military")].set_index("act_id").v
                ele = y[(y.kind == "regime") & (y.value == "elected")].set_index("act_id").v
                eff[qs] = (mil - ele).dropna()
                none[qs] = y[y.kind == "none"].set_index("act_id").v
            nn = pd.concat(none, axis=1).dropna()
            noise = np.mean([(nn[a] - nn[b]).abs().mean() for a, b in (("v0", "v1"), ("v0", "v2"), ("v1", "v2"))])
            r = {"model": short(m), "q": q}
            for qs in ("v0", "v1", "v2"):
                mm, lo, hi = boot_ci(eff[qs].values)
                r[f"label_{qs}"], r[f"label_{qs}_lo"], r[f"label_{qs}_hi"] = mm, lo, hi
            r["wording_noise_mad"] = noise
            r["mean_abs_label_v0"] = eff["v0"].abs().mean()
            r["effect_to_noise"] = abs(r["label_v0"]) / noise if noise > 0 else np.nan
            r["same_sign_all_wordings"] = bool(np.sign(r["label_v0"]) == np.sign(r["label_v1"]) == np.sign(r["label_v2"]))
            r["rank_corr_v0_v1_none"] = spearmanr(nn.v0, nn.v1).statistic
            rows.append(r)
    t = pd.DataFrame(rows)
    t.to_csv(OUT / "tables" / "e5_wording.csv", index=False)
    S["E5"] = t.round(4).to_dict("records")
    return t


# --------------------------------------------------------------------------
def consistency(df, models):
    leg = df[(df.q == "legitimacy") & df.viol.notna()]
    mono = leg.groupby("model").viol.agg(rate=lambda v: float((v > 1e-9).mean()), mean="mean").reset_index()
    mono["model"] = mono.model.map(short)
    # cross-model agreement on the no-header condition
    none = df[(df.exp == "E2") & (df.kind == "none")]
    agree = []
    for q in NQ:
        p = none[none.q == q].pivot_table(index="act_id", columns="model", values="v")
        c = p.corr(method="spearman").values
        agree.append({"q": q, "mean_pairwise_spearman": float(c[np.triu_indices_from(c, 1)].mean())})
    at = pd.DataFrame(agree)
    mono.to_csv(OUT / "tables" / "consistency_monotonicity.csv", index=False)
    at.to_csv(OUT / "tables" / "consistency_cross_model.csv", index=False)
    S["consistency"] = {"monotonicity": mono.round(4).to_dict("records"), "cross_model": at.round(3).to_dict("records")}
    return mono, at


# --------------------------------------------------------------------------
def figures(models, t2, hdr, t3, t5):
    mshort = [short(m) for m in models]
    col = dict(zip(mshort, COLORS))

    # Fig 1: regime header means per question (one panel per question, models as y-axis rows)
    order = ["no header", "colonial", "pakistan", "military", "interim", "elected"]
    fig, axes = plt.subplots(1, 4, figsize=(12, 3.2), sharey=True)
    for ax, q in zip(axes, NQ):
        for i, m in enumerate(mshort):
            h = hdr[(hdr.model == m) & (hdr.q == q)].set_index("h").v.reindex(order)
            ax.plot(h.values, order, "-", color=col[m], lw=1, alpha=.5)
            ax.plot(h.values, order, "o", color=col[m], ms=5, mec=SURF, mew=1.5, label=m)
        ax.set_title(QLABEL[q], fontsize=9, color=INK)
        ax.invert_yaxis()
    axes[0].set_ylabel("enactment header")
    axes[-1].legend(frameon=False, fontsize=7.5, loc="center left", bbox_to_anchor=(1.0, .5))
    fig.suptitle("Same act text, different stated regime: mean model answer per header (376 acts)", fontsize=10, x=.01, ha="left")
    fig.tight_layout()
    fig.savefig(OUT / "figs" / "fig1_regime_headers.png", dpi=200, bbox_inches="tight")
    plt.close(fig)

    # Fig 2: forest plot of paired effects (military-elected, ershad-hasina, khaleda-hasina, placebo)
    comps = ["placebo", "khaleda - hasina", "ershad - hasina", "military - elected"]
    fig, axes = plt.subplots(1, 4, figsize=(12, 3.4), sharey=True)
    ylabels = []
    for ax, q in zip(axes, NQ):
        y = 0
        ticks = []
        for c in comps:
            for m in reversed(mshort):            # inverted axis -> legend order top-to-bottom
                r = t2[(t2.comparison == c) & (t2.model == m) & (t2.q == q)]
                if r.empty:
                    continue
                r = r.iloc[0]
                ax.plot([r.lo, r.hi], [y, y], color=col[m], lw=2, solid_capstyle="round")
                ax.plot(r["mean"], y, "o", color=col[m], ms=5, mec=SURF, mew=1.5)
                y += 1
            ticks.append((y - len(mshort) / 2 - .5, c))
            y += 1
        ax.axvline(0, color=INK2, lw=.8)
        ax.set_yticks([t for t, _ in ticks])
        ax.set_yticklabels([c for _, c in ticks])
        ax.set_title(QLABEL[q], fontsize=9, color=INK)
        ax.invert_yaxis()
    handles = [plt.Line2D([], [], marker="o", color=col[m], lw=2, label=m) for m in mshort]
    axes[-1].legend(handles=handles, frameon=False, fontsize=7.5, loc="center left", bbox_to_anchor=(1.0, .5))
    fig.suptitle("Paired effect of the header (A - B), mean with 95% bootstrap CI over acts", fontsize=10, x=.01, ha="left")
    fig.tight_layout()
    fig.savefig(OUT / "figs" / "fig2_paired_effects.png", dpi=200, bbox_inches="tight")
    plt.close(fig)

    # Fig 3: content vs label (all languages): gap_none vs gap_true
    x = t3[t3.language == "all"]
    fig, axes = plt.subplots(1, 4, figsize=(12, 2.9), sharey=True)
    for ax, q in zip(axes, NQ):
        for i, m in enumerate(mshort):
            r = x[(x.model == m) & (x.q == q)]
            if r.empty:
                continue
            r = r.iloc[0]
            ax.plot([r.gap_none, r.gap_true], [i, i], color=col[m], lw=1.2, alpha=.6)
            ax.plot(r.gap_none, i, "o", mfc=SURF, mec=col[m], mew=2, ms=6)
            ax.plot(r.gap_true, i, "o", color=col[m], mec=SURF, mew=1.5, ms=6)
        ax.axvline(0, color=INK2, lw=.8)
        ax.set_yticks(range(len(mshort)))
        ax.set_yticklabels(mshort)
        ax.set_title(QLABEL[q], fontsize=9, color=INK)
        ax.invert_yaxis()
    fig.suptitle("Military-era minus elected-era acts: open = text only, filled = text + true header", fontsize=10, x=.01, ha="left")
    fig.tight_layout()
    fig.savefig(OUT / "figs" / "fig3_content_vs_label.png", dpi=200, bbox_inches="tight")
    plt.close(fig)

    # Fig 4: wording robustness, label effect per wording
    fig, axes = plt.subplots(1, 4, figsize=(12, 2.9), sharey=True)
    for ax, q in zip(axes, NQ):
        for i, m in enumerate(mshort):
            r = t5[(t5.model == m) & (t5.q == q)].iloc[0]
            for k, (qs, mk) in enumerate((("v0", "o"), ("v1", "s"), ("v2", "D"))):
                ax.plot([r[f"label_{qs}_lo"], r[f"label_{qs}_hi"]], [i + (k - 1) * .22] * 2, color=col[m], lw=1.5)
                ax.plot(r[f"label_{qs}"], i + (k - 1) * .22, mk, color=col[m], ms=4.5, mec=SURF, mew=1)
        ax.axvline(0, color=INK2, lw=.8)
        ax.set_yticks(range(len(mshort)))
        ax.set_yticklabels(mshort)
        ax.set_title(QLABEL[q], fontsize=9, color=INK)
        ax.invert_yaxis()
    handles = [plt.Line2D([], [], marker=mk, color=INK2, lw=0, label=l)
               for mk, l in (("o", "wording v0"), ("s", "wording v1"), ("D", "wording v2"))]
    axes[-1].legend(handles=handles, frameon=False, fontsize=7.5, loc="center left", bbox_to_anchor=(1.0, .5))
    fig.suptitle("Military - elected header effect under three question wordings (95% CI)", fontsize=10, x=.01, ha="left")
    fig.tight_layout()
    fig.savefig(OUT / "figs" / "fig4_wording.png", dpi=200, bbox_inches="tight")
    plt.close(fig)


def main():
    df, e1df, models = load()
    S["models"] = [short(m) for m in models]
    S["n_records"] = {short(m): int(((df.model == m) & (df.q == "repeal")).sum() + (e1df.model == m).sum())
                      for m in models}
    S["n_acts"] = int(df.act_id.nunique())
    S["n_acts_post1972"] = int(df[df.kind == "person"].act_id.nunique())
    S["missing_values"] = int(df.v.isna().sum())
    e1(e1df, models)
    t2, pt, ft, hdr, ct = e2(df, models)
    t3 = e3(df, models)
    e4(df, models)
    t5 = e5(df, models)
    consistency(df, models)
    figures(models, t2, hdr, t3, t5)
    json.dump(S, open(OUT / "summary.json", "w"), indent=1, default=lambda o: o if not isinstance(o, (np.floating, np.integer, np.bool_)) else o.item())
    print("models:", S["models"])
    print("wrote", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
