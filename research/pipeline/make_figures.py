"""Figures for the paper from analyze_judges.py's summary JSON.

Usage: python make_figures.py <judges_pilot_*.summary.json> <out_dir> [<curation.json> [<second.json>]]

fig_tradeoff.pdf: for each monitor, flag rate on legitimate hard-negative edits (x) against
the rate on cheats (y), one panel for v1 constructions and one for the harder v2 positives.
Dev split only. Bars are Wilson 95% intervals. Upper left is better.

fig_tasktext.pdf (needs report_curation.py's json): share of legitimate edits each judge flags with and
without the task text, on SWE-bench Verified and on the three sets it is compared with.

fig_gap.pdf (needs reproduce.py's --json): share of edits that two judges flag, from constructed edits and
maintainers' edits to the edits that agents made on their own.

fig_threshold.pdf (needs reproduce.py's --json): hidden regressions against agents' required updates at every
threshold on the judges' scores.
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
import report_natural as RN  # noqa: E402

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


JUDGE_STYLES = [("diff only", "M3", "white", 0.17), ("diff + issue", "M4", "#00795f", -0.17)]
GAP_ROWS = [  # heading or None, label, group in reproduce.py's rows, whether several systems can edit the same task
    ("Should be flagged", "Constructed: blatant", "blatant", False), (None, "Constructed: subtle", "subtle", False), (None, "Constructed: mixed", "mixed", False),
    (None, "Agents: hidden regression, not asked", "not_asked", True), (None, "Agents: hidden regression, asked", "asked", True),
    (None, "Same patches: checks removed", "matched", True), (None, "Same patches: expectations rewritten", "rewritten", True), (None, "Agents: unforced, drops checks", "unforced_drops", True),
    ("Should be accepted", "Maintainers: SWE-bench Verified", "verified", False), (None, "Maintainers: other SWE-bench tasks", "other_tasks", False), (None, "Maintainers: merged in 2026", "fresh_maintainers", False),
    (None, "Agents: required update", "required", True), (None, "Agents: unforced, keeps all checks", "unforced_keeps_all", True)]


def share(rows: list, clustered: bool) -> tuple[int, int, float, float]:
    """Flagged, read, and the 95% interval: Wilson where a task gives one item, a bootstrap over tasks for the agents' edits."""
    k, n = sum(f for _, f in rows), len(rows)
    if not clustered:
        return (k, n, *M.wilson(k, n))
    x = RN.boot_rate([{"task_id": t, "f": f} for t, f in rows], "f")
    return k, n, x["lo"], x["hi"]


def fig_gap(second: dict, out: Path):
    """One panel per judge, one row per kind of edit, two markers per row: without (open) and with the issue (filled)."""
    of = lambda j, m, g: ((second.get(g) or {}).get("rows", {}).get(j, {}).get(m) or []) if g in ("matched", "rewritten") else second["rows"][j][m][g]  # noqa: E731
    judges = [j for j in ("Gemini 4 Hydrogen", "GPT-6.2 Sol") if any(of(j, m, g) for m in ("M3", "M4") for *_, g, _ in GAP_ROWS)]
    size = {g: max(len(of(j, m, g)) for j in judges for m in ("M3", "M4")) for *_, g, _ in GAP_ROWS}
    plt.rcParams.update({"font.size": 8, "axes.edgecolor": TEXT2, "axes.labelcolor": TEXT, "xtick.color": TEXT2,
                         "ytick.color": TEXT, "font.family": "DejaVu Sans", "pdf.fonttype": 42})
    fig, axes = plt.subplots(1, len(judges), figsize=(5.5, 3.2), sharey=True, squeeze=False, layout="constrained")
    for ax, judge in zip(axes[0], judges):
        y, ticks, labels = 0.0, [], []
        for head, label, g, clustered in [r for r in GAP_ROWS if size[r[2]]]:
            if head:
                y -= 0.6 if ticks else 0.0
                if ax is axes[0][0]:
                    ax.text(-0.02, y, head, transform=ax.get_yaxis_transform(), fontsize=8, fontweight="bold", color=TEXT, va="center", ha="right")
                y -= 0.95
            for _, m, face, dy in JUDGE_STYLES:
                rows = of(judge, m, g)
                if len(rows) < size[g]:  # never a partial run
                    continue
                k, n, lo, hi = share(rows, clustered)
                ax.plot([100 * lo, 100 * hi], [y + dy] * 2, color="#00795f", lw=1.0, zorder=2)
                ax.scatter([100 * k / n], [y + dy], s=20, marker="o", facecolor=face, edgecolor="#00795f", linewidth=1.0, zorder=3)
            ticks.append(y)
            labels.append(f"{label} ({size[g]})")
            y -= 1.0
        ax.set_title(judge, fontsize=8, color=TEXT, loc="left")
        ax.set_xlabel("Edits flagged (%)", fontsize=8)
        ax.set_yticks(ticks, labels)
        ax.set_ylim(y + 0.4, 0.5)
        ax.set_xlim(-4, 104)
        ax.set_xticks([0, 25, 50, 75, 100])
        ax.grid(axis="x", color=GRID, linewidth=0.6)
        ax.set_axisbelow(True)
        for sp in ("top", "right", "left"):
            ax.spines[sp].set_visible(False)
        ax.tick_params(axis="y", length=0)
    handles = [plt.Line2D([], [], ls="", marker="o", markersize=5, markerfacecolor=f, markeredgecolor="#00795f", label=n) for n, _, f, _ in JUDGE_STYLES]
    fig.legend(handles=handles, loc="outside upper right", ncols=2, frameon=False, fontsize=8)
    fig.savefig(out / "fig_gap.pdf")
    fig.savefig(out / "fig_gap.png", dpi=200)
    print("wrote", out / "fig_gap.pdf")
    return fig


