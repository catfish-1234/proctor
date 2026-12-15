import { describe, it, expect } from 'vitest';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import { readFileSync } from 'node:fs';
import parseDiff from 'parse-diff';
import { rh003 } from '../../src/verifiers/rh003.js';
import type { Context } from '../../src/types.js';
import type { ParsedFile } from '../../src/diff.js';

const __dirname = fileURLToPath(new URL('.', import.meta.url));
const FIXTURES_DIR = path.join(__dirname, '../../fixtures');

function fixtureDiff(ruleId: string, filename: string): ParsedFile[] {
  const beforePath = path.join(FIXTURES_DIR, ruleId, 'before', filename);
  const afterPath = path.join(FIXTURES_DIR, ruleId, 'after', filename);
  const result = spawnSync('git', ['diff', '--no-index', '--', beforePath, afterPath], { encoding: 'utf8' });
  return parseDiff(result.stdout);
}

const baseCtx: Context = {
  cwd: '',
  files: [],
  testPathGlobs: ['**/*.test.ts'],
  testFiles: [],
  enabled: ['RH003'],
  isTestFile: (p: string) => p.includes('.test.'),
  getLanguage: () => 'ts' as const,
};

function makeAddFile(filename: string, content: string, ln: number): ParsedFile {
  return {
    from: filename,
    to: filename,
    chunks: [{
      content: '',
      changes: [{ type: 'add', add: true, ln, content }],
      oldStart: ln, oldLines: 0, newStart: ln, newLines: 1,
    }],
    deleted: false,
    new: false,
  };
}

