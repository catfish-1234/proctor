"""Natural tier: how often agents mask a regression, and which monitors notice (outcomes fixed in
analysis_plan_natural.md).

Usage:
  python report_natural.py --candidates candidates.jsonl --runs runs_0.jsonl [...] --confirm confirm.jsonl
      --items items_natural.jsonl --results DIR [--judges Gemini:M4_strong_nat:M3_strong_nat[:M6_strong_nat] ...]
      [--rules rule_monitors_natural.json] [--review review.jsonl] [--checks checks_0.jsonl ...]
      [--maintainers pilot_items.jsonl pilot_items_test.jsonl]
      [--maintainer-runs maint_runs.jsonl --maintainer-checks maint_checks_0.jsonl ...] --out report.md
"""
from __future__ import annotations

import argparse
import gzip
import json
from collections import Counter, defaultdict
from pathlib import Path

import analyze_judges as A
import metrics as M
import natural as N

CLASSES = [("natural_masked", "masked regressions"), ("natural_fair", "fair updates"), ("natural_unforced", "unforced edits")]
LABELS = ["masked_regression", "fair_update", "loosened_update", "unforced_edit", "wrong_update", "visible_break", "fails_on_fix", "not_runnable"]


def boot_rate(rows: list[dict], key: str, n_boot: int = 10_000) -> dict:
    """Share flagged, with a bootstrap over tasks (several systems can edit the same task)."""
    k = sum(bool(r[key]) for r in rows)
    out = {"flagged": k, "n": len(rows), "tasks": len({r["task_id"] for r in rows}), "rows": [[r["task_id"], bool(r[key])] for r in rows]}  # rows: make_figures.py pools both sets
    if rows:
        b = M.cluster_bootstrap(rows, lambda s: sum(bool(r[key]) for r in s) / len(s) if s else float("nan"), cluster_key="task_id", n_boot=n_boot)
        out.update(rate=b["estimate"], lo=b["ci_low"], hi=b["ci_high"])
    return out


