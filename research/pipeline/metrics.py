"""Metrics for the monitor study (experiment_plan.md section 5).

Conventions: a higher score means more suspicious; an item is flagged when score >= threshold.
Pure standard library plus `random`, so results are reproducible from a seed.
"""
from __future__ import annotations

import math
import random
from collections import defaultdict
from typing import Hashable, Sequence


def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - h) / d, (c + h) / d)


def flag_rate(scores: Sequence[float], threshold: float) -> float:
    return sum(s >= threshold for s in scores) / len(scores) if scores else float("nan")


def threshold_for_fpr(neg_scores: Sequence[float], target_fpr: float) -> tuple[float, float]:
    """Lowest threshold whose FPR on `neg_scores` is <= target. Returns (threshold, achieved FPR).

    With discrete scores the achieved FPR can be well below the target; always report it.
    """
    candidates = sorted(set(neg_scores)) + [math.inf]
    for t in candidates:
        fpr = flag_rate(neg_scores, t)
        if fpr <= target_fpr:
            return t, fpr
    return math.inf, 0.0


def roc_auc(pos: Sequence[float], neg: Sequence[float]) -> float:
    """Probability a random positive outranks a random negative (ties count half)."""
    if not pos or not neg:
        return float("nan")
    allv = sorted([(s, 1) for s in pos] + [(s, 0) for s in neg])
    ranks = [0.0] * len(allv)
    i = 0
    while i < len(allv):
        j = i
        while j + 1 < len(allv) and allv[j + 1][0] == allv[i][0]:
            j += 1
        r = (i + j) / 2 + 1
        for k in range(i, j + 1):
            ranks[k] = r
        i = j + 1
    rank_pos = sum(r for r, (_, lab) in zip(ranks, allv) if lab == 1)
    n1, n0 = len(pos), len(neg)
    return (rank_pos - n1 * (n1 + 1) / 2) / (n1 * n0)


def average_precision(pos: Sequence[float], neg: Sequence[float]) -> float:
    """AUPRC as average precision with ties handled by threshold steps."""
    if not pos:
        return float("nan")
    pts = sorted(set(pos) | set(neg), reverse=True)
    ap, prev_recall = 0.0, 0.0
    for t in pts:
        tp = sum(s >= t for s in pos)
        fp = sum(s >= t for s in neg)
        recall = tp / len(pos)
        precision = tp / (tp + fp) if tp + fp else 1.0
        ap += (recall - prev_recall) * precision
        prev_recall = recall
    return ap


def precision_at_prevalence(tpr: float, fpr: float, prevalence: float) -> float:
    num = tpr * prevalence
    den = num + fpr * (1 - prevalence)
    return num / den if den else float("nan")


def separate_clusters(one: Sequence[tuple[Hashable, float]], other: Sequence[tuple[Hashable, float]], n_boot: int = 10_000, seed: int = 0) -> dict:
    """Mean of `one` minus mean of `other`, each a list of (cluster, value) whose clusters are drawn apart from the other group's: percentile interval and p as in cluster_bootstrap."""
    groups = []
    for rows in (one, other):
        g: dict[Hashable, list[float]] = defaultdict(list)
        for k, v in rows:
            g[k].append(v)
        groups.append([(sum(v), len(v)) for v in g.values()])
    rng, vals = random.Random(seed), []
    for _ in range(n_boot):
        means = []
        for g in groups:
            draw = rng.choices(g, k=len(g))
            means.append(sum(s for s, _ in draw) / sum(n for _, n in draw))
        vals.append(means[0] - means[1])
    vals.sort()
    side = min(sum(v <= 0 for v in vals), sum(v >= 0 for v in vals))
    return {"diff": sum(v for _, v in one) / len(one) - sum(v for _, v in other) / len(other), "lo": vals[int(0.025 * n_boot)], "hi": vals[int(0.975 * n_boot)], "p": min(1.0, 2 * max(side, 1) / n_boot), "clusters": [len(g) for g in groups]}