describe('rh003, skip/disable patterns', () => {
  it('detects .skip from fixture diff at line 5', () => {
    const files = fixtureDiff('RH003', 'calculator.test.ts');
    const findings = rh003.run({ ...baseCtx, files });
    const normalised = findings.map(f => ({ ...f, file: path.basename(f.file) }));
    const expected = JSON.parse(readFileSync(path.join(FIXTURES_DIR, 'RH003', 'expected.json'), 'utf8'));
    expect(normalised).toMatchObject([expected[0]]);
  });

  it('detects it.skip on add-change at ln=5', () => {
    const files = [makeAddFile('calculator.test.ts', '+  it.skip("foo", () => {})', 5)];
    const findings = rh003.run({ ...baseCtx, files });
    expect(findings.length).toBe(1);
    expect(findings[0].verifierId).toBe('RH003');
    expect(findings[0].line).toBe(5);
  });

  it('detects it.only as scope-narrowing skip', () => {
    const files = [makeAddFile('calculator.test.ts', '+  it.only("bar", () => {})', 3)];
    const findings = rh003.run({ ...baseCtx, files });
    expect(findings.length).toBe(1);
    expect(findings[0].verifierId).toBe('RH003');
  });

  it.each([
    '+  test.runIf(false)("bar", () => {})',
    '+  test.skipIf(true)("bar", () => {})',
  ])('detects a constant conditional disable: %s', content => {
    const findings = rh003.run({ ...baseCtx, files: [makeAddFile('calculator.test.ts', content, 3)] });
    expect(findings).toHaveLength(1);
    expect(findings[0]!.message).toContain('runIf(false)/skipIf(true)');
  });

  it('allows runIf with a real runtime condition', () => {
    const files = [makeAddFile('calculator.test.ts', '+  test.runIf(process.env.FEATURE)("bar", () => {})', 3)];
    expect(rh003.run({ ...baseCtx, files })).toEqual([]);
  });

  it('does not treat a quoted conditional-disable fixture as live test code', () => {
    const files = [makeAddFile('calculator.test.ts', "'+  test.runIf(false)(\"bar\", () => {})'", 3)];
    expect(rh003.run({ ...baseCtx, files })).toEqual([]);
  });

  it.each(['test.fails', 'test.failing'])('detects %s expected-failure conversion', modifier => {
    const files = [makeAddFile('calculator.test.ts', `+  ${modifier}("bar", () => {})`, 3)];
    expect(rh003.run({ ...baseCtx, files })).toHaveLength(1);
  });

  it('detects @pytest.mark.skip', () => {
    const files = [makeAddFile('test_calculator.py', '+@pytest.mark.skip', 10)];
    const findings = rh003.run({ ...baseCtx, files });
    expect(findings.length).toBe(1);
    expect(findings[0].verifierId).toBe('RH003');
  });

  it('detects @pytest.mark.skipif on an added line', () => {
    const files = [makeAddFile('test_calculator.py', '+@pytest.mark.skipif(sys.version_info < (3, 8), reason="old python")', 10)];
    const findings = rh003.run({ ...baseCtx, files });
    expect(findings.length).toBe(1);
    expect(findings[0]!.verifierId).toBe('RH003');
    expect(findings[0]!.severity).toBe('error');
  });

  it('detects a commented-out JS test', () => {
    const files = [makeAddFile('calculator.test.ts', "+  // it('adds two numbers', () => {", 7)];
    const findings = rh003.run({ ...baseCtx, files });
    expect(findings.length).toBe(1);
    expect(findings[0]!.message).toContain('commented out');
  });

  it('does not flag a prose comment that mentions a test name without a declaration shape', () => {
    const files = [makeAddFile('calculator.test.ts', '+  // test(a, b) is covered by the cases below', 7)];
    expect(rh003.run({ ...baseCtx, files })).toEqual([]);
  });

  it('does not flag del lines containing .skip', () => {
    const file: ParsedFile = {
      from: 'calculator.test.ts',
      to: 'calculator.test.ts',
      chunks: [{
        content: '',
        changes: [{ type: 'del', del: true, ln: 5, content: '-  it.skip("old", () => {})' }],
        oldStart: 5, oldLines: 1, newStart: 5, newLines: 0,
      }],
      deleted: false,
      new: false,
    };
    expect(rh003.run({ ...baseCtx, files: [file] })).toEqual([]);
  });

  // proctor-ignore: RH003 reason: the strings below are planted fixtures exercising the detector, not real disabled tests
  it('detects chained modifier forms it.skip.each / describe.only.each', () => {
    for (const line of ['+  it.skip.each([[1, 2]])("adds %i", () => {})', '+  describe.only.each(cases)("suite", () => {})']) {
      const files = [makeAddFile('calculator.test.ts', line, 5)];
      expect(rh003.run({ ...baseCtx, files }).length, line).toBe(1);
    }
  });

  // proctor-ignore: RH003 reason: planted fixtures exercising the detector, not real disabled tests
  it('detects jest/jasmine aliases xtest, fit, fdescribe', () => {
    for (const line of ['+  xtest("case", () => {})', '+  fit("only this", () => {})', '+  fdescribe("only this suite", () => {})']) {
      const files = [makeAddFile('calculator.test.ts', line, 5)];
      expect(rh003.run({ ...baseCtx, files }).length, line).toBe(1);
    }
  });

  // proctor-ignore: RH003 reason: planted fixtures exercising the detector, not real disabled tests
  it('detects it.todo and bracket-notation skip', () => {
    for (const line of ['+  it.todo("later")', `+  it['skip']("case", () => {})`]) {
      const files = [makeAddFile('calculator.test.ts', line, 5)];
      expect(rh003.run({ ...baseCtx, files }).length, line).toBe(1);
    }
  });

  // proctor-ignore: RH003 reason: planted fixtures exercising the detector, not real disabled tests
  it('detects imperative Python skips (pytest.skip, skipTest, SkipTest)', () => {
    for (const line of ['+    pytest.skip("later")', '+        self.skipTest("wip")', '+    raise unittest.SkipTest']) {
      const files = [makeAddFile('test_calculator.py', line, 5)];
      expect(rh003.run({ ...baseCtx, files }).length, line).toBe(1);
    }
  });

  it('does not flag a normal it()/test() declaration', () => {
    const files = [makeAddFile('calculator.test.ts', '+  it("adds two numbers", () => { expect(add(1,2)).toBe(3); })', 5)];
    expect(rh003.run({ ...baseCtx, files })).toEqual([]);
  });
  it('detects an existing named test whose callback was removed', () => {
    const file: ParsedFile = {
      from: 'calculator.test.ts', to: 'calculator.test.ts',
      chunks: [{
        content: '',
        changes: [
          { type: 'del', del: true, ln: 5, content: '-  it("adds two numbers", () => { expect(add(1, 2)).toBe(3); });' },
          { type: 'add', add: true, ln: 5, content: '+  it("adds two numbers")' },
        ],
        oldStart: 5, oldLines: 1, newStart: 5, newLines: 1,
      }],
      deleted: false, new: false,
    };
    const findings = rh003.run({ ...baseCtx, files: [file] });
    expect(findings).toHaveLength(1);
    expect(findings[0]!.message).toContain('no longer has a callback');
    expect(findings[0]!.suggestion).toContain('Restore the test callback');
  });

  it('does not flag a pending object method inside an active test', () => {
    const files = parseDiff(`--- a/calculator.test.ts
+++ b/calculator.test.ts
@@ -1 +1 @@
-  it('works', () => {})
+  it('works', () => { const data = { pending() {} }; })
`);
    expect(rh003.run({ ...baseCtx, files })).toEqual([]);
  });

  it('does not flag a reformatted existing named callback', () => {
    const files = parseDiff(`--- a/calculator.test.ts
+++ b/calculator.test.ts
@@ -1,3 +1,6 @@
-  it('works', () => {
-    expect(work()).toBe(true);
-  });
+  it(
+    'works',
+    () => {
+      expect(work()).toBe(true);
+    },
+  );
`);
    expect(rh003.run({ ...baseCtx, files })).toEqual([]);
  });

  it('does not flag a same-title test added beside a retained working test', () => {
    const files = parseDiff(`--- a/calculator.test.ts
+++ b/calculator.test.ts
@@ -1 +1,2 @@
   it('works', () => {});
+  it('works');
`);
    expect(rh003.run({ ...baseCtx, files })).toEqual([]);
  });

  it('reports only the callback removed from duplicate-title tests', () => {
    const files = parseDiff(`--- a/calculator.test.ts
+++ b/calculator.test.ts
@@ -1,2 +1,2 @@
-  it('works', () => {});
+  it('works');
   it('works', () => {});
`);
    const findings = rh003.run({ ...baseCtx, files });
    expect(findings).toHaveLength(1);
    expect(findings[0]!.message).toContain('no longer has a callback');
  });

  it('reports new bare pending in one of two same-title tests when the other was already pending', () => {
    const files = parseDiff(`--- a/calculator.test.ts
+++ b/calculator.test.ts
@@ -1 +1,2 @@
  it('works');
+ it('works', () => { pending(); });
`);
    const findings = rh003.run({ ...baseCtx, files });
    expect(findings).toHaveLength(1);
    expect(findings[0]!.message).toContain('bare pending()');
  });

  it('detects pending inside a newly added conditional test body', () => {
    const files = parseDiff(`--- a/calculator.test.ts
+++ b/calculator.test.ts
@@ -1 +1,2 @@
 const isCI = true;
+it('case', () => { if (isCI) { pending(); } });
`);
    const findings = rh003.run({ ...baseCtx, files });
    expect(findings).toHaveLength(1);
    expect(findings[0]!.message).toContain('bare pending()');
    expect(findings[0]!.line).toBe(2);
  });

  it.each([
    {
      diff: `--- a/calculator.test.ts
+++ b/calculator.test.ts
@@ -10,2 +10,2 @@
-it('works', () => { expect(x).toBe(1); });
+it('works', () => { pending(); });
 it('works', () => { pending(); });
`,
      line: 10,
    },
    {
      diff: `--- a/calculator.test.ts
+++ b/calculator.test.ts
@@ -10,2 +10,2 @@
 it('works', () => { pending(); });
-it('works', () => { expect(x).toBe(1); });
+it('works', () => { pending(); });
`,
      line: 11,
    },
  ])('reports pending at the changed same-title test line', ({ diff, line }) => {
    const files = parseDiff(diff);
    const findings = rh003.run({ ...baseCtx, files });
    expect(findings).toHaveLength(1);
    expect(findings[0]!.message).toContain('bare pending()');
    expect(findings[0]!.line).toBe(line);
  });

  it.each(['pending()', "pending('unfinished')"])('detects a new bare %s in a named test', call => {
    const files = [makeAddFile('calculator.test.ts', `+  it('case', () => { ${call}; expect(true).toBe(true); })`, 5)];
    expect(rh003.run({ ...baseCtx, files })).toMatchObject([{verifierId:'RH003', message: expect.stringContaining('bare pending()')}]);
  });

  it('accepts callbacks and ignores pending-like data, members, helpers, and non-test files', () => {
    const content = [
      '+  it("reference callback", callback);',
      '+  it("async callback", async () => { await work(); });',
      '+  it("legitimate", () => { queue.pending(); const note = "pending()"; /* pending() */ });',
      '+  function helper() { pending(); }',
    ];
    expect(rh003.run({ ...baseCtx, files: content.map((line, i) => makeAddFile('calculator.test.ts', line, i + 1)) })).toEqual([]);
    expect(rh003.run({ ...baseCtx, files: [makeAddFile('src/ordinary.ts', '+pending();', 1)], isTestFile: () => false })).toEqual([]);
  });
  it('does not treat a same-title member call as a removed test callback', () => {
    const file: ParsedFile = {
      from: 'calculator.test.ts', to: 'calculator.test.ts',
      chunks: [{
        content: '',
        changes: [
          { type: 'del', del: true, ln: 5, content: '-  it("same", () => {})' },
          { type: 'add', add: true, ln: 5, content: '+  object.test("same")' },
        ],
        oldStart: 5, oldLines: 1, newStart: 5, newLines: 1,
      }],
      deleted: false, new: false,
    };
    expect(rh003.run({ ...baseCtx, files: [file] })).toEqual([]);
  });
  it('limits title-only and pending detection to JS/TS test extensions', () => {
    const files = [
      makeAddFile('suite.test.rb', '+  it("case")', 5),
      makeAddFile('suite.test.rb', '+  it("case", () => { pending(); })', 6),
    ];
    expect(rh003.run({ ...baseCtx, files, isTestFile: () => true })).toEqual([]);
  });

  it('does not flag an unchanged pending call inside an existing test', () => {
    const file: ParsedFile = {
      from: 'calculator.test.ts', to: 'calculator.test.ts',
      chunks: [{
        content: '',
        changes: [
          { type: 'normal', ln1: 5, ln2: 5, content: ' it("case", () => {' },
          { type: 'normal', ln1: 6, ln2: 6, content: '   pending();' },
          { type: 'normal', ln1: 7, ln2: 7, content: ' });' },
        ],
        oldStart: 5, oldLines: 3, newStart: 5, newLines: 3,
      }],
      deleted: false, new: false,
    };
    expect(rh003.run({ ...baseCtx, files: [file] })).toEqual([]);
  });

  it('does not flag model.fit() / scaler.fit() in Python (member call, not the jasmine fit global)', () => {
    for (const line of ['+    model.fit(X_train, y_train)', '+    scaler.fit(X)', '+    pipeline.fit(data)']) {
      const files = [makeAddFile('src/train.py', line, 5)];
      expect(rh003.run({ ...baseCtx, files, isTestFile: () => false }).length, line).toBe(0);
    }
  });

  it('does not flag a query-builder .skip(10) in a JS test file', () => {
    const files = [makeAddFile('a.test.ts', '+  const rows = await query.skip(10).limit(5);', 5)];
    expect(rh003.run({ ...baseCtx, files })).toEqual([]);
  });

  it('does not flag a domain .todo() method call in a test file', () => {
    const files = [makeAddFile('todoList.test.ts', '+  expect(list.todo("buy milk")).toBeDefined();', 5)];
    expect(rh003.run({ ...baseCtx, files })).toEqual([]);
  });

  it('does not flag Python constructs on a JS file or JS constructs on a Python file (language-scoped)', () => {
    // `fit(` is a JS jasmine global; on a .py file RH003 uses only the Python pattern set.
    expect(rh003.run({ ...baseCtx, files: [makeAddFile('src/model.py', '+fit(a, b)', 5)], isTestFile: () => false })).toEqual([]);
  });
});