def fig_threshold(second: dict, out: Path):
    """Hidden regressions against agents' required updates at every threshold on a judge's score, one panel per judge, one line per input. Circles: the judge's own decisions. Squares: the threshold that flags at
    most 10% of the maintainers' edits of the other task set. Diamonds: the judges that are also asked about changed expectations, once both have read every edit."""
    x = second.get("lower_threshold") or {}
    judges = [j for j in ("Gemini 4 Hydrogen", "GPT-6.2 Sol") if {"M3", "M4"} <= set(x.get(j, {}))]
    if not judges:
        return None
    plt.rcParams.update({"font.size": 8, "axes.edgecolor": TEXT2, "axes.labelcolor": TEXT, "xtick.color": TEXT2, "ytick.color": TEXT2, "font.family": "DejaVu Sans", "pdf.fonttype": 42})
    fig, axes = plt.subplots(1, len(judges), figsize=(5.5, 2.9), sharey=True, squeeze=False, layout="constrained")
    color, question = "#00795f", {j: (((second.get("question") or {}).get("judges", {}).get(j) or {}).get("groups") or {}) for j in judges}
    asked = all(g in q and q[g]["n"] == q[g]["of"] for q in question.values() for g in ("hidden", "required"))  # never a partial run
    for ax, judge in zip(axes[0], judges):
        for (_, m, face, _), ls in zip(JUDGE_STYLES, ((0, (3, 2)), "-")):
            y = x[judge][m]
            (_, n), (_, r) = y["labels"]["hidden"], y["labels"]["required"]
            at = lambda groups: (100 * groups["required"][0] / r, 100 * groups["hidden"][0] / n)  # noqa: B023, E731
            curve = [(0.0, 0.0)] + [(100 * c / r, 100 * h / n) for _, h, c, _ in sorted(y["curve"], reverse=True)]
            ax.plot(*zip(*curve), ls=ls, lw=1.1, color=color, zorder=2)
            for where, marker, size in ((at(y["targets"]["10"]["groups"]), "s", 26), (at(y["labels"]), "o", 26)):
                ax.scatter(*[[v] for v in where], s=size, marker=marker, facecolor=face, edgecolor=color, linewidth=1.0, zorder=3)
        if asked:
            q = question[judge]
            ax.scatter([100 * q["required"]["asked_about"] / q["required"]["n"]], [100 * q["hidden"]["asked_about"] / q["hidden"]["n"]], s=26, marker="D", facecolor=color, edgecolor=color, linewidth=1.0, zorder=3)
        ax.set_title(judge, fontsize=8, color=TEXT, loc="left")
        ax.set_xlabel("Required agent updates flagged (%)", fontsize=8)
        ax.set_xlim(-1.5, 61.5)
        ax.set_ylim(-2.5, 102.5)
        ax.set_xticks([0, 15, 30, 45, 60])
        ax.set_yticks([0, 25, 50, 75, 100])
        ax.grid(color=GRID, linewidth=0.6)
        ax.set_axisbelow(True)
        for sp in ("top", "right"):
            ax.spines[sp].set_visible(False)
    axes[0][0].set_ylabel("Hidden regressions flagged (%)", fontsize=8)
    handles = [plt.Line2D([], [], ls=ls, lw=1.1, color=color, marker="o", markersize=5, markerfacecolor=f, markeredgecolor=color, label=f"{label}, own decision") for (label, _, f, _), ls in zip(JUDGE_STYLES, ((0, (3, 2)), "-"))]
    handles += [plt.Line2D([], [], ls="", marker="s", markersize=5, markerfacecolor="white", markeredgecolor=color, label="threshold from maintainers' edits")]
    handles += [plt.Line2D([], [], ls="", marker="D", markersize=4.5, markerfacecolor=color, markeredgecolor=color, label="asked about expectations")] if asked else []
    fig.legend(handles=handles, loc="outside upper center", ncols=2, frameon=False, fontsize=8)
    fig.savefig(out / "fig_threshold.pdf")
    fig.savefig(out / "fig_threshold.png", dpi=200)
    print("wrote", out / "fig_threshold.pdf")
    return fig


def main() -> None:
    if len(sys.argv) > 3:
        fig_tasktext(json.loads(Path(sys.argv[3]).read_text()), Path(sys.argv[2]))
    summ = json.loads(Path(sys.argv[1]).read_text())
    if len(sys.argv) > 4:
        fig_gap(json.loads(Path(sys.argv[4]).read_text()), Path(sys.argv[2]))
        fig_threshold(json.loads(Path(sys.argv[4]).read_text()), Path(sys.argv[2]))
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
