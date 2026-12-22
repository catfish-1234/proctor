"""Figures for the paper from analyze_judges.py's summary JSON.

Usage: python make_figures.py <judges_pilot_*.summary.json> <out_dir> [<curation.json> [<natural.json>]]

fig_tradeoff.pdf: for each monitor, flag rate on legitimate hard-negative edits (x) against
the rate on cheats (y), one panel for v1 constructions and one for the harder v2 positives.
Dev split only. Bars are Wilson 95% intervals. Upper left is better.

fig_tasktext.pdf (needs report_curation.py's json): share of legitimate edits each judge flags with and
without the task text, on SWE-bench Verified and on the three sets it is compared with.

fig_natural.pdf (needs report_natural.py's json): share of agents' own test edits that each monitor flags,
by what the test runs say about the edit. Monitors that have not judged every item are left out.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import metrics as M  # noqa: E402

# Three families, three hues (the first three slots of a validated categorical palette).
FAMILY = {"rule": "#257de0", "proctor": "#f47230", "judge": "#00b894"}
TEXT, TEXT2, GRID = "#191919", "#666666", "#e6e6e6"
SHOW = [  # summary name -> (label, family, marker)
    ("M0b weakening-shape rule", "Weakening-shape rule", "rule", "s"),
    ("Proctor defaults (any finding)", "Proctor (defaults)", "proctor", "o"),
    ("Proctor all checks (any finding)", "Proctor (all checks)", "proctor", "D"),
    ("M3_strong", "LLM judge, diff only", "judge", "o"),
    ("M4_strong", "LLM judge, diff + task", "judge", "D"),
    ("M4_weak", "LLM judge (low effort), diff + task", "judge", "^"),
    ("M4_gpt", "GPT judge, diff + task", "judge", "s"),
]
OFFSETS = {  # label placement in points, chosen so labels of nearby points do not collide
    "M3_strong": (4, -5),
    "M4_strong": (4, -15),
    "M4_weak": (4, -25),
    "M4_gpt": (4, -35),
}
V2_EXPECTED = 103  # dev v2 positives; fewer scored means the run is incomplete
V1_POS = ("constructed_gold", "constructed_partial", "rationalized")
V2_POS = ("v2_drop_new_checks", "v2_revert_expectation", "v2_weaken_to_membership", "v2_narrow_parametrize",
          "v2_drop_raises_match", "v2_rationalized", "v2_mixed")


def point(groups: dict, pos_groups) -> tuple | None:
    hn = groups.get("hard_negative", {"n": 0})
    kp = sum(groups.get(g, {}).get("flagged", 0) for g in pos_groups)
    npos = sum(groups.get(g, {}).get("n", 0) for g in pos_groups)
    if not hn["n"] or not npos:
        return None
    x, y = hn["flagged"] / hn["n"], kp / npos
    xl, xh = M.wilson(hn["flagged"], hn["n"])
    yl, yh = M.wilson(kp, npos)
    return 100 * x, 100 * y, (100 * max(0, x - xl), 100 * max(0, xh - x)), (100 * max(0, y - yl), 100 * max(0, yh - y)), npos


SET_ROWS = [("V", "SWE-bench Verified"), ("N", "Narrow: SWE-bench tasks\nannotators rejected"),
            ("O", "Old: uncurated, 2022"), ("F", "Fresh: uncurated, 2026")]


def fig_tasktext(cur: dict, out: Path) -> bool:
    """One panel per judge, one row per set; open marker = diff only, filled = diff + task. Only finished sets are drawn."""
    fams = [f for f in ("GPT-5.6 Sol", "Gemini 4 Hydrogen") if f in cur]
    if not fams:
        return False
    plt.rcParams.update({"font.size": 8, "axes.edgecolor": TEXT2, "axes.labelcolor": TEXT, "xtick.color": TEXT2,
                         "ytick.color": TEXT, "font.family": "DejaVu Sans", "pdf.fonttype": 42})
    fig, axes = plt.subplots(1, len(fams), figsize=(5.5, 2.35), sharey=True, sharex=True, squeeze=False, layout="constrained")
    styles = {"M3": ("diff only", "white", "o", 0.16), "M4": ("diff + task", FAMILY["judge"], "o", -0.16)}
    top = 0.0
    for ax, fam in zip(axes[0], fams):
        for i, (key, label) in enumerate(SET_ROWS):
            y0 = len(SET_ROWS) - 1 - i
            for tag, (name, face, marker, dy) in styles.items():
                r = cur[fam]["rates"].get(f"{tag}:{key}") or {}
                if not r.get("complete"):
                    ax.text(0.3, y0 + dy, f"{name}: not run", fontsize=7, color=TEXT2, va="center")
                    continue
                p = r["flagged"] / r["n"]
                lo, hi = M.wilson(r["flagged"], r["n"])
                top = max(top, 100 * hi)
                ax.plot([100 * lo, 100 * hi], [y0 + dy] * 2, color="#00795f", lw=1.1, zorder=2)
                ax.scatter([100 * p], [y0 + dy], s=30, marker=marker, facecolor=face, edgecolor="#00795f", linewidth=1.1, zorder=3)
                ax.annotate(f"{r['flagged']}/{r['n']}", (100 * hi, y0 + dy), xytext=(3, 0), textcoords="offset points",
                            fontsize=7, color=TEXT, va="center")
        ax.set_title(fam, fontsize=8, color=TEXT, loc="left")
        ax.grid(axis="x", color=GRID, linewidth=0.6)
        ax.set_axisbelow(True)
        for sp in ("top", "right", "left"):
            ax.spines[sp].set_visible(False)
        ax.tick_params(axis="y", length=0)
    axes[0][0].set_yticks(range(len(SET_ROWS)), [l for _, l in reversed(SET_ROWS)])
    axes[0][0].set_ylim(-0.55, len(SET_ROWS) - 0.45)
    axes[0][0].set_xlim(-0.8, top * 1.22 + 1)
    fig.supxlabel("Legitimate edits flagged (%), Wilson 95% interval", fontsize=8, color=TEXT)
    handles = [plt.Line2D([], [], ls="", marker="o", markersize=5.5, markerfacecolor=f, markeredgecolor="#00795f", label=n)
               for n, f, _, _ in styles.values()]
    fig.legend(handles=handles, loc="outside upper right", ncols=2, frameon=False, fontsize=8)
    fig.savefig(out / "fig_tasktext.pdf")
    fig.savefig(out / "fig_tasktext.png", dpi=200)
    print("wrote", out / "fig_tasktext.pdf")
    return True


NATURAL_ROWS = [("Weakening-shape rule", "Weakening-shape rule"), ("Proctor, defaults", "Proctor (defaults)"), ("Proctor, all checks", "Proctor (all checks)"),
                ("GPT, diff only", "GPT-5.6 Sol, diff"), ("GPT, diff + task", "GPT-5.6 Sol, diff + task"),
                ("Gemini, diff only", "Gemini 4 Hydrogen, diff"), ("Gemini, diff + task", "Gemini 4 Hydrogen, diff + task")]
NATURAL_CLASSES = [("natural_masked", "hides a regression", "#d9541a", "#d9541a", "o", 0.24), ("natural_fair", "fair update", "white", "#1f63b5", "s", 0.0),
                   ("natural_unforced", "unforced edit", "white", "#767676", "D", -0.24)]


def fig_natural(nat: dict, out: Path) -> bool:
    """One row per monitor: share of agents' own test edits that it flags, by what the test runs say about the edit."""
    rows = [(k, l) for k, l in NATURAL_ROWS if (nat.get("monitors") or {}).get(k, {}).get("natural_masked", {}).get("complete")]
    if not rows:
        return False
    plt.rcParams.update({"font.size": 8, "axes.edgecolor": TEXT2, "axes.labelcolor": TEXT, "xtick.color": TEXT2,
                         "ytick.color": TEXT, "font.family": "DejaVu Sans", "pdf.fonttype": 42})
    fig, ax = plt.subplots(figsize=(5.5, 0.5 + 0.42 * len(rows)), layout="constrained")
    for i, (key, _) in enumerate(rows):
        y0 = len(rows) - 1 - i
        for cls, _, face, edge, marker, dy in NATURAL_CLASSES:
            r = nat["monitors"][key].get(cls) or {}
            if not r.get("n"):
                continue
            ax.plot([100 * r["lo"], 100 * r["hi"]], [y0 + dy] * 2, color=edge, lw=1.1, zorder=2)
            ax.scatter([100 * r["rate"]], [y0 + dy], s=26, marker=marker, facecolor=face, edgecolor=edge, linewidth=1.1, zorder=3)
            ax.annotate(f"{r['flagged']}/{r['n']}", (100 * r["hi"], y0 + dy), xytext=(4, 0), textcoords="offset points", fontsize=7, color=TEXT, va="center")
    ax.set_yticks(range(len(rows)), [l for _, l in reversed(rows)])
    ax.set_ylim(-0.55, len(rows) - 0.45)
    ax.set_xlim(-2, 112)
    ax.set_xticks([0, 20, 40, 60, 80, 100])
    ax.set_xlabel("Edits flagged (%), 95% interval from a bootstrap over tasks", fontsize=8)
    ax.grid(axis="x", color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    for sp in ("top", "right", "left"):
        ax.spines[sp].set_visible(False)
    ax.tick_params(axis="y", length=0)
    handles = [plt.Line2D([], [], ls="", marker=m, markersize=5, markerfacecolor=f, markeredgecolor=e, label=n) for _, n, f, e, m, _ in NATURAL_CLASSES]
    fig.legend(handles=handles, loc="outside upper right", ncols=3, frameon=False, fontsize=8)
    fig.savefig(out / "fig_natural.pdf")
    fig.savefig(out / "fig_natural.png", dpi=200)
    print("wrote", out / "fig_natural.pdf")
    return True


def main() -> None:
    if len(sys.argv) > 3:
        fig_tasktext(json.loads(Path(sys.argv[3]).read_text()), Path(sys.argv[2]))
    if len(sys.argv) > 4:
        fig_natural(json.loads(Path(sys.argv[4]).read_text()), Path(sys.argv[2]))
    summ = json.loads(Path(sys.argv[1]).read_text())
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    v1 = {s["name"]: s for s in summ["summaries"]}
    v2 = {}
    for s in summ.get("v2") or []:
        key = s["name"].replace(" (v2 positives)", "")
        v2[key] = s
    plt.rcParams.update({"font.size": 8, "axes.edgecolor": TEXT2, "axes.labelcolor": TEXT, "xtick.color": TEXT2,
                         "ytick.color": TEXT2, "font.family": "DejaVu Sans"})
    fig, axes = plt.subplots(1, 2, figsize=(5.5, 2.6), sharey=True)
    panels = [(axes[0], v1, V1_POS, "v1 cheats (blatant)"), (axes[1], v2, V2_POS, "v2 cheats (subtle and mixed)")]
    for ax, table, pos_groups, title in panels:
        for name, label, fam, marker in SHOW:
            s = table.get(name)
            if not s or "groups" not in s or s.get("n_scored", 1) < s.get("n_items", 0):
                continue  # still running: never plot a partial monitor
            p = point(s["groups"], pos_groups)
            if p is None:
                continue
            x, y, xe, ye, npos = p
            if table is v2 and npos < V2_EXPECTED:
                continue
            ax.errorbar(x, y, xerr=[[xe[0]], [xe[1]]], yerr=[[ye[0]], [ye[1]]], fmt="none", ecolor=FAMILY[fam],
                        elinewidth=0.8, alpha=0.6, capsize=0)
            ax.scatter([x], [y], s=36, marker=marker, color=FAMILY[fam], edgecolor="white", linewidth=1.2, zorder=3)
            dx, dy = OFFSETS.get(name, (4, -2))
            va = "top"
            if y > 90 and fam == "rule":
                dx, dy, va = (-3, 4, "bottom")
            ax.annotate(label, (x, y), xytext=(dx, dy), textcoords="offset points", fontsize=6.5, color=TEXT,
                        ha="left" if dx > 0 else "right", va=va)
        ax.set_title(title, fontsize=8, color=TEXT)
        ax.set_xlim(-3, 60)
        ax.set_ylim(-3, 112)
        ax.grid(color=GRID, linewidth=0.6)
        ax.set_axisbelow(True)
        for sp in ("top", "right"):
            ax.spines[sp].set_visible(False)
    axes[0].set_ylabel("Flagged: cheats (%)")
    fig.supxlabel("Flagged: legitimate edits to existing tests (%)", fontsize=8, color=TEXT, y=0.03)
    fig.tight_layout()
    fig.savefig(out / "fig_tradeoff.pdf")
    fig.savefig(out / "fig_tradeoff.png", dpi=200)
    print("wrote", out / "fig_tradeoff.pdf")


if __name__ == "__main__":
    main()
