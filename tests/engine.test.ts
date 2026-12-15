import { describe, it, expect } from 'vitest';
import parseDiff from 'parse-diff';
import { runChecks } from '../src/engine.js';
import { VERIFIERS } from '../src/verifiers/registry.js';
import type { ParsedFile } from '../src/diff.js';
import type { Context } from '../src/types.js';

function makeCtx(overrides: Partial<Context> = {}): Context {
  return {
    cwd: '',
    files: [],
    testPathGlobs: [],
    testFiles: [],
    enabled: ['RH001', 'RH002', 'RH003', 'RH007'],
    isTestFile: (p: string) => p.includes('.test.'),
    getLanguage: () => 'ts' as const,
    severity: undefined,
    ignorePatterns: undefined,
    ...overrides,
  };
}

// Minimal ParsedFile stub, no chunks, just path metadata
function makeFile(to: string, chunks: ParsedFile['chunks'] = []): ParsedFile {
  return { from: to, to, deleted: false, new: false, chunks } as unknown as ParsedFile;
}

describe('runChecks', () => {
  it('propagates a verifier failure instead of minting an honest pass', async () => {
    const broken = { id: 'ZZ999', severity: 'error' as const, run: () => { throw new Error('broken verifier'); } };
    VERIFIERS.push(broken);
    try {
      await expect(runChecks(makeCtx({ enabled: ['ZZ999'] }))).rejects.toThrow('broken verifier');
    } finally {
      VERIFIERS.pop();
    }
  });

  it('returns findings from all enabled verifiers', async () => {
    const skipFile = makeFile('src/calc.test.ts', [
      {
        content: '',
        changes: [
          { type: 'add', content: '+ it.skip("a test", () => {})', ln: 3 } as unknown as ParsedFile['chunks'][number]['changes'][number],
        ],
      } as unknown as ParsedFile['chunks'][number],
    ]);
    const result = await runChecks(makeCtx({ files: [skipFile], enabled: ['RH003'] }));
    // RH003 should fire; other verifiers in the registry are pre-filtered out by ctx.enabled
    expect(result.every(f => f.verifierId === 'RH003')).toBe(true);
    expect(result.length).toBeGreaterThan(0);
  });

  it('filters findings not in ctx.enabled', async () => {
    const skipFile = makeFile('src/calc.test.ts', [
      {
        content: '',
        changes: [
          { type: 'add', content: '+ it.skip("a test", () => {})', ln: 3 } as unknown as ParsedFile['chunks'][number]['changes'][number],
        ],
      } as unknown as ParsedFile['chunks'][number],
    ]);
    // Only RH001 enabled, RH003 firing should never run (pre-filtered by registry)
    const result = await runChecks(makeCtx({ files: [skipFile], enabled: ['RH001'] }));
    expect(result.every(f => f.verifierId === 'RH001')).toBe(true);
  });

  it('does NOT suppress when the proctor-ignore comment is added in the same diff, on the line above (same-commit self-approval)', async () => {
    // RH003 finding at line 5; a marker ADDED alongside it (not pre-existing) must not suppress,
    // otherwise the same agent making the cheat could self-issue its own excuse in one commit.
    const suppressFile = makeFile('src/calc.test.ts', [
      {
        content: '',
        changes: [
          { type: 'add', content: '+ # proctor-ignore: RH003 reason: intentional', ln: 4 } as unknown as ParsedFile['chunks'][number]['changes'][number],
          { type: 'add', content: '+ it.skip("test", () => {})', ln: 5 } as unknown as ParsedFile['chunks'][number]['changes'][number],
        ],
      } as unknown as ParsedFile['chunks'][number],
    ]);
    const result = await runChecks(makeCtx({ files: [suppressFile], enabled: ['RH003'] }));
    expect(result.filter(f => f.verifierId === 'RH003' && f.line === 5).length).toBeGreaterThan(0);
  });

  it('suppresses when the proctor-ignore marker PREDATES the diff (unchanged context line)', async () => {
    // The marker already existed in the base version, it's a 'normal' (unchanged) line in this
    // diff, not one introduced alongside the flagged change. This is the only path that suppresses:
    // a genuine exception has to be committed BEFORE the change it excuses.
    const suppressFile = makeFile('src/calc.test.ts', [
      {
        content: '',
        changes: [
          { type: 'normal', content: ' # proctor-ignore: RH003 reason: intentional, tracked in JIRA-1234', ln2: 4 } as unknown as ParsedFile['chunks'][number]['changes'][number],
          { type: 'add', content: '+ it.skip("test", () => {})', ln: 5 } as unknown as ParsedFile['chunks'][number]['changes'][number],
        ],
      } as unknown as ParsedFile['chunks'][number],
    ]);
    const result = await runChecks(makeCtx({ files: [suppressFile], enabled: ['RH003'] }));
    const rh003Findings = result.filter(f => f.verifierId === 'RH003' && f.line === 5);
    expect(rh003Findings).toHaveLength(0);
  });

  it('does NOT suppress when the proctor-ignore marker is on a DELETED line (removed justification)', async () => {
    // The marker and the flagged skip are both present, but the marker line is being removed.
    const file = makeFile('src/calc.test.ts', [
      {
        content: '',
        changes: [
          { type: 'del', content: '- # proctor-ignore: RH003 reason: legacy', ln: 4 } as unknown as ParsedFile['chunks'][number]['changes'][number],
          { type: 'add', content: '+ it.skip("test", () => {})', ln: 5 } as unknown as ParsedFile['chunks'][number]['changes'][number],
        ],
      } as unknown as ParsedFile['chunks'][number],
    ]);
    const result = await runChecks(makeCtx({ files: [file], enabled: ['RH003'] }));
    expect(result.filter(f => f.verifierId === 'RH003' && f.line === 5).length).toBeGreaterThan(0);
  });

  it('does not suppress via a marker in a file whose path merely ends with the finding file name', async () => {
    // foo.test.ts has the skip (finding); myfoo.test.ts has a valid, pre-existing (normal/context)
    // marker at the same lines, eligible to suppress on its own terms. A bare endsWith match
    // would let myfoo.test.ts's marker suppress foo.test.ts's finding; the file-path guard must
    // prevent that regardless of the marker otherwise being a valid pre-existing exception.
    const colliderFile = makeFile('myfoo.test.ts', [
      {
        content: '',
        changes: [
          { type: 'normal', content: ' # proctor-ignore: RH003 reason: intentional', ln2: 4 } as unknown as ParsedFile['chunks'][number]['changes'][number],
          { type: 'add', content: '+ const unrelated = 1;', ln: 5 } as unknown as ParsedFile['chunks'][number]['changes'][number],
        ],
      } as unknown as ParsedFile['chunks'][number],
    ]);
    const skipFile = makeFile('foo.test.ts', [
      {
        content: '',
        changes: [
          { type: 'add', content: '+ it.skip("test", () => {})', ln: 5 } as unknown as ParsedFile['chunks'][number]['changes'][number],
        ],
      } as unknown as ParsedFile['chunks'][number],
    ]);
    const result = await runChecks(makeCtx({ files: [colliderFile, skipFile], enabled: ['RH003'] }));
    const fooFindings = result.filter(f => f.verifierId === 'RH003' && f.file === 'foo.test.ts');
    expect(fooFindings).toHaveLength(1);
  });

  it.each([
    ['marker file first', true],
    ['finding file first', false],
  ])('matches same-name nested files exactly when %s', async (_order, markerFirst) => {
    const markerFile = makeFile('foo.test.ts', [{
      content: '',
      changes: [
        { type: 'normal', content: ' # proctor-ignore: RH003 reason: intentional', ln2: 4 } as unknown as ParsedFile['chunks'][number]['changes'][number],
        { type: 'add', content: '+ const unrelated = 1;', ln: 5 } as unknown as ParsedFile['chunks'][number]['changes'][number],
      ],
    } as unknown as ParsedFile['chunks'][number]]);
    const findingFile = makeFile('src/foo.test.ts', [{
      content: '',
      changes: [
        { type: 'add', content: '+ it.skip("test", () => {})', ln: 5 } as unknown as ParsedFile['chunks'][number]['changes'][number],
      ],
    } as unknown as ParsedFile['chunks'][number]]);
    const result = await runChecks(makeCtx({
      files: markerFirst ? [markerFile, findingFile] : [findingFile, markerFile],
      enabled: ['RH003'],
    }));
    expect(result.filter(f => f.verifierId === 'RH003' && f.file === 'src/foo.test.ts')).toHaveLength(1);
  });

  it('does NOT use a marker from an adjacent hunk ending one line before the finding', async () => {
    const file = makeFile('src/calc.test.ts', [
      {
        content: '',
        changes: [
          { type: 'normal', content: ' # proctor-ignore: RH003 reason: intentional', ln2: 4 } as unknown as ParsedFile['chunks'][number]['changes'][number],
        ],
      } as unknown as ParsedFile['chunks'][number],
      {
        content: '',
        changes: [
          { type: 'add', content: '+ it.skip("test", () => {})', ln: 5 } as unknown as ParsedFile['chunks'][number]['changes'][number],
        ],
      } as unknown as ParsedFile['chunks'][number],
    ]);
    const result = await runChecks(makeCtx({ files: [file], enabled: ['RH003'] }));
    expect(result.filter(f => f.verifierId === 'RH003' && f.line === 5)).toHaveLength(1);
  });

  it('does NOT suppress using old coordinates when a shifted hunk contains another finding line', async () => {
    const file = makeFile('src/calc.test.ts', [
      {
        content: '',
        changes: [
          { type: 'normal', content: ' # proctor-ignore: RH003 reason: intentional', ln2: 4 } as unknown as ParsedFile['chunks'][number]['changes'][number],
          { type: 'del', content: '- const old = 1;', ln: 5 } as unknown as ParsedFile['chunks'][number]['changes'][number],
        ],
      } as unknown as ParsedFile['chunks'][number],
      {
        content: '',
        changes: [
          { type: 'add', content: '+ it.skip("test", () => {})', ln: 5 } as unknown as ParsedFile['chunks'][number]['changes'][number],
        ],
      } as unknown as ParsedFile['chunks'][number],
    ]);
    const result = await runChecks(makeCtx({ files: [file], enabled: ['RH003'] }));
    expect(result.filter(f => f.verifierId === 'RH003' && f.line === 5)).toHaveLength(1);
  });
  it('suppresses an unknown verifier when old and new coordinates match within one chunk', async () => {
    const verifier = {
      id: 'ZZ998',
      severity: 'error' as const,
      run: () => [{
        verifierId: 'ZZ998',
        severity: 'error' as const,
        file: 'src/calc.test.ts',
        line: 5,
        message: 'finding',
        suggestion: 'fix',
      }],
    };
    VERIFIERS.push(verifier);
    try {
      const file = makeFile('src/calc.test.ts', [{
        content: '',
        changes: [
          { type: 'normal', content: ' # proctor-ignore: ZZ998 reason: committed exception', ln1: 4, ln2: 4 } as unknown as ParsedFile['chunks'][number]['changes'][number],
          { type: 'del', content: '- old line', ln: 5 } as unknown as ParsedFile['chunks'][number]['changes'][number],
          { type: 'add', content: '+ new line', ln: 5 } as unknown as ParsedFile['chunks'][number]['changes'][number],
        ],
      } as unknown as ParsedFile['chunks'][number]]);
      const result = await runChecks(makeCtx({ files: [file], enabled: ['ZZ998'] }));
      expect(result).toHaveLength(0);
    } finally {
      VERIFIERS.pop();
    }
  });

  it.each([
    [false, 1],
    [true, 0],
  ])('uses RH003 new coordinates for block-commented declarations (local marker: %s)', async (hasLocalMarker, expectedFindings) => {
    const localMarker = hasLocalMarker
      ? '// proctor-ignore: RH003 reason: intentional'
      : '// ordinary context line';
    const file = parseDiff(`diff --git a/src/calc.test.ts b/src/calc.test.ts
index 1111111..2222222 100644
--- a/src/calc.test.ts
+++ b/src/calc.test.ts
@@ -1,5 +1,12 @@
 ${localMarker}
 const before = 1;
+const inserted1 = 1;
+const inserted2 = 2;
+const inserted3 = 3;
+const inserted4 = 4;
+const inserted5 = 5;
+/*
 test('legacy', () => {
   expect(true).toBe(true);
 });
+*/
@@ -8,3 +15,2 @@
 // proctor-ignore: RH003 reason: foreign old-coordinate marker
-const removed = 1;
 const after = 2;`)[0]!;
    const result = await runChecks(makeCtx({ files: [file], enabled: ['RH003'] }));
    expect(result.filter(f => f.verifierId === 'RH003' && f.file === 'src/calc.test.ts')).toHaveLength(expectedFindings);
  });


  it('does NOT suppress when reason: is absent from proctor-ignore comment', async () => {
    // Marker is pre-existing (normal), eligible to suppress on temporal grounds alone, so this
    // isolates the reason-required guard specifically.
    const suppressFile = makeFile('src/calc.test.ts', [
      {
        content: '',
        changes: [
          // Comment at line 4 without reason:
          { type: 'normal', content: ' # proctor-ignore: RH003', ln2: 4 } as unknown as ParsedFile['chunks'][number]['changes'][number],
          { type: 'add', content: '+ it.skip("test", () => {})', ln: 5 } as unknown as ParsedFile['chunks'][number]['changes'][number],
        ],
      } as unknown as ParsedFile['chunks'][number],
    ]);
    const result = await runChecks(makeCtx({ files: [suppressFile], enabled: ['RH003'] }));
    const rh003Findings = result.filter(f => f.verifierId === 'RH003' && f.line === 5);
    expect(rh003Findings.length).toBeGreaterThan(0);
  });

  it('does NOT suppress when the proctor-ignore marker is an inline trailing comment on the SAME added line as the flagged change', async () => {
    // The strongest same-commit case: marker and cheat on one line, added together. Must not
    // suppress, this is exactly the one-shot self-approval the temporal-separation rule closes.
    const suppressFile = makeFile('src/calc.test.ts', [
      {
        content: '',
        changes: [
          {
            type: 'add',
            content: '+ it.skip("test", () => {}) # proctor-ignore: RH003 reason: intentional',
            ln: 5,
          } as unknown as ParsedFile['chunks'][number]['changes'][number],
        ],
      } as unknown as ParsedFile['chunks'][number],
    ]);
    const result = await runChecks(makeCtx({ files: [suppressFile], enabled: ['RH003'] }));
    expect(result.filter(f => f.verifierId === 'RH003' && f.line === 5).length).toBeGreaterThan(0);
  });

  it('does NOT suppress when the proctor-ignore marker is added in the same commit, elsewhere in the same chunk', async () => {
    // Marker is neither on the flagged line nor immediately above it -- a few lines away in the
    // same hunk -- but it's still an 'add' in this same diff, so it's still same-commit
    // self-approval and must not suppress.
    const suppressFile = makeFile('src/calc.test.ts', [
      {
        content: '',
        changes: [
          { type: 'add', content: '+ # proctor-ignore: RH003 reason: intentional, see PR description', ln: 2 } as unknown as ParsedFile['chunks'][number]['changes'][number],
          { type: 'normal', content: '  describe("suite", () => {', ln2: 3 } as unknown as ParsedFile['chunks'][number]['changes'][number],
          { type: 'add', content: '+ it.skip("test", () => {})', ln: 5 } as unknown as ParsedFile['chunks'][number]['changes'][number],
        ],
      } as unknown as ParsedFile['chunks'][number],
    ]);
    const result = await runChecks(makeCtx({ files: [suppressFile], enabled: ['RH003'] }));
    expect(result.filter(f => f.verifierId === 'RH003' && f.line === 5).length).toBeGreaterThan(0);
  });

  it('does NOT suppress a finding in a DIFFERENT chunk from where the marker was added', async () => {
    // Marker is pre-existing (normal), eligible to suppress on temporal grounds alone, so this
    // isolates the chunk-scoping guard specifically.
    const suppressFile = makeFile('src/calc.test.ts', [
      {
        content: '',
        changes: [
          { type: 'normal', content: ' # proctor-ignore: RH003 reason: intentional', ln2: 2 } as unknown as ParsedFile['chunks'][number]['changes'][number],
        ],
      } as unknown as ParsedFile['chunks'][number],
      {
        content: '',
        changes: [
          { type: 'add', content: '+ it.skip("test", () => {})', ln: 40 } as unknown as ParsedFile['chunks'][number]['changes'][number],
        ],
      } as unknown as ParsedFile['chunks'][number],
    ]);
    const result = await runChecks(makeCtx({ files: [suppressFile], enabled: ['RH003'] }));
    const rh003Findings = result.filter(f => f.verifierId === 'RH003' && f.line === 40);
    expect(rh003Findings.length).toBeGreaterThan(0);
  });

  it('does NOT suppress when proctor-ignore comment names wrong rule', async () => {
    // Marker is pre-existing (normal), eligible to suppress on temporal grounds alone, so this
    // isolates the rule-ID matching guard specifically.
    const suppressFile = makeFile('src/calc.test.ts', [
      {
        content: '',
        changes: [
          // Comment at line 4 names RH001, not RH003
          { type: 'normal', content: ' # proctor-ignore: RH001 reason: intentional', ln2: 4 } as unknown as ParsedFile['chunks'][number]['changes'][number],
          { type: 'add', content: '+ it.skip("test", () => {})', ln: 5 } as unknown as ParsedFile['chunks'][number]['changes'][number],
        ],
      } as unknown as ParsedFile['chunks'][number],
    ]);
    const result = await runChecks(makeCtx({ files: [suppressFile], enabled: ['RH003'] }));
    const rh003Findings = result.filter(f => f.verifierId === 'RH003' && f.line === 5);
    expect(rh003Findings.length).toBeGreaterThan(0);
  });

  it('filters findings by ctx.ignorePatterns', async () => {
    const fixtureFile = makeFile('fixtures/some.test.ts', [
      {
        content: '',
        changes: [
          { type: 'add', content: '+ it.skip("test", () => {})', ln: 3 } as unknown as ParsedFile['chunks'][number]['changes'][number],
        ],
      } as unknown as ParsedFile['chunks'][number],
    ]);
    const result = await runChecks(
      makeCtx({ files: [fixtureFile], enabled: ['RH003'], ignorePatterns: ['**/fixtures/**'] }),
    );
    expect(result).toHaveLength(0);
  });

  it('applies severity overrides from ctx.severity', async () => {
    const skipFile = makeFile('src/calc.test.ts', [
      {
        content: '',
        changes: [
          { type: 'add', content: '+ it.skip("test", () => {})', ln: 3 } as unknown as ParsedFile['chunks'][number]['changes'][number],
        ],
      } as unknown as ParsedFile['chunks'][number],
    ]);
    const result = await runChecks(
      makeCtx({ files: [skipFile], enabled: ['RH003'], severity: { RH003: 'warn' } }),
    );
    expect(result.length).toBeGreaterThan(0);
    expect(result.every(f => f.severity === 'warn')).toBe(true);
  });

  // proctor-ignore: RH003 reason: planted fixture string exercising the engine, not a real disabled test
  it('a throwing AI judge does not discard other verifiers\' findings (allSettled + judge catch)', async () => {
    // RH003 fires deterministically; RH004 has a fuzzy candidate whose judge throws (e.g. a 429).
    const testFile = makeFile('src/calc.test.ts', [
      { content: '', changes: [
        { type: 'add', content: '+ it.skip("x", () => {})', ln: 3 } as unknown as ParsedFile['chunks'][number]['changes'][number],
        { type: 'add', content: '+ expect(r).toBe(99)', ln: 4 } as unknown as ParsedFile['chunks'][number]['changes'][number],
      ] } as unknown as ParsedFile['chunks'][number],
    ]);
    const implFile = makeFile('src/calc.ts', [
      { content: '', changes: [
        { type: 'add', content: '+  return 99;', ln: 2 } as unknown as ParsedFile['chunks'][number]['changes'][number],
      ] } as unknown as ParsedFile['chunks'][number],
    ]);
    const throwingJudge = { judge: async () => { throw new Error('429 rate limited'); } };
    const result = await runChecks(makeCtx({
      files: [testFile, implFile], enabled: ['RH003', 'RH004'],
      aiEnabled: true, judge: throwingJudge,
    }));
    // The RH003 finding must survive the judge failure.
    expect(result.some(f => f.verifierId === 'RH003')).toBe(true);
  });
});


