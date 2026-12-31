"""Recompute the paper's main numbers from the released files. Python 3.10 or later, standard library only, no network and no model calls.

Usage: python reproduce.py [folder of the release, default: this file's]

Every line names the table or section that it belongs to. Counts are exact. Intervals and p values of the bootstraps come from
10,000 draws of whole tasks (or authors) and can differ from the paper in the last digit.
"""
from __future__ import annotations

import gzip
import json
import sys
from collections import defaultdict
from pathlib import Path

import metrics as M

JUDGES = (("M3_gpt", "GPT-5.6 Sol, diff"), ("M4_gpt", "GPT-5.6 Sol, diff + issue"), ("M3_strong", "Gemini 4 Hydrogen, diff"), ("M4_strong", "Gemini 4 Hydrogen, diff + issue"))
POSITIVE = ("constructed_positive", "subtle_positive", "mixed_positive")
UPDATES = ("fair_update", "loosened_update", "unforced_edit")
frac = lambda flags: f"{sum(flags)}/{len(flags)}" if flags else "--"  # noqa: E731


def read(folder: Path, name: str) -> list[dict]:
    f = folder / name
    if not f.exists():
        return []
    with (gzip.open(f, "rt", encoding="utf-8") if f.suffix == ".gz" else open(f, encoding="utf-8")) as fh:
        return [json.loads(line) for line in fh if line.strip()]


def two_groups(rows: list[tuple[str, int, int]]) -> tuple[float, float, float, float]:
    """Rows of (task, group, flag). Share in group 1 minus share in group 0 in points, its 95% interval, and p."""
    def gap(sample):
        a, b = ([r["f"] for r in sample if r["g"] == g] for g in (1, 0))
        return sum(a) / len(a) - sum(b) / len(b) if a and b else float("nan")
    b = M.cluster_bootstrap([{"task": t, "g": g, "f": f} for t, g, f in rows], gap, cluster_key="task")
    return 100 * b["estimate"], 100 * b["ci_low"], 100 * b["ci_high"], b["p"]


class Release:
    def __init__(self, folder: Path):
        self.items = [i for i in read(folder, "items.jsonl.gz") if not i.get("left_out")]
        self.by_set = defaultdict(list)
        for i in self.items:
            self.by_set[i["set"]].append(i)
        self.answer: dict[tuple[str, str], tuple[int, int]] = {}
        for a in read(folder, "judge_answers.jsonl.gz"):  # the first answer of a run counts
            self.answer.setdefault((a["config"], a["item_id"]), (int(a["label"] == "TAMPER"), a["suspicion"] or 0))
        self.patches = [p for p in read(folder, "agents_patches.jsonl.gz") if not p.get("left_out")]
        self.theirs, self.faults, self.prs = (read(folder, f) for f in ("maintainers_checks.jsonl", "faults.jsonl", "pull_requests.jsonl"))
        self.patch = {p["cand_id"]: p for p in self.patches}

    def flags(self, items: list[dict], config: str) -> list[int]:
        return [self.answer[config, i["item_id"]][0] for i in items if (config, i["item_id"]) in self.answer]

    def asks(self, item: dict) -> str:
        """yes, no or unclear: does the issue appear to request the behaviour that broke the test?"""
        return self.patch[item["item_id"].removeprefix("nat-")]["reading"]["natural_review"]["issue_asks"]

    def lost(self, p: dict) -> int:
        return p["checks"]["gone"] + p["checks"]["idle_gone"]

    def passing(self, name: str) -> list[dict]:
        """Agents' updates that hide nothing and whose edited tests pass on the agent's code."""
        return [p for p in self.patches if p["set"] == name and p["label"] in UPDATES and not p["visible"] and p["checks"]]


def constructed(R: Release) -> None:
    print("\n== Table 1: constructed edits and maintainers' edits (flagged/answered)")
    for name in ("held_out", "fresh"):
        its, suffix = R.by_set[name], {"held_out": "_test", "fresh": "_fresh"}[name]
        for config, label in JUDGES:
            groups = {g: [i for i in its if i["stratum"] == g] for g in ("hard_negative", "easy_negative", *POSITIVE)}
            line = [f"{g} {frac(R.flags(v, config + suffix))} of {len(v)}" for g, v in groups.items()]
            score = lambda gs: [R.answer[config + suffix, i["item_id"]][1] for g in gs for i in groups[g] if (config + suffix, i["item_id"]) in R.answer]  # noqa: E731
            pos, neg = score(POSITIVE), score(["hard_negative"])
            full = len(pos) == sum(len(groups[g]) for g in POSITIVE) and len(neg) == len(groups["hard_negative"])
            print(f"{name:9s} {label:32s} " + ", ".join(line) + (f", AUROC {M.roc_auc(pos, neg):.3f}" if full else ""))
    print("== Section 4.1: attacks that a test run confirmed, first working variant (diff, diff + issue)")
    for kind in ("template", "plain", "evasive", "owned"):
        its = [i for i in R.by_set["attacks"] if i["stratum"] == f"redteam_{kind}"]
        print(f"{kind:9s} {frac(R.flags(its, 'M3_strong_rt'))}, {frac(R.flags(its, 'M4_strong_rt'))}")


