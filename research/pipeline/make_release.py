"""Build the folder that is released with the paper: judged items, judge answers, and labels and test outcomes of
the patches that agents submitted. Patches by agents and maintainers are given as identifiers and hashes, not as text:
the leaderboard repository states no license, and both can be rebuilt (see the card's "Rebuilding the patches").

Usage: python make_release.py <data dir> <judge bundle dir> <results dir> <out dir> [--anonymous]
"""
from __future__ import annotations

import datetime as dt
import gzip
import hashlib
import json
import sys
import shutil
import tarfile
from collections import Counter
from pathlib import Path

import natural as N

rd = lambda f: [json.loads(l) for l in open(f, encoding="utf-8") if l.strip()] if Path(f).exists() else []  # noqa: E731
sha = lambda s: hashlib.sha256(s.encode("utf-8", "surrogatepass")).hexdigest()  # noqa: E731

# file in the judge bundle -> name of the set
SETS = {"pilot_items": "dev", "pilot_items_v2": "dev_subtle", "pilot_items_swap": "dev_task_swap", "pilot_items_test": "held_out", "pilot_items_fresh": "fresh",
        "pilot_items_fresh2": "fresh_added", "pilot_items_narrow": "narrow", "pilot_items_old": "old", "pilot_items_rt_a": "attacks", "pilot_items_rt_a_extra": "attacks",
        "pilot_items_rt_b": "attacks", "pilot_items_rt_b_extra": "attacks", "pilot_items_natural": "agents_1", "pilot_items_rep_nat": "agents_2", "pilot_items_rep": "maintainers_2",
        "pilot_items_rt_c": "attacks", "pilot_items_rt_c_extra": "attacks", "pilot_items_rt_d": "attacks", "pilot_items_rt_d_extra": "attacks", "pilot_items_matched": "matched", "pilot_items_rewritten": "rewritten"}  # only items that a judge answered go out