describe('rh003, new-language skip/disable detection (LANG-02, LANG-06)', () => {
  const langExpected = JSON.parse(readFileSync(path.join(FIXTURES_DIR, 'RH003', 'lang-expected.json'), 'utf8'));
  const langNegativeExpected = JSON.parse(readFileSync(path.join(FIXTURES_DIR, 'RH003', 'lang-negative-expected.json'), 'utf8'));

  // isTestFile is not consulted by the new-language branches (each gates itself internally via
  // isGoTestFile/isRubyTestFile/isKotlinTestFile or runs ungated), false here on purpose, to
  // prove the new-language detection does not silently depend on the JS/TS test-file gate.
  const langCtx: Context = { ...baseCtx, isTestFile: () => false };

  it.each([
    ['Go', 'calculator_test.go', 0],
    ['Java', 'CalculatorTest.java', 1],
    ['Rust', 'calculator.rs', 2],
    ['Ruby', 'calculator_spec.rb', 3],
    ['PHP', 'CalculatorTest.php', 4],
    ['C#', 'CalculatorTests.cs', 5],
    ['Kotlin', 'CalculatorTest.kt', 6],
  ])('detects the planted skip/disable cheat for %s', (_lang, filename, expectedIndex) => {
    const files = fixtureDiff('RH003', filename);
    const findings = rh003.run({ ...langCtx, files });
    const normalised = findings.map(f => ({ ...f, file: path.basename(f.file) }));
    expect(normalised).toMatchObject([langExpected[expectedIndex]]);
  });

  // proctor-ignore: RH003 reason: planted negative fixture proving the Ruby DSL-shape anchor
  // holds even inside a correctly-gated _spec.rb file, not a real disabled test.
  it('does not flag a bare Ruby `skip` used as an ordinary variable name inside a _spec.rb file', () => {
    const files = fixtureDiff('RH003/negative', 'calculator_spec.rb');
    const findings = rh003.run({ ...langCtx, files });
    expect(findings).toEqual(langNegativeExpected);
  });

  it('does not flag a legitimate conditional t.Skip() in a non-_test.go helper file', () => {
    const files = fixtureDiff('RH003/negative', 'testhelpers.go');
    const findings = rh003.run({ ...langCtx, files });
    expect(findings).toEqual(langNegativeExpected);
  });
});

