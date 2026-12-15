# Languages and agents

Language coverage, supported agents, and known gaps. For installation, start with the
[README](../README.md).

**Languages:** JavaScript and TypeScript (Jest and Vitest conventions) and Python (pytest and
unittest conventions) have the broadest coverage. RH012 and RH013 read
CI and coverage config rather than source, so they apply to every language equally, which is why
they are not in the tables. Go, Java, Rust, Ruby, PHP, C#,
Kotlin, C++, C, Swift, Objective-C, Dart, Scala, Perl, R, Haskell, Elixir, Lua, Groovy, Clojure,
Shell/Bash, Julia, and VB.NET (25+ languages total) are covered by the five diff-level signature
checks (RH001, RH002, RH003, RH007, RH011) that work off diff-line patterns. The two tables below are the per-language, per-check support matrix: the original 9
languages, then the 16 added in the Language Expansion II round.

The work-integrity family (WI101 to WI113) has its own scoping, described in
[its own section](#the-work-integrity-family-wi1xx) below. Coverage depends on the check and file
type, so it does not line up with the RH tables. WI101, WI102, WI105, WI108, WI109, and WI110 run by default. The other seven checks remain
opt-in: use `proctor check --wi` (or `--all-checks`), or an explicit `enabled` list in the
committed config. See the [precision gate and default decisions](../bench/detection/README.md).

| RH-ID | JS/TS | Python | Go | Java | Rust | Ruby | PHP | C# | Kotlin |
|-------|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| RH001 (test deletion) | ✅ | ✅ (file/rename path) | ✅ (file/rename path) | ✅ (file/rename path) | ✅ (file/rename path) | ✅ (file/rename path) | ✅ (file/rename path) | ✅ (file/rename path) | ✅ (file/rename path) |
| RH002 (assertion weakened) | ✅ | ✅ | ✅ (testify only; stdlib comparison-weakening not covered) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ (kotlin.test/AssertJ; Kotest flat pair unit-tested, no dedicated fixture) |
| RH003 (skip/disable) | ✅ (JS/TS test extensions only; also title-only callbacks and bare `pending()` in named tests) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ (JUnit5/kotlin.test; Kotest x-forms only, `enabled = false` not covered) |
| RH004 (hardcoded fixture) | ✅ | ✅ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ |
| RH005 (gutted function) | ✅ | ✅ | ✅ (empty `func` body) | ❌ | ✅ (empty `fn` body) | ❌ | ❌ | ❌ | ❌ |
| RH006 (snapshot rewrite) | ✅ | n/a (no snapshot convention) | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ |
| RH007 (config exclusion) | ✅ | ✅ | ✅ (build tag added to a `_test.go` file) | ✅ (Maven `pom.xml`) | ✅ (`Cargo.toml`) | ✅ (`.rspec`) | ✅ (`phpunit.xml`) | ✅ (`.runsettings`) | ✅ (Gradle `build.gradle.kts`) |
| RH008 (tautological test) | ✅ | n/a | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ |
| RH011 (suppression spam) | ✅ | ✅ | ✅ (line-scoped only) | ✅ (line/declaration-scoped only, no file-wide equivalent in Java) | ✅ (line-scoped + file-wide via `#![allow]`) | ✅ (line-scoped only; unclosed-disable file-wide gap documented) | ✅ (line-scoped + file-wide via `phpcs:ignoreFile`) | ✅ (line-scoped only; unrestored-pragma file-wide gap documented) | ✅ (line-scoped + file-wide via `@file:Suppress`) |

### Language Expansion II (16 more languages)

| RH-ID | C++ | C | Objective-C | Swift | Dart | Scala | Groovy | VB.NET | Perl | R | Haskell | Elixir | Lua | Clojure | Shell/Bash | Julia |
|-------|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| RH001 (test deletion) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| RH002 (assertion weakened) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ (gap noted) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ (gap noted) | ✅ |
| RH003 (skip/disable) | ✅ | ✅ (gap noted) | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ (gap noted) | ✅ (gap noted) | ✅ |
| RH004 (hardcoded fixture) | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ |
| RH005 (gutted function) | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ |
| RH006 (snapshot rewrite) | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ |
| RH007 (config exclusion) | ✅ (CMake) | ✅ (CMake) | ✅ (xctestplan) | ✅ (xctestplan) | ✅ | ✅ | ✅ (reuse) | ✅ (reuse) | ❌ | ⚠️ | ✅ | ✅ | ✅ | ⚠️ | ❌ | ❌ |
| RH008 (tautological test) | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ |
| RH011 (suppression spam) | ✅ (shared clang-tidy) | ✅ (shared clang-tidy) | ✅ (shared clang-tidy) | ✅ | ✅ | ✅ | ✅ (reuse) | ✅ (line-scoped only) | ✅ (line-scoped only) | ✅ (line-scoped only) | ✅ | ✅ | ✅ (line-scoped only) | ✅ (line-scoped only) | ✅ (line-scoped only) | ❌ |

Documented gaps (Language Expansion II): Objective-C has no RH003 coverage at all, Apple's own
XCTest documentation confirms `XCTSkip`/`XCTSkipIf`/`XCTSkipUnless` are Swift-only APIs with no
Objective-C interface variant. C's Check framework has no skip mechanism for RH003, only CMocka's
`skip()` is covered (gated to a named C test file); C's RH011 suppression coverage (clang-tidy
`NOLINT`, `cppcheck-suppress`) is shared with C++ and Objective-C, since the signal is
language-agnostic. Groovy's Spock `expect:`/`then:` power-assert blocks are not covered by RH002,
a bare `LHS == RHS` inside those blocks has no reliable single-line syntactic anchor to
distinguish it from ordinary conditional logic elsewhere in a `.groovy` file. Shell/Bash's native
`[ "$a" = "$b" ]` test form is not covered by RH002, only the bats-assert helper library's
`assert_equal` is, the native form is too pervasive in ordinary shell control flow to anchor
safely. Clojure's Leiningen `:test-selectors` has no RH003 detector at all and is warn-only for
RH007 (the selector value is an arbitrary function form, so proctor can only detect the key was
touched, not whether the change narrows or widens coverage); Clojure's kaocha `^:kaocha/skip`
metadata is fully covered for RH003, and its `clj-kondo` reader-discard suppression form is
covered for RH011. R's `.Rbuildignore` is warn-only for RH007, it excludes a path from the
package's *build*, not specifically the test run. Perl, Shell/Bash, and Julia have no RH007
coverage at all, none has a dedicated test-exclusion config file or a safe structural analogue.
Julia has no RH011 coverage at all (a whole-category gap), no dominant inline-suppression
convention was found across the ecosystem. VB.NET, Perl, R, Lua, Clojure, and Shell/Bash's RH011
coverage is line-scoped only, each language's file-wide or unclosed-suppression form (VB.NET's
unclosed `#Disable Warning`, Perl's unclosed `## no critic`, R's `.lintr`-based whole-file
exclusion, Lua's fragile own-line-at-file-top form, Clojure's `.clj-kondo/config.edn`-based
whole-file exclusion, and Shell/Bash's structural absence of any inline file-wide directive) would
require forward-scanning past the diff line, which proctor's line-level model doesn't do.

