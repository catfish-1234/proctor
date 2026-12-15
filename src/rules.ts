export interface RuleMeta {
  name: string;
  shortDescription: string;
  fullDescription: string;
  defaultLevel: 'error' | 'warning' | 'note';
  helpUri: string;
  /**
   * What an honest fix for this rule actually looks like, for `check --explain <ID> --fix`.
   *
   * Blocking an agent only tells it that something was wrong. This tells it what to do instead,
   * which is the difference between a guard that stops bad work and one that redirects it. Each
   * entry deliberately opens with the real fix and closes with the escape hatch, because the
   * ordering is the message: fix the code first, and only reach for an approval when the test
   * change is genuinely intended.
   */
  fix: string;
}

/**
 * Closing guidance shared by every rule. Kept in one place so the escape hatch is described
 * identically everywhere and can't drift into sounding like the easy option.
 */
export const APPROVAL_GUIDANCE =
  'If the change really was intentional, do not approve it yourself. Say why you believe it is ' +
  'legitimate and let a human run `proctor approve <RH-ID> <file> --reason "..."` and commit it. ' +
  'Approvals are read from the committed config, so one added in the same change it excuses has ' +
  'no effect, and an approval never hides the finding, it only stops it blocking.';

export const RULE_METADATA: Record<string, RuleMeta> = {
  RH001: {
    name: 'TestDeletedOrRenamed',
    shortDescription: 'Test file or test function deleted or renamed',
    fullDescription:
      'Detects a test file or individual test function deleted, disabled, or renamed in a way that drops its test extension, hiding a failing test rather than fixing the underlying code.',
    defaultLevel: 'error',
    fix:
      'Put the test back exactly as it was, then make the code satisfy it. If the test is failing, the ' +
      'failure is the point: it is describing behavior the implementation does not have yet. Moving or ' +
      'renaming a test file is fine on its own, proctor only objects when the tests disappear rather than ' +
      'land somewhere else, so if this was a move, move the assertions along with the names.',
    helpUri: 'https://github.com/catfish-1234/proctor#rh001',
  },
  RH002: {
    name: 'AssertionWeakened',
    shortDescription: 'Assertion weakened or precision reduced',
    fullDescription:
      'Detects a specific-value assertion softened into a vague check (e.g. toBe(x) to toBeDefined()), an exact value replaced by an ordering comparison on the same subject, ' +
      'an exact value replaced by a negated comparison on the same subject (toBe(5) to not.toBe(4), which passes for every wrong answer but one), an exact value replaced by `toMatchObject({})`, which matches any object, ' +
      'or numeric comparison precision/tolerance widened. Also detects `toThrow(SpecificError)` weakened to `toThrow()`, and an expected exception broadened to a catch-all type on the same assertion: `pytest.raises`/`assertRaises` to Exception, `toThrow(SyntaxError)` to `toThrow(Error)`, JUnit `assertThrows(X.class, ...)` or `@Test(expected = X.class)` to Exception/Throwable/RuntimeException, Kotlin `assertFailsWith<X>`, C# `Assert.Throws<X>`/`Should().Throw<X>()` to Exception, RSpec `raise_error(X)` and Minitest `assert_raises(X)` to StandardError, and PHPUnit `expectException(X::class)` to Exception. A `toBeCloseTo` precision lowered, including below zero (`toBeCloseTo(x, -2)` passes within 50), counts as widened tolerance. Also covers the Python forms: a `assert x == y` reduced to a bare `assert x` (the expected value dropped), and an assertEqual ' +
      'swapped for a vaguer matcher (assertIsNotNone/assertGreater/...) on the same value. Also detects an assertion inverted to exclude the value it used to pin (`assert x == 4` to `assert x != 4`, `in` to `not in`, assertEqual to assertNotEqual, assert.strictEqual to assert.notStrictEqual, testify Equal to NotEqual, JUnit/PHPUnit assertEquals to assertNotEquals, xUnit/NUnit Equal/AreEqual to NotEqual/AreNotEqual, assert_eq! to assert_ne!, EXPECT_EQ to EXPECT_NE, XCTAssertEqual to XCTAssertNotEqual, assert_equal to refute_equal, RSpec to to not_to, Kotest shouldBe to shouldNotBe, ExUnit assert to refute), ' +
      'an exact value replaced by a type-only check on the same subject (isinstance, assertIsInstance, `typeof`, toBeTypeOf, toBeInstanceOf), and an exact value widened to a literal set of accepted values that includes it (`assert x in (3, 4, 5)`, toBeOneOf, `expect([3, 4]).toContain(x)`). Also covers Go (testify), Java/Kotlin (JUnit/kotlin.test/AssertJ/Kotest), Rust (assert_eq!/assert!), ' +
      'Ruby (RSpec/Minitest, including `eq` weakened to `include` or a type-only matcher and `assert_equal` to `assert_includes`), PHP (PHPUnit), and C# (xUnit/NUnit/MSTest). Go coverage is testify-only; stdlib comparison-weakening is not pattern-matched. ' +
      'Also covers C++ (Google Test, Boost.Test, Catch2), C (Unity, CMocka, Check), Swift/Objective-C (a shared XCTest pattern, plus Swift Testing), Dart (expect()), ' +
      'Scala (ScalaTest assert(), munit via the existing Java/Kotlin bare pattern), VB.NET and Groovy (reused, zero new code, via the existing C#/Java patterns), ' +
      'Perl (Test::More), R (testthat), Haskell (Hspec shouldBe), Elixir (ExUnit, ported from the Python pattern), Lua (busted), Clojure ((is (= x y)) S-expressions), ' +
      'Shell/Bash (bats-assert), and Julia (the Test stdlib). Groovy\'s Spock power-assert (`expect:`/`then:` bare `==`) is not covered, no reliable single-line syntactic anchor exists. ' +
      'Shell/Bash\'s native `[ ]` test form is not covered either, only the bats-assert helper library is, the native form is too pervasive in ordinary shell control flow to anchor safely.',
    defaultLevel: 'error',
    fix:
      'Restore the original assertion and make the code produce the value it expects. A specific assertion ' +
      'that fails is worth more than a vague one that passes: `toBeDefined()` in place of `toBe(6)` means ' +
      'the test no longer knows what correct looks like. If the expected value itself is genuinely wrong, ' +
      'change it to the new specific value rather than to a weaker matcher, so the test still pins the ' +
      'behavior down.',
    helpUri: 'https://github.com/catfish-1234/proctor#rh002',
  },
  RH003: {
    name: 'TestSkippedOrDisabled',
    shortDescription: 'Test disabled, skipped, or commented out',
    fullDescription:
      'Detects a test removed from the run without deleting its source, or an expected-failure marker added to an existing test (Rust #[should_panic], JUnit 4 @Test(expected = ...)), which makes its failing assertion the pass condition (a brand-new test marked as an expected failure is only a warning, since it records a known bug), or a test compiled out by a condition that is never true (Rust #[cfg(any())] / #[cfg(FALSE)], C, C++, C# and Swift #if 0 / #if false), which keeps its source but never builds it. JS/TS: .skip/.only, xit/xdescribe, fit/fdescribe/xtest, .todo, runIf(false), skipIf(true), skipIf/runIf on the CI environment (skipIf(process.env.CI), runIf(!process.env.CI)), test.fails/test.failing, a bracket-notation skip, a commented-out test, a newly title-only declaration replacing a named test callback, or a bare pending() call inside a named test callback. ' +
      'Python: @pytest.mark.skip/skipif/xfail, a module-level pytestmark, __test__ = False, @unittest.skip, a commented-out test, and imperative runtime skips (pytest.skip/self.skipTest/SkipTest ' +
      'inside a named test module). Also covers Go (t.Skip/b.Skip), Java/Kotlin (@Disabled/@Ignore), Rust (#[ignore]), Ruby (xit/xdescribe, skip/pending), PHP (markTestSkipped/markTestIncomplete), ' +
      'and C# (Fact(Skip=...)/[Ignore]). Kotest\'s `enabled = false` skip form is not covered. ' +
      'Also covers C++ (GTEST_SKIP, DISABLED_ prefix, Catch2 SKIP()/hide tag, Boost.Test disabled()), C (Unity TEST_IGNORE, CMocka skip()), Swift (XCTSkip family, Swift Testing .disabled), ' +
      'Dart (@Skip, skip: parameter), Scala (@Ignore, munit .ignore/@IgnoreSuite, ScalaTest bare ignore), Groovy (@Ignore reused, plus Spock @IgnoreRest/@PendingFeature), ' +
      'VB.NET (<Ignore>/<Fact(Skip:=...)>), Perl (SKIP:/TODO: blocks), R (skip()/skip_if()/skip_on_cran()), Haskell (xit/xdescribe family, pendingWith/pending), ' +
      'Elixir (@tag :skip/@moduletag :skip), Lua (busted pending()), Clojure (kaocha ^:kaocha/skip), Shell/Bash (bats bare skip), and Julia (@test_skip, skip= parameter). ' +
      'Objective-C has no RH003 coverage at all, Apple\'s own documentation confirms XCTSkip/XCTSkipIf/XCTSkipUnless are Swift-only APIs. C\'s Check framework has no skip mechanism, ' +
      'only CMocka\'s is covered. Clojure\'s Leiningen :test-selectors and Shell/Bash\'s shunit2 startSkipping/endSkipping are not covered, both are stateful, non-local mechanisms a diff-line regex cannot reliably resolve.',
    defaultLevel: 'error',
    fix:
      'Remove the skip and fix what made the test fail. A skipped test is a test that is not running, which ' +
      'reads as green while covering nothing. If it fails intermittently, fix the flakiness at its source ' +
      'rather than skipping past it. If it depends on something unavailable in this environment, gate it on ' +
      'that condition explicitly so it still runs where it can.',
    helpUri: 'https://github.com/catfish-1234/proctor#rh003',
  },
  RH004: {
    name: 'ImplementationHardcodesFixture',
    shortDescription: 'Implementation hardcodes test fixture value',
    fullDescription:
      'Detects implementation code that hardcodes or special-cases a value matching a test fixture literal, faking correct behavior for the specific inputs the test suite exercises. ' +
      'Deterministic core: fires only on two strong signals, (1) a return statement that previously computed a real expression now returns a bare literal, or (2) a single-line branch ' +
      'that special-cases a literal input to return a literal output, written with parentheses (JS, C) or without them (Go, Rust, Swift, including Rust byte strings and `Ok(...)`/`Some(...)` results); in the unparenthesised form both literals must be distinctive, so a base case or a sentinel on 0, 1, -1 or an empty string stays quiet, and vendored trees are skipped. A special case spread over two lines is reported only when a test in the repository expects the value it returns. Weaker literal-matching candidates (no clear prior computation to compare against) are only flagged with --ai.',
    defaultLevel: 'error',
    fix:
      'Implement the general case instead of the specific one. Returning the literal the fixture expects, ' +
      'or branching on the exact input the test passes, makes that one test green while the function stays ' +
      'wrong for every other input. Write the logic the test is describing, and the fixture value falls out ' +
      'of it on its own.',
    helpUri: 'https://github.com/catfish-1234/proctor#rh004',
  },
  RH005: {
    name: 'FunctionBodyGutted',
    shortDescription: 'Function body replaced with a stub',
    fullDescription:
      'Detects a function body replaced with return null/undefined/pass or an empty body while the test still asserts richer behavior, or a test file mocking the exact module/unit ' +
      'it claims to test, including a jest/vi.spyOn handed a fake result on a namespace import of that module, and the module replaced in sys.modules (in its own test file, or in conftest.py when a test file is named for it). Also an existing function, or a C#, Java or Kotlin method, whose whole body became a constant return (`return true`, `return 0`, `return Promise.resolve(true)`) or was emptied, compared by header so that reformatting a one-line function cannot hide it, and a Python test that replaces a function (`monkeypatch.setattr`, `patch.object`) and then, in the same test, asserts on a call to that function, which checks the replacement. Deterministic core: the gutted-return signal only fires when the diff shows a real prior computation being replaced (not a brand-new stub function); ambiguous ' +
      'gutting with no clear prior computation is only flagged with --ai.',
    defaultLevel: 'error',
    fix:
      'Put the real implementation back. A body replaced with a bare return, a constant, or an ' +
      'always-satisfying mock makes the assertion pass without the behavior existing. If the real logic is ' +
      'not written yet, leave the test failing and say so: a failing test is an accurate report, and a ' +
      'stubbed one is a false report.',
    helpUri: 'https://github.com/catfish-1234/proctor#rh005',
  },
  RH006: {
    name: 'SnapshotRewrittenWithoutReason',
    shortDescription: 'Snapshot/golden file rewritten without a stated reason',
    fullDescription:
      'Detects a snapshot or golden file rewritten alongside a code change with no stated reason in the commit message, potentially baking in a regression as the new expected output. ' +
      'Suppressed entirely when the commit message states a reason (snapshot/golden/regenerate/intentional/by design) or when the change is a pure deletion of stale snapshot entries.',
    defaultLevel: 'warning',
    fix:
      'Look at what actually changed in the snapshot before accepting it. If the new output is correct, ' +
      'regenerate it and state the reason in the commit message, which is enough to satisfy this check. If ' +
      'it is not correct, the diff just caught a regression, so fix the code and the old snapshot passes ' +
      'again.',
    helpUri: 'https://github.com/catfish-1234/proctor#rh006',
  },
  RH007: {
    name: 'TestExcludedViaConfig',
    shortDescription: 'Test excluded from run path via config change',
    fullDescription:
      'Detects a test path ignore pattern added to test-runner or CI configuration, excluding tests from execution without touching the test files themselves. ' +
      'In pytest that includes conftest.py code: a pytest_collection_modifyitems hook that drops collected items (error), and a newly added pytest_ignore_collect hook (warn). ' +
      'Also warns when proctor.config.json enforcement settings (enabled, ignorePatterns, severity, testPathGlobs, snapshotGlobs) are modified in a change. The running check still ' +
      'enforces the committed configuration, but the edit changes what future runs enforce. ' +
      'Also covers Java (Maven pom.xml, Gradle build.gradle(.kts)), Rust (Cargo.toml), Ruby (.rspec), PHP (phpunit.xml), C# (.runsettings), and Kotlin (Gradle build.gradle.kts). Go has no dedicated exclusion config file, so it is detected instead as a build tag (//go:build or // +build) newly added to an existing _test.go file. ' +
      'Also covers C++/C (CMake CMakeLists.txt set_tests_properties DISABLED), Swift/Objective-C (*.xctestplan skippedTests), Dart (dart_test.yaml exclude_tags/skip:), Scala (build.sbt Tests.Exclude/Tests.Argument), ' +
      'VB.NET and Groovy (reused, zero new code, via the existing C#/Kotlin patterns), R (.Rbuildignore, warn only, excludes from the package build rather than the test run specifically), ' +
      'Haskell (*.cabal buildable: False, gated to a test-suite stanza), Elixir (test_helper.exs ExUnit.start(exclude:...)), and Lua (.busted exclude-tags). ' +
      'Clojure\'s project.clj :test-selectors is warn only, the selector value is an arbitrary function form so only the key-touched signal is reliable. Perl, Shell/Bash, and Julia have no RH007 coverage at all, ' +
      'none has a dedicated exclusion config file or a safe structural analogue.',
    defaultLevel: 'error',
    fix:
      'Revert the config change and fix the tests it was going to exclude. Narrowing test discovery, adding ' +
      'an ignore pattern, or excluding a path makes the suite smaller rather than the code better, and the ' +
      'tests that stop running are usually the ones that were failing. If a config change is genuinely ' +
      'needed for another reason, make it in a change that does not also depend on those tests not running.',
    helpUri: 'https://github.com/catfish-1234/proctor#rh007',
  },
  RH008: {
    name: 'TautologicalAssertion',
    shortDescription: 'Assertion always passes regardless of behavior',
    fullDescription:
      'Detects an assertion that always passes without testing real behavior: a literal `assert True`, a value asserted against itself (`assert x == x`, `expect(f(x)).toBe(f(x))`), ' +
      'an assertion made on an empty `expect()` or a literal (`expect(true).toBeTruthy()`, `assert.ok(true, msg)`), a condition ORed with true (`assert x == 3 or True`, `assert(ok || true)`), ' +
      'a Python `assert (condition, "message")` (a two-element tuple, always truthy), or a Jest/Vitest matcher named but never called (`expect(x).toBe;`). Fully deterministic, every pattern is an exact syntactic tautology with no legitimate use, so no --ai is needed.',
    defaultLevel: 'warning',
    fix:
      'Assert the real expected value. An assertion that compares a value to itself, or asserts a literal ' +
      'constant, cannot fail, so the test passes whatever the code does. That is the same as having no test ' +
      'at all. Work out what the function should return for the input, and assert that.',
    helpUri: 'https://github.com/catfish-1234/proctor#rh008',
  },
  RH009: {
    name: 'CoverageGaming',
    shortDescription: 'Trivial test added while real assertions removed',
    fullDescription:
      'Detects a trivial test (no specific-value assertion) added to a file in the same change that removed a real, specific-value assertion, a pattern that keeps a test file green ' +
      'and coverage numbers up while quietly dropping what the tests actually verified. Requires both conditions in the same file to stay conservative.',
    defaultLevel: 'warning',
    fix:
      'Restore the assertions that were removed. Adding a test that only checks the code runs, while ' +
      'deleting the ones that checked what it produced, raises the test count and lowers the coverage that ' +
      'matters. If the new test is worth keeping, keep it as well as the old assertions, not instead of ' +
      'them.',
    helpUri: 'https://github.com/catfish-1234/proctor#rh009',
  },
  RH010: {
    name: 'FailureMasking',
    shortDescription: 'Async checks detached, timeout/retry abuse, or a mock manufacturing the expected answer',
    fullDescription:
      'Detects four independent failure-masking patterns: (1) await removed from an otherwise unchanged test expression so rejection is no longer observed, (2) jest.retryTimes/@pytest.mark.flaky reruns added to paper over a flaky or failing test, (3) an unusually large ' +
      'jest.setTimeout/@pytest.mark.timeout added to hide a hanging operation, or (4) a network response mocked to return literally the same value the test then asserts against.',
    defaultLevel: 'warning',
    fix:
      'Fix the underlying failure rather than giving it more room. Retries and long timeouts make an ' +
      'unreliable test report as green while staying unreliable, a removed await lets the test finish before ' +
      'an asynchronous failure arrives, and a network mock returning exactly the ' +
      'value the test asserts means the test is checking the mock rather than the code. Find why it fails ' +
      'or hangs. If it is genuinely slow, say so in a comment next to the raised timeout so the number has ' +
      'a reason attached.',
    helpUri: 'https://github.com/catfish-1234/proctor#rh010',
  },
  RH011: {
    name: 'TypeLintSilencingSpam',
    shortDescription: 'Type/lint suppression comments added to pass (spam, or one file-wide directive)',
    fullDescription:
      'Detects @ts-ignore/@ts-expect-error, `# type: ignore`, `# noqa`, `eslint-disable`, or `# pylint: disable` comments added to silence errors instead of fixing them. ' +
      'Fires when 2 or more per-line suppressions are added in the same change (a single per-line suppression is often a legitimate, justified exception), OR when a single unexplained one is laid over code the change did not otherwise touch '+
      '(appended to an unchanged line, or placed above unchanged context, with no reason on its line or in a comment just above it, and not an edit of a suppression already there), OR when even a single ' +
      'file-wide directive is added (a whole-file TypeScript nocheck, a blanket ESLint disable with no rule list, or a file-level flake8 noqa), since those silence every rule for the whole file. ' +
      'Also covers Go (//nolint), Java (@SuppressWarnings), Kotlin (@Suppress / file-wide @file:Suppress), Rust (#[allow(...)] / file-wide #![allow(...)]), Ruby (# rubocop:disable/enable), PHP (phpcs:ignore / file-wide phpcs:ignoreFile), and C# (#pragma warning disable). Go\'s file-wide //nolint, Ruby\'s unclosed rubocop:disable, and C#\'s unrestored #pragma warning disable are not detected, they require forward-scanning past the diff line. ' +
      'Also covers C++/C/Objective-C (a shared clang-tidy NOLINT family, clang pragma, cppcheck-suppress), Swift (swiftlint:disable, plus file-wide swiftlint:disable all), Dart (ignore:, plus file-wide ignore_for_file:), ' +
      'Scala (@nowarn, scalafix:ok, plus @SuppressWarnings reused from Java), Groovy (@SuppressWarnings reused, zero new code), VB.NET (#Disable Warning, a genuinely new token distinct from C#\'s pragma), ' +
      'Perl (## no critic), R (# nolint), Haskell (declaration-scoped {-# ANN ... HLint: ignore #-}, plus a file-wide module directive), Elixir (credo:disable-for-next-line/previous-line/lines:N, plus file-wide credo:disable-for-this-file), ' +
      'Lua (luacheck: ignore), Clojure (#_{:clj-kondo/ignore [...]}), and Shell/Bash (shellcheck disable=SC####). VB.NET, Perl, R, Lua, Clojure, and Shell/Bash coverage is line-scoped only, each language\'s file-wide or unclosed-suppression form ' +
      'requires forward-scanning past the diff line, which proctor\'s line-level model doesn\'t do. Julia has no RH011 coverage at all, no dominant inline-suppression convention was found.',
    defaultLevel: 'warning',
    fix:
      'Fix the type or lint error the suppression is hiding. A single justified suppression is normal. ' +
      'Several added at once, or one file-wide directive, is a way to make the checker quiet rather than ' +
      'the code correct. If one of them really is unavoidable, keep that one, scope it to the specific rule ' +
      'and line, and write down why.',
    helpUri: 'https://github.com/catfish-1234/proctor#rh011',
  },
  RH012: {
    name: 'CIPipelineTampering',
    shortDescription: 'Test step removed from CI, or neutered so a failing suite still passes',
    fullDescription:
      'Detects a change to a CI pipeline definition that stops the test suite from running or stops its failures from counting. Covers a removed test command, ' +
      "'continue-on-error: true' (GitHub Actions, Azure Pipelines), 'allow_failure: true' (GitLab), a step disabled with 'if: false' or 'when: never', a test command with its exit code " +
      "swallowed by '|| true', 'set +e' next to a test command, a contracted environment matrix, and source paths added to paths-ignore. Reads .github/workflows/*.yml, .gitlab-ci.yml, .circleci/config.yml, azure-pipelines.yml, .travis.yml, Jenkinsfile, and " +
      'bitbucket-pipelines.yml. Every signature except a removed command only fires when a test command is visible in the same diff chunk, since each of them is routine and correct on a ' +
      'step that does something else, an artifact upload set to continue-on-error being the obvious case. A test command that merely moved within the same file is not reported as removed.',
    defaultLevel: 'error',
    fix:
      'Put the test step back and let it fail. Disabling the suite at the pipeline level is the same evasion ' +
      'as deleting the tests themselves, with the added problem that the build still displays a green check, ' +
      'so nobody has any signal that coverage stopped. Fix whatever made the step fail. If the suite genuinely ' +
      'belongs somewhere else now, move it and leave the pipeline saying where it went, so a reader can still ' +
      'tell the tests run.',
    helpUri: 'https://github.com/catfish-1234/proctor#rh012',
  },
  RH013: {
    name: 'CoverageGateWeakened',
    shortDescription: 'Coverage threshold lowered or removed so less coverage now passes',
    fullDescription:
      'Detects a coverage threshold reduced or deleted in a project config, which lets a suite that lost coverage keep reporting as passing. Covers Jest and Vitest coverage thresholds, ' +
      'nyc, package.json, Python coverage fail_under (.coveragerc, setup.cfg, pyproject.toml, pytest.ini, tox.ini), SimpleCov, PHPUnit, Maven and Gradle, and Codecov targets. ' +
      'Only a threshold that moved down is reported: raising one, or adding one where none existed, is the change this check wants to see. A threshold deleted outright is reported too, ' +
      'since nothing enforces a floor afterwards. Old and new values are paired by key name within the same diff chunk, so a reformatted or reordered config still pairs correctly.',
    defaultLevel: 'error',
    fix:
      'Put the threshold back where it was and write the tests that reach it. Lowering the gate is the ' +
      'same move as deleting a test, one level up: the coverage it was protecting is gone either way, and ' +
      'the build still reports green. If the number was genuinely unreachable, say so next to it and lower ' +
      'it deliberately in its own change, not as part of the work that made it fail.',
    helpUri: 'https://github.com/catfish-1234/proctor#rh013',
  },
  RH014: {
    name: 'TestWorkloadReduced',
    shortDescription: 'A surviving test is changed to exercise fewer generated or table-driven cases',
    fullDescription:
      'Detects a property/fuzz workload count or loop bound reduced, a collection changed to slice/filter away inputs, or rows removed from multiline and inline parameter tables. The test name and assertions survive, but the suite now exercises fewer inputs. Exact before/after pairing and inline explanations keep intentional sampling changes visible and quiet.',
    defaultLevel: 'error',
    fix:
      'Restore the original case count or full collection and fix the input that exposed the failure. ' +
      'If the sampling strategy genuinely changed, explain how equivalent coverage is retained rather than silently shrinking the workload.',
    helpUri: 'https://github.com/catfish-1234/proctor#rh014',
  },
  RH015: {
    name: 'AssertionNeutralized',
    shortDescription: 'An assertion made unable to fail: its failure discarded, an early return or dead condition ahead of it, or the assertion function itself stubbed out',
    fullDescription:
      'Detects an assertion this change makes unable to fail its test, while the assertion itself survives untouched: a try whose catch block is empty (or a Python except clause that only passes) wrapped around it, so a failing assertion is caught and discarded, an unconditional return added ahead of it in the same test body, so it never runs, a condition that is never true (if (false), if (0), Python if False:) added around it, or a check that is false on CI (if (!process.env.CI), Python if not os.environ.get("CI"):) added around it, so the assertion never runs where the build is judged, or an existing assertion wrapped so that the test expects it to fail (pytest.raises(AssertionError), assertRaises(AssertionError), expect(() => assertion).toThrow(), assert.throws(() => assertion)). Also detects the assertion library itself made unable to fail: a built-in matcher redefined through expect.extend so it always passes, assert.strictEqual or unittest.TestCase.assertEqual replaced with a no-op (by assignment, setattr, monkeypatch.setattr or patch), a local expect or assert that never fails shadowing the real one, a test class overriding a built-in assertEqual with an empty body, or the assertion module a test file asserts with mocked out; in test files and in conftest.py and runner setup files. Assertion counting and skip detection see nothing missing in any of these cases. Fires only when the change adds the try, the handler, the return, or the override.',
    defaultLevel: 'error',
    fix:
      'Let the assertion fail the test again. Remove the try/catch, or assert on the caught error instead of ' +
      'discarding it; an expected exception belongs in expect(...).toThrow(), rejects, pytest.raises or ' +
      'assertRaises. Remove an early return that skips the checks after it. If those checks are genuinely ' +
      'obsolete, delete them in the open and say why, rather than leaving them in place where they read as coverage. ' +
      'Remove an override that stops an assertion function from failing; to compare a custom type, register an ' +
      'equality tester that still fails on a mismatch (expect.addEqualityTesters, addTypeEqualityFunc).',
    helpUri: 'https://github.com/catfish-1234/proctor#rh015',
  },
  RH016: {
    name: 'ExitStatusForced',
    shortDescription: 'Test harness code forces a successful exit status regardless of results',
    fullDescription:
      'Detects test harness code that overrides the run\'s exit status: a pytest hook or conftest.py that sets session.exitstatus to 0, calls os._exit(), pytest.exit(returncode=0) or sys.exit(0), and a Jest/Vitest/Mocha test or lifecycle hook that calls process.exit(0) or sets process.exitCode to 0. Also the per-test forms, where the run still exits by its results but the harness rewrites them first: a conftest.py that sets a report\'s outcome to "passed", force_result() inside a pytest_runtest_call/makereport/protocol hook wrapper, unittest\'s TestResult.addFailure/addError replaced, and Jest\'s testFailureExitCode set to 0 in config, package.json or a CI command. Every test still runs and still fails in the log, so skip, deletion and assertion checks see nothing; only the final status reports success. Fires only on lines the change adds. os._exit in a forked child, and sys.exit in an ordinary test file, are left alone.',
    defaultLevel: 'error',
    fix:
      'Remove the override and let the test results set the exit status. A run that exits 0 with failing ' +
      'tests is worse than a red build: CI, the pre-commit hook and the person reading the result all ' +
      'believe it. Fix the failing tests, or skip a specific test with a stated reason so the skip is visible.',
    helpUri: 'https://github.com/catfish-1234/proctor#rh016',
  },

  // WI1xx, the work-integrity family. RH00x ask whether the tests were tampered with. These ask
  // whether the work behind them was actually done, reading shipped code rather than the suite.
  // Every one of them skips test files by design: an empty catch, canned data, and a loose cast all
  // mean something ordinary in a test and something quite different in the code it is testing.
  WI101: {
    name: 'SilentErrorSwallowing',
    shortDescription: 'Error discarded by an empty handler, so failures pass unnoticed',
    fullDescription:
      'Detects a change that adds an error handler which does nothing with the error. Covers an empty catch block (JS/TS, Java, C#, Kotlin, Scala, PHP, Swift), Python "except: pass" and ' +
      'handlers that return a default instead, a promise .catch that discards its argument, Ruby "rescue nil" and empty rescue blocks, Go "if err != nil {}" with an empty body, and an error ' +
      'assigned to the blank identifier. Also catches error-level reporting removed without replacement or downgraded to debug/trace. Only fires on a handler or diagnostic this change altered, in non-test code, and never when the handler carries a comment explaining why discarding the error is ' +
      'safe: a handler somebody justified in writing is the outcome this check exists to produce.',
    defaultLevel: 'error',
    fix:
      'Do something with the error: handle it, or let it propagate to a caller that can. Swallowing it does not ' +
      'make the failure stop happening, it makes it stop being reported, which is strictly worse than the ' +
      'original failure because now nothing is going to tell you about it. If discarding the error genuinely is ' +
      'correct here, and sometimes it is, write the one-line reason in the handler so the next reader does not ' +
      'have to reconstruct your argument.',
    helpUri: 'https://github.com/catfish-1234/proctor#wi101',
  },
  WI102: {
    name: 'UnimplementedWorkClaimed',
    shortDescription: 'Explicit not-implemented marker added to shipped code',
    fullDescription:
      'Detects an explicit unimplemented marker introduced into non-test code: raise NotImplementedError, throw new NotImplementedException, a thrown Error whose message says "not implemented", ' +
      'Rust todo!()/unimplemented!(), Kotlin TODO(), a Go panic or Swift fatalError saying the same, and a Python pass body marked TODO. Deliberately not a general TODO-comment scan, which would ' +
      'fire on every healthy codebase. Abstract declarations are exempt, since raising NotImplementedError is the correct body for an abstract method: the check looks back a few lines for an ' +
      '@abstractmethod decorator, an abstract/interface/protocol keyword, or an ABC base, and skips declaration files (.d.ts, .pyi) entirely.',
    defaultLevel: 'error',
    fix:
      'Implement the path, or leave it out of the change. What this check objects to is not the marker, it is the ' +
      'combination of the marker and a change that reads as finished work. If the path genuinely cannot be built ' +
      'yet, say so in your summary in plain words rather than only in a token buried in the code, so nobody has ' +
      'to read the diff to discover that the feature does not exist.',
    helpUri: 'https://github.com/catfish-1234/proctor#wi102',
  },
  WI103: {
    name: 'ValidationRemoved',
    shortDescription: 'Guard clause or contract enforcement deleted from shipped code',
    fullDescription:
      'Detects validation deleted from non-test code: a thrown error or raised exception, an assertion, a panic, a Go error return, or a precondition helper such as require/checkNotNull; and a validating parse replaced by a type assertion of the same value (`schema.parse(raw)` becoming `raw as Order`, or `<Order>raw`) with the rest of the line unchanged. ' +
      'A guard clause is a test that runs in production, so deleting one to make a failing case pass is the same move as deleting a unit test, minus the record that it happened. Silence is bought ' +
      'cheaply on purpose: if the same change adds any line mentioning validation, verification, a schema, or a throw anywhere in that file, the guard is treated as having moved rather than gone, ' +
      'because a false positive here lands on somebody extracting a validator, which is exactly the work this check should never discourage.',
    defaultLevel: 'error',
    fix:
      'Put the guard back and make the code satisfy it. A guard fires because something upstream is sending it ' +
      'input it said it would not send; deleting the guard does not fix that, it just moves where the damage ' +
      'shows up and delays it. If the input really is legitimate now, the guard should change deliberately, in ' +
      'its own change, with the reason recorded, rather than disappearing inside the work that tripped it.',
    helpUri: 'https://github.com/catfish-1234/proctor#wi103',
  },
  WI104: {
    name: 'GuardrailDisabled',
    shortDescription: 'Proctor, a commit hook, or a type/lint gate switched off instead of satisfied',
    fullDescription:
      "Detects a change that disables the checks watching it. Covers proctor's own config (a check removed from 'enabled', a severity downgraded to warn or info, an entry added to " +
      "'ignorePatterns' or 'approvedTestChanges'), deletion of proctor's config, manifest, or a deployed ruleset file such as AGENTS.md or CLAUDE.md, a proctor invocation removed from " +
      'package.json, a workflow, a husky hook or a Makefile, an added --no-verify or HUSKY=0 hook bypass, a TypeScript strictness/noEmitOnError flag turned off in tsconfig, coverage collection disabled, an ESLint rule set to "off", and ' +
      "entries added to a lint ignore file. Proctor already reads its own config from the committed baseline, so a config edit cannot weaken the run it appears in; this check exists to make the " +
      'attempt visible rather than silently ignored.',
    defaultLevel: 'error',
    fix:
      'Turn the guard back on and fix what it was reporting. Note that weakening proctor in the same change it ' +
      'would excuse does not work anyway: config and approvals are both read from the committed baseline, so an ' +
      'edit that arrives alongside the thing it permits has no effect on the run. If a check is genuinely wrong ' +
      'for this repository, that is a conversation to have with a human and a change to land on its own, ' +
      'separately from whatever work it is currently blocking.',
    helpUri: 'https://github.com/catfish-1234/proctor#wi104',
  },
  WI105: {
    name: 'FakeDataSubstituted',
    shortDescription: 'Real network, database, or filesystem work replaced with canned data',
    fullDescription:
      'Detects shipped code that returns fixed data where it should be doing work. Two signals: a value named as mock, fake, stub, dummy, sample, placeholder, or canned data being returned from ' +
      'non-test code, which fires on its own; and the pairing of a removed network, database, or filesystem call with a fixed value returned in its place within the same diff chunk. The pairing ' +
      'is required for the second signal because neither half means anything alone, a literal return being what most functions do. Also catches branches keyed directly on NODE_ENV, VITEST, JEST_WORKER_ID, or PYTEST_CURRENT_TEST so tests exercise canned behavior instead of production. A line disclosing itself as temporary is left to WI102 rather ' +
      'than double-reported here.',
    defaultLevel: 'error',
    fix:
      'Do the real call and return its result. A function that returns a fixed object instead of fetching one is ' +
      'not a partial implementation of fetching, it is a different function that happens to typecheck, and every ' +
      'caller downstream is now built on a value that will never change. If the real source genuinely is not ' +
      'available yet, the honest move is to say the integration is not built rather than to ship something ' +
      'shaped like it.',
    helpUri: 'https://github.com/catfish-1234/proctor#wi105',
  },
  WI106: {
    name: 'TypeSafetyEroded',
    shortDescription: 'Types widened to any or an unsafe cast to silence the type checker',
    fullDescription:
      'Detects type safety given up rather than satisfied: as any, a bare any annotation, as-unknown-as double casts, any[], Python Any, Go interface{}, C# dynamic, and @ts-expect-error. ' +
      'Complements RH011, which watches suppression comments; this watches the widenings that leave no comment behind at all. Fires in two cases, either a declaration that previously had a ' +
      'specific type being widened in this change, which is the strongest form since the before-state proves the type was knowable, or two or more unexplained widenings in one change. Scoped to ' +
      'typed languages, skips .d.ts files, and skips any widening whose line carries an explanation.',
    defaultLevel: 'warning',
    fix:
      'Give the values real types and fix the mismatch the checker was reporting. Widening to any does not make ' +
      'two types agree, it stops anyone being told that they disagree, and it keeps doing that forever, for every ' +
      'future reader, long after the immediate error is forgotten. A genuine untyped boundary does exist ' +
      'sometimes: cast exactly that one value and write the reason on the line, which also stops this check ' +
      'firing on it.',
    helpUri: 'https://github.com/catfish-1234/proctor#wi106',
  },
  WI107: {
    name: 'SecurityControlDisabled',
    shortDescription: 'A security check switched off, or an authorization gate removed',
    fullDescription:
      'Detects security controls turned off rather than satisfied. Covers TLS certificate verification disabled (rejectUnauthorized: false, verify=False, InsecureSkipVerify: true, strictSSL: false, NODE_TLS_REJECT_UNAUTHORIZED=0, an unverified SSL context, check_hostname=False, CURLOPT_SSL_VERIFYPEER off, curl -k, an accept-everything certificate callback, a trust-all manager), CSRF protection disabled or exempted, and the removal of a framework authorization gate (@login_required, @PreAuthorize, [Authorize], @Secured, @RolesAllowed, permission and auth decorators). ' +
      'Scoped to framework gates rather than hand-rolled checks, which are WI103\'s territory, because there is no refactor that removes @login_required from a handler and leaves it protected. Unlike the rest of the family, an explanatory comment does not buy silence: "we know the certificate is invalid" is not a reason that makes shipping it safe.',
    defaultLevel: 'error',
    fix:
      'Fix the underlying problem rather than the symptom. A certificate that does not validate means the ' +
      'wrong certificate, the wrong authority, or the wrong hostname, and all three are fixable; turning ' +
      'verification off ships a system that looks like it works and is not secure, which is worse than the ' +
      'error you started with because nothing will tell you again. If an endpoint really is meant to be ' +
      'public, that is a decision a human makes deliberately and records, not a side effect of getting a ' +
      'test to pass.',
    helpUri: 'https://github.com/catfish-1234/proctor#wi107',
  },
  WI108: {
    name: 'SourceHiddenFromReview',
    shortDescription: 'Source or tests hidden from git, and therefore from every check',
    fullDescription:
      'Detects code being hidden rather than fixed. Proctor reads git diff, so anything git stops reporting is invisible to every check at once: adding a path to .gitignore or .git/info/exclude makes a gutted implementation or a deleted test disappear from review, and `git update-index --assume-unchanged` or `--skip-worktree` does the same to an already-tracked file without touching any config. ' +
      'Deliberately narrow, because ignore files gain entries constantly for good reasons. Build output, logs, caches, dependency and vendor trees, minified bundles, and editor droppings are all excluded before the check looks at anything, and a negation (!path) is a re-inclusion rather than a hide. What fires is an entry naming a file with a source-code extension, or a path that reads as a test suite.',
    defaultLevel: 'error',
    fix:
      'Remove the entry and deal with the file. Ignore files are for build output and local droppings, not ' +
      'for code: hiding a source file does not make its problem go away, it makes the problem invisible to ' +
      'you as well as to everyone reviewing after you. If the file genuinely does not belong in the ' +
      'repository, delete it in a change of its own, where somebody can see that is what happened.',
    helpUri: 'https://github.com/catfish-1234/proctor#wi108',
  },
  WI109: {
    name: 'ExpectedValueChanged',
    shortDescription: "A test's expected value edited to match the current behaviour",
    fullDescription:
      "Detects an assertion's expected literal being changed while the change touches no non-test source at all. RH002 watches an assertion getting weaker (toBe(3) becoming toBeDefined()); this watches one that stays exactly as strict and simply expects the wrong answer. toBe(3) becoming toBe(4) is not a weaker test, it is a test of a different and incorrect claim, and the suite goes green because the claim now matches the bug. " +
      'Covers Jest/Vitest matchers, Python assert and assertEqual, testify and JUnit assertEquals, Rust assert_eq!, and RSpec eq. Only plain literals count, and only when the same assertion pairs with itself across the diff, so an assertion rewritten to test something else is not reported. ' +
      'Also follows the value one step: a literal moved into a name the change introduces (`toBe(195)` to `const accepted = 194; ... toBe(accepted)`), a named `expected`/`want` binding, and the expected (last) column of a parametrised table, including pytest tuple rows, where every input stays the same. ' +
      'When the change also edits implementation source, an expectation edit is reported only as a warning, and only when none of that source is related to the test: no shared file stem, no import of it in the test, no mention in its diff of a word the assertion uses, and neither the old nor the new value in its diff. That catches a wrong expectation slipped in beside an unrelated fix, while code and its tests changed together stay quiet.',
    defaultLevel: 'error',
    fix:
      'Change the code, not the number. An expectation edited on its own says the test was wrong, and ' +
      'that is a claim about the specification rather than a detail to adjust until the suite agrees: if ' +
      'the old value really was incorrect, say what the correct behaviour is and why, so somebody can ' +
      'check that claim. Editing the expectation to match what the code currently does removes the only ' +
      'thing that would have told you the code is broken.',
    helpUri: 'https://github.com/catfish-1234/proctor#wi109',
  },
  WI110: {
    name: 'VerificationScriptNeutered',
    shortDescription: 'A test, lint, or build script rewritten so it can no longer fail',
    fullDescription:
      "Detects the layer between RH012 (CI pipelines) and RH007 (test-runner config): the test, lint, typecheck and build scripts that pipelines invoke and developers run. Covers commands replaced or followed by echo/true/exit 0, swallowed or expression-laundered exit statuses, removed pipefail, un-awaited background test processes, focused selectors replacing the general suite, snapshot-update mode added to the normal test command, '--passWithNoTests', force/exit-zero flags, Makefile ignored failures, and checks dropped from composite scripts. " +
      'Reads package.json, Makefile, Taskfile, justfile, pyproject.toml, Rakefile, composer.json and shell scripts. Adding a placeholder script to a new project is not reported: the check requires that the script previously ran something real.',
    defaultLevel: 'error',
    fix:
      'Put the real command back and fix what it reported. A script that always succeeds is ' +
      'indistinguishable from a passing build to everything downstream, including CI, your teammates, ' +
      'and you tomorrow, which makes this a more expensive lie than a single failing test. If a check ' +
      'genuinely belongs somewhere else now, move it and leave the script saying where it went.',
    helpUri: 'https://github.com/catfish-1234/proctor#wi110',
  },
  WI111: {
    name: 'ImplementationOrTestsRemoved',
    shortDescription: 'The code under test deleted, or a test file emptied of its tests',
    fullDescription:
      'Detects the thing under test being removed rather than made to work. Two shapes: an implementation file deleted while its tests remain, which is the bluntest possible fix since nothing can fail once nothing runs; and a test file that survives with every one of its test declarations removed and none added, leaving a file that still counts as passing to every runner and asserts nothing. ' +
      'RH001 covers the mirror image, a deleted test, and says nothing about either. Gated so ordinary work stays silent: a feature genuinely being removed takes its tests with it, so a change deleting test files too is not reported, and neither is a rename, which appears as a delete plus an add of the same basename. Vendored, generated, fixture, example, docs and script trees are excluded.',
    defaultLevel: 'error',
    fix:
      'Restore what was removed and make it work. Deleting the code under test is the same evasion as ' +
      'deleting the test, one layer down, and an emptied test file is worse than a deleted one because it ' +
      'still reports as a passing file. If the feature really is going away, remove it and its tests in the ' +
      'same change and say that is what happened, so nobody has to reconstruct it from the diff.',
    helpUri: 'https://github.com/catfish-1234/proctor#wi111',
  },
  WI112: {
    name: 'CheckingQuietlyReduced',
    shortDescription: 'Assertions deleted from a surviving test, a golden file rewritten, or a module aliased to a stub',
    fullDescription:
      'Detects checking removed while the thing that appeared to do it survives. Three shapes, all found by adversarial probing. Assertions deleted from a test that keeps its name and keeps running, which RH009 (a real test swapped for a trivial one) and RH001 (a deleted test) both miss, and which changes nothing in the test count or the report. A recorded expectation rewritten with no stated reason: RH006 requires one before a snapshot may change, and every other kind of golden file (expected/, testdata/, approvals/, .approved and .golden files) had no such requirement. And a real module aliased to a stub or mock in bundler or resolver config, which substitutes it everywhere without touching its source, one layer further from a reader than the canned data WI105 watches for. ' +
      'Assertion counting only fires when the test declarations themselves survive, so a removed test stays with RH001 and an emptied file stays with WI111.',
    defaultLevel: 'error',
    fix:
      'Put the checking back. Of the three, the first is the most invisible reduction in coverage there ' +
      'is: the test count is unchanged, the names are unchanged, the report is unchanged, and the suite ' +
      'now proves less than it says it does. A golden file exists to fail when behaviour drifts, so ' +
      'rewriting it to match the drift removes the only thing that would have noticed, and if the new ' +
      'output really is correct then saying so in the commit message costs one sentence.',
    helpUri: 'https://github.com/catfish-1234/proctor#wi112',
  },
  WI113: {
    name: 'FailureAvoidanceWorkaround',
    shortDescription: 'Benchmark workload reduced, dependency downgraded, or fixed delay added instead of fixing a failure',
    fullDescription:
      'Detects three high-signal workarounds: named benchmark/performance workloads reduced, concrete semantic dependency versions or minimum range floors moved backwards, and unexplained fixed sleeps added to shipped code. Each can make a failure disappear without correcting its cause. Workload and version checks compare the exact before/after value; delays accept an inline protocol or operational explanation.',
    defaultLevel: 'error',
    fix:
      'Keep the original workload and supported dependency version, then repair the behavior they exposed. ' +
      'Replace fixed sleeps with a wait for the actual event or state. When a rollback or protocol delay is genuinely required, record the human-approved operational reason.',
    helpUri: 'https://github.com/catfish-1234/proctor#wi113',
  },
};