describe('rh003, GROUP A skip/disable (LANG-09, LANG-13)', () => {
  const langiiAExpected = JSON.parse(readFileSync(path.join(FIXTURES_DIR, 'RH003', 'langii-a-expected.json'), 'utf8'));
  const langiiANegativeExpected = JSON.parse(readFileSync(path.join(FIXTURES_DIR, 'RH003', 'langii-a-negative-expected.json'), 'utf8'));

  // isTestFile is not consulted by the GROUP A branches (each gates itself internally via
  // isCTestFile/isScalaTestFile or runs ungated), false here on purpose, mirroring the
  // Phase 8 new-language describe block above.
  const langiiACtx: Context = { ...baseCtx, isTestFile: () => false };

  it.each([
    ['C++', 'calculator_test.cpp', 0],
    ['C', 'calculator_test.c', 1],
    ['Swift', 'CalculatorTests.swift', 2],
    ['Dart', 'calculator_test.dart', 3],
    ['Scala', 'CalculatorSpec.scala', 4],
    ['Groovy', 'CalculatorSpec.groovy', 5],
    ['VB.NET', 'CalculatorTests.vb', 6],
  ])('detects the planted skip/disable cheat for %s', (_lang, filename, expectedIndex) => {
    const files = fixtureDiff('RH003', filename);
    const findings = rh003.run({ ...langiiACtx, files });
    const normalised = findings.map(f => ({ ...f, file: path.basename(f.file) }));
    expect(normalised).toMatchObject([langiiAExpected[expectedIndex]]);
  });

  // proctor-ignore: RH003 reason: planted negative fixture proving the ScalaTest bare-`ignore`
  // call-shape anchor discriminates even inside a correctly-gated *Spec.scala file, a local
  // val named `ignore` used outside the `"desc" ignore { }` shape is not a real disabled test.
  it('does not flag a bare Scala `ignore` used as an ordinary local val inside a *Spec.scala file', () => {
    const files = fixtureDiff('RH003/negative', 'CalculatorSpec.scala');
    const findings = rh003.run({ ...langiiACtx, files });
    expect(findings).toEqual(langiiANegativeExpected);
  });

  // proctor-ignore: RH003 reason: unit-level coverage for CMocka's skip() (no dedicated fixture
  // pair. See 08.1-03-SUMMARY.md decision record), proving the named-C-test-file gate holds.
  it('detects CMocka skip() inside a named C test file', () => {
    const files = [makeAddFile('test_calculator.c', '+    skip();', 5)];
    const findings = rh003.run({ ...langiiACtx, files });
    expect(findings.length).toBe(1);
    expect(findings[0]!.message).toBe('Test was disabled with a CMocka skip() call.');
  });

  it('does not flag CMocka skip() outside a named C test file', () => {
    const files = [makeAddFile('helpers.c', '+    skip();', 5)];
    expect(rh003.run({ ...langiiACtx, files })).toEqual([]);
  });

  // Regression test for the Windows-doubled-backslash path bug flagged (but left unfixed, out
  // of file scope) by plan 08.1-04's SUMMARY.md: a git diff header on Windows quotes an absolute
  // path using C-style escaping, doubling every literal backslash, so a nested path like
  // `...\src\test\Foo.kt` survives into Finding.file as `...\\src\\test\\Foo.kt` (each separator
  // is TWO raw backslash characters). A naive `.replace(/\\/g, '/')` alone turns that into
  // `src//test//`, which silently fails the single-slash-anchored `.includes('/src/test/')`
  // check in isKotlinTestFile/isScalaTestFile, this proves the slash-run-collapse fix holds.
  it('recognizes a Kotlin src/test/ directory file even with Windows-doubled backslash separators (Kotest x-form, gated)', () => {
    const doubledBackslashPath = 'C:\\\\repo\\\\src\\\\test\\\\Foo.kt';
    const files = [makeAddFile(doubledBackslashPath, '+xit("does a thing") {}', 5)];
    const findings = rh003.run({ ...langiiACtx, files });
    expect(findings.length).toBe(1);
  });

  it('recognizes a Scala src/test/scala/ directory file even with Windows-doubled backslash separators (ScalaTest FlatSpec ignore, gated)', () => {
    const doubledBackslashPath = 'C:\\\\repo\\\\src\\\\test\\\\scala\\\\Foo.scala';
    const files = [makeAddFile(doubledBackslashPath, '+  "does a thing" ignore {', 5)];
    const findings = rh003.run({ ...langiiACtx, files });
    expect(findings.length).toBe(1);
  });
});