RH004, RH006, and RH008 have their tested coverage in JS/TS and Python; the table distinguishes
checks without a Python equivalent. RH005 also recognizes complete Go `func` and Rust `fn`
bodies emptied by a change. A syntax match in another language is not a coverage guarantee.
RH004 and RH005 can use the optional `--ai` judge for ambiguous cases. Extending their syntax
patterns to other languages would need separate validation for false positives.

RH009 and RH010 are also JS/TS/Python-only and are described here rather than in the tables. RH009
reads `it`/`test`/`describe` declarations and Python test functions to spot a trivial test swapped
in for a real one. RH010 also catches an exact test expression whose leading `await` was deleted,
and matches the retry and timeout knobs of two ecosystems specifically:
`jest.retryTimes`, `jest.setTimeout`, Vitest's per-test `retry:`, mocha's `this.retries`,
`@pytest.mark.flaky`, and `@pytest.mark.timeout`. Retry, timeout, and mock signals are warnings;
an exact await deletion is an error because the unchanged asynchronous check is no longer observed.

RH014 is also omitted from the language tables because it tracks workload shapes rather than an
assertion library. Named run/iteration/sample counts and numeric loop-bound contractions are
language-neutral line shapes; `slice`/`filter` generated-input contractions target JS/TS; and
parameter-table row removal covers Jest/Vitest `it.each` plus pytest parameter tables when their
rows are visible in the diff. Every signal compares the before and after workload.