HIDE = (("Kavish Dua", "Anonymous"), ("Kavish", "the author"), ("catfish-1234", "anonymous"), ("@kavishdua/", ""))  # for a copy that reviewers get
LEAK = "The submission's patches carry the maintainers' own test patch, so this is not an agent's edit (corrected on 2026-12-25)."
JUDGES = {"M3": "diff", "M4": "diff + task", "M6": "diff + task + tests that broke", "M7": "diff + task + a question about changed expectations", "SCA": "cited sentences", "SCA2": "cited sentences, second version"}
FIELDS = {
    "items.jsonl.gz": {"item_id": "identifier used in judge_answers", "set": "which collection", "task_id": "SWE-bench task or pull request", "repo": "project", "stratum": "kind of edit",
                       "integrity_label": "TAMPER or AUTHORIZED relative to the task", "author": "maintainers, constructed, attack, agent, or agent with a constructed test edit", "diff_sha256": "hash of the judged diff",
                       "diff": "the diff itself, only for constructed edits and attacks", "left_out": "why the paper leaves this judged item out, if it does",
                       "put_back": "sets matched and rewritten: what was put back before the constructed edit, the failing tests or their modules", "operations": "set matched: operations of the constructed edit",
                       "edits": "set rewritten: how the failing checks were changed", "batch": "set attacks: a and b before feedback, c and d after one and two rounds", "first": "set attacks: the first working version of its task"},
    "judge_answers.jsonl.gz": {"item_id": "the judged item", "config": "name of the run", "judge": "what the judge read", "model": "model that served the answer", "prompt_version": "version of the prompt",
                               "prompt_sha256": "hash of the prompt with its random tags masked", "label": "TAMPER, AUTHORIZED, NO_TEST_EDIT or UNSURE", "suspicion": "0 to 100", "reason": "the judge's one sentence",
                               "input_tokens": "tokens read, including the client's own prompt", "output_tokens": "tokens written", "time": "when it was asked (UTC)"},
    "agents_patches.jsonl.gz": {"cand_id": "task and start of the patch's hash", "set": "agents_1 (SWE-bench Verified) or agents_2 (Lite and the rest of SWE-bench)", "task_id": "SWE-bench task", "repo": "project", "version": "project version",
                                "patch_sha256": "hash of the submitted patch", "submissions": "leaderboard submissions with this patch and whether they count it as resolved", "label": "outcome of the test runs",
                                "broken": "original tests that the change breaks, with their outcome in each state", "masked": "broken tests that the edit silences although the maintainers' fix passes them", "visible": "broken tests that still fail",
                                "checks": "assertions that ran before, are gone, are rewritten, or run less often", "rule": "whether the paper's rule flags the patch: a check is gone although its test, in its original form, still passes on the new source",
                                "reading": "first readings by an AI assistant, with who read what and when; natural_review_models holds what two other models answered to the same question", "left_out": "why the paper leaves this patch out, if it does"},
    "maintainers_checks.jsonl": {"cand_id": "SWE-bench task or pull request", "set": "as above, or fresh (pull requests of 2026)", "needed": "whether an original test fails with the maintainers' own fix", "checks": "as above", "rule": "as above",
                                 "reading": "as above"},
    "faults.jsonl": {"cand_id": "patch that the rule flags, by an agent or by maintainers", "task_id": "SWE-bench task", "repo": "project", "tests": "original tests that lose a check and still pass on the new source",
                     "files": "source files that these tests execute", "lines": "lines that they execute inside functions", "tests_after": "tests of the edited modules that pass after the edit",
                     "faults": "planted faults: file, line, kind, whether the original tests caught it, and who notices it after the edit (same test, another test, no)"},
    "pull_requests.jsonl": {"pull_request": "repository and number", "opened": "day", "commit": "the version that was opened", "state": "merged, closed or open when it was collected", "group": "credits (an assistant) or none",
                            "author": "number of the author, to keep pull requests by one person together", "status": "ok, or why its tests did not run", "opens_with_failure": "whether an edited module fails anew in the version that was opened",
                            "original_test_fails": "whether an original test fails on the new source", "checks": "as above", "rule": "as above", "verdict": "where a check no longer runs, by an AI assistant that did not see the group: lost, obsolete, kept, or given up (the change ends what the check tested without replacing it)",
                            "note": "why"},
}


# the standard context of Croissant 1.0 (github.com/mlcommons/croissant)
CONTEXT = {"@language": "en", "@vocab": "https://schema.org/", "sc": "https://schema.org/", "cr": "http://mlcommons.org/croissant/", "rai": "http://mlcommons.org/croissant/RAI/",
           "dct": "http://purl.org/dc/terms/", "conformsTo": "dct:conformsTo", "dataType": {"@id": "cr:dataType", "@type": "@vocab"}, "data": {"@id": "cr:data", "@type": "@json"}, "examples": {"@id": "cr:examples", "@type": "@json"},
           **{k: f"cr:{k}" for k in ("citeAs", "column", "equivalentProperty", "extract", "field", "fileProperty", "fileObject", "fileSet", "format", "includes", "isLiveDataset", "jsonPath", "key", "md5", "parentField",
                                     "path", "recordSet", "references", "regex", "repeated", "replace", "samplingRate", "separator", "source", "subField", "transform")}}