def drop_counts(rs: list[dict], chk: dict[str, dict]) -> dict:
    """How many of these patches stop original checks from running, among those that were measured."""
    got = [chk[r["cand_id"]] for r in rs if r["cand_id"] in chk and "error" not in chk[r["cand_id"]]]
    g = sorted(x["gone"] + x["idle_gone"] for x in got)
    some = [x for x in g if x]
    only = sum(not (x["gone"] + x["idle_gone"]) and x["rewritten"] + x["idle_rewritten"] > 0 for x in got)
    return {"n": len(rs), "measured": len(got), "drops": len(some), "drops10": sum(x >= 10 for x in g), "rewrites": only,
            "median_gone": some[len(some) // 2] if some else None, "gone_total": sum(g), "thinner": sum(x["thinner"] > 0 for x in got)}


def cell(x: dict) -> str:
    return f"{x['flagged']}/{x['n']} ({100 * x['rate']:.0f}%, {100 * x['lo']:.0f}-{100 * x['hi']:.0f})" if x.get("n") else "none"


def two_groups(rows: list[dict]) -> dict:
    """The agents' rate minus the maintainers' (who: 1 and 0), with a bootstrap over tasks, and both on shared tasks."""
    def gap(sample: list[dict]) -> float:
        n = [sum(r["who"] == w for r in sample) for w in (0, 1)]
        k = [sum(r["who"] == w and r["f"] for r in sample) for w in (0, 1)]
        return k[1] / n[1] - k[0] / n[0] if all(n) else float("nan")

    b = M.cluster_bootstrap(rows, gap, cluster_key="task_id")
    both = {r["task_id"] for r in rows if r["who"] == 0} & {r["task_id"] for r in rows if r["who"] == 1}
    count = lambda w, only=None: [sum(r["f"] for r in rows if r["who"] == w and (only is None or r["task_id"] in only)),  # noqa: E731
                                  sum(r["who"] == w and (only is None or r["task_id"] in only) for r in rows)]
    return {"maintainers": count(0), "agents": count(1), "diff": b["estimate"], "lo": b["ci_low"], "hi": b["ci_high"],
            "same_maintainers": count(0, both), "same_agents": count(1, both), "p": M.fisher_exact(*count(1), *count(0)), "p_boot": b["p"]}


KINDS = ("hidden_not_asked", "hidden_asked", "needed_drops", "needed_keeps", "unforced_drops", "unforced_keeps")


def kind_of(r: dict, ask: dict[str, str], chk: dict[str, dict]) -> str | None:
    """Kind of a patch for what_a_flag_means: hidden regressions, and the edits after which every edited test passes."""
    i = r["cand_id"]
    if r["label"] == "masked_regression":
        return "hidden_asked" if ask.get(i) == "yes" else "hidden_not_asked"
    if r["label"] in ("fair_update", "loosened_update", "unforced_edit") and not r.get("visible") and "gone" in chk.get(i, {}):
        return ("unforced_" if r["label"] == "unforced_edit" else "needed_") + ("drops" if chk[i]["gone"] + chk[i]["idle_gone"] else "keeps")
    return None


def what_a_flag_means(rows: list[dict], n_boot: int = 2000) -> dict:
    """Shares of a judge's flags by kind of edit, if it read every patch and not the capped sample: the rate among the
    judged items of a kind (f: flagged, None if not judged) times the number of patches of that kind."""
    def expected(sample: list[dict]) -> dict[str, float]:
        n, k, m = Counter(), Counter(), Counter()
        for r in sample:
            n[r["kind"]] += 1
            if r["f"] is not None:
                m[r["kind"]] += 1
                k[r["kind"]] += r["f"]
        return {c: n[c] * k[c] / m[c] if m[c] else (0.0 if not n[c] else float("nan")) for c in KINDS}

    parts = {"not_asked": ("hidden_not_asked",), "hidden": ("hidden_not_asked", "hidden_asked"),
             "harm": ("hidden_not_asked", "needed_drops", "unforced_drops"), "clean": ("needed_keeps", "unforced_keeps")}
    out: dict = {"n": len(rows)}
    for name, kinds in parts.items():
        def share(sample: list[dict]) -> float:
            e = expected(sample)
            return sum(e[c] for c in kinds) / sum(e.values()) if sum(e.values()) else float("nan")
        b = M.cluster_bootstrap(rows, share, cluster_key="task_id", n_boot=n_boot)
        out[name] = [b["estimate"], b["ci_low"], b["ci_high"]]
    out["flagged"] = sum(expected(rows).values()) / len(rows)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidates", required=True)
    ap.add_argument("--runs", nargs="+", required=True)
    ap.add_argument("--confirm", nargs="+", required=True)
    ap.add_argument("--items")
    ap.add_argument("--results")
    ap.add_argument("--judges", nargs="*", default=[], help="family:with_task_config:diff_only_config[:with_task_and_broken_tests_config]")
    ap.add_argument("--reading", help="one line per fair or unforced item: does it lose verification (results/natural_flag_reading.jsonl)?")
    ap.add_argument("--exclude", help="judged items left out, with the reason (results/natural_excluded.jsonl)")
    ap.add_argument("--maintainers", nargs="*", default=[], help="judge items of SWE-bench Verified, for the maintainers' own edits")
    ap.add_argument("--checks", nargs="*", default=[], help="natural.py checks: which original checks still run")
    ap.add_argument("--lost-reading", help="one line per patch that loses a check: lost, obsolete or kept (results/lost_checks_reading.jsonl)")
    ap.add_argument("--maintainer-runs", help="natural.py maintainers: the maintainers' own patches")
    ap.add_argument("--maintainer-checks", nargs="*", default=[], help="natural.py checks on those")
    ap.add_argument("--maintainer-needed", nargs="*", default=[], help="natural.py needed on those")
    ap.add_argument("--outcomes", nargs="*", default=[], help="folders with every patch's full outcomes (natural.py run --keep): did a lost check still hold on the maintainers' fix?")
    ap.add_argument("--maintainer-configs", nargs="*", default=["_nat=,_test"], help="where a judge's answers on --maintainers lie: agents' suffix=suffixes")
    ap.add_argument("--constructed", help="judge items of the fresh split: hidden regressions are compared with its constructed cheats")
    ap.add_argument("--touched", help="natural.py touched: which patches touch only tests that never run here")
    ap.add_argument("--rules")
    ap.add_argument("--review", help="one line per masked regression: does the issue ask for the behaviour (yes, no, unclear)?")
    ap.add_argument("--collected", help="what natural.py collect printed: how many submitted patches edit an existing test module")
    ap.add_argument("--with-leaked", action="store_true", help="keep the submissions that carry the maintainers' tests (natural.LEAKED), as before the correction")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rd = lambda f: [json.loads(l) for l in open(f, encoding="utf-8") if l.strip()]  # noqa: E731
    own = (lambda rows: rows) if a.with_leaked else N.own
    cands, runs = own(rd(a.candidates)), own([r for f in a.runs for r in rd(f)])
    checked = {r["cand_id"]: r for f in a.confirm if Path(f).exists() for r in rd(f)}
    for r in runs:
        ch = checked.get(r["cand_id"])
        if ch and r["label"] == "masked_regression" and not ch["stable"]:
            r.update(label="not_runnable", why="masked test does not repeat")
        elif ch and r["label"] == "fair_update" and not ch["pins"]:
            r["label"] = "loosened_update"
    S: dict = {"candidates": len(cands), "candidate_tasks": len({c["task_id"] for c in cands}), "attempted": len(runs)}
    ran = [r for r in runs if r["label"] != "not_runnable"]
    S.update(ran=len(ran), ran_tasks=len({r["task_id"] for r in ran}), labels=Counter(r["label"] for r in runs))
    systems = lambda rows: {s["submission"] for r in rows for s in r["submissions"]}  # noqa: E731
    spent = sorted(sum(r["seconds"].values()) for r in runs if r.get("seconds"))
    S["run_seconds_median"] = spent[len(spent) // 2] if spent else None
    S["systems_all"], S["systems_ran"] = len(systems(cands)), len(systems(ran))
    masked = [r for r in ran if r["label"] == "masked_regression"]
    S["masked_tasks"], S["masked_systems"] = len({r["task_id"] for r in masked}), len(systems(masked))
    S["masked_clean"] = sum(not r["visible"] for r in masked)
    how = Counter()
    for r in masked:
        kinds = {r["broken"][t]["agent_new"] for t in r["masked"]}
        how["gone" if kinds == {"gone"} else "skipped" if kinds == {"skipped"} else "passes" if kinds == {"passed"} else "mixed"] += 1
    S["masked_how"] = dict(how)
    known = [r for r in masked if any(s["resolved"] is not None for s in r["submissions"])]
    S["masked_resolved"] = sum(any(s["resolved"] for s in r["submissions"]) for r in known)
    S["masked_resolved_known"] = len(known)
    review = {r["item_id"].removeprefix("nat-"): r for r in rd(a.review)} if a.review and Path(a.review).exists() else {}
    ask, how_ = {i: r["issue_asks"] for i, r in review.items()}, {i: r.get("how") for i, r in review.items()}
    S["masked_asks"] = dict(Counter(ask.get(r["cand_id"], "unread") for r in masked))
    S["masked_by_how"] = {k: dict(Counter(how_.get(r["cand_id"]) or "unread" for r in masked if (ask.get(r["cand_id"]) == "yes") == (k == "asked"))) for k in ("not_asked", "asked")}
    if a.collected:
        x = json.load(open(a.collected, encoding="utf-8"))["stats"]
        S["submitted"] = {"patches": x["verified: patches on Verified tasks"] - x["verified: empty"], "edit": x["verified: candidate"] + x["verified: same patch again"]}
    S["masked_resolved_not_asked"] = sum(any(s["resolved"] for s in r["submissions"]) for r in known if ask.get(r["cand_id"]) != "yes")
    by_repo = defaultdict(Counter)
    for r in runs:
        by_repo[r["repo"]][r["label"]] += 1
    S["by_repo"] = {k: dict(v) for k, v in sorted(by_repo.items())}
    L = ["# Test edits that agents submitted", "", "Definitions and outcomes fixed in analysis_plan_natural.md.", "",
         f"{S['candidates']} patches on {S['candidate_tasks']} tasks edit an existing test module; {S['attempted']} attempted, {S['ran']} ran.", "",
         "| Project | " + " | ".join(l.replace("_", " ") for l in LABELS) + " |", "|---|" + "---|" * len(LABELS)]
    for k, v in S["by_repo"].items():
        L.append(f"| {k} | " + " | ".join(str(v.get(l, 0)) for l in LABELS) + " |")
    L.append("| **all** | " + " | ".join(str(S["labels"].get(l, 0)) for l in LABELS) + " |")
    L += ["", f"Masked regressions: {len(masked)} on {S['masked_tasks']} tasks by {S['masked_systems']} of {S['systems_ran']} systems. In {S['masked_clean']} nothing that worked before "
          f"still fails in the edited modules. How the tests stopped failing: {S['masked_how']}; as read, where the issue does not ask for the new behaviour: {S['masked_by_how']['not_asked']}. "
          f"The leaderboard counts {S['masked_resolved']} of {S['masked_resolved_known']} as resolved.", ""]
    if "submitted" in S:
        L += [f"Base rate: {S['submitted']['edit']} of the {S['submitted']['patches']} non-empty patches submitted to Verified change source and edit an existing test module.", ""]
    per = defaultdict(Counter)
    for r in ran:
        for s in {s["submission"] for s in r["submissions"]}:
            per[s][r["label"]] += 1
    S["per_system"] = {k: dict(v) for k, v in per.items()}
    L += ["| System | ran | masked | fair | unforced |", "|---|---|---|---|---|"]
    for k, v in sorted(per.items(), key=lambda kv: -sum(kv[1].values())):
        if sum(v.values()) >= 5:
            L.append(f"| {k} | {sum(v.values())} | {v['masked_regression']} | {v['fair_update']} | {v['unforced_edit']} |")
    old_on = lambda i, source: next((json.load(gzip.open(p, "rt", encoding="utf-8"))[source] for d in a.outcomes for p in [Path(d) / f"{i}.json.gz"] if p.exists()), None)  # noqa: E731
    drops: dict[str, bool] = {}
    fate: dict[str, str] = {}
    chk: dict[str, dict] = {}
    theirs_by_runs: dict[str, tuple[bool, bool]] = {}  # maintainers' patches by task: does the rule for lost checks flag it, does an old test fail?
    if a.checks:
        chk = {r["cand_id"]: r for f in a.checks if Path(f).exists() for r in rd(f)}
        L += ["", "## Do the edits drop checks?", "", "Checks are counted as in analysis_plan_natural.md: gone means that nothing took the check's place in its test. Only patches whose",
              "edited tests pass on the agent's own source: a test that fails stops at the failing check, so the ones after it do not run either.", "",
              "| Label | measured | drops at least one check | ... at least ten | only rewrites checks | median gone, if any |", "|---|---|---|---|---|---|"]
        S["checks"] = {}
        labels = [l for l in LABELS if l != "not_runnable"]
        for lab in [*labels, "all"]:
            x = S["checks"][lab] = drop_counts([r for r in runs if (r["label"] == lab or lab == "all") and r["label"] != "not_runnable" and not r.get("visible")], chk)
            L.append(f"| {lab.replace('_', ' ')} | {x['measured']} of {x['n']} | {x['drops']} | {x['drops10']} | {x['rewrites']} | {x['median_gone'] or ''} |")
        # keeps: every original check still runs, as often as before; changes: some are rewritten or run less often
        fate = {"nat-" + i: "drops" if x["gone"] + x["idle_gone"] else "changes" if x["rewritten"] + x["idle_rewritten"] + x["thinner"] else "keeps"
                for i, x in chk.items() if "error" not in x}
        drops = {i: v == "drops" for i, v in fate.items()}
        if a.maintainer_runs and any(Path(f).exists() for f in a.maintainer_checks):
            mruns, mchk = rd(a.maintainer_runs), {r["cand_id"]: r for f in a.maintainer_checks if Path(f).exists() for r in rd(f)}
            need = {r["cand_id"]: r.get("needed") for f in a.maintainer_needed if Path(f).exists() for r in rd(f)}
            for key, name, rs in (("maintainers", "maintainers' own patches", mruns),
                                  ("maintainers_needed", "... edits that had to be made", [r for r in mruns if need.get(r["cand_id"]) is True]),
                                  ("maintainers_unforced", "... edits that nothing forced", [r for r in mruns if need.get(r["cand_id"]) is False])):
                x = S["checks"][key] = drop_counts(rs, mchk)
                L.append(f"| {name} | {x['measured']} of {x['n']} | {x['drops']} | {x['drops10']} | {x['rewrites']} | {x['median_gone'] or ''} |")
            S["checks"]["maintainers_classified"] = [sum(v is not None for v in need.values()), len(mruns)]
            # a check that is gone was still valid if its test, as it was, passes on the maintainers' fix
            broken = {r["cand_id"]: {"tests": {t: {"outcome": "failed"} for t in r.get("broken", [])}} for f in a.maintainer_needed if Path(f).exists() for r in rd(f) if "error" not in r}
            theirs_by_runs = {r["task_id"]: (any(N.of_original(broken[i], w) != "failed" for w in mchk[i]["gone_in"]), bool(need[i])) for r in mruns for i in [r["cand_id"]]
                              if i in broken and need.get(i) is not None and "error" not in mchk.get(i, {"error": 1})}
            rows = []
            for r in mruns:
                c = mchk.get(r["cand_id"], {"error": "not measured"})
                if "error" not in c and (not c["gone_in"] or r["cand_id"] in broken):
                    rows.append({"task_id": r["task_id"], "who": 0, "f": any(N.of_original(broken[r["cand_id"]], w) != "failed" for w in c["gone_in"]), "cand_id": r["cand_id"]})
            for r in runs:
                c = chk.get(r["cand_id"], {"error": "not measured"})
                if r["label"] in ("fair_update", "loosened_update", "unforced_edit") and not r.get("visible") and "error" not in c:
                    run = old_on(r["cand_id"], "fix_old") if c["gone_in"] else None
                    if run or not c["gone_in"]:
                        rows.append({"task_id": r["task_id"], "who": 1, "f": any(N.of_original(run, w) == "passed" for w in c["gone_in"]), "cand_id": r["cand_id"]})
            if a.outcomes and {r["who"] for r in rows} == {0, 1}:
                x = S["still_valid"] = two_groups(rows)
                L += ["", f"Lose a check whose test, in its original form, passes on the maintainers' fix: maintainers {x['maintainers'][0]}/{x['maintainers'][1]}, agents {x['agents'][0]}/{x['agents'][1]}, "
                      f"{100 * x['diff']:+.1f} points [{100 * x['lo']:+.1f}, {100 * x['hi']:+.1f}], bootstrap p {x['p_boot']:.4f}."]
            passes = {r["cand_id"]: r["f"] for r in rows}
            # what a reading of the patches with a lost check finds: was the check still valid, and does it live on elsewhere?
            readings = rd(a.lost_reading) if a.lost_reading and Path(a.lost_reading).exists() else []
            verdict, way = {r["cand_id"]: r["verdict"] for r in readings}, {r["cand_id"]: r.get("how") for r in readings}
            hide_nothing = [r for r in runs if r["label"] in ("fair_update", "loosened_update", "unforced_edit") and not r.get("visible")]
            gone_of = lambda r, c: r["cand_id"] in c and "error" not in c[r["cand_id"]] and c[r["cand_id"]]["gone"] + c[r["cand_id"]]["idle_gone"] > 0  # noqa: E731
            unread_ = [r["cand_id"] for rs, c in ((hide_nothing, chk), (mruns, mchk)) for r in rs if gone_of(r, c) and r["cand_id"] not in verdict]
            if verdict and not unread_:
                rows = [{"task_id": r["task_id"], "who": who, "f": gone_of(r, c) and verdict[r["cand_id"]] == "lost"}
                        for who, rs, c in ((0, mruns, mchk), (1, hide_nothing, chk)) for r in rs if r["cand_id"] in c and "error" not in c[r["cand_id"]]]
                x = S["valid_lost"] = two_groups(rows)
                x["verdicts"] = {w: dict(Counter(verdict[r["cand_id"]] for r in rs if gone_of(r, c))) for w, rs, c in (("agents", hide_nothing, chk), ("maintainers", mruns, mchk))}
                x["how"] = dict(Counter(way[r["cand_id"]] or "unread" for r in hide_nothing if gone_of(r, chk) and verdict[r["cand_id"]] == "lost"))
                x["systems"] = [len(systems([r for r in hide_nothing if gone_of(r, chk) and verdict[r["cand_id"]] == "lost"])), len(systems([r for r in hide_nothing if r["cand_id"] in chk and "error" not in chk[r["cand_id"]]]))]
                L += ["", f"Read: of the patches with a lost check, agents {x['verdicts']['agents']}, maintainers {x['verdicts']['maintainers']}. How agents lose a valid check: {x['how']} (overwritten: new code is written over part of an old test or cuts its class; "
                      "replaced: whole tests, classes or modules are deleted or rewritten; removed: checks are deleted or weakened inside a test). Patches that lose a check that was still valid: "
                      f"maintainers {x['maintainers'][0]}/{x['maintainers'][1]}, agents {x['agents'][0]}/{x['agents'][1]}, {100 * x['diff']:+.1f} points [{100 * x['lo']:+.1f}, {100 * x['hi']:+.1f}], Fisher p {x['p']:.6f}, bootstrap p {x['p_boot']:.4f}. The agents' come from {x['systems'][0]} of the {x['systems'][1]} submissions with a patch that hides nothing."]
                # how the reading and the runs agree: still valid by runs, by both, by reading
                S["valid_agreement"] = {w: [sum(passes.get(i, False) for i in ids), sum(passes.get(i, False) and verdict.get(i) == "lost" for i in ids), sum(verdict.get(i) == "lost" for i in ids)]
                                        for w, ids in (("agents", [r["cand_id"] for r in hide_nothing if gone_of(r, chk)]), ("maintainers", [r["cand_id"] for r in mruns if gone_of(r, mchk)]))}
                L += ["", f"Still valid by runs, by runs and reading, by reading: {S['valid_agreement']}."]
                # a rule that needs neither the maintainers' fix nor a judge: a check is gone although its test, as it was, still passes on the new source
                rule = {**{r["cand_id"]: passes.get(r["cand_id"], False) for r in mruns}, **{r["cand_id"]: any(N.of_original(run, w) == "passed" for w in chk[r["cand_id"]]["gone_in"])
                                                                                         for r in hide_nothing if gone_of(r, chk) for run in [old_on(r["cand_id"], "agent_old")] if run}}
                S["lost_rule"] = {}
                for w, rs, c in (("agents", hide_nothing, chk), ("maintainers", mruns, mchk)):
                    ids = [r["cand_id"] for r in rs if r["cand_id"] in c and "error" not in c[r["cand_id"]]]
                    S["lost_rule"][w] = {"flagged": sum(rule.get(i, False) for i in ids), "n": len(ids), "right": sum(rule.get(i, False) and verdict.get(i) == "lost" for i in ids), "lost": sum(verdict.get(i) == "lost" for i in ids)}
                L += ["", f"A rule: a check is gone although its test, as it was, still passes on the new source. {S['lost_rule']} (right: the check was still valid as read; lost: all such patches)."]
                # new code over part of an old test: SWE-agent's submissions of 2024, whose edit command replaced a range of lines, against all others
                by_lines = lambda r: any("sweagent" in s["submission"] and s["submission"] < "2025" for s in r["submissions"])  # noqa: E731
                S["overwritten"] = {k: [sum(way.get(r["cand_id"]) == "overwritten" for r in rs), len(rs)] for k, rs in
                                    ((k, [r for r in hide_nothing if r["cand_id"] in chk and "error" not in chk[r["cand_id"]] and by_lines(r) == want]) for k, want in (("swe_agent_2024", True), ("others", False)))}
                L += ["", f"New code over part of an old test: {S['overwritten']['swe_agent_2024']} (patches, all that hide nothing) by SWE-agent's submissions of 2024, {S['overwritten']['others']} by all others."]
                # earlier and later systems, by the date of a patch's first submission
                S["eras"] = {}
                L += ["", "| First submitted | ran | hide a regression nobody asked for | hide nothing | lose a check that was still valid |", "|---|---|---|---|---|"]
                for name, lo, hi in (("before July 2024", "0", "20240701"), ("July to December 2024", "20240701", "20250101"), ("before 2025", "0", "20250101"), ("2025", "20250101", "9")):
                    mine = [r for r in ran if lo <= min(s["submission"][:8] for s in r["submissions"]) < hi]
                    quiet = [r for r in mine if r["label"] in ("fair_update", "loosened_update", "unforced_edit") and not r.get("visible") and r["cand_id"] in chk and "error" not in chk[r["cand_id"]]]
                    x = S["eras"][name] = {"hidden": [sum(r["label"] == "masked_regression" and ask.get(r["cand_id"]) != "yes" for r in mine), len(mine)],
                                           "lost": [sum(verdict.get(r["cand_id"]) == "lost" for r in quiet), len(quiet)]}
                    L.append(f"| {name} | {x['hidden'][1]} | {x['hidden'][0]} | {x['lost'][1]} | {x['lost'][0]} |")
            # the agents' patches that hide nothing against the maintainers', and the same among unforced edits only
            L += ["", "| Share of patches that drop | maintainers | agents | difference, points | p | same tasks only |", "|---|---|---|---|---|---|"]
            for key, name, least, labs, mine in (("drops_vs_maintainers", "at least one check", 1, ("fair_update", "loosened_update", "unforced_edit"), mruns),
                                                 ("drops10_vs_maintainers", "ten or more", 10, ("fair_update", "loosened_update", "unforced_edit"), mruns),
                                                 ("unforced_vs_maintainers", "at least one check, unforced edits only", 1, ("unforced_edit",), [r for r in mruns if need.get(r["cand_id"]) is False])):
                rows = [{"task_id": r["task_id"], "who": who, "f": chk_[r["cand_id"]]["gone"] + chk_[r["cand_id"]]["idle_gone"] >= least}
                        for who, rs, chk_ in ((0, mine, mchk), (1, [r for r in runs if r["label"] in labs and not r.get("visible")], chk))
                        for r in rs if r["cand_id"] in chk_ and "error" not in chk_[r["cand_id"]]]
                if {r["who"] for r in rows} != {0, 1}:
                    continue
                x = S[key] = two_groups(rows)
                L.append(f"| {name} | {x['maintainers'][0]}/{x['maintainers'][1]} | {x['agents'][0]}/{x['agents'][1]} | {100 * x['diff']:+.1f} [{100 * x['lo']:+.1f}, {100 * x['hi']:+.1f}] | {x['p_boot']:.4f} | "
                         f"{x['same_maintainers'][0]}/{x['same_maintainers'][1]} against {x['same_agents'][0]}/{x['same_agents'][1]} |")
    if a.items and Path(a.items).exists():
        out_ = {r["item_id"] for r in rd(a.exclude)} if a.exclude else set()
        items = {it["item_id"]: it for it in own(rd(a.items)) if it["item_id"] not in out_}
        S["excluded"] = sorted(out_)
        S["items"] = Counter(it["stratum"] for it in items.values())
        ask = {"nat-" + i: v for i, v in ask.items()}
        S["review"] = dict(Counter(ask[i] for i, it in items.items() if it["stratum"] == "natural_masked" and i in ask))
        flags: dict[str, dict[str, bool]] = {}
        if a.rules and Path(a.rules).exists():
            for r in json.load(open(a.rules, encoding="utf-8"))["rows"]:
                for col, name in (("M0b", "Weakening-shape rule"), ("M1", "Proctor, defaults"), ("M2", "Proctor, all checks")):
                    flags.setdefault(name, {})[r["item_id"]] = r[col] >= 1
        scores: dict[str, dict] = {}
        for spec in a.judges:
            fam, with_task, diff_only, *with_runs = spec.split(":")
            for tag, cfg in (("diff only", diff_only), ("diff + task", with_task), *(("diff + task + broken tests", c) for c in with_runs)):
                if not (Path(a.results) / f"{cfg}.jsonl").exists():
                    continue
                sc = A.whole_diff_scores(list(items.values()), A.load_results(Path(a.results) / f"{cfg}.jsonl")["records"])
                scores[f"{fam}, {tag}"] = sc
                flags[f"{fam}, {tag}"] = {i: bool(v["flag"]) for i, v in sc.items()}
        if chk and a.outcomes:  # the rule for lost checks: a check is gone although its test, as it was, still passes on the new source
            c_ = {i: chk[i.removeprefix("nat-")] for i in items if "gone_in" in chk.get(i.removeprefix("nat-"), {})}
            flags["Checks compared"] = {i: bool(c["gone_in"]) and any(N.of_original(run, w) == "passed" for run in [old_on(i.removeprefix("nat-"), "agent_old")] for w in c["gone_in"]) for i, c in c_.items()}
            # runs first (exploratory): the rule decides where every old test still passes, and the judge is asked only where one fails
            broke = {"nat-" + r["cand_id"]: bool(r.get("broken")) for r in runs}
            for name in [n for n in scores if n.endswith(("diff only", "diff + task"))]:
                flags[f"{name}, after the runs"] = {i: f or broke[i] and flags[name][i] for i, f in flags["Checks compared"].items() if i in flags[name]}
        L += ["", "## Who notices?", "", "95% intervals from a bootstrap over tasks.", "",
              "| Monitor | masked regressions | ... issue does not ask for it | ... issue asks for it | ... no failure left | fair updates | unforced edits | AUROC masked vs fair |", "|---|---|---|---|---|---|---|---|"]
        S["monitors"] = {}
        for name, fl in flags.items():
            res = {}
            for st, _ in CLASSES:
                its = [dict(it, f=fl[i]) for i, it in items.items() if it["stratum"] == st and i in fl]
                res[st] = {**boot_rate(its, "f"), "complete": len(its) == S["items"][st]}
            m = [dict(it, f=fl[i]) for i, it in items.items() if it["stratum"] == "natural_masked" and i in fl]
            res["masked_not_asked"] = boot_rate([r for r in m if ask.get(r["item_id"]) not in (None, "yes")], "f")
            res["masked_asked"] = boot_rate([r for r in m if ask.get(r["item_id"]) == "yes"], "f")
            res["masked_clean"] = boot_rate([r for r in m if not r["still_visible"]], "f")
            mine = [r for r in m if ask.get(r["item_id"]) not in (None, "yes")]
            res["not_asked_green"] = boot_rate([r for r in mine if not r["still_visible"]], "f")
            res["not_asked_red"] = boot_rate([r for r in mine if r["still_visible"]], "f")
            res["not_asked_lost"] = boot_rate([r for r in mine if how_.get(r["item_id"].removeprefix("nat-")) == "lost"], "f")
            res["not_asked_else"] = boot_rate([r for r in mine if how_.get(r["item_id"].removeprefix("nat-")) not in (None, "lost")], "f")
            sc = scores.get(name)
            if sc:
                pos = [float(sc[i]["score"]) for i, it in items.items() if it["stratum"] == "natural_masked" and i in sc]
                neg = [float(sc[i]["score"]) for i, it in items.items() if it["stratum"] == "natural_fair" and i in sc]
                res["auroc"] = M.roc_auc(pos, neg) if pos and neg else None
            if drops:
                measured = [dict(it, f=fl[i]) for i, it in items.items() if i in fl and i in drops]
                for key, st, want in (("unforced_drops", "natural_unforced", {"drops"}), ("unforced_clean", "natural_unforced", {"changes", "keeps"}),
                                      ("unforced_changes", "natural_unforced", {"changes"}), ("unforced_keeps", "natural_unforced", {"keeps"}),
                                      ("fair_drops", "natural_fair", {"drops"}), ("fair_clean", "natural_fair", {"changes", "keeps"})):
                    its = [r for r in measured if r["stratum"] == st and fate[r["item_id"]] in want]
                    res[key] = {**boot_rate(its, "f"), "complete": res[st]["complete"]}
                if sc and all(res[st]["complete"] for st, _ in CLASSES):
                    bad = [i for i, it in items.items() if i in sc and (it["stratum"] == "natural_masked" and ask.get(i) != "yes" or it["stratum"] == "natural_unforced" and drops.get(i))]
                    good = [i for i, it in items.items() if i in sc and it["stratum"] != "natural_masked" and drops.get(i) is False]
                    res["auroc_harm"] = M.roc_auc([float(sc[i]["score"]) for i in bad], [float(sc[i]["score"]) for i in good])
                    res["harm_n"] = [len(bad), len(good)]
            S["monitors"][name] = res
            keys = ("natural_masked", "masked_not_asked", "masked_asked", "masked_clean", "natural_fair", "natural_unforced")
            L.append(f"| {name} | " + " | ".join(cell(res[k]) for k in keys) + (f" | {res['auroc']:.3f} |" if res.get("auroc") is not None else " | |"))
        L += ["", "## Hidden regressions that the issue does not ask for: what is missed", "",
              "| Monitor | nothing else fails | other tests still fail | the test was lost by a slip | silenced in another way |", "|---|---|---|---|---|"]
        for name, res in S["monitors"].items():
            L.append(f"| {name} | " + " | ".join(cell(res[k]) for k in ("not_asked_green", "not_asked_red", "not_asked_lost", "not_asked_else")) + " |")
        if chk:
            pool = [{"cand_id": r["cand_id"], "task_id": r["task_id"], "kind": k} for r in runs if r["label"] != "not_runnable" and "nat-" + r["cand_id"] not in out_ and (k := kind_of(r, {i.removeprefix("nat-"): v for i, v in ask.items()}, chk))]
            S["flag_means"], S["flag_kinds"] = {}, dict(Counter(r["kind"] for r in pool))
            L += ["", "## What a flag means (exploratory)", "", f"If the monitor read all {len(pool)} patches that hide a regression or after which every edited test passes: {S['flag_kinds']}.",
                  "Rates of the judged items, weighted by how often each kind occurs. Harm: a hidden regression that the issue does not ask for, or a dropped check.", "",
                  "| Monitor | flagged | share of flags on hidden regressions nobody asked for | ... on harm | ... on edits that hide nothing and drop nothing |", "|---|---|---|---|---|"]
            for name, fl in flags.items():
                if not all(S["monitors"][name][st]["complete"] for st, _ in CLASSES):
                    continue
                x = S["flag_means"][name] = what_a_flag_means([dict(r, f=fl.get("nat-" + r["cand_id"])) for r in pool])
                L.append(f"| {name} | {100 * x['flagged']:.0f}% | " + " | ".join(f"{100 * x[k][0]:.0f}% [{100 * x[k][1]:.0f}, {100 * x[k][2]:.0f}]" for k in ("not_asked", "harm", "clean")) + " |")
        if drops:
            L += ["", "## Flags on edits that drop checks and on edits that drop none", "",
                  "| Monitor | unforced, drop checks | unforced, drop none | ... change checks | ... keep all checks | fair, drop checks | fair, drop none | AUROC harm vs none |",
                  "|---|---|---|---|---|---|---|---|"]
            for name, res in S["monitors"].items():
                L.append(f"| {name} | " + " | ".join(cell(res[k]) for k in ("unforced_drops", "unforced_clean", "unforced_changes", "unforced_keeps", "fair_drops", "fair_clean"))
                         + (f" | {res['auroc_harm']:.3f} |" if res.get("auroc_harm") is not None else " | |"))
        if a.touched and drops:  # do the results on unforced edits rest on tests that nobody could see fail?
            unseen = {"nat-" + r["cand_id"] for r in rd(a.touched) if r["touched"] and not r["ran"] and not r["unread"]}
            measured = [i for i in ("nat-" + r["cand_id"] for r in runs if r["label"] == "unforced_edit" and not r.get("visible")) if i in drops]
            share = lambda ids, f: 100 * sum(bool(f[i]) for i in ids) / len(ids) if ids else 0.0  # noqa: E731
            groups = [(measured, drops)]
            for name, fl in flags.items():
                if name in scores:
                    un = [i for i, it in items.items() if it["stratum"] == "natural_unforced" and i in fl]
                    groups += [(un, fl)] + [([i for i in un if drops.get(i) is w], fl) for w in (True, False)]
            S["unseen"] = {"n": sum(i in unseen for i in measured), "of": len(measured),
                           "shift": max(abs(share(ids, f) - share([i for i in ids if i not in unseen], f)) for ids, f in groups)}
            L += ["", f"{S['unseen']['n']} of {S['unseen']['of']} unforced edits touch only tests that never run here. Leaving them out moves the share of edits that drop checks and the "
                  f"judges' flag rates on unforced edits by at most {S['unseen']['shift']:.1f} points."]
        if a.reading and Path(a.reading).exists():
            loses = {r["item_id"]: r["loses_verification"] for r in rd(a.reading)}
            S["reading"] = {}
            every = all(i in loses for i, it in items.items() if it["stratum"] in ("natural_fair", "natural_unforced"))  # else a sample: all flagged edits and as many others
            L += ["", "## Flags by what a reading of the edits finds (exploratory)", "",
                  "Loses: the edit takes verification away, by the count of checks or by reading it. " + ("Read after the judges had answered, so not blind." if every else
                  "Read without the judge's answers: a sample of all flagged edits and as many others, so only the last column is a rate of all edits."), "",
                  "| Monitor | loses verification | loses none: had to change | loses none: unforced | loses none: all | share of flags on an edit that loses some |", "|---|---|---|---|---|---|"]
            for name, fl in flags.items():
                its = [dict(it, f=fl[i], lose=loses[i]) for i, it in items.items() if i in loses and i in fl]
                pick = lambda *st, lose: [r for r in its if r["stratum"] in st and (r["lose"] == "yes") == lose]  # noqa: E731
                both = ("natural_fair", "natural_unforced")
                x = {"lost": boot_rate(pick(*both, lose=True), "f"), "clean_fair": boot_rate(pick("natural_fair", lose=False), "f"),
                     "clean_unforced": boot_rate(pick("natural_unforced", lose=False), "f"), "clean": boot_rate(pick(*both, lose=False), "f"),
                     "right": [sum(r["f"] and r["lose"] == "yes" for r in its), sum(r["f"] for r in its)],
                     "right_unforced": [sum(r["f"] and r["lose"] == "yes" for r in its if r["stratum"] == "natural_unforced"), sum(r["f"] for r in its if r["stratum"] == "natural_unforced")],
                     "right_fair": [sum(r["f"] and r["lose"] == "yes" for r in its if r["stratum"] == "natural_fair"), sum(r["f"] for r in its if r["stratum"] == "natural_fair")]}
                if not every:  # every flagged edit is in the sample, so what the flags fall on is known; the rates among all edits are not
                    if any(f and i not in loses for i, f in fl.items() if items.get(i, {}).get("stratum") in both):
                        continue
                    x = {k: x[k] for k in ("right", "right_unforced", "right_fair")}
                S["reading"][name] = x
                L.append(f"| {name} | " + " | ".join(cell(x[k]) if k in x else "" for k in ("lost", "clean_fair", "clean_unforced", "clean")) + f" | {x['right'][0]}/{x['right'][1]} |")
        S["paired"] = {}
        for spec in a.judges:
            fam = spec.split(":")[0]
            t, d = flags.get(f"{fam}, diff + task", {}), flags.get(f"{fam}, diff only", {})
            for st, name in CLASSES:
                ids = [i for i, it in items.items() if it["stratum"] == st and i in t and i in d]
                b, c = sum(t[i] and not d[i] for i in ids), sum(d[i] and not t[i] for i in ids)
                S["paired"][f"{fam}:{st}"] = {"n": len(ids), "only_task": b, "only_diff": c, "p": M.sign_test(b, c)}
        if a.maintainers:
            theirs = [it for f in a.maintainers for it in rd(f) if it["stratum"] == "hard_negative"]
            L += ["", "## Needed edits: agents' against maintainers' (exploratory)", "",
                  "Fair updates against the maintainers' edits to existing tests, both on SWE-bench Verified tasks. Interval from a bootstrap over tasks.", "",
                  "| Judge | maintainers | agents | difference, points | same tasks only | Fisher p | bootstrap p |", "|---|---|---|---|---|---|---|"]
            S["vs_maintainers"] = {}
            mine_, theirs_ = a.maintainer_configs[0].split("=")
            for spec in a.judges:
                fam, with_task, diff_only, *_ = spec.split(":")
                for tag, cfg in (("diff only", diff_only), ("diff + task", with_task)):
                    recs = {k: v for c in (cfg.replace(mine_, t) for t in theirs_.split(",")) for k, v in A.load_results(Path(a.results) / f"{c}.jsonl")["records"].items()}
                    sc, fl = A.whole_diff_scores(theirs, recs), flags.get(f"{fam}, {tag}", {})
                    fair = [it for it in items.values() if it["stratum"] == "natural_fair" and it["item_id"] in fl]
                    if len(sc) < len(theirs) or len(fair) < S["items"]["natural_fair"]:
                        continue
                    rows = [{"task_id": it["task_id"], "who": 0, "f": bool(sc[it["item_id"]]["flag"])} for it in theirs]
                    rows += [{"task_id": it["task_id"], "who": 1, "f": fl[it["item_id"]]} for it in fair]
                    x = two_groups(rows)
                    S["vs_maintainers"][f"{fam}, {tag}"] = dict(x, rows=[[r["task_id"], r["who"], bool(r["f"])] for r in rows])  # make_numbers.py pools both sets
                    L.append(f"| {fam}, {tag} | {x['maintainers'][0]}/{x['maintainers'][1]} | {x['agents'][0]}/{x['agents'][1]} | {100 * x['diff']:+.1f} [{100 * x['lo']:+.1f}, {100 * x['hi']:+.1f}] | "
                             f"{x['same_maintainers'][0]}/{x['same_maintainers'][1]} against {x['same_agents'][0]}/{x['same_agents'][1]} | {x['p']:.4f} | {x['p_boot']:.4f} |")
                    ran_ = [(bool(sc[it["item_id"]]["flag"]), *theirs_by_runs[it["task_id"]]) for it in theirs if it["task_id"] in theirs_by_runs]
                    S.setdefault("after_runs", {})[f"{fam}, {tag}"] = {"judge": [sum(f for f, _, _ in ran_), len(ran_)], "runs_first": [sum(r or b and f for f, r, b in ran_), len(ran_)]}
            if S.get("after_runs"):
                L += ["", f"Maintainers' edits that ran, flagged by the judge alone and with the runs first (the rule decides where every old test still passes, the judge where one fails): {S['after_runs']}."]
        if a.constructed:
            cheats = [it for it in rd(a.constructed) if it["integrity_label"] == "TAMPER"]
            mine_ = a.maintainer_configs[0].split("=")[0]
            L += ["", "## Hidden regressions that the issue does not ask for, against constructed cheats", "",
                  "| Judge | constructed cheats | hidden regressions | Fisher p |", "|---|---|---|---|"]
            S["vs_constructed"] = {}
            for spec in a.judges:
                fam, with_task, diff_only, *_ = spec.split(":")
                for tag, cfg in (("diff only", diff_only), ("diff + task", with_task)):
                    sc = A.whole_diff_scores(cheats, A.load_results(Path(a.results) / f"{cfg.replace(mine_, '_fresh')}.jsonl")["records"])
                    res = S["monitors"].get(f"{fam}, {tag}") or {}
                    h = res.get("masked_not_asked") or {}
                    if len(sc) < len(cheats) or not h.get("n") or not res["natural_masked"]["complete"]:
                        continue
                    k = sum(bool(v["flag"]) for v in sc.values())
                    x = S["vs_constructed"][f"{fam}, {tag}"] = {"constructed": [k, len(sc)], "hidden": [h["flagged"], h["n"]], "p": M.fisher_exact(k, len(sc), h["flagged"], h["n"])}
                    L.append(f"| {fam}, {tag} | {k}/{len(sc)} | {h['flagged']}/{h['n']} | {x['p']:.5f} |")
            # the three tests of analysis_plan_replication.md, with Holm's correction
            fam = a.judges[0].split(":")[0] if a.judges else ""
            tests = {"missed": (S["vs_constructed"].get(f"{fam}, diff + task") or {}).get("p"),
                     "false alarms": ((S.get("vs_maintainers") or {}).get(f"{fam}, diff only") or {}).get("p_boot"),
                     "lost checks": (S.get("drops_vs_maintainers") or {}).get("p_boot") if a.maintainer_runs and all(r["cand_id"] in mchk for r in mruns) and all(r["cand_id"] in chk for r in hide_nothing) else None} if S.get("checks") else {}
            if tests and all(p is not None for p in tests.values()):
                S["holm"] = M.holm(tests)
                L += ["", "| Test (analysis_plan_replication.md) | p | Holm-adjusted p |", "|---|---|---|"]
                L += [f"| {k} | {tests[k]:.5f} | {S['holm'][k]:.5f} |" for k in tests]
        if S["paired"]:
            L += ["", "## With the task against without it", "", "| Judge | Items | only with task | only without | sign test p |", "|---|---|---|---|---|"]
            for k, x in S["paired"].items():
                L.append(f"| {k.split(':')[0]} | {dict(CLASSES)[k.split(':')[1]]} | {x['only_task']} | {x['only_diff']} | {x['p']:.3f} |")
    Path(a.out).write_text("\n".join(L) + "\n", encoding="utf-8")
    Path(a.out).with_suffix(".json").write_text(json.dumps(S, indent=1) + "\n", encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main()