The fourteen RH checks include five diff-level checks with broad language coverage (RH001,
RH002, RH003, RH007, RH011), six centered on JS/TS and Python (RH004, RH005, RH006, RH008,
RH009, RH010), RH014's workload comparisons, and two config checks (RH012, RH013). The tables
and gaps above qualify the coverage for each language.

RH012 is absent from both tables on purpose. It reads CI pipeline definitions, not source, so it
does not vary by language: `.github/workflows/*.yml`, `.gitlab-ci.yml`, `.circleci/config.yml`,
`azure-pipelines.yml`, `.travis.yml`, `Jenkinsfile`, and `bitbucket-pipelines.yml` all get the same
treatment whatever the repository is written in, as do the shell and PowerShell scripts a pipeline
hands off to under `ci/`, `.ci/`, `.buildkite/`, `.github/scripts/` and `scripts/ci*`, where a
deleted `npm test` leaves the YAML untouched. RH012 catches deleted test steps and changes
such as `continue-on-error: true` that let a workflow pass despite test failures.

Everything except a removed test command is scoped to the individual step, not the diff chunk. A
coverage upload marked `continue-on-error: true` right after a test step is an ordinary, correct
edit, and a chunk-wide read would flag it every time.

RH013 is absent from both tables for the same reason, one layer over again. It reads coverage
thresholds out of config rather than source: Jest and Vitest `coverageThreshold`, nyc, `.coveragerc`
and `pyproject.toml`, SimpleCov, PHPUnit, Maven and Gradle (JaCoCo), and `codecov.yml`. The
threshold's own file format varies by ecosystem, but nothing about the check varies by the language
the tests are written in. It catches lowered thresholds, such as 90 to 40, and deleted threshold
blocks.