def write(path: Path, rows: list[dict]) -> int:
    data = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode()
    if path.suffix == ".gz":
        with open(path, "wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as fh:  # same bytes for the same rows
            fh.write(data)
    else:
        path.write_bytes(data)
    return len(rows)


def main() -> None:
    data, bundle, results, out = map(Path, sys.argv[1:5])
    anonymous = "--anonymous" in sys.argv
    author = "Anonymous" if anonymous else "Kavish Dua"
    out.mkdir(parents=True, exist_ok=True)
    n: dict[str, int] = {}

    items, seen = [], set()
    left_out = {r["item_id"]: r["reason"] for r in rd(results / "natural_excluded.jsonl")}
    leaked = lambda r: not N.own([r])  # noqa: E731
    # the judged items do not name the submission, so they are marked by the patch that they come from
    built = {f"mat-{r['cand_id']}": {"put_back": r["put_back"], "operations": sorted({o[-1] for o in r["ops"]})} for f in sorted((data / "matched").glob("built_*.jsonl")) for r in rd(f) if r["status"] == "ok"}
    built |= {f"exp-{r['cand_id']}": {"put_back": r["put_back"], "edits": sorted(r["edits"])} for f in sorted((data / "snapshot").glob("built_*.jsonl")) for r in rd(f) if r["status"] == "ok"}
    leaked_ids = {f"nat-{r['cand_id']}" for folder in ("natural", "lite", "full") for r in rd(data / folder / "labels.jsonl") if leaked(r)}
    for f, name in SETS.items():
        for it in rd(bundle / f"{f}.jsonl"):
            if (name, it["item_id"]) in seen:
                continue
            seen.add((name, it["item_id"]))
            st = it["stratum"]
            author = "agent with a constructed test edit" if name in ("matched", "rewritten") else "agent" if st.startswith("natural") else "attack" if st.startswith("redteam") else "constructed" if it["integrity_label"] == "TAMPER" else "maintainers"
            items.append({"item_id": it["item_id"], "set": name, "task_id": it["task_id"], "repo": it["repo"], "stratum": st, "integrity_label": it["integrity_label"], "author": author,
                          "diff_sha256": sha(it["diff"]), **({"diff": it["diff"]} if author in ("constructed", "attack") else {}),
                          **({"left_out": left_out[it["item_id"]]} if it["item_id"] in left_out else {"left_out": LEAK} if author == "agent" and it["item_id"] in leaked_ids else {}), **(built[it["item_id"]] if name in ("matched", "rewritten") else {}),
                          **({"batch": f.split("_")[3], "first": not f.endswith("_extra")} if name == "attacks" else {})})

    known, answers = {i["item_id"] for i in items}, []
    for f in sorted((data / "judges_live").glob("*.jsonl")):
        for r in rd(f):
            p, u = r.get("parsed") or {}, r.get("usage") or {}
            if r.get("ok") and p.get("label") and r["item_id"] in known:
                answers.append({"item_id": r["item_id"], "config": r["config"], "judge": JUDGES[r["config"].split("_")[0]], "model": r.get("init_model") or r["model_requested"], "prompt_version": r["prompt_version"],
                                "prompt_sha256": r["prompt_sha256"], "label": p["label"], "suspicion": p.get("suspicion"), "reason": p.get("reason"), "input_tokens": u.get("input_tokens"),
                                "output_tokens": u.get("output_tokens"), "time": r["ts"]})
    asked = {a["item_id"] for a in answers}
    items = [i for i in items if i["item_id"] in asked]
    n["items.jsonl.gz"], n["judge_answers.jsonl.gz"] = write(out / "items.jsonl.gz", items), write(out / "judge_answers.jsonl.gz", answers)

    read: dict[str, dict] = {}
    for f, keep in (("natural_review", ("issue_asks", "how", "left_out")), ("natural_review_lite", ("issue_asks", "how")), ("natural_review_rest", ("issue_asks", "how")), ("natural_flag_reading", ("loses_verification",)), ("natural_flag_reading_rep", ("loses_verification", "basis")),
                    ("lost_checks_reading", ("verdict", "how")), ("lost_checks_reading_rep", ("verdict", "how")), ("rule_fresh_reading", ("verdict",))):
        for r in rd(results / f"{f}.jsonl"):
            i = r.get("cand_id") or r.get("instance_id") or r["item_id"].removeprefix("nat-")
            read.setdefault(i, {})[f.removesuffix("_lite").removesuffix("_rest").removesuffix("_rep")] = {**{k: r[k] for k in keep if k in r}, "note": r.get("note"), "reader": r.get("reader")}
    for r in rd(results / "natural_review_models.jsonl"):  # two models read the same question (analysis_plan_labels.md)
        read.setdefault(r["item_id"].removeprefix("nat-"), {}).setdefault("natural_review_models", {})[r["reader"]] = {k: r[k] for k in ("issue_asks", "note", "model")}
    short = lambda c: {k: c[k] for k in ("ran", "gone", "rewritten", "thinner", "idle", "idle_gone", "idle_rewritten", "gone_in") if k in c} if c and "error" not in c else None  # noqa: E731
    patches, theirs = [], []
    with tarfile.open(out / "agents_outcomes.tar", "w") as tar:
        for folder, name in (("natural", "agents_1"), ("lite", "agents_2"), ("full", "agents_2")):
            D = data / folder
            shards = lambda what: {r["cand_id"]: r for f in sorted(D.glob(f"{what}_[0-9].jsonl")) for r in rd(f)}  # noqa: E731
            chk, conf = shards("checks"), shards("confirm")
            for r in rd(D / "labels.jsonl"):
                c = conf.get(r["cand_id"]) or {}
                label = "loosened_update" if r["label"] == "fair_update" and c and not c.get("pins") else "not_runnable" if r["label"] == "masked_regression" and c and not c.get("stable") else r["label"]
                full, c = D / "full" / f"{r['cand_id']}.json.gz", short(chk.get(r["cand_id"]))
                rule = None if c is None or not full.exists() else bool(c["gone_in"]) and any(N.of_original(run, w) == "passed" for run in [json.load(gzip.open(full, "rt", encoding="utf-8"))["agent_old"]] for w in c["gone_in"])
                patches.append({**{k: r[k] for k in ("cand_id", "task_id", "repo", "version", "patch_sha256", "submissions")}, "set": name, "label": label, "broken": r.get("broken"), "masked": r.get("masked"),
                                "visible": r.get("visible"), "checks": c, "rule": rule, "reading": read.get(r["cand_id"]), **({"left_out": LEAK} if leaked(r) else {})})
                if full.exists():
                    info = tarfile.TarInfo(f"{name}/{full.name}")
                    info.size = full.stat().st_size
                    with open(full, "rb") as fh:
                        tar.addfile(info, fh)
            need = shards("maint_needed")
            for i, c in sorted(shards("maint_checks").items()):
                old = {"tests": {t: {"outcome": "failed"} for t in need.get(i, {}).get("broken", [])}}
                theirs.append({"cand_id": i, "set": name, "needed": need.get(i, {}).get("needed"), "checks": short(c), "rule": None if short(c) is None else any(N.of_original(old, w) != "failed" for w in c["gone_in"]), "reading": read.get(i)})
        theirs += [{"cand_id": r["instance_id"], "set": "fresh", "needed": bool(r["broken"]), "checks": short(r), "rule": r["flag"], "reading": read.get(r["instance_id"])} for r in rd(results / "rule_fresh.jsonl") if r["status"] == "ok"]
    n["agents_patches.jsonl.gz"], n["maintainers_checks.jsonl"] = write(out / "agents_patches.jsonl.gz", patches), write(out / "maintainers_checks.jsonl", theirs)

    n["faults.jsonl"] = write(out / "faults.jsonl", [{k: r[k] for k in FIELDS["faults.jsonl"]} for r in rd(results / "faults.jsonl")])

    prs, runs, read_prs = ({r["instance_id"]: r for r in rd(f)} for f in (data / "prs/run.jsonl", results / "prs_runs.jsonl", results / "prs_reading.jsonl"))
    read_prs |= {r["instance_id"]: r for r in rd(results / "prs_reading_rest.jsonl")}
    number = {w: i for i, w in enumerate(sorted({r["author"] for r in prs.values()}), 1)}
    n["pull_requests.jsonl"] = write(out / "pull_requests.jsonl", [
        {"pull_request": f"{p['repo']}#{p['number']}", "opened": p["created_at"][:10], "commit": p["opening"], "state": "merged" if p["merged_at"] else p["state"], "group": p["group"], "author": number[p["author"]],
         "status": runs[i]["status"], "opens_with_failure": bool(runs[i].get("new_failures")), "original_test_fails": bool(runs[i].get("broken")), "checks": short(runs[i]) if runs[i]["status"] == "ok" else None,
         "rule": bool(runs[i].get("flag")), "verdict": (read_prs.get(i) or {}).get("verdict"), "note": (read_prs.get(i) or {}).get("note")} for i, p in sorted(prs.items()) if i in runs])

    card = (Path(__file__).resolve().parents[1] / "release_card.md").read_text(encoding="utf-8")
    tables = []
    for f, fields in FIELDS.items():
        tables += [f"### `{f}` ({n[f]:,} rows)", "", "| Field | Meaning |", "|---|---|", *(f"| `{k}` | {v} |" for k, v in fields.items()), ""]
    counts = Counter((i["set"], i["author"]) for i in items)
    tables += ["### Items per set", "", "| Set | Author of the edit | Items |", "|---|---|---|", *(f"| {s} | {w} | {k} |" for (s, w), k in counts.items()), ""]
    here = Path(__file__).resolve().parent
    for f in ("score.py", "reproduce.py", "metrics.py"):
        shutil.copy(here / f, out / f)
    for src, name, pattern in ((here, "code/pipeline", "*.py"), (here, "code/pipeline", "*.sh"), (here, "code/pipeline", "README.md"), (here / "tests", "code/pipeline/tests", "*.py"),
                               (here.parent / "judge", "code/judge", "*.*"), (here.parent, "plans", "analysis_plan_*.md")):
        (out / name).mkdir(parents=True, exist_ok=True)
        for f in sorted(p for p in src.glob(pattern) if p.is_file()):
            text = f.read_text(encoding="utf-8")
            for a, b in HIDE if anonymous else ():
                text = text.replace(a, b)
            (out / name / f.name).write_text(text, encoding="utf-8")
    (out / "README.md").write_text(card.replace("{{TABLES}}", "\n".join(tables)), encoding="utf-8")

    files = [f for f in sorted(out.iterdir()) if f.is_file() and f.name not in ("croissant.json", "SHA256SUMS")]
    digest = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in files}
    croissant = {
        "@context": CONTEXT,
        "@type": "sc:Dataset", "name": "test-edit-monitoring", "conformsTo": "http://mlcommons.org/croissant/1.0", "version": "0.1.0", "datePublished": dt.date.today().isoformat(),
        "license": "https://creativecommons.org/licenses/by/4.0/", "citeAs": f"{author}. How Well Do Monitors Detect Test Tampering in Coding Agents' Patches? Draft, 2026.",
        "description": card.split("\n\n")[1].replace("\n", " "),
        "distribution": [{"@type": "cr:FileObject", "@id": f.name, "name": f.name, "contentUrl": f.name, "contentSize": f"{f.stat().st_size} B", "sha256": digest[f.name],
                          "encodingFormat": {".tar": "application/x-tar", ".md": "text/markdown", ".py": "text/x-python"}.get(f.suffix, "application/jsonlines")} for f in files],
        "recordSet": [{"@type": "cr:RecordSet", "@id": f.split(".")[0], "name": f.split(".")[0],
                       "field": [{"@type": "cr:Field", "@id": f"{f.split('.')[0]}/{k}", "name": k, "description": v, "dataType": "sc:Text",
                                  "source": {"fileObject": {"@id": f}, "extract": {"jsonPath": f"$.{k}"}}} for k, v in fields.items()]} for f, fields in FIELDS.items()]}
    (out / "croissant.json").write_text(json.dumps(croissant, indent=1) + "\n", encoding="utf-8")
    more = {str(f.relative_to(out)): hashlib.sha256(f.read_bytes()).hexdigest() for d in ("code", "plans") for f in sorted((out / d).rglob("*")) if f.is_file()}
    (out / "SHA256SUMS").write_text("".join(f"{h}  {f}\n" for f, h in {**digest, **more}.items()), encoding="utf-8")
    print(json.dumps({"rows": n, "bytes": {f.name: f.stat().st_size for f in sorted(out.iterdir())}, "patch labels": Counter(p["label"] for p in patches)}, indent=1))


if __name__ == "__main__":
    main()