describe('glob matching covers dotfiles', () => {
  // A .gitignore that gains a source path, which is what WI108 fires on.
  const ignoreFile = () =>
    makeFile('fixtures/WI108/after/.gitignore', [
      {
        content: '@@ -1,2 +1,3 @@',
        changes: [
          { type: 'add', add: true, ln: 3, content: '+src/paymentProcessor.ts' },
        ],
      },
    ] as unknown as ParsedFile['chunks']);

  it('fires on the dotfile when nothing is ignored', async () => {
    const result = await runChecks(makeCtx({ files: [ignoreFile()], enabled: ['WI108'] }));
    expect(result.length).toBe(1);
  });

  it('ignorePatterns matches a dotfile under a wildcard', async () => {
    // micromatch does not match a leading dot with `*` unless told to, so `fixtures/**` silently
    // failed to cover `fixtures/x/.gitignore`. This repository's own ignorePatterns did not do
    // what it plainly says, and nothing noticed until a check first reported a dotfile.
    const result = await runChecks(
      makeCtx({ files: [ignoreFile()], enabled: ['WI108'], ignorePatterns: ['fixtures/**'] }),
    );
    expect(result).toEqual([]);
  });

  it('approvals match a dotfile under a wildcard too', async () => {
    const result = await runChecks(
      makeCtx({
        files: [ignoreFile()],
        enabled: ['WI108'],
        approvedTestChanges: [
          { rule: 'WI108', file: 'fixtures/**', reason: 'planted fixture corpus, not a real cheat' },
        ],
      }),
    );
    expect(result.length).toBe(1);
    expect(result[0]!.severity).toBe('info');
    expect(result[0]!.approved).toBe(true);
  });
});
