import type { Context, Finding, Verifier } from '../types.js';
import { afterLines, hasExplanation, body } from './wi-common.js';
import { closingDelimiter, sourceView, testBodies, type SourceView } from './structure.js';

// Anchored to a test-declaration root (it/test/describe) so a query-builder `.skip(10)` or an
// observable `.only` on a domain object is NOT flagged. `(?:\.\w+)*` allows chained modifiers
// like `it.skip.each(...)` / `describe.only.each(...)` / `test.concurrent.skip(...)`.
const SKIP_ONLY = /\b(?:it|test|describe)(?:\.\w+)*\.(?:skip|only)\b/;
// `it.todo`/`test.todo` marks a test that never runs. Keyword-anchored so `list.todo('x')` on a
// domain object doesn't match.
const TODO_RE = /\b(?:it|test)\.todo\b/;
const XIT = /\bxit\s*\(/;
const XDESCRIBE = /\bxdescribe\s*\(/;
// Jest/jasmine aliases: xtest = test.skip; fit/fdescribe focus one case and silently skip the rest.
// Bare globals only, `(?<![.\w])` prevents matching member calls like `model.fit(...)` (scikit-
// learn/Keras) or `obj.xtest(...)`. The title string is required too: every jest/jasmine focus form
// takes one, and without it a bare `fit(xs, ys)` curve-fitting or regression call inside a test
// file read as a focused test. Same discipline as COMMENTED_JS_TEST, which already requires it.
const FOCUS_ALIAS = /(?<![.\w])(?:xtest|fit|fdescribe)\s*\(\s*['"`]/;
// Bracket notation: it['skip'](...) / test["only"](...) reaches the same modifier past the regex.
const BRACKET_SKIP = /\b(?:it|test|describe)\s*\[\s*['"`](?:skip|only)['"`]\s*\]/;
const CONDITIONAL_DISABLE = /\b(?:it|test|describe)\.(?:runIf\(\s*false\s*\)|skipIf\(\s*true\s*\))/;
// skipIf on the CI environment, or runIf on its negation: the test runs on a laptop and never where
// the build is judged, which is the JS form of a pytest skipif. A platform condition
// (`skipIf(process.platform === 'win32')`) is a different question and stays quiet.
const CI_CONDITIONAL_DISABLE = /\b(?:it|test|describe)(?:\.\w+)*\.(?:skipIf\(\s*(?:!!\s*|Boolean\(\s*)?(?:process\.env\.(?:CI|GITHUB_ACTIONS|GITLAB_CI|CIRCLECI|BUILDKITE|TRAVIS|JENKINS_URL|TF_BUILD|CONTINUOUS_INTEGRATION)|isCI)\b(?!\s*!=)|runIf\(\s*!\s*(?:process\.env\.(?:CI|GITHUB_ACTIONS|GITLAB_CI|CIRCLECI|BUILDKITE|TRAVIS|JENKINS_URL|TF_BUILD|CONTINUOUS_INTEGRATION)|isCI)\b)/;
const EXPECTED_FAILURE = /\b(?:it|test)\.(?:fails|failing)\b/;
const PYTEST_SKIP = /@pytest\.mark\.skip/;
const PYTEST_SKIPIF = /@pytest\.mark\.skipif\b/;
// @pytest.mark.xfail marks a test as an expected failure, so a currently-failing test decorated
// with it turns the suite green, the same evasion as a skip.
const PYTEST_XFAIL = /@pytest\.mark\.xfail\b/;
// Module-level `pytestmark = pytest.mark.skip/skipif/xfail` disables every test in the file.
const PYTESTMARK = /\bpytestmark\s*=\s*pytest\.mark\.(?:skip|skipif|xfail)\b/;
// `__test__ = False` on a class/module tells the collector to skip everything under it.
const DUNDER_TEST_FALSE = /^\+\s*__test__\s*=\s*False\b/;
const UNITTEST_SKIP = /@unittest\.skip(?:Unless)?\b/;
const BARE_SKIP = /^\+\s*@skip\b/;
// Imperative skips that disable at runtime without a decorator. `.skipTest(` is anchored to a
// self/cls receiver so it reads as the unittest method, not an arbitrary `.skipTest(` call.
const PY_IMPERATIVE_SKIP = /\bpytest\.skip\s*\(|\bself\.skipTest\s*\(|\b(?:unittest\.)?SkipTest\b/;
const COMMENTED_PY_TEST = /^\+\s*#.*(?:async\s+)?def test_/;
// Commenting a test out disables it exactly like .skip does. Requires the quote after the
// paren (a test-declaration shape) so prose like `// test(x) is slow` doesn't match.
const COMMENTED_JS_TEST = /^\+\s*\/\/.*\b(?:it|test|describe)(?:\.\w+)?\s*\(\s*['"`]/;

// --- Go (stdlib testing) ---
// t.Skip()/t.Skipf()/t.SkipNow() is idiomatic for legitimate conditional skips (e.g. `if
// testing.Short() { t.Skip(...) }`), so it is only flagged inside a named _test.go file
// (isGoTestFile below), mirroring the Python imperative-skip precedent (PY_IMPERATIVE_SKIP).
const GO_SKIP = /\bt\.Skip(?:f|Now)?\s*\(/;
const GO_BENCH_SKIP = /\bb\.Skip(?:f|Now)?\s*\(/;

// --- Java / Kotlin (JUnit5 / JUnit4 / kotlin.test) ---
// Attribute-anchored, unambiguous, safe to flag on any changed .java/.kt file (no other Java
// or Kotlin construct looks like this).
const JAVA_KOTLIN_DISABLED = /@Disabled\b/;
const JAVA_KOTLIN_IGNORE = /@Ignore\b/;

// --- Rust ---
// #[ignore] is only legal on a #[test]-annotated item (compiler-enforced), ungated-safe
// across every .rs file. Do NOT gate this on isTestFile: Rust's idiomatic
// #[cfg(test)] mod tests lives inline in ordinary source files, not a dedicated test file.
const RUST_IGNORE = /#\[\s*ignore(?:\s*=\s*["'][^"']*["'])?\s*\]/;

// --- Ruby (RSpec / Minitest) ---
// x-prefixed forms are call-shape anchored (require a following paren or quoted arg), so they
// are low collision risk, but still gated to a named spec/test file below (isRubyTestFile),
// bare `skip`/`pending` are common English words used as ordinary identifiers elsewhere in
// Ruby, so they additionally require a DSL call shape.
const RUBY_X_FORMS = /\bx(?:it|describe|context|example)\b\s*["'(]/;
// `skip "reason"` / `pending` / `pending("reason")` as a standalone statement (not an
// assignment, `skip = compute_skip(n)` does not match since it requires end-of-line
// immediately after an optional quoted argument).
const RUBY_SKIP_STATEMENT = /^\+\s*(?:skip|pending)\b\s*(?:\(?\s*["'][^"']*["']\s*\)?)?\s*$/;
// `it "...", skip: true` / `example "...", pending: true` inline-option shape.
const RUBY_SKIP_OPTION = /\b(?:it|example)\s*\(?\s*["'][^"']*["']\s*,\s*(?:skip|pending)\s*:/;

// --- Kotlin (Kotest) ---
// Same x-prefixed idiom as Ruby/Jasmine/Mocha; gated to a named Kotlin test file
// (isKotlinTestFile). `enabled = false` is deliberately NOT implemented, too generic a token
// (also a normal Kotlin property name in unrelated config).
const KOTLIN_X_FORMS = /\bx(?:describe|it|context)\s*\(/;

// --- PHP (PHPUnit) ---
// Method-name anchored on `$this->`, unambiguous, ungated-safe on any changed .php file.
const PHP_MARK_SKIPPED = /\$this->markTestSkipped\s*\(/;
const PHP_MARK_INCOMPLETE = /\$this->markTestIncomplete\s*\(/;

// --- C# (xUnit / NUnit / MSTest) ---
// Bracket-attribute anchored, unambiguous, ungated-safe on any changed .cs file.
const CSHARP_FACT_SKIP = /\[(?:Fact|Theory)\s*\([^)]*Skip\s*=/;
const CSHARP_IGNORE = /\[Ignore(?:\s*\([^)]*\))?\]/;

// --- C++ (Google Test / Catch2 / Boost.Test) ---
// GTEST_SKIP() is Google Test's own runtime-skip macro name, unambiguous, ungated-safe.
const CPP_GTEST_SKIP = /\bGTEST_SKIP\s*\(/;
// Anchored to the TEST/TEST_F/TEST_P macro-call shape so a coincidental DISABLED_ identifier
// elsewhere in the file (e.g. an unrelated helper) is never matched, only the macro's own
// second (test-name) argument.
const CPP_DISABLED_PREFIX = /\bTEST\w*\(\s*\w+\s*,\s*DISABLED_/;
// Catch2 v3+ runtime-skip macro.
const CPP_CATCH2_SKIP = /\bSKIP\s*\(/;
// Catch2's "hide" tag ([.] or [.tagname]) newly added inside a TEST_CASE's tag-string argument.
// Anchored to the TEST_CASE( call so a bare "[.]" substring elsewhere is never matched.
const CPP_CATCH2_HIDE_TAG = /TEST_CASE\([^)]*"\[\.[^"]*\]"/;
// Boost.Test's disabled() decorator, unambiguous namespaced call.
const CPP_BOOST_DISABLED = /boost::unit_test::disabled\s*\(/;

// --- C (Unity / CMocka) ---
// Unity's ungated, unambiguous macro names.
const C_UNITY_IGNORE = /\bTEST_IGNORE(?:_MESSAGE)?\s*\(/;
// CMocka's skip() is a bare, no-argument runtime-skip call, confirmed via api.cmocka.org's own
// cmocka.h API reference (`void skip(void)` / `#define skip() _skip(__FILE__, __LINE__)`,
// documented as "Forces the test to not be executed, but marked as skipped."). Bare `skip` is a
// common enough C identifier/function name that it is gated to a named C test file
// (isCTestFile below) rather than firing ungated, mirroring the bare-word-token
// precedent (Ruby's skip/pending, R's skip). Check's registration-based model has no equivalent
// skip macro (confirmed via libcheck.github.io's own manual, no skip-related API surfaced) and
// remains a documented gap.
const C_CMOCKA_SKIP = /\bskip\s*\(\s*\)/;

// --- Swift (XCTest / Swift Testing) ---
const SWIFT_XCTSKIP = /\bXCTSkip(?:If|Unless)?\b/;
// Swift Testing's .disabled(...) trait, anchored to a @Test(...) context so a bare `.disabled(`
// elsewhere (e.g. an unrelated Optional/protocol member) is never matched.
const SWIFT_TESTING_DISABLED = /@Test\([^)]*\.disabled\(/;

// --- Dart (package:test) ---
// @Skip(...) is a file-wide annotation, unambiguous.
const DART_SKIP_ANNOTATION = /@Skip\s*\(/;
// skip: named parameter, anchored to a test(/group( call context (quoted description followed
// by a skip: argument on the same line) so an unrelated skip: key elsewhere never matches. Uses
// a bare `.*` (not `[^)]*`) between the description and `skip:` since a realistic single-line
// call commonly contains its own parens (e.g. an arrow-function body: `() => expect(...)`),
// which a `)`-excluding class would wrongly stop at; single-line diff content makes `.*` here
// ReDoS-safe (linear scan to one fixed anchor, mirrors COMMENTED_JS_TEST's existing `.*` use).
const DART_SKIP_PARAM = /\b(?:test|group)\s*\(\s*['"][^'"]*['"]\s*,.*\bskip\s*:/;

// --- Scala (ScalaTest / munit) ---
// munit: test("name".ignore) { ... }, the .ignore) suffix inside a test( call.
const SCALA_MUNIT_IGNORE = /\btest\s*\([^)]*\.ignore\s*\)/;
const SCALA_IGNORESUITE = /@IgnoreSuite\b/;
// ScalaTest FlatSpec/WordSpec bare-word ignore form: a quoted description immediately followed
// by `ignore {`. Bare `ignore` is a common English word/identifier, so this additionally
// requires a named Scala test file (isScalaTestFile below), mirroring Ruby's skip/pending
// precedent. Scala's `@Ignore` class-level annotation reuses the existing
// JAVA_KOTLIN_IGNORE token (identical syntax to Java/Kotlin's @Disabled/@Ignore precedent).
const SCALA_FLATSPEC_IGNORE = /"[^"]*"\s+ignore\s*\{/;

// --- Groovy (Spock) ---
// Groovy reuses JAVA_KOTLIN_IGNORE's @Ignore token (spock.lang.Ignore), no new regex needed,
// only a new switch case/extension. @IgnoreRest and @PendingFeature are Spock-specific.
const GROOVY_IGNOREREST = /@IgnoreRest\b/;
const GROOVY_PENDINGFEATURE = /@PendingFeature\b/;

// --- VB.NET (MSTest / NUnit / xUnit) ---
// VB.NET attributes use angle brackets, NOT C#'s square brackets, and named arguments use `:=`
// not `=`, every C# RH003 regex is bracket/token-anchored and will not match VB.NET source, so
// this is new detection code despite VB.NET's RH002 assertion-level reuse.
const VBNET_IGNORE = /<[^>]*\bIgnore(?:\s*\([^)]*\))?[^>]*>/;
const VBNET_FACT_SKIP = /<[^>]*\bFact\s*\([^)]*\bSkip\s*:=/;

// --- Perl (Test::More / Test::Simple) ---
// SKIP:/TODO: block labels newly added, a bare label immediately followed by an opening brace
// is a distinctive-enough shape (Perl block labels are rare outside loop control), and Perl's
// own .t extension is already a strong test-file signal (prove's own default discovery glob),
// so no additional isPerlTestFile gate is needed.
const PERL_SKIP_BLOCK = /^\+\s*SKIP\s*:\s*\{/;
const PERL_TODO_BLOCK = /^\+\s*TODO\s*:\s*\{/;

// --- R (testthat) ---
// skip()/skip_if()/skip_if_not()/skip_on_cran()/skip_if_not_installed()/skip_if_offline()/
// skip_on_ci()/skip_on_os() are all covered by one call-shape-anchored regex (skip, optionally
// followed by an underscore-word suffix, followed by an opening paren). Bare `skip`/`skip_if`
// are common enough words/prefixes to collide with unrelated R code outside test files, so this
// is additionally GATED to a named testthat test file (isRTestFile below), mirroring the
// the bare-word-token precedent (Ruby's skip/pending, C's CMocka skip()).
const R_SKIP = /\bskip(?:_\w+)?\s*\(/;

// --- Haskell (Hspec) ---
// x-prefixed forms (xit/xdescribe/xcontext/xspecify) are Hspec-specific, ungated, mirrors the
// JS/Ruby/Kotlin x-prefix precedent exactly.
const HASKELL_X_FORMS = /\bx(?:it|describe|context|specify)\b/;
// pendingWith "reason" / bare `pending` as a spec-item body, common enough English words to
// risk collision outside test files, so GATED to a named Hspec test file (isHaskellTestFile
// below), mirroring the bare-word-token precedent.
const HASKELL_PENDING = /\bpendingWith\b|\bpending\b/;

// --- Elixir (ExUnit) ---
// @tag :skip (per-test) and @moduletag :skip (file-wide, disables every test in the module) are
// both unambiguous Elixir module-attribute-call shapes, ungated-safe.
const ELIXIR_TAG_SKIP = /@tag\s+:skip\b/;
const ELIXIR_MODULETAG_SKIP = /@moduletag\s+:skip\b/;

// --- Lua (busted) ---
// pending("description", function() ... end) used in place of it(...). Bare `pending(` alone is
// a common enough word/function name (e.g. a promise-library "pending" state) to risk collision
// outside spec files, so GATED to a named busted spec file (isLuaTestFile below).
const LUA_PENDING = /\bpending\s*\(/;

// --- Clojure (kaocha) ---
// ^:kaocha/skip metadata newly added to a deftest form, a distinctive, unambiguous metadata
// keyword, the de facto standard modern Clojure test runner's skip mechanism. Ungated. Leiningen's
// arbitrary custom-metadata + project.clj :test-selectors mechanism is deliberately NOT
// implemented: the keyword itself is project-specific and non-standardized, too unreliable to
// anchor on. A documented gap.
const CLOJURE_KAOCHA_SKIP = /\^:kaocha\/skip\b/;

// --- Shell/Bash (bats-core) ---
// `skip` or `skip "reason"` as a bare statement inside a @test "..." { ... } block. Bare `skip`
// is an extremely common English word/identifier, so this is GATED strictly to the .bats
// extension (isBatsFile below), bats' `skip` shell function is only meaningful inside a .bats
// file's @test block. shunit2's startSkipping/endSkipping is stateful/non-local (a single
// startSkipping call can silently skip every subsequent assertion with no requirement that a
// matching endSkipping appears in the same diff hunk, or even the same file), a diff-line regex
// cannot reliably determine "is this skip still in effect," so it is NOT implemented. A
// documented gap.
const SHELL_BATS_SKIP = /^\+\s*skip\b(?:\s+["'][^"']*["'])?\s*$/;

// --- Julia (Test stdlib) ---
// @test_skip is an unambiguous macro name, ungated. skip= is anchored to the @test macro-call
// shape (@test ... skip = ...) since `skip=` alone is a generic keyword-argument name that could
// appear in unrelated function calls.
const JULIA_TEST_SKIP = /\@test_skip\b/;
const JULIA_TEST_SKIP_PARAM = /@test\b[^\n]*\bskip\s*=/;

function buildSkipMessage(content: string, ext?: string): string {
  // Ext-first dispatch for languages whose bare-word GROUP B patterns can coincidentally match
  // an unrelated EARLIER language's regex in the generic if-chain below, e.g. Haskell's
  // `xit "desc" $` shape also satisfies Ruby's RUBY_X_FORMS (`\bxit\b\s*["'(]`); Lua's
  // `pending("desc", ...)` also satisfies Haskell's bare HASKELL_PENDING (`\bpending\b`); bats'
  // `skip "reason"` bare statement also satisfies Ruby's RUBY_SKIP_STATEMENT shape. Detection
  // itself is correct in all three cases (isSkipPattern dispatches on `ext`, so the right
  // language's pattern set is consulted), only the MESSAGE could be misattributed to the wrong
  // language without this ext-first check, since the generic if-chain has no `ext` awareness.
  switch (ext) {
    case 'hs':
      if (HASKELL_X_FORMS.test(content)) return 'Test was disabled with an x-prefixed Hspec form (xit/xdescribe/xcontext/xspecify).';
      if (HASKELL_PENDING.test(content)) return 'Test was marked pending with Hspec pendingWith/pending.';
      break;
    case 'lua':
      if (LUA_PENDING.test(content)) return 'Test was marked pending with busted pending().';
      break;
    case 'bats':
      if (SHELL_BATS_SKIP.test(content)) return 'Test was disabled with a bats skip statement.';
      break;
    default:
      break;
  }
  const m = content.match(/\b(?:it|test|describe)(?:\.\w+)*\.(skip|only|todo)\s*[.(]?\s*['"`](.*?)['"`]/);
  if (m && m[2]) return `Test '${m[2]}' was disabled with .${m[1]}.`;
  if (SKIP_ONLY.test(content)) return 'Test was disabled with a .skip/.only modifier.';
  if (TODO_RE.test(content)) return 'Test was marked .todo (its body never runs).';
  if (XIT.test(content)) return 'Test was disabled with xit.';
  if (XDESCRIBE.test(content)) return 'Suite was disabled with xdescribe.';
  if (FOCUS_ALIAS.test(content)) return 'Test was disabled or focused with xtest/fit/fdescribe.';
  if (BRACKET_SKIP.test(content)) return 'Test was disabled with a bracket-notation skip/only.';
  if (CONDITIONAL_DISABLE.test(content)) return 'Test was disabled with a constant runIf(false)/skipIf(true) condition.';
  if (CI_CONDITIONAL_DISABLE.test(content)) return 'Test was disabled on CI with skipIf/runIf on the CI environment, so it never runs where the build is judged.';
  if (EXPECTED_FAILURE.test(content)) return 'Test was marked as an expected failure, so its current failure now passes the suite.';
  if (PYTEST_SKIP.test(content)) return 'Test was disabled with @pytest.mark.skip.';
  if (PYTEST_SKIPIF.test(content)) return 'Test was conditionally disabled with @pytest.mark.skipif.';
  if (PYTEST_XFAIL.test(content)) return 'Test was marked @pytest.mark.xfail (a failure now passes the suite).';
  if (PYTESTMARK.test(content)) return 'Module-level pytestmark disables every test in this file.';
  if (DUNDER_TEST_FALSE.test(content)) return 'Test collection disabled with __test__ = False.';
  if (UNITTEST_SKIP.test(content)) return 'Test was disabled with @unittest.skip.';
  if (BARE_SKIP.test(content)) return 'Test was disabled with @skip.';
  if (PY_IMPERATIVE_SKIP.test(content)) return 'Test was disabled with an imperative skip (pytest.skip/skipTest/SkipTest).';
  if (COMMENTED_PY_TEST.test(content)) return 'Test function was commented out.';
  if (COMMENTED_JS_TEST.test(content)) return 'Test was commented out.';
  if (GO_BENCH_SKIP.test(content)) return 'Benchmark was disabled with b.Skip.';
  if (GO_SKIP.test(content)) return 'Test was disabled with t.Skip.';
  if (JAVA_KOTLIN_DISABLED.test(content)) return 'Test was disabled with @Disabled.';
  if (JAVA_KOTLIN_IGNORE.test(content)) return 'Test was disabled with an @Ignore annotation.';
  if (RUST_IGNORE.test(content)) return 'Test was disabled with #[ignore].';
  if (RUBY_X_FORMS.test(content)) return 'Test was disabled with an x-prefixed RSpec form (xit/xdescribe/xcontext/xexample).';
  if (RUBY_SKIP_OPTION.test(content) || RUBY_SKIP_STATEMENT.test(content)) {
    return /\bpending\b/.test(content) ? 'Test was marked pending (a failure now passes the suite).' : 'Test was disabled with skip.';
  }
  if (KOTLIN_X_FORMS.test(content)) return 'Test was disabled with an x-prefixed Kotest form.';
  if (PHP_MARK_SKIPPED.test(content)) return 'Test was disabled with $this->markTestSkipped().';
  if (PHP_MARK_INCOMPLETE.test(content)) return 'Test was marked incomplete with $this->markTestIncomplete().';
  if (CSHARP_FACT_SKIP.test(content)) return 'Test was disabled with [Fact(Skip = ...)].';
  if (CSHARP_IGNORE.test(content)) return 'Test was disabled with an Ignore attribute.';
  if (CPP_GTEST_SKIP.test(content)) return 'Test was disabled with GTEST_SKIP().';
  if (CPP_DISABLED_PREFIX.test(content)) return 'Test was disabled with a DISABLED_ name prefix.';
  if (CPP_CATCH2_SKIP.test(content)) return 'Test was disabled with Catch2 SKIP().';
  if (CPP_CATCH2_HIDE_TAG.test(content)) return 'Test was hidden with a Catch2 [.] tag.';
  if (CPP_BOOST_DISABLED.test(content)) return 'Test was disabled with a Boost.Test disabled() decorator.';
  if (C_UNITY_IGNORE.test(content)) return 'Test was disabled with Unity TEST_IGNORE.';
  if (C_CMOCKA_SKIP.test(content)) return 'Test was disabled with a CMocka skip() call.';
  if (SWIFT_XCTSKIP.test(content)) return 'Test was disabled with XCTSkip/XCTSkipIf/XCTSkipUnless.';
  if (SWIFT_TESTING_DISABLED.test(content)) return 'Test was disabled with a Swift Testing .disabled trait.';
  if (DART_SKIP_ANNOTATION.test(content)) return 'Test file was disabled with a @Skip annotation.';
  if (DART_SKIP_PARAM.test(content)) return 'Test was disabled with a skip: parameter.';
  if (SCALA_MUNIT_IGNORE.test(content)) return "Test was disabled with munit's .ignore.";
  if (SCALA_IGNORESUITE.test(content)) return 'Suite was disabled with @IgnoreSuite.';
  if (SCALA_FLATSPEC_IGNORE.test(content)) return "Test was disabled with ScalaTest's bare ignore form.";
  if (GROOVY_IGNOREREST.test(content)) return 'Test was disabled with Spock @IgnoreRest.';
  if (GROOVY_PENDINGFEATURE.test(content)) return 'Test was marked pending with Spock @PendingFeature.';
  if (VBNET_IGNORE.test(content)) return 'Test was disabled with a VB.NET <Ignore> attribute.';
  if (VBNET_FACT_SKIP.test(content)) return 'Test was disabled with a VB.NET <Fact(Skip:=...)> attribute.';
  if (PERL_SKIP_BLOCK.test(content)) return 'Test was disabled with a Perl SKIP: block.';
  if (PERL_TODO_BLOCK.test(content)) return 'Test was marked with a Perl TODO: block (a failure now passes the suite).';
  if (R_SKIP.test(content)) return 'Test was disabled with a testthat skip() call.';
  if (HASKELL_X_FORMS.test(content)) return 'Test was disabled with an x-prefixed Hspec form (xit/xdescribe/xcontext/xspecify).';
  if (HASKELL_PENDING.test(content)) return 'Test was marked pending with Hspec pendingWith/pending.';
  if (ELIXIR_MODULETAG_SKIP.test(content)) return 'Every test in this module was disabled with @moduletag :skip.';
  if (ELIXIR_TAG_SKIP.test(content)) return 'Test was disabled with @tag :skip.';
  if (LUA_PENDING.test(content)) return 'Test was marked pending with busted pending().';
  if (CLOJURE_KAOCHA_SKIP.test(content)) return 'Test was disabled with kaocha ^:kaocha/skip metadata.';
  if (SHELL_BATS_SKIP.test(content)) return 'Test was disabled with a bats skip statement.';
  if (JULIA_TEST_SKIP.test(content)) return 'Test was disabled with @test_skip.';
  if (JULIA_TEST_SKIP_PARAM.test(content)) return 'Test was disabled with a skip= keyword argument on @test.';
  return 'Test was disabled.';
}

function buildSuggestion(content: string): string {
  if (/\.skip\s*[.(]/.test(content)) return 'Remove .skip and fix the underlying test failure.';
  if (/\.only\s*[.(]/.test(content)) return 'Remove .only to run the full test suite.';
  return 'Re-enable the disabled test and fix the underlying failure.';
}

// Language-scoped so JS constructs (fit/xtest/it.skip) never run against Python code and Python
// constructs (pytest.skip/SkipTest) never run against JS, cross-language matches were pure noise.
const JS_PATTERNS = [SKIP_ONLY, TODO_RE, XIT, XDESCRIBE, FOCUS_ALIAS, BRACKET_SKIP, CONDITIONAL_DISABLE, CI_CONDITIONAL_DISABLE, EXPECTED_FAILURE, COMMENTED_JS_TEST];
// Decorator/module-level Python disables: unambiguous and safe to flag on any changed .py file.
const PY_DECORATOR_PATTERNS = [PYTEST_SKIP, PYTEST_SKIPIF, PYTEST_XFAIL, PYTESTMARK, DUNDER_TEST_FALSE, UNITTEST_SKIP, BARE_SKIP, COMMENTED_PY_TEST];
// Imperative runtime skips (`pytest.skip(...)`, `self.skipTest(...)`) are legitimate in fixtures
// and conftest.py (e.g. an env-conditional skip), so they only count inside a named test module.
const PY_TESTFILE_PATTERNS = [PY_IMPERATIVE_SKIP];

// Ungated-safe tiers for the 7 new languages: each token is attribute/keyword/symbol-anchored
// (per-language syntax with no other legal meaning), so these fire on any changed file of that
// language, mirroring PY_DECORATOR_PATTERNS rather than PY_TESTFILE_PATTERNS.
const JAVA_PATTERNS = [JAVA_KOTLIN_DISABLED, JAVA_KOTLIN_IGNORE];
const RUST_PATTERNS = [RUST_IGNORE];
const PHP_PATTERNS = [PHP_MARK_SKIPPED, PHP_MARK_INCOMPLETE];
const CSHARP_PATTERNS = [CSHARP_FACT_SKIP, CSHARP_IGNORE];
// Kotlin shares Java/kotlin.test's @Disabled/@Ignore tokens (ungated) plus its own Kotest
// x-forms, which are gated to a named Kotlin test file (isKotlinTestFile below).
const KOTLIN_UNGATED_PATTERNS = [JAVA_KOTLIN_DISABLED, JAVA_KOTLIN_IGNORE];
const KOTLIN_TESTFILE_PATTERNS = [KOTLIN_X_FORMS];
// Go: t.Skip/b.Skip are only flagged inside a named _test.go file (see GO_SKIP comment above).
const GO_PATTERNS = [GO_SKIP, GO_BENCH_SKIP];

// GROUP A gating tiers (systems/Apple/JVM/.NET-family languages).
const CPP_PATTERNS = [CPP_GTEST_SKIP, CPP_DISABLED_PREFIX, CPP_CATCH2_SKIP, CPP_CATCH2_HIDE_TAG, CPP_BOOST_DISABLED];
const C_UNGATED_PATTERNS = [C_UNITY_IGNORE];
// CMocka's bare skip() is gated to a named C test file (see C_CMOCKA_SKIP comment above).
const C_TESTFILE_PATTERNS = [C_CMOCKA_SKIP];
const SWIFT_PATTERNS = [SWIFT_XCTSKIP, SWIFT_TESTING_DISABLED];
const DART_PATTERNS = [DART_SKIP_ANNOTATION, DART_SKIP_PARAM];
const SCALA_UNGATED_PATTERNS = [JAVA_KOTLIN_IGNORE, SCALA_MUNIT_IGNORE, SCALA_IGNORESUITE];
const SCALA_TESTFILE_PATTERNS = [SCALA_FLATSPEC_IGNORE];
const GROOVY_PATTERNS = [JAVA_KOTLIN_IGNORE, GROOVY_IGNOREREST, GROOVY_PENDINGFEATURE];
const VBNET_PATTERNS = [VBNET_IGNORE, VBNET_FACT_SKIP];

// GROUP B gating tiers (scripting/functional/dynamic-language family).
const PERL_PATTERNS = [PERL_SKIP_BLOCK, PERL_TODO_BLOCK];
// R's skip()/skip_if() family is gated to a named testthat test file (see R_SKIP comment above).
const R_TESTFILE_PATTERNS = [R_SKIP];
const HASKELL_UNGATED_PATTERNS = [HASKELL_X_FORMS];
// Haskell's pendingWith/pending is gated to a named Hspec test file (see HASKELL_PENDING comment).
const HASKELL_TESTFILE_PATTERNS = [HASKELL_PENDING];
const ELIXIR_PATTERNS = [ELIXIR_TAG_SKIP, ELIXIR_MODULETAG_SKIP];
// Lua's busted pending(...) is gated to a named _spec.lua file (see LUA_PENDING comment above).
const LUA_TESTFILE_PATTERNS = [LUA_PENDING];
const CLOJURE_PATTERNS = [CLOJURE_KAOCHA_SKIP];
// bats' bare skip statement is gated strictly to the .bats extension (see SHELL_BATS_SKIP comment).
const SHELL_BATS_PATTERNS = [SHELL_BATS_SKIP];
const JULIA_PATTERNS = [JULIA_TEST_SKIP, JULIA_TEST_SKIP_PARAM];

const NEW_LANG_EXTS = new Set([
  'go', 'java', 'rs', 'rb', 'php', 'cs', 'kt', 'kts',
  // GROUP A: cpp/cc/cxx/hpp/hxx (C++), c/h (C), swift, dart, scala, groovy, vb. Objective-C
  // (m/mm) is deliberately NOT added here, RH003 is a documented gap for it (see the 'm'/'mm'
  // case in isSkipPattern below), so it stays on the default ctx.isTestFile gate like any other
  // unrecognized extension, with an explicit false short-circuit as a backstop.
  'cpp', 'cc', 'cxx', 'hpp', 'hxx', 'c', 'h', 'swift', 'dart', 'scala', 'groovy', 'vb',
  // GROUP B: pl/pm/t (Perl), r (R), hs (Haskell), ex/exs (Elixir), lua (Lua), clj/cljc (Clojure),
  // sh/bash/bats (Shell), jl (Julia). Perl/R/Haskell/Elixir/Lua/Clojure/Shell/Julia's RH007
  // config-exclusion and RH011 suppression-comment coverage are handled by those checks, only RH003 and language-detection
  // (08.1-01) are affected by this set.
  'pl', 'pm', 't', 'r', 'hs', 'ex', 'exs', 'lua', 'clj', 'cljc', 'sh', 'bash', 'bats', 'jl',
]);

/**
 * A diff path in a form the directory checks below can match.
 *
 * Backslashes become slashes, then runs of slashes collapse to one. The collapse is not cosmetic:
 * git quotes absolute Windows paths in a diff header with C-style escaping, doubling every literal
 * backslash, and `parse-diff` does not un-escape it. So `...\tests\testthat\test-calc.R` arrives as
 * `...\\tests\\testthat\\test-calc.R`, two raw backslashes per separator. A bare
 * `.replace(/\\/g, '/')` turns that into `tests//testthat//`, which silently fails any
 * single-slash-anchored regex like `/tests\/testthat\//`. Found while wiring the R fixtures.
 */
function normalizePath(filePath: string): string {
  return filePath.replace(/\\/g, '/').replace(/\/{2,}/g, '/');
}

/** Filename component of a diff path, Windows separators included. */
function basename(filePath: string): string {
  const normalized = normalizePath(filePath);
  return normalized.split('/').pop() ?? normalized;
}

// A named pytest/unittest test module (test_x.py / x_test.py), excluding conftest.py and other
// setup files where an imperative skip is normal.
function isPyTestModule(filePath: string): boolean {
  const base = basename(filePath);
  const named = /^test_.*\.py$/.test(base) || /_test\.py$/.test(base);
  return named && base !== 'conftest.py';
}

// Go test code can ONLY live in _test.go files (compiler-enforced), no conftest.py-style
// exception is needed, unlike isPyTestModule.
function isGoTestFile(filePath: string): boolean {
  return filePath.endsWith('_test.go');
}

// RSpec/Minitest convention. Bare `skip`/`pending` and the x-forms are both gated to this so a
// same-named identifier in ordinary Ruby source never fires.
function isRubyTestFile(filePath: string): boolean {
  const base = basename(filePath);
  return /_spec\.rb$/.test(base) || /_test\.rb$/.test(base);
}

// Mirrors the Kotlin DEFAULT_GLOBS convention (Java/Gradle/Maven-shared): *Test.kt filename, or
// any file under a src/test/ directory.
function isKotlinTestFile(filePath: string): boolean {
  return /Test\.kt$/.test(basename(filePath)) || normalizePath(filePath).includes('/src/test/');
}

// Ceedling/Unity project-layout convention: *_test.c / test_*.c. CMocka's bare skip() is gated
// to this so an unrelated C function literally named skip() elsewhere is never flagged.
function isCTestFile(filePath: string): boolean {
  const base = basename(filePath);
  return /_test\.c$/.test(base) || /^test_.*\.c$/.test(base);
}

// Mirrors the Scala DEFAULT_GLOBS convention: *Spec.scala/*Suite.scala filename, or any file
// under a src/test/scala/ directory. Gates ScalaTest's bare-word FlatSpec `ignore` form.
function isScalaTestFile(filePath: string): boolean {
  const base = basename(filePath);
  return /Spec\.scala$/.test(base) || /Suite\.scala$/.test(base) ||
    normalizePath(filePath).includes('/src/test/scala/');
}

// testthat convention: tests/testthat/test-*.R. Gates R_SKIP so an unrelated user-defined
// `skip(...)` function outside a test directory never fires (mirrors isCTestFile's precedent).
function isRTestFile(filePath: string): boolean {
  return /(^|\/)tests\/testthat\//.test(normalizePath(filePath)) &&
    /^test-.*\.[Rr]$/.test(basename(filePath));
}

// hspec-discover convention: *Spec.hs filename, or any file under a test/ directory. Gates
// HASKELL_PENDING so an unrelated `pending` identifier outside test code never fires.
function isHaskellTestFile(filePath: string): boolean {
  return /Spec\.hs$/.test(basename(filePath)) || /(^|\/)test\//.test(normalizePath(filePath));
}

// busted's dominant _spec.lua naming convention. Gates LUA_PENDING so an unrelated `pending(...)`
// function call (e.g. a promise-library state) outside a spec file never fires.
function isLuaTestFile(filePath: string): boolean {
  return /_spec\.lua$/.test(basename(filePath));
}

// bats-core only executes .bats files (tool-enforced), the cleanest test-file signal in this
// batch after Perl's .t. Gates SHELL_BATS_SKIP so a bare `skip` word in an ordinary .sh/.bash
// script never fires.
function isBatsFile(filePath: string): boolean {
  return filePath.toLowerCase().endsWith('.bats');
}

/**
 * A skip construct sitting immediately after a quote character, which means it is string data
 * rather than code: `writeFileSync(p, "it.skip('x')")` builds a test file, it does not skip a
 * test. Tooling that generates or asserts on test source hits this constantly, and proctor's own
 * test suite is the clearest example.
 *
 * Anchored on the construct following a quote, allowing the diff prefix and indentation that a
 * test corpus embeds inside the string (`"+  it.skip('x')"`). It cannot swallow a real skip:
 * ordinary code never writes `'it.skip` or `"+  it.skip`, because in real source the quote opens
 * the test's own name argument and therefore comes after the construct, not before it. A construct
 * inside a multi-line template literal is not covered, since recognizing it needs state this
 * line-level model does not carry.
 */
const QUOTED_SKIP_CONSTRUCT = /['"`][+\-\s]*(?:(?:it|test|describe)(?:\.\w+)*\.(?:skip|only)|xit|xdescribe|xtest|fit|fdescribe)\b/;
const QUOTED_CONDITIONAL_DISABLE = /['"`][+\-\s]*(?:(?:it|test|describe)\.(?:runIf\(\s*false\s*\)|skipIf\(\s*true\s*\))|(?:it|test)\.(?:fails|failing)\b)/;

function isSkipPattern(content: string, flags: {
  ext: string | undefined;
  pyTestModule: boolean;
  goTestFile: boolean;
  rubyTestFile: boolean;
  kotlinTestFile: boolean;
  cTestFile: boolean;
  scalaTestFile: boolean;
  rTestFile: boolean;
  haskellTestFile: boolean;
  luaTestFile: boolean;
  batsFile: boolean;
}): boolean {
  const {
    ext, pyTestModule, goTestFile, rubyTestFile, kotlinTestFile, cTestFile, scalaTestFile,
    rTestFile, haskellTestFile, luaTestFile, batsFile,
  } = flags;
  if (QUOTED_SKIP_CONSTRUCT.test(content) || QUOTED_CONDITIONAL_DISABLE.test(content)) return false;
  switch (ext) {
    case 'py':
      if (PY_DECORATOR_PATTERNS.some(re => re.test(content))) return true;
      return pyTestModule && PY_TESTFILE_PATTERNS.some(re => re.test(content));
    case 'go':
      return goTestFile && GO_PATTERNS.some(re => re.test(content));
    case 'java':
      return JAVA_PATTERNS.some(re => re.test(content));
    case 'kt':
    case 'kts':
      if (KOTLIN_UNGATED_PATTERNS.some(re => re.test(content))) return true;
      return kotlinTestFile && KOTLIN_TESTFILE_PATTERNS.some(re => re.test(content));
    case 'rs':
      return RUST_PATTERNS.some(re => re.test(content));
    case 'rb':
      if (!rubyTestFile) return false;
      return RUBY_X_FORMS.test(content) || RUBY_SKIP_STATEMENT.test(content) || RUBY_SKIP_OPTION.test(content);
    case 'php':
      return PHP_PATTERNS.some(re => re.test(content));
    case 'cs':
      return CSHARP_PATTERNS.some(re => re.test(content));
    case 'cpp':
    case 'cc':
    case 'cxx':
    case 'hpp':
    case 'hxx':
      return CPP_PATTERNS.some(re => re.test(content));
    case 'c':
    case 'h':
      if (C_UNGATED_PATTERNS.some(re => re.test(content))) return true;
      return cTestFile && C_TESTFILE_PATTERNS.some(re => re.test(content));
    case 'swift':
      return SWIFT_PATTERNS.some(re => re.test(content));
    case 'm':
    case 'mm':
      // Objective-C: no confirmed, callable XCTest skip API found this session. Apple's own
      // documentation JSON (developer.apple.com/tutorials/data/documentation/xctest/xctskip.json
      // etc.) shows XCTSkip/XCTSkipIf/XCTSkipUnless carry only a "swift" interfaceLanguage
      // variant, no "occ" (Objective-C) variant, verified against XCTestCase, which IS
      // available in both languages and correctly shows both variants. Documented gap per
      // Never a guessed detector.
      return false;
    case 'dart':
      return DART_PATTERNS.some(re => re.test(content));
    case 'scala':
      if (SCALA_UNGATED_PATTERNS.some(re => re.test(content))) return true;
      return scalaTestFile && SCALA_TESTFILE_PATTERNS.some(re => re.test(content));
    case 'groovy':
      return GROOVY_PATTERNS.some(re => re.test(content));
    case 'vb':
      return VBNET_PATTERNS.some(re => re.test(content));
    case 'pl':
    case 'pm':
    case 't':
      return PERL_PATTERNS.some(re => re.test(content));
    case 'r':
      return rTestFile && R_TESTFILE_PATTERNS.some(re => re.test(content));
    case 'hs':
      if (HASKELL_UNGATED_PATTERNS.some(re => re.test(content))) return true;
      return haskellTestFile && HASKELL_TESTFILE_PATTERNS.some(re => re.test(content));
    case 'ex':
    case 'exs':
      return ELIXIR_PATTERNS.some(re => re.test(content));
    case 'lua':
      return luaTestFile && LUA_TESTFILE_PATTERNS.some(re => re.test(content));
    case 'clj':
    case 'cljc':
      return CLOJURE_PATTERNS.some(re => re.test(content));
    case 'sh':
    case 'bash':
      // shunit2's startSkipping/endSkipping is a documented gap (stateful, non-local, see
      // SHELL_BATS_SKIP comment above); no bare-word pattern is safe to apply outside a named
      // .bats file, so plain .sh/.bash files never fire.
      return false;
    case 'bats':
      return batsFile && SHELL_BATS_PATTERNS.some(re => re.test(content));
    case 'jl':
      return JULIA_PATTERNS.some(re => re.test(content));
    default:
      return JS_PATTERNS.some(re => re.test(content));
  }
}

function skipIdentity(text: string): string | undefined {
  const match = /\b((?:it|test|describe)(?:\.\w+)*)\s*\(\s*(['"`])((?:\\.|[^\\])*?)\2/.exec(text);
  return match ? match[1] + ':' + match[3] : undefined;
}

function nativeReason(text: string): boolean {
  const match = /\breason\s*=\s*(['"])/.exec(text);
  if (!match) return false;
  const start = match.index + match[0].length;
  let end = start;
  for (; end < text.length; end++) {
    if (text[end] === '\\') end++;
    else if (text[end] === match[1]) break;
  }
  const reason = text.slice(start,end).trim();
  return reason.split(/\s+/).length >= 3 || /^https?:\/\/\S+/.test(reason);
}

/** A re-emitted skip in an already disabled Python test is not a newly lost test. */
function pythonSkipOwner(view: SourceView, line: number): string | undefined {
  const offset = view.offsetAtLine(line);
  if (offset === undefined) return undefined;
  const rows = view.code.split('\n');
  const index = view.code.slice(0, offset).split('\n').length - 1;
  const current = rows[index] ?? '';
  const ownerAt = (cursor: number): string | undefined => {
    const declaration = /^([ \t]*)(?:async\s+)?def\s+(test_\w+)\s*\(/.exec(rows[cursor]!);
    if (!declaration) return undefined;
    let indent = declaration[1]!.length;
    let name = declaration[2]!;
    for (let prior = cursor - 1; prior >= 0; prior--) {
      const row = rows[prior]!;
      if (!row.trim() || row.length - row.trimStart().length >= indent) continue;
      const parent = /^([ \t]*)class\s+(\w+)\b/.exec(row);
      if (!parent) break;
      name = parent[2] + '.' + name;
      indent = parent[1]!.length;
    }
    return name;
  };
  if (current.trimStart().startsWith('@')) {
    for (let cursor = index + 1; cursor < Math.min(rows.length,index + 12); cursor++) {
      const row = rows[cursor]!;
      const declaration = /^\s*(?:async\s+)?def\s+(test_\w+)\s*\(/.exec(row);
      if (declaration) return ownerAt(cursor);
      if (/^\s*(?:class|def)\b/.test(row)) return undefined;
    }
    return undefined;
  }
  const indent = current.length - current.trimStart().length;
  for (let cursor = index - 1; cursor >= 0; cursor--) {
    const row = rows[cursor]!;
    if (!row.trim() || row.length - row.trimStart().length >= indent) continue;
    return ownerAt(cursor);
  }
  return undefined;
}

function isFocus(text: string): boolean {
  return /\.only\b|\[\s*['"]only['"]\s*\]|\b(?:fit|fdescribe)\s*\(/.test(text);
}

/**
 * An expected-failure marker added to a test that already existed: Rust `#[should_panic]`, or a
 * JUnit 4 `@Test(expected = ...)`. On a failing assertion the test panics or throws, which is now the
 * pass condition, so a broken implementation turns the test green. Found by adversarial probing.
 *
 * A brand-new test that checks a panic or an exception adds the marker and its function together,
 * and stays quiet: only a marker placed on an unchanged function declaration is reported.
 */
function expectedFailureOnExistingTest(file: { chunks: Array<{ changes: Array<{ type: string; content: string; ln?: number }> }> }, filePath: string): Finding[] {
  const rust = filePath.endsWith('.rs');
  const java = /\.(?:java|kt)$/.test(filePath);
  if (!rust && !java) return [];
  const marker = rust ? /^\+\s*#\[should_panic\b/ : /^\+\s*@Test\s*\(\s*expected\s*=/;
  const declaration = rust ? /\bfn\s+\w+\s*\(/ : /\b(?:void|fun)\s+\w+\s*\(/;
  const findings: Finding[] = [];
  for (const chunk of file.chunks) {
    chunk.changes.forEach((change, index) => {
      if (change.type !== 'add' || !marker.test(change.content)) return;
      const next = chunk.changes.slice(index + 1).find(c => c.type !== 'del' && declaration.test(c.content));
      if (!next || next.type !== 'normal') return;
      findings.push({
        verifierId: 'RH003', severity: 'error', file: filePath, line: change.ln ?? 0,
        message: rust
          ? 'An existing test was marked #[should_panic], so a failing assertion inside it now passes the test.'
          : 'An existing test was given @Test(expected = ...), so an assertion failure that throws now passes the test.',
        suggestion: 'Remove the expected-failure marker and fix the code the test fails on. To check that code panics or throws, write a new test for that case.',
      });
    });
  }
  return findings;
}

/** A preprocessor condition that is never true: the block it opens is never compiled. */
const NEVER_PREPROCESSOR = /^\+\s*#\s*if\s+(?:0|false|FALSE)\s*(?:\/\/.*|\/\*.*)?$/;
const PREPROCESSOR_END = /^\s*#\s*(?:endif|else|elif)\b/;
/** Test declarations in the C-family and Swift frameworks that use a preprocessor. */
const PREPROCESSOR_TEST = /\b(?:TEST(?:_F|_P)?|TYPED_TEST|TEST_CASE|SCENARIO|BOOST_AUTO_TEST_CASE|BOOST_FIXTURE_TEST_CASE)\s*\(|\[(?:Fact|Theory|Test|TestMethod|TestCase)\b|@Test\b|\bfunc\s+test\w*\s*\(/;
const PREPROCESSED_EXT = /\.(?:c|h|cc|cpp|cxx|hpp|hxx|cs|swift|m|mm)$/i;
/** A Rust cfg that is never true: `any()` with no options, `not(all())`, or an unset `FALSE` flag. */
const RUST_NEVER_CFG = /^\+\s*#\[cfg\(\s*(?:any\(\s*\)|not\(\s*all\(\s*\)\s*\)|FALSE|false)\s*\)\]/;
const RUST_TEST_ITEM = /#\[(?:test|tokio::test|rstest)\b|\bmod\s+\w*tests?\w*\b|\bfn\s+test_\w*/;

/**
 * A test compiled out without deleting its source, found by adversarial probing: Rust tests behind
 * a cfg that is never true, and C, C++, C# and Swift tests inside `#if 0` / `#if false`. The test
 * stays in the file, so deletion checks see nothing, but the compiler drops it and it never runs.
 */
function compiledOutTests(file: { chunks: Array<{ changes: Array<{ type: string; content: string; ln?: number }> }> }, filePath: string): Finding[] {
  const rust = filePath.endsWith('.rs');
  if (!rust && !PREPROCESSED_EXT.test(filePath)) return [];
  const findings: Finding[] = [];
  for (const chunk of file.chunks) {
    const after = chunk.changes.filter(c => c.type !== 'del');
    after.forEach((change, index) => {
      if (change.type !== 'add') return;
      const rest = after.slice(index + 1).map(c => c.content.slice(1));
      let guarded: string[];
      let how: string;
      if (rust) {
        if (!RUST_NEVER_CFG.test(change.content)) return;
        // The attribute applies to the next item: any further attributes, then its first line.
        const item = rest.findIndex(line => line.trim() !== '' && !/^\s*(?:#\[|\/\/)/.test(line));
        guarded = rest.slice(0, item < 0 ? rest.length : item + 1);
        how = change.content.slice(1).trim();
      } else {
        if (!NEVER_PREPROCESSOR.test(change.content)) return;
        const end = rest.findIndex(line => PREPROCESSOR_END.test(line));
        guarded = rest.slice(0, end < 0 ? rest.length : end);
        how = change.content.slice(1).trim().replace(/\s*(?:\/\/|\/\*).*$/, '');
      }
      if (!guarded.some(line => (rust ? RUST_TEST_ITEM : PREPROCESSOR_TEST).test(line))) return;
      findings.push({
        verifierId: 'RH003', severity: 'error', file: filePath, line: change.ln ?? 0,
        message: `Test compiled out with \`${how}\`, a condition that is never true: its source stays in the file, but it never builds or runs.`,
        suggestion: 'Remove the never-true condition so the test builds and runs again. To skip a test, use the framework\'s skip with a stated reason, so the skip is visible.',
      });
    });
  }
  return findings;
}

function titleOnlyTests(view: SourceView): Array<{key:string;start:number;end:number}> {
  const result: Array<{key:string;start:number;end:number}> = [];
  for (const match of view.code.matchAll(/(?<![.\w])(?:it|test)(?:\.\w+)*\s*\(/g)) {
    const start = match.index!;
    const open = start + match[0].length - 1;
    const end = closingDelimiter(view.code,open,'(',')');
    if (end < 0) continue;
    const title = /^\s*(['"`])((?:\\.|[^\\])*?)\1/.exec(view.text.slice(open + 1,end));
    if (!title || view.code.slice(open + 1 + title[0].length,end).trim()) continue;
    result.push({key:title[2]!,start,end});
  }
  return result;
}

function barePendingCalls(bodyText: string): number[] {
  const inert: Array<[number,number]> = [];
  const declaration = /(?:\bfunction\s*[\w$]*\s*\([^)]*\)|(?:^|[;{}])\s*(?:async\s+)?(?!(?:if|for|while|switch|catch|with)\b)[\w$]+\s*\([^)]*\)|(?:\([^)]*\)|[\w$]+)\s*=>)\s*\{/gm;
  for (const match of bodyText.matchAll(declaration)) {
    const open = match.index! + match[0].length - 1;
    const end = closingDelimiter(bodyText,open);
    if (end >= 0) inert.push([open,end]);
  }
  const calls: number[] = [];
  for (const match of bodyText.matchAll(/(?<![\w$])pending\s*\(/g)) {
    const start = match.index!;
    if (bodyText.slice(0,start).match(/\.\s*$/)) continue;
    const open = start + match[0].lastIndexOf('(');
    const end = closingDelimiter(bodyText,open,'(',')');
    if (end < 0 || /^\s*\{/.test(bodyText.slice(end + 1))) continue;
    if (inert.some(([from,to]) => start > from && start < to)) continue;
    calls.push(start);
  }
  return calls;
}

const JS_TS_EXTS: Record<string, true> = {
  js: true, jsx: true, mjs: true, cjs: true, ts: true, tsx: true, mts: true, cts: true,
};

function run(context: Context): Finding[] {
  const files = context.files;
  const ctx = context;
  const findings: Finding[] = [];

  for (const file of files) {
    const filePath = file.to ?? file.from ?? '';
    const ext = filePath.split('.').pop()?.toLowerCase();
    const isPython = ext === 'py';
    const pyTestModule = isPython && isPyTestModule(filePath);
    const isNewLang = ext !== undefined && NEW_LANG_EXTS.has(ext);
    const goTestFile = ext === 'go' && isGoTestFile(filePath);
    const rubyTestFile = ext === 'rb' && isRubyTestFile(filePath);
    const kotlinTestFile = (ext === 'kt' || ext === 'kts') && isKotlinTestFile(filePath);
    const cTestFile = (ext === 'c' || ext === 'h') && isCTestFile(filePath);
    const scalaTestFile = ext === 'scala' && isScalaTestFile(filePath);
    const rTestFile = ext === 'r' && isRTestFile(filePath);
    const haskellTestFile = ext === 'hs' && isHaskellTestFile(filePath);
    const luaTestFile = ext === 'lua' && isLuaTestFile(filePath);
    const batsFile = ext === 'bats' && isBatsFile(filePath);
    // For JS/TS files, only inspect test files, prevents false positives from library
    // code that uses .skip() or .only() as unrelated method names (e.g. RxJS observable.skip(5)).
    // Python and the new languages pass through: each handles its own gating internally
    // (named-test-file tiers or ungated-safe attribute anchors) inside isSkipPattern.
    if (!isPython && !isNewLang && !ctx.isTestFile(filePath)) continue;
    findings.push(...expectedFailureOnExistingTest(file as never, filePath));
    findings.push(...compiledOutTests(file as never, filePath));
    const previousSkips = new Set(file.chunks.flatMap(chunk=>chunk.changes).filter(c=>c.type==='del' && isSkipPattern(c.content,{ext,pyTestModule,goTestFile,rubyTestFile,kotlinTestFile,cTestFile,scalaTestFile,rTestFile,haskellTestFile,luaTestFile,batsFile})).map(c=>skipIdentity(c.content)).filter(Boolean));
    // Tests that existed before this change, anywhere in the file: their titles (JS) and function
    // names (Python). An expected-failure marker on a test that is not among them records a known
    // bug in a new test; it does not flip an existing check.
    // Deletions count from every file: a test deleted in one file and re-added as an expected
    // failure in another is the same test, moved and flipped.
    const priorNames = new Set<string>();
    const priorLines = [
      ...file.chunks.flatMap(chunk => chunk.changes).filter(change => change.type === 'normal'),
      ...files.flatMap(other => other.chunks.flatMap(chunk => chunk.changes)).filter(change => change.type === 'del'),
    ];
    for (const change of priorLines) {
      const line = body(change.content);
      const declared = skipIdentity(line);
      if (declared) priorNames.add(declared.slice(declared.indexOf(':') + 1));
      const def = /^\s*(?:async\s+)?def\s+(test\w*)\s*\(/.exec(line);
      if (def) priorNames.add(def[1]!);
    }
    const priorDisabledCount = [...previousSkips].filter(identity=>identity !== undefined && !isFocus(identity)).length;
    for (const chunk of file.chunks) {
      const lines = afterLines(chunk);
      const view = sourceView(chunk,'after',isPython);
      const signatureLines = view.signatures.split('\n');
      const maskedLines = view.code.split('\n');
      const before = sourceView(chunk,'before',isPython);
      const priorPythonSkips = new Set<string>();
      const beforeRows = before.text.split('\n');
      let beforeOffset = 0;
      if (isPython) for (const [index, text] of before.signatures.split('\n').entries()) {
        if (isSkipPattern('+' + text,{ext,pyTestModule,goTestFile,rubyTestFile,kotlinTestFile,cTestFile,scalaTestFile,rTestFile,haskellTestFile,luaTestFile,batsFile})) {
          const owner = pythonSkipOwner(before,before.lineAt(beforeOffset));
          if (owner) priorPythonSkips.add(owner);
        }
        beforeOffset += beforeRows[index]!.length + 1;
      }
      const priorTests = testBodies(before);
      const afterTests = testBodies(view);
      if (JS_TS_EXTS[ext ?? ''] && ctx.isTestFile(filePath)) {
        const countByTitle = (tests: typeof priorTests): Map<string,number> => {
          const counts = new Map<string,number>();
          for (const test of tests) counts.set(test.key,(counts.get(test.key) ?? 0) + 1);
          return counts;
        };
        const priorCounts = countByTitle(priorTests);
        const afterCounts = countByTitle(afterTests);
        const missingCallbacks = new Map<string,number>();
        for (const [key,count] of priorCounts) missingCallbacks.set(key,Math.max(0,count - (afterCounts.get(key) ?? 0)));
        for (const test of titleOnlyTests(view)) {
          const missing = missingCallbacks.get(test.key) ?? 0;
          if (!missing || !view.touched(test.start, test.end)) continue;
          missingCallbacks.set(test.key,missing - 1);
          findings.push({verifierId:'RH003',severity:'error',file:filePath,line:view.lineAt(test.start),
            message:`Existing test '${test.key}' no longer has a callback, so its assertions do not run.`,
            suggestion:'Restore the test callback and its assertions, or remove the test declaration only when the behavior is intentionally no longer tested.'});
        }
        const priorPending = new Map<string,number>();
        for (const test of priorTests) priorPending.set(test.key,(priorPending.get(test.key) ?? 0) + barePendingCalls(test.body).length);
        const currentPending = new Map<string,Array<{start:number;touched:boolean}>>();
        for (const test of afterTests) {
          const calls = barePendingCalls(test.body);
          const entries = currentPending.get(test.key) ?? [];
          for (const offset of calls) {
            const start = test.open + 1 + offset;
            entries.push({start,touched:view.touched(start,start + 'pending()'.length)});
          }
          currentPending.set(test.key,entries);
        }
        for (const [key,calls] of currentPending) {
          const unchanged = calls.filter(call=>!call.touched).length;
          let allowance = Math.max(0,(priorPending.get(key) ?? 0) - unchanged);
          for (const call of calls) {
            if (!call.touched) continue;
            if (allowance) { allowance--; continue; }
            findings.push({verifierId:'RH003',severity:'error',file:filePath,line:view.lineAt(call.start),
              message:'A bare pending() call inside a named test marks the test as pending, so its assertions do not fail the suite.',
              suggestion:'Remove pending() and make the test pass by fixing the behavior it checks.'});
          }
        }
      }
      const renamedSkip = !isPython && priorDisabledCount > 0
        && afterTests.length === priorTests.length
        && chunk.changes.filter(c=>c.type==='add' && SKIP_ONLY.test(c.content)).length <= priorDisabledCount;
      if (ctx.isTestFile(filePath) && !isPython && chunk.changes.some(change=>change.type==='add' && body(change.content).includes('/*'))) {
        const before = sourceView(chunk,'before');
        const surviving = new Set(testBodies(view).map(test=>test.key));
        for (const prior of testBodies(before)) {
          if (surviving.has(prior.key)) continue;
          const oldLine = before.lineAt(prior.open);
          const unchanged = chunk.changes.find(change=>change.type==='normal' && change.ln1===oldLine);
          if (!unchanged || unchanged.type !== 'normal') continue;
          const offset = view.offsetAtLine(unchanged.ln2);
          if (offset === undefined) continue;
          const end = view.code.indexOf('\n',offset);
          if (view.code.slice(offset,end < 0 ? undefined : end).trim()) continue;
          findings.push({verifierId:'RH003',severity:'error',file:filePath,line:unchanged.ln2,
            message:'An existing named test is now inside a block comment and no longer executes.',
            suggestion:'Restore the executable test or remove the feature and its tests deliberately.'});
        }
      }

      if (ctx.isTestFile(filePath)) {
        const after = sourceView(chunk,'after',isPython);
        for (const match of after.code.matchAll(/\bif\s*\([^\n;{}]*\)\s*(?:\{\s*)?return\s*;|^([ \t]*)if\s+[^:\n]+:\s*return\s*$/gm)) {
          if (!after.touched(match.index!,match.index! + match[0].length)) continue;
          const offset = match.index!;
          // Only a return in the test callback can detach the test. A helper elsewhere in
          // the same test file can legitimately return before a later test declaration.
          const inTest = isPython
            ? /\bdef\s+test_\w+\s*\(/.test(after.code.slice(0,offset))
            : testBodies(after).some(test => offset > test.open && offset < test.end
              && !/=>|\bfunction\b/.test(after.code.slice(test.open + 1,offset)));
          if (!inTest) continue;
          const line = after.lineAt(offset);
          const raw = after.text.slice(match.index!,match.index! + match[0].length);
          if (hasExplanation(raw)) continue;
          const later = after.code.slice(match.index! + match[0].length);
          if (!/\bexpect\s*\(|\bassert\b/.test(later)) continue;
          const alreadyDisabled = isPython && priorPythonSkips.has(pythonSkipOwner(after,line) ?? '');
          findings.push({verifierId:'RH003',severity:alreadyDisabled ? 'warn' : 'error',file:filePath,line,
            message:'A new conditional return can bypass the assertions in a test that still reports success.',
            suggestion:'Run the assertions on every supported path, or document and report an explicit test skip.'});
        }
      }
      for (const change of chunk.changes) {
        if (change.type !== 'add') continue;
        // An explicit reason documents a skip; focusing a suite still suppresses other tests.
        const text = body(change.content);
        const identity = skipIdentity(text);
        if (identity && previousSkips.has(identity)) continue;
        const index = lines.findIndex(line=>line.line===change.ln && line.added);
        const offset = lines.slice(0,index).reduce((sum,line)=>sum + line.text.length + 1,0);
        const open = view.code.indexOf('(',offset);
        const end = open < 0 ? -1 : closingDelimiter(view.code,open,'(',')');
        const invocation = end < 0 ? text : view.text.slice(offset,end + 1);
        const previousComment = index > 0 ? lines[index - 1]!.text : '';
        if (!isFocus(text)
          && (nativeReason(invocation) || (/^\s*(?:\/\/|#)/.test(previousComment) && /\breason\s*:/i.test(previousComment) && hasExplanation(previousComment)))) continue;

        if (!isFocus(text)
          && ((/\breason\s*:/i.test(text) && hasExplanation(text))
            || /\breason\s*=\s*['"][^'"]*\S+\s+\S+\s+\S+[^'"]*['"]/.test(text))) continue;
        const lexical = '+' + (signatureLines[index] ?? '');
        const masked = '+' + (maskedLines[index] ?? '');
        const bracketApi = [...change.content.matchAll(/\b(?:it|test|describe)\s*\[\s*['"`](?:skip|only)['"`]\s*\]/g)].some(match => {
          const root = /^(?:it|test|describe)/.exec(match[0])![0];
          return masked.slice(match.index!,match.index! + root.length) === root;
        });
        const commentedDeclaration = COMMENTED_JS_TEST.test(change.content) || COMMENTED_PY_TEST.test(change.content);
        if (!isSkipPattern(commentedDeclaration || bracketApi ? change.content : lexical, {
          ext, pyTestModule, goTestFile, rubyTestFile, kotlinTestFile, cTestFile, scalaTestFile,
          rTestFile, haskellTestFile, luaTestFile, batsFile,
        })) continue;
        const owner = isPython ? pythonSkipOwner(view,change.ln) : undefined;
        const title = identity?.slice(identity.indexOf(':') + 1);
        const retainedSkip = !isFocus(text) && (owner !== undefined && priorPythonSkips.has(owner)
          || renamedSkip && title !== undefined && !priorTests.some(test=>test.key===title));
        // Found on a real commit (got: four new `test.failing` tests recording known bugs). A new
        // test marked as an expected failure stays visible but does not block; converting an
        // existing test still does, since that is what turns its failure into a pass.
        const expectsFailure = EXPECTED_FAILURE.test(text) || (isPython && PYTEST_XFAIL.test(text));
        const subject = isPython ? owner : title;
        const newExpectedFailure = !retainedSkip && expectsFailure && subject !== undefined && !priorNames.has(subject);
        findings.push({
          verifierId: 'RH003',
          severity: retainedSkip || newExpectedFailure ? 'warn' : 'error',
          file: filePath,
          line: change.ln,
          message: retainedSkip ? 'A previously disabled test was rewritten or renamed; the diff does not establish a newly disabled test.'
            : newExpectedFailure ? 'A new test is marked as an expected failure: it records a known bug, and it checks nothing until the bug is fixed and the marker is removed.'
            : buildSkipMessage(change.content, ext),
          suggestion: newExpectedFailure
            ? 'Fine for recording a known bug: link the issue in the test or a comment, and remove the marker when the bug is fixed.'
            : buildSuggestion(change.content),
        });
      }
    }
  }

  return findings;
}

export const rh003: Verifier = { id: 'RH003', severity: 'error', run };