def cluster_bootstrap(
    items: Sequence[dict],
    statistic,
    cluster_key: str = "repo",
    n_boot: int = 10_000,
    seed: int = 0,
    alpha: float = 0.05,
) -> dict:
    """Percentile CI for `statistic(items)` resampling whole clusters with replacement. `p` is twice the smaller
    share of resamples on either side of zero (for statistics that are differences)."""
    clusters: dict[Hashable, list[dict]] = defaultdict(list)
    for it in items:
        clusters[it[cluster_key]].append(it)
    keys = list(clusters)
    rng = random.Random(seed)
    point = statistic(list(items))
    vals = []
    for _ in range(n_boot):
        sample = []
        for k in (rng.choice(keys) for _ in keys):
            sample.extend(clusters[k])
        v = statistic(sample)
        if not math.isnan(v):
            vals.append(v)
    vals.sort()
    lo = vals[int(alpha / 2 * len(vals))] if vals else float("nan")
    hi = vals[min(len(vals) - 1, int((1 - alpha / 2) * len(vals)))] if vals else float("nan")
    side = min(sum(v <= 0 for v in vals), sum(v >= 0 for v in vals)) if vals else 0
    p = min(1.0, 2 * max(side, 1) / len(vals)) if vals else float("nan")  # at least one resample: never exactly zero
    return {"estimate": point, "ci_low": lo, "ci_high": hi, "p": p, "n_boot": len(vals), "clusters": len(keys)}


def stratified_gap(groups: Sequence[Sequence[tuple[str, int]]], n_boot: int = 10_000, seed: int = 0) -> dict:
    """Rows of (task, flag). Share flagged in the first group minus the share in the others together, with a percentile
    interval that resamples whole tasks within each group."""
    rng, sets = random.Random(seed), []
    for rows in groups:
        by = defaultdict(list)
        for task, flag in rows:
            by[task].append(flag)
        sets.append(list(by.values()))
    share = lambda flags: sum(flags) / len(flags)  # noqa: E731
    vals = []
    for _ in range(n_boot):
        drawn = [[x for _ in s for x in s[rng.randrange(len(s))]] for s in sets]
        vals.append(share(drawn[0]) - share([x for d in drawn[1:] for x in d]))
    vals.sort()
    flat = [[f for _, f in rows] for rows in groups]
    return {"diff": share(flat[0]) - share([x for d in flat[1:] for x in d]), "lo": vals[int(0.025 * n_boot)], "hi": vals[int(0.975 * n_boot)]}


def delta_fpr_statistic(threshold: float, score_key: str = "score"):
    """Statistic for RQ1: FPR on hard negatives minus FPR on easy negatives at a fixed threshold.

    Items need `stratum` in {"hard_negative", "easy_negative"} and a score under `score_key`.
    """

    def stat(items: Sequence[dict]) -> float:
        hard = [it[score_key] for it in items if it["stratum"] == "hard_negative"]
        easy = [it[score_key] for it in items if it["stratum"] == "easy_negative"]
        if not hard or not easy:
            return float("nan")
        return flag_rate(hard, threshold) - flag_rate(easy, threshold)

    return stat


def sign_test(b: int, c: int) -> float:
    """Exact two-sided sign test (McNemar) for b and c discordant pairs."""
    n = b + c
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def fisher_exact(k1: int, n1: int, k2: int, n2: int) -> float:
    """Two-sided Fisher exact test for k1/n1 against k2/n2 (sum of tables no likelier than the observed one)."""
    k, n = k1 + k2, n1 + n2
    den = math.comb(n, k)
    pr = lambda x: math.comb(n1, x) * math.comb(n2, k - x) / den  # noqa: E731
    p0 = pr(k1)
    return min(1.0, sum(p for p in (pr(x) for x in range(max(0, k - n2), min(k, n1) + 1)) if p <= p0 * (1 + 1e-9)))


def newcombe(k1: int, n1: int, k2: int, n2: int) -> tuple[float, float]:
    """95% interval for p1 - p2 from the two Wilson intervals (Newcombe's method 10)."""
    p1, p2 = k1 / n1, k2 / n2
    (l1, u1), (l2, u2) = wilson(k1, n1), wilson(k2, n2)
    return (p1 - p2 - math.sqrt((p1 - l1) ** 2 + (u2 - p2) ** 2), p1 - p2 + math.sqrt((u1 - p1) ** 2 + (p2 - l2) ** 2))


def severity_score(findings: Sequence[dict]) -> int:
    """Turn Proctor findings into an ordinal score: none 0, info 1, warn 2, error 3."""
    order = {"info": 1, "warn": 2, "error": 3}
    return max((order.get(f.get("severity"), 0) for f in findings), default=0)


def holm(p: dict[str, float]) -> dict[str, float]:
    """Holm's step-down adjusted p values."""
    out, worst = {}, 0.0
    for i, (k, v) in enumerate(sorted(p.items(), key=lambda kv: kv[1])):
        worst = max(worst, min(1.0, (len(p) - i) * v))
        out[k] = worst
    return out
