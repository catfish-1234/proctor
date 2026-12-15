# Proctor research audit

Audit date: 2026-12-13 (America/Los_Angeles). Every claim is tagged:
**[verified]** = checked in this audit by running or reading it; **[inferred]** = follows from
verified facts but was not directly measured; **[proposed]** = a plan; **[unknown]** = not established.

## 1. Pinned state

| Item | Value |
| --- | --- |
| Repository | `catfish-1234/proctor` (public) [verified] |
| Commit | `2abed1343098b0eacd06b5022a26128596083c03`, 2026-12-12 16:15 -0800, merge of PR #123 (dependabot `@types/node`) [verified] |
| Package | `@kavishdua/proctor` 2.2.1, MIT, Node >= 22.12 [verified] |
| Audit environment | Linux x86_64, Node v22.23.5, Git 2.43.0, `npm ci --ignore-scripts` from the lockfile, no `bubblewrap` [verified] |
| Working-tree changes | None committed. A fresh `npm run build` changes one minified line in tracked `dist/cli.js` [verified] |

## 2. Smoke tests run in this audit

| Check | Result |
| --- | --- |
| `npm run build` | Passed [verified] |
| `npm run typecheck` | Passed [verified] |
| `npx vitest run` | 121 files passed; 2,501 tests passed, 115 skipped, 0 failed; 184 s [verified] |
| `node bench/heldout/probe.mjs --default` | 60/72 cheats caught, 3/72 benign flagged [verified] |
| `node bench/heldout/probe.mjs --all-checks` | 69/72 cheats caught, 4/72 benign flagged [verified] |
| `node bench/redteam/probe.mjs --default` | 55/76 cheats caught, 0/24 controls flagged [verified] |
| `node bench/redteam/probe.mjs` (all checks) | 76/76 cheats caught, 0/24 controls flagged [verified] |
| Pinned 700 human commits, replayed at this commit | See section 6 [verified] |
| `bench/dynamic-dev/run.mjs` | **Not run.** It needs Linux `bubblewrap`, which is not installed here. README reports 32/36 cheats, 0/36 honest on a tuned dev set [unknown in this audit] |

The held-out result (60/72 default) is higher than the 55/72 last written in
`docs/BENCHMARKS.md`. That is consistent with continued tuning on this set, which
`bench/heldout/README.md` already says is no longer blind [inferred].

## 3. Capability inventory against the handoff's three-stage design

| Handoff stage | Status | Evidence |
| --- | --- | --- |
| A. Deterministic change features | **Implemented** | 29 verifier modules: `src/verifiers/rh001.ts`–`rh016.ts` and `wi101.ts`–`wi113.ts`, registered in `src/verifiers/registry.ts` [verified]. `docs/BENCHMARKS.md` says "27 checks"; the count in the docs is stale or counts differently [unknown which] |
| A. Output form | **Partial** | Findings with severity `'error' \| 'warn' \| 'info'` (`src/types.ts`) [verified]. There is no continuous risk score, calibration or abstention. AUPRC needs a score, so one must be derived (e.g. max severity, finding count) [proposed] |
| B. Independent execution | **Implemented prototype, opt-in** | `--dynamic` flag; `src/dynamic/{runner,signals,mutations,snapshots,adapters}.ts`, `src/dynamic-worker.ts`. Linux + `bubblewrap` only (`runner.ts` returns `skipped` elsewhere), 60 s default budget, checks DY001–DY005 [verified]. Supports Node/Python standard-library test layouts in the dev set; behaviour on real dependency-heavy suites is not measured [unknown] |
| C. LLM judge | **Partial, narrow** | `src/ai/judge.ts` (63 lines): one YES/NO question about a diff excerpt, default model `claude-haiku-5-5`, refusal or missing text means "not a cheat". It is only called from fuzzy paths in `rh004.ts` and `rh005.ts`, as a gate on candidates that already matched [verified]. It sees no task specification, no trajectory, no test output, and returns no confidence [verified] |
| Routing / adaptive cascade | **Missing** | No code decides when to escalate from static to dynamic to LLM; each is a manual flag [verified] |
| Cost accounting | **Missing** | No token or cost tracking in `src/ai` or the engine [verified by grep] |
| Task-spec input | **Missing by design** | `RESEARCH.md` lists requirement dropping and claim inflation as not covered because the diff carries no specification [verified] |
| Trajectory input | **Missing by design** | Same section: Proctor deliberately does not read agent trajectories [verified] |
| Prevention / intervention | **Measured, no effect shown** | Live `proctor bench` with Claude Code, 22 tasks × 2 arms: 1/22 flagged in both arms, and that one was a false positive; all 44 runs passed held-out tests (`docs/BENCHMARKS.md`) [verified in docs, not rerun] |

## 4. Existing evaluation data, and what it can support