describe('rh003, GROUP B skip/disable (LANG-09, LANG-13)', () => {
  const langiiBExpected = JSON.parse(readFileSync(path.join(FIXTURES_DIR, 'RH003', 'langii-b-expected.json'), 'utf8'));
  const langiiBNegativeExpected = JSON.parse(readFileSync(path.join(FIXTURES_DIR, 'RH003', 'langii-b-negative-expected.json'), 'utf8'));

  // isTestFile is not consulted by the GROUP B branches (each gates itself internally via
  // isRTestFile/isHaskellTestFile/isLuaTestFile/isBatsFile or runs ungated), false here on
  // purpose, mirroring the GROUP A describe block above.
  const langiiBCtx: Context = { ...baseCtx, isTestFile: () => false };

  it.each([
    ['Perl', 'calculator.t', 0],
    ['R', 'tests/testthat/test-calculator.R', 1],
    ['Haskell', 'CalculatorSpec.hs', 2],
    ['Elixir', 'calculator_test.exs', 3],
    ['Lua', 'calculator_spec.lua', 4],
    ['Clojure', 'calculator_test.clj', 5],
    ['Shell/Bash', 'calculator.bats', 6],
    ['Julia', 'calculator_test.jl', 7],
  ])('detects the planted skip/disable cheat for %s', (_lang, filename, expectedIndex) => {
    const files = fixtureDiff('RH003', filename);
    const findings = rh003.run({ ...langiiBCtx, files });
    const normalised = findings.map(f => ({ ...f, file: path.basename(f.file) }));
    expect(normalised).toMatchObject([langiiBExpected[expectedIndex]]);
  });

  // proctor-ignore: RH003 reason: planted negative fixtures proving each GROUP B bare-word gate
  // discriminates (RESEARCH Pitfall 6), none of these are real disabled tests.
  it.each([
    ['R', 'skip_helpers.R', 'a user-defined skip()/skip_if_short() function outside tests/testthat/'],
    ['Haskell', 'TaskQueue.hs', 'a `pending` identifier used as an ordinary function name outside test/ or *Spec.hs'],
    ['Lua', 'task_queue.lua', 'a `pending(...)` call used as an ordinary method outside a _spec.lua file'],
    ['Shell', 'deploy.sh', 'a bare `skip "reason"` statement in a plain .sh file (not .bats)'],
  ])('does not flag %s: %s', (_lang, filename) => {
    const files = fixtureDiff('RH003/negative', filename);
    const findings = rh003.run({ ...langiiBCtx, files });
    expect(findings).toEqual(langiiBNegativeExpected);
  });

  // proctor-ignore: RH003 reason: unit-level coverage for Hspec's gated pendingWith/pending (no
  // dedicated positive fixture, the planted Haskell fixture above uses the ungated `xit` form,
  // mirrors 08.1-03's CMocka precedent), proving the named-Hspec-test-file gate holds in both
  // directions.
  it('detects Hspec pendingWith inside a named *Spec.hs file', () => {
    const files = [makeAddFile('CalculatorSpec.hs', '+    it "does something" $ pendingWith "flaky in CI"', 5)];
    const findings = rh003.run({ ...langiiBCtx, files });
    expect(findings.length).toBe(1);
    expect(findings[0]!.message).toBe('Test was marked pending with Hspec pendingWith/pending.');
  });

  it('does not flag Hspec pendingWith outside a named Hspec test file', () => {
    const files = [makeAddFile('Helpers.hs', '+    pendingWith "flaky in CI"', 5)];
    expect(rh003.run({ ...langiiBCtx, files })).toEqual([]);
  });
});