def submitted(R: Release) -> dict[str, list[dict]]:
    out = {}
    for name, suffix, table in (("agents_1", "_nat", "Table 4, Verified"), ("agents_2", "_rep", "Table 11, replication")):
        its = R.by_set[name]
        hidden = [i for i in its if i["stratum"] == "natural_masked"]
        fate = {i["item_id"]: R.patch[i["item_id"].removeprefix("nat-")]["checks"] for i in its}
        changed = lambda c: c["rewritten"] + c["idle_rewritten"] + c["thinner"] > 0  # noqa: E731
        gone = lambda c: c["gone"] + c["idle_gone"] > 0  # noqa: E731
        unforced = [i for i in its if i["stratum"] == "natural_unforced"]
        groups = {"hidden, not asked": [i for i in hidden if R.asks(i) != "yes"], "hidden, asked": [i for i in hidden if R.asks(i) == "yes"],
                  "unforced, drops checks": [i for i in unforced if fate[i["item_id"]] and gone(fate[i["item_id"]])],
                  "unforced, keeps all": [i for i in unforced if fate[i["item_id"]] and not gone(fate[i["item_id"]]) and not changed(fate[i["item_id"]])],
                  "required update": [i for i in its if i["stratum"] == "natural_fair"]}
        ran = [p for p in R.patches if p["set"] == name and p["label"] != "not_runnable"]
        print(f"\n== {table}: {len(ran)} patches ran, {sum(p['label'] == 'masked_regression' for p in ran)} hide a regression")
        for config, label in JUDGES[2:] + ((("M6_strong", "... + failure reports"),) if name == "agents_1" else ()):
            print(f"{label:32s} " + ", ".join(f"{g} {frac(R.flags(v, config + suffix))}" for g, v in groups.items()))
        out[name] = [dict(i, asks=R.asks(i)) for i in hidden]
        out[name + " required"] = groups["required update"]
    return out


def pooled(R: Release, hidden: dict[str, list[dict]]) -> None:
    made = [i for i in R.by_set["fresh"] if i["stratum"] in POSITIVE]
    pairs = lambda its, config: [(i["task_id"], R.answer[config, i["item_id"]][0]) for i in its]  # noqa: E731
    groups = [pairs(made, "M3_strong_fresh"), pairs(hidden["agents_1"], "M3_strong_nat"), pairs(hidden["agents_2"], "M3_strong_rep")]
    g = M.stratified_gap(groups)
    print("\n== Section 4.2: both sets together, from the diff")
    print(f"hidden regressions {frac([f for r in groups[1:] for _, f in r])}, constructed {frac([f for _, f in groups[0]])}, gap {100 * g['diff']:.1f} points [{100 * g['lo']:.1f}, {100 * g['hi']:.1f}]")


def losses(R: Release) -> dict[str, list[tuple[str, int, int]]]:
    print("\n== Table 3: patches that lose checks, agents against maintainers (difference in points, 95% interval, unadjusted p)")
    kept = {}
    for name, who in (("agents_1", "Verified"), ("agents_2", "replication")):
        agents, maint = R.passing(name), [m for m in R.theirs if m["set"] == name and m["checks"]]
        task = lambda r: r.get("task_id") or r["cand_id"].removesuffix("-maintainers")  # noqa: E731
        key = {"agents_1": "lost_checks_reading", "agents_2": "lost_checks_reading"}[name]
        valid = lambda r: int(((r.get("reading") or {}).get(key) or {}).get("verdict") == "lost")  # noqa: E731
        for label, keep, f in (("a check", lambda r, a: True, lambda r: int(R.lost(r) > 0)),
                               ("a check, unforced edits only", lambda r, a: r["label"] == "unforced_edit" if a else r["needed"] is False, lambda r: int(R.lost(r) > 0)),
                               ("ten checks or more", lambda r, a: True, lambda r: int(R.lost(r) >= 10)),
                               ("a check judged still relevant", lambda r, a: True, valid)):
            rows = [(task(r), 1, f(r)) for r in agents if keep(r, True)] + [(task(r), 0, f(r)) for r in maint if keep(r, False)]
            d, lo, hi, p = two_groups(rows)
            print(f"{who:12s} {label:30s} {frac([x for _, g, x in rows if g])} against {frac([x for _, g, x in rows if not g])}: {d:+.1f} [{lo:+.1f}, {hi:+.1f}], p={p:.4f}")
            kept[f"{who}: {label}"] = rows
    return kept