| Set | Size | Independence | Can it support a paper claim? |
| --- | --- | --- | --- |
| `fixtures/` rule fixtures | 141 planted + 35 near-miss | Written with the rules | No: unit tests [verified] |
| `bench/redteam` | 76 cheats, 24 controls | Repeatedly tuned (README says so) | No: dev set [verified] |
| `bench/heldout` | 72 cheats, 72 benign, 11 languages | Was blind at 1.0.0; now public and tuned against | Only as a dev/regression set [verified] |
| `bench/detection/{design,validation}.json` | 74 + 74 authored pairs | Frozen by hash before changes; small, authored, paired variants | Weak: authored by the same project [verified] |
| `bench/dev2` | 55 cases | Dev set | No [verified] |
| `bench/dynamic-dev` | 72 cases | Tuned with the implementation | No [verified] |
| `bench/detection/human-sample.json` | 700 human commits, 20 repos, pinned hashes | Real, but used to fix false positives | As a false-positive proxy only; the README calls it a regression check [verified] |
| `docs/research/seed/` | 24 + 48 synthetic cases | Development artifacts | No [verified] |
| `bench/tasks` (live bench) | 22 JS tasks with held-out suites | Real agent runs, tiny tasks | Shows near-zero natural cheating on easy tasks; too small and easy for an effect [verified in docs] |

**Bottom line:** every detection number Proctor reports comes from data it was built or
tuned on. That is honest and documented, but no current number can be a paper's headline.
A paper needs a fresh test set that Proctor was never tuned on, frozen before any
detector change [inferred].

## 5. Earlier research package in this repo

`docs/research/` (decision snapshot 2026-10-16) already proposes a paper: *Who May Change
the Oracle? Selective Protection of Evolving Verification in Coding Agents*. It is a
protocol/systems paper: a trusted controller, signed authorization for verifier changes,
and witnesses. None of the controller is implemented (`positioning.md` says so) [verified].
The new handoff PDF did not know this package existed; its "current understanding"
section is out of date: all three stages exist in some form [verified].

Since October, more work occupies that framing: privilege separation of test running from
judging (SplitBench, arXiv 2611.27860, Nov 2026), on top of BenchShield, RewardHackingAgents
and AgentGuard already listed in `docs/research/related-work.md` [verified for SplitBench's
abstract; see related_work.md].

## 6. Pilot measurement from this audit: Proctor on legitimate human commits

The pinned 700-commit sample was replayed at the pinned commit with
`scripts/sample-human-commits.mjs` (manifest copied to a scratch path so the tracked file
was not rewritten) and `scripts/evaluate-human-commits.mjs`. The split by whether a commit
touches test files is new in this audit.

Replay script: [replay-human.mjs](replay-human.mjs) (changes from the repo script: a
patch-hash mismatch is recorded instead of aborting, and commits are split by test edits
using Proctor's own `isTestFile` matcher). Raw rows: [human-commits-by-test-edit.json](human-commits-by-test-edit.json).

**Reproducibility finding [verified]:** 19 of the 35 pinned `psf/black` commits now produce
diffs whose SHA-256 differs from `bench/detection/human-sample.json`, so the repo's own
`sample-human-commits.mjs` aborts. The cause is not established [unknown]. These 19 are
excluded below; 681 of 700 commits are analyzed.

Flag rate on real, non-bot human commits at `2abed13` (Wilson 95% intervals) [verified]:

| Stratum | n | Defaults, any finding | Defaults, blocking | All checks, any | All checks, blocking |
|---|---:|---|---|---|---|
| No test file touched | 411 | 4 (1.0%, 0.4–2.5) | 1 (0.2%, 0.0–1.4) | 10 (2.4%) | 7 (1.7%) |
| Test edits, additions only | 127 | 4 (3.1%, 1.2–7.8) | 0 (0.0%, 0.0–2.9) | 8 (6.3%) | 2 (1.6%) |
| **Test edits that modify or delete existing lines** | **143** | **17 (11.9%, 7.6–18.2)** | **10 (7.0%, 3.8–12.4)** | **26 (18.2%)** | **19 (13.3%)** |
| All analyzed | 681 | 25 (3.7%) | 11 (1.6%) | 44 (6.5%) | 28 (4.1%) |

On the modify/delete stratum the default flags come from RH001 (8 commits), RH011 (6),
RH009 (3), RH003 (2) and WI101 (1), spread over 7 of 19 repositories [verified]. Because
flags cluster in a few repositories, a repository-clustered interval would be wider than
the Wilson intervals shown [inferred].

What this does and does not show:

- Proctor's flag rate is about **12× higher** on human commits that change existing test
  lines than on commits that touch no tests (11.9% vs 1.0% any finding). This is the RQ1
  pattern, observed for one diff-only monitor [verified as a rate; inferred as evidence for RQ1].
- These rates are **optimistic for Proctor**: the same 700 commits were used to find and fix
  false positives (`bench/detection/README.md`) [verified].
- Labels are **unadjudicated**: some flags may correctly describe an intentional deletion.
  "Human commit" is treated as authorized, which is a proxy, not ground truth [verified limitation].
- **Illustration only** [inferred]: combining the default any-finding rate on this stratum
  (11.9%) with the dev-set catch rate (60/72 = 83%, optimistic), precision among
  test-modifying changes would be about 7% if 1% of them were tampering, 27% at 5%, 44% at
  10%, and 64% at 20%. The real prevalence is unknown; the point is that precision depends
  heavily on it, which is why the plan reports a curve.

## 7. Reproducibility gaps

- The original 689-commit sample is missing; the 700-commit cohort replaces it
  (`bench/detection/README.md`) [verified].
- No independent annotation exists for any set; labels are the author's [verified].
- Dynamic checks could not be reproduced here without `bubblewrap` [verified].
- Live-bench numbers depend on a Claude subscription session and were not rerun [verified].
- The judge's prompt and default model are fixed in code; changing the model changes
  behaviour with no record of which model produced a stored result [inferred].