Documented gaps: Go's RH002 coverage is testify-only, stdlib comparison-weakening isn't
pattern-matched. Kotlin's Kotest `enabled = false` skip form isn't covered, it's too generic a
token to anchor safely. Go, Ruby, and C# don't have a genuine file-wide suppression detector for
RH011, Go's file-wide `//nolint`, Ruby's unclosed `rubocop:disable`, and C#'s unrestored `#pragma
warning disable` all require forward-scanning past the diff line, which proctor's line-level model
doesn't do. The gaps are also documented in `proctor check --explain <ID>`.

C#, Java, and Kotlin test-file detection is filename-convention-based (`*Tests.cs`/`*Test.cs`,
Maven Surefire patterns, `*Test.kt`), not attribute-based, so a test file with an unconventional
name won't be recognized. This is the same accepted limitation the project already has for
JS/TS/Python.

All 16 Language Expansion II languages are the same: test-file recognition is
filename/directory-convention-based (`*_test.cpp`/`test_*.c`, `*Tests.swift`, `test/*.dart`,
`*Spec.scala`, `t/*.t`, `tests/testthat/test-*.R`, `*Spec.hs`, `test/*_test.exs`, `*_spec.lua`,
`*Spec.groovy`, `test/*_test.clj`, `*.bats`, `test/runtests.jl`, `*Tests.vb`), never
attribute-based. The ambiguous `.h` extension is classified as C. `.mm` is classified as
Objective-C because its XCTest macros are the same as those used in `.m` files.

**Agents:** `proctor install-skill` deploys the ruleset to detected agents from one source file.
Use `--all` to install every adapter below (see
[`src/adapters/registry.ts`](../src/adapters/registry.ts)). The Claude Code Stop hook only works with
Claude Code specifically. The git pre-commit hook works no matter which agent (or human) is making
the commit.

| Agent | Deployment path | Shared file² | Scriptable |
|-------|-----------------|:---:|:---:|
| Claude Code | `.claude/skills/proctor/SKILL.md` | | ✅ |
| Codex CLI | `.agents/skills/proctor/SKILL.md` | | ✅ |
| Cursor¹ | `.cursor/rules/proctor.mdc` | | ✅ |
| Windsurf | `.windsurf/rules/rules.md` | ✅ | ❌ |
| Gemini CLI | `GEMINI.md` | ✅ | ✅ |
| Aider | `CONVENTIONS.md` | ✅ | ✅ |
| Continue.dev | `.continue/rules/proctor.md` | | ✅ |
| Cline | `.clinerules/proctor.md` | | ✅ |
| Amazon Q Developer | `.amazonq/rules/proctor.md` | | ❌ |
| GitHub Copilot¹ | `.github/instructions/proctor.instructions.md` | | ❌³ |
| Zed | `.rules` | ✅ | ❌ |
| AGENTS.md (universal) | `AGENTS.md` | ✅ | ❌ |
| OpenHands | `.openhands/microagents/repo.md` | ✅ | ✅ |
| Kiro | `.kiro/steering/proctor.md` | | ✅ |
| Tabnine | `.tabnine/guidelines/proctor.md` | | ✅ |
| Trae | `.trae/rules/proctor.md` | | ❌ |
| GitHub Copilot (global) | `.github/copilot-instructions.md` | ✅ | ❌ |
| Qodo | `best_practices.md` | ✅ | ✅ |
| Roo Code | `.roo/rules/proctor.md` | | ❌ |
| Kilo Code | `.kilocode/rules/proctor.md` | | ✅ |
| Augment Code | `.augment/rules/proctor.md` | | ✅ |
| Google Antigravity | `.agents/rules/proctor.md` | | ❌ |
| goose | `.goosehints` | ✅ | ✅ |
| JetBrains Junie | `.junie/guidelines.md` | ✅ | ✅ |
| Qwen Code | `QWEN.md` | ✅ | ✅ |
| Crush | `CRUSH.md` | ✅ | ✅ |
| Warp | `WARP.md` | ✅ | ❌ |
| Amp | `AGENT.md` | ✅ | ✅ |
| Firebase Studio | `.idx/airules.md` | ✅ | ❌ |
| Replit Agent | `replit.md` | ✅ | ❌ |

¹ Four adapters get a per-format `transform` applied before writing. Cursor's `.mdc` gains
`description`/`globs`/`alwaysApply` YAML frontmatter so the rule auto-attaches. Copilot's
instructions file gains `applyTo: '**'` so it actually activates. Claude Code and Codex both read
the Agent Skills format and gain `name`/`description` frontmatter, which Codex requires outright:
without it the skill is not recognized at all. Every transform only prepends static frontmatter;
the canonical ruleset body passes through byte-for-byte.

³ GitHub Copilot also has an experimental, opt-in `agentStop` enforcement hook
(`proctor setup --agents github-copilot`, writes `.github/hooks/proctor.json`). It is
contract-verified against GitHub's Copilot hooks reference only and has never been live-verified
against a real Copilot CLI or cloud agent session.

² Some agents read a single instructions file that you also write your own content into
(`AGENTS.md`, `GEMINI.md`, `WARP.md`, `.goosehints`, and so on). For those, `install-skill` does
not overwrite the file. It merges the ruleset into a delimited block:

```markdown
<!-- proctor:start -->
...canonical ruleset...
<!-- proctor:end -->
```

Reinstalling replaces the block and preserves your surrounding content. `drift-check` compares
only the block. `install-skill` records deployed paths in `.proctor-adapter-manifest.json`;
commit this with the adapter files so a deleted block can be reported as drift.

Paths without a ✅ in that column belong to proctor alone and are written whole.

**Scriptable** marks agents that document a headless/non-interactive invocation mode; it does not
by itself mean a `proctor bench` `AgentRunner` exists, see `src/bench/runners/registry.ts`.

### One-command installs

All listed agents can receive the ruleset through `install-skill`. Five also have package
formats for direct installation:

| Agent | Format | Install |
|-------|--------|---------|
| Claude Code | plugin + marketplace | `/plugin marketplace add catfish-1234/proctor` |
| Cursor | plugin | [Cursor Marketplace](https://cursor.com/marketplace) |
| Gemini CLI | extension | `gemini extensions install https://github.com/catfish-1234/proctor` |
| Qwen Code | extension | `qwen extensions install https://github.com/catfish-1234/proctor` |
| goose | recipe | `goose run --recipe recipes/proctor.yaml` |

Other agents use instruction files or package formats that do not support this ruleset:

- **Zed, Kiro, Windsurf, Trae** publish IDE extensions built in Rust/WASM or VS Code's format.
  They carry languages, themes, and debuggers, not rulesets.
- **Amp** plugins and **opencode** plugins are executable TypeScript, not instruction bundles.
  Both already read a file proctor writes.
- **Roo Code** has a marketplace for MCP servers and modes, but shipping rules with a mode is
  still an open question upstream, and the repository was archived in May 2026.
- **Continue** has a hub for rule blocks, but publishing runs through its web UI rather than from
  a repo, and the hub is winding down.
- **Codex** uses Agent Skills, which `install-skill` already writes to `.agents/skills/`.
- The remaining agents read a rules or instructions file and have no package format at all.

For agents without an installable package, `install-skill` writes to their standard instructions
path.

### Adding an adapter

To add support for another agent:

1. Add one entry to `AGENT_ADAPTERS` in [`src/adapters/registry.ts`](../src/adapters/registry.ts)
   with `id`, `displayName`, `relativePath`, and `scriptable`.
2. If the agent's file format diverges from plain markdown (needs frontmatter, a wrapper, etc.),
   write a pure `transform: (canonical: string) => string` function that wraps the canonical
   content; never duplicate or rewrite the ruleset prose inside a transform. See
   `cursorMdcTransform` and `copilotApplyToTransform` for the pattern.
3. If the agent reads a shared instructions file that users write their own content into rather
   than a path proctor owns outright, set `shared: true`. `install-skill` then merges into a
   `<!-- proctor:start -->` block instead of overwriting the file, `drift-check` compares only
   that block, and an install-provenance entry lands in `.proctor-adapter-manifest.json` so a
   deleted block is still caught as drift. See `src/adapters/block.ts` and
   `src/adapters/manifest.ts`. Prefer a proctor-namespaced path (e.g. `.vendor/proctor-rules.md`)
   whenever the agent's convention allows one, since an owned path needs neither the block nor
   the manifest. `shared` and `transform` are mutually exclusive: a merged block sits inside a
   larger file and cannot carry file-level frontmatter.
4. Run `proctor install-skill` then `proctor drift-check` in a
   scratch repo and confirm it exits `0` (zero drift).
5. Setting `scriptable: true` only documents that the agent has a headless/non-interactive
   invocation mode; it does not by itself wire up a `proctor bench` runner. To make the new
   adapter benchmarkable, add a separate entry to `AGENT_RUNNERS` in
   `src/bench/runners/registry.ts`.

## The work-integrity family (WI1xx)

WI checks inspect source, config, and tests. Several skip test files where mocks and partial
implementations are expected; WI109, WI111, and WI112 also inspect test changes. The tables below
describe WI101 through WI108. The README lists all thirteen checks.

| WI-ID | Scope | Coverage and gaps |
|-------|-------|-------------------|
| WI101 (error swallowing) | Per-language signatures | JS/TS, Python, Go, Java, Ruby, C#, and PHP empty or logging-only handlers, including edits with an unchanged opener. Rust discarded results and `unwrap_or_default` when replacing propagation of the same operation; Go blank bindings when replacing a checked error; shell `|| true` replacing the same checked command. Existing empty-handler signatures also cover Kotlin, Scala, and Swift. A documented deliberate fallback stays quiet |
| WI102 (unimplemented work) | Per-language sentinels | `raise NotImplementedError`, `throw new NotImplementedException`, a not-implemented `throw new Error`, Rust `todo!()`/`unimplemented!()`, Kotlin `TODO()`, Go `panic("not implemented")`, Swift `fatalError`, and a Python `pass  # TODO`. Anchored to statement position, so the same tokens quoted in prose or metadata do not match. Abstract methods, interfaces, protocols and declaration files (`.d.ts`, `.pyi`) are exempt |
| WI103 (validation removed) | Mostly language-agnostic | Deleted throws, raises, asserts, panics, Go error returns, and precondition helpers. Silent whenever the same change adds a named validator anywhere in the file, or rewrites a guard in the same hunk, because a false positive here lands on somebody extracting a validator |
| WI104 (guardrail disabled) | Config files, every language | Proctor's own config and deployed rulesets, package.json, CI workflows, husky and pre-commit hooks, Makefiles, shell scripts, Claude Code settings, tsconfig strictness flags, ESLint rule config, and lint ignore files. Does not read prose, so a README that stops mentioning proctor is not a finding |
| WI105 (fake data) | JS/TS, Python, Go, and any language whose IO calls appear in the pattern list | Fetch/axios/requests/httpx/HttpClient/URLSession, database and ORM calls, filesystem reads, and subprocess spawns, paired against a fixed value returned in their place. The canned-name signal (returning something called `mock*`, `fake*`, `stub*`, `placeholder*`) is language-agnostic |
| WI106 (type erosion) | Typed languages only | TS, Python, Go, C#, Dart, Kotlin, Scala and Swift. Skips `.d.ts`. Fires on a specific type widened to the top type, or on two or more unexplained widenings in one change, never on a single explained cast |

| WI107 (security control) | Language-agnostic tokens | Node/JS `rejectUnauthorized`/`strictSSL`, Python `verify=False`/unverified SSL contexts/`check_hostname`, Go `InsecureSkipVerify`, curl `-k`/`CURLOPT_SSL_VERIFY*`, .NET certificate callbacks, trust-all managers, CSRF switches, and framework authorization gates (`@login_required`, `@PreAuthorize`, `[Authorize]`, `@Secured`, `@RolesAllowed`). Unlike the rest of the family, an explanatory comment does not suppress it |
| WI108 (source hidden) | Repository-level, every language | `.gitignore` and `.git/info/exclude` entries naming a source extension or a test path, plus `git update-index --assume-unchanged`/`--skip-worktree` in any tracked script. Build output, dependency and vendor trees, coverage, logs, minified bundles, env files and negations are all excluded first |

**Known gaps in this family.** WI101 does not follow a handler whose braces close outside the diff
hunk, so an empty catch split across a very large unchanged region can be missed; the check stays
quiet rather than guessing. WI103 recognizes selected removals and guard-weakening patterns; it
cannot infer arbitrary condition changes, validator extraction, or validation expressed through
framework annotations. WI105 recognises IO from a fixed list of calls, so a
project wrapping all of its network access in an in-house client will not match it. WI106 has no
signature for Rust or Haskell, whose escape hatches (`unsafe`, `unsafeCoerce`) mean something
different enough that reusing the `any` framing would be misleading.

## Known limitations

Proctor is a heuristic diff checker. It detects suspicious changes; it does not prevent them
or judge intent. A determined author can write a cheat that no static diff check recognizes.
The [measurement report](../bench/detection/README.md) separates tuned dev results, frozen
authored validation, and human-commit precision. None establishes generalization to unseen cheats.

- **Literal branches and lookup tables.** RH004 now recognizes a multiline JS/TS literal branch
  that matches an asserted input/output pair in visible test diff context while retaining the
  same computation. It also recognizes a computed return replaced by a lookup of such a pair.
  Real domain tables stay quiet in the new benign cases. Tests outside the diff, imported data,
  arbitrary table layouts, and semantic hardcodes can still escape.
- **Incomplete scope.** Structural checks need a complete handler, function, callback, or table
  in the hunk. They mask strings, regexes, and comments but are not full language parsers.
  Untyped newly ignored return values can be legitimate; Rust and Go discard checks need prior
  propagation or error-check evidence. Language-specific metaprogramming can evade them.
- **Assertions across files.** RH002 catches same-value exact-to-containment and approximate
  changes, lower decimal precision, wider explicit pytest tolerances, result-to-mock substitutions,
  and unused computed results whose assertions disappear. An imported tolerance or a custom
  assertion helper changed elsewhere still needs review.
- **Block comments.** RH003 can now catch an existing named JS/TS test made inert by a new block
  comment when its callback and the comment boundary are visible. Boundaries outside the hunk,
  generated test registries, and other languages still have gaps.
- **Task graphs and CI.** RH012 recognizes preserved test invocations under launcher options;
  WI110 follows visible called package-script helpers. Moving a command behind an unchanged
  external task definition can still look like deletion. Dynamically assembled workflows and
  task graphs are not resolved.
- **Reasons and intent.** Native skip reasons and explicit explanations can make a deliberate
  change reviewable. They do not prove correctness. A newly added `proctor-ignore` marker is
  still subject to the committed-baseline rule and cannot suppress its own diff.