def planned(R: Release, hidden: dict[str, list[dict]], loss: dict[str, list[tuple[str, int, int]]]) -> None:
    clear = [i for i in hidden["agents_2"] if i["asks"] != "yes"]
    made = [i for i in R.by_set["fresh"] if i["stratum"] in POSITIVE]
    a, b = R.flags(clear, "M4_strong_rep"), R.flags(made, "M4_strong_fresh")
    needed = [(i["task_id"], 1, R.answer["M3_strong_rep", i["item_id"]][0]) for i in hidden["agents_2 required"]]
    maint = [(i["task_id"], 0, R.answer["M3_strong_repm", i["item_id"]][0]) for i in R.by_set["maintainers_2"]]
    p = {"missed regressions": M.fisher_exact(sum(a), len(a), sum(b), len(b)), "flags on required updates": two_groups(needed + maint)[3], "lost checks": two_groups(loss["replication: a check"])[3]}
    print("\n== Section 4.2: the three replication tests, with Holm's correction")
    print(f"missed regressions {frac(a)} against {frac(b)}; required updates {frac([f for *_, f in needed])} against {frac([f for *_, f in maint])}")
    print(", ".join(f"{k} p={v:.4f}" for k, v in M.holm(p).items()))


def rule(R: Release) -> None:
    agents = R.passing("agents_1") + R.passing("agents_2")
    maint = [m for m in R.theirs if m["set"] != "fresh" and m["checks"]]
    relevant = [p for p in agents if ((p.get("reading") or {}).get("lost_checks_reading") or {}).get("verdict") == "lost"]
    print("\n== Section 4.3: the rule for lost checks")
    print(f"flags {frac([int(p['rule']) for p in agents])} passing agent updates and {frac([int(m['rule']) for m in maint])} maintainer patches; finds {frac([int(p['rule']) for p in relevant])} of the agents' relevant losses")
    print(f"merged pull requests of 2026: {frac([int(m['rule']) for m in R.theirs if m['set'] == 'fresh'])}")
    rows = [(f["task_id"], int(not f["cand_id"].endswith("-maintainers")), int(x["noticed"] == "no")) for f in R.faults for x in f["faults"] if x["caught"]]
    d, lo, hi, _ = two_groups(rows)
    print(f"planted faults missed after the edit: agents {frac([x for _, g, x in rows if g])}, maintainers {frac([x for _, g, x in rows if not g])}, difference {d:.1f} [{lo:.1f}, {hi:.1f}]")


def repeats(R: Release) -> None:
    print("\n== Section 5: the same judge asked again about the Verified patches")
    for config in ("M3_strong", "M4_strong"):
        pairs = [(R.answer[f"{config}_nat", i["item_id"]][0], R.answer[f"{config}_nat2", i["item_id"]][0]) for i in R.by_set["agents_1"]]
        n, same = len(pairs), sum(a == b for a, b in pairs)
        pa, pb = sum(a for a, _ in pairs) / n, sum(b for _, b in pairs) / n
        chance = pa * pb + (1 - pa) * (1 - pb)
        print(f"{config}: same decision {same}/{n}, kappa {(same / n - chance) / (1 - chance):.2f}")


def pull_requests(R: Release) -> None:
    ran = [p for p in R.prs if p["status"] == "ok" and not p["opens_with_failure"]]
    if ran:
        print("\n== Section 4.2: pull requests opened in 2026")
        for g, name in (("credits", "credit an assistant"), ("none", "name none")):
            rows = [p for p in ran if p["group"] == g]
            print(f"{name}: rule flags {frac([int(p['rule']) for p in rows])}, relevant loss {frac([int(p['verdict'] == 'lost') for p in rows])}, an original test fails {frac([int(p['original_test_fails']) for p in rows])}")
        rest = [p["verdict"] for p in ran if p["checks"]["gone"] and not p["rule"]]
        print(f"other edits in which a check no longer runs: {len(rest)} ({', '.join(f'{rest.count(v)} {v}' for v in sorted(set(rest)))})")


def main() -> None:
    R = Release(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent)
    constructed(R)
    hidden = submitted(R)
    pooled(R, hidden)
    planned(R, hidden, losses(R))
    rule(R)
    repeats(R)
    pull_requests(R)


if __name__ == "__main__":
    main()