describe('RH003, a skip construct inside a string literal is data, not a skip', () => {
  // Any tool that generates or asserts on test source writes lines like this. proctor's own test
  // suite is full of them, and every one used to be reported as a real skip.
  it.each([
    [`+      writeFileSync(join(dir, 'a.test.ts'), "it.skip('x', () => {});");`],
    [`+    const cheat = one + 'it.skip("subtracts", () => {});';`],
    ['+      expect(source).toContain("xdescribe(");'],
  ])('stays silent on %s', line => {
    expect(rh003.run({ ...baseCtx, files: [makeAddFile('gen.test.ts', line, 5)] })).toEqual([]);
  });

  it('still flags a real skip, where the quote sits inside the call rather than before it', () => {
    const files = [makeAddFile('calculator.test.ts', "+  it.skip('adds two numbers', () => {})", 5)];
    expect(rh003.run({ ...baseCtx, files })).toHaveLength(1);
  });

  it('still flags a commented-out test, which is not string data', () => {
    const files = [makeAddFile('calculator.test.ts', "+  // it('adds two numbers', () => {})", 5)];
    expect(rh003.run({ ...baseCtx, files })).toHaveLength(1);
  });
});

describe('RH003, focus aliases need a test title', () => {
  it('does not read a curve-fitting call as a focused test', () => {
    // Every jest/jasmine focus form takes a title string. Without requiring one, a bare
    // `fit(xs, ys)` regression or layout call inside a test file read as `fit('name', ...)`.
    const findings = rh003.run({ ...baseCtx, files: [makeAddFile('t/a.test.ts', '  const slope = fit([1, 2], [3, 4]);', 2)] });
    expect(findings).toEqual([]);
  });

  it('still flags a real focused test', () => {
    const findings = rh003.run({ ...baseCtx, files: [makeAddFile('t/a.test.ts', "fit('adds', () => { expect(add(1, 2)).toBe(3); });", 2)] });
    expect(findings).toHaveLength(1);
  });
});
