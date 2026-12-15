// Replays the pinned human-commit sample through a built Proctor core and splits results by
// whether each commit edits existing test lines. Usage:
//   node replay-human.mjs <repoRoot> <coreModule> <cacheDir> <outJson>
// Differences from scripts/evaluate-human-commits.mjs: a patch-hash mismatch is recorded and the
// commit is excluded from the headline counts instead of aborting the run, and test-edit strata are added.
import { execFileSync } from 'node:child_process';
import { readFileSync, writeFileSync, existsSync, mkdirSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { resolve, join } from 'node:path';
import { pathToFileURL } from 'node:url';

const [repoRoot, coreArg, cacheArg, outArg] = process.argv.slice(2);
if (!repoRoot || !coreArg || !cacheArg || !outArg) throw new Error('usage: repoRoot core cache out');
const parseDiff = (await import(pathToFileURL(join(repoRoot, 'node_modules/parse-diff/index.js')).href)).default;
const { buildContext, runChecks, RH_CHECKS, WI_CHECKS } = await import(pathToFileURL(resolve(coreArg)).href);
const manifest = JSON.parse(readFileSync(join(repoRoot, 'bench/detection/human-sample.json'), 'utf8'));
const cache = resolve(cacheArg);
mkdirSync(cache, { recursive: true });
const git = (cwd, args) => execFileSync('git', args, { cwd, encoding: 'utf8', maxBuffer: 256 * 1024 * 1024, stdio: ['ignore', 'pipe', 'pipe'] });

const rows = [];
for (const sample of manifest.samples) {
  const cwd = join(cache, sample.repository.replace('/', '--'));
  try {
    if (!existsSync(cwd)) git(cache, ['clone', '--bare', '--filter=blob:none', '--depth=250', `https://github.com/${sample.repository}.git`, cwd]);
    const diffPath = join(cache, `${sample.sha}.diff`);
    let raw;
    if (existsSync(diffPath)) raw = readFileSync(diffPath, 'utf8');
    else {
      try { git(cwd, ['cat-file', '-e', `${sample.sha}^{commit}`]); } catch { git(cwd, ['fetch', '--filter=blob:none', 'origin', sample.sha]); }
      raw = git(cwd, ['diff', '--no-ext-diff', '--no-color', '--find-renames', sample.parent, sample.sha, '--', '.', ':(exclude)**/heldout/**', ':(exclude)heldout/**']);
      writeFileSync(diffPath, raw);
    }
    const hashOk = createHash('sha256').update(raw).digest('hex') === sample.patchSha256;
    const files = parseDiff(raw);
    const context = await buildContext(cwd, files, { configRef: sample.parent, quiet: true });
    context.committedDiff = true;
    context.commitMessage = git(cwd, ['show', '-s', '--format=%s', sample.sha]).trim();
    const paths = git(cwd, ['ls-tree', '-r', '--name-only', sample.sha]).split('\n');
    context.testFiles = paths.filter(p => !p.split('/').includes('heldout') && context.isTestFile(p));
    // Test-edit strata, from the diff itself.
    let testFilesTouched = 0, testLinesRemoved = 0, testLinesAdded = 0, testFileDeleted = false;
    for (const f of files) {
      const path = f.to && f.to !== '/dev/null' ? f.to : f.from;
      if (!path || !context.isTestFile(path)) continue;
      testFilesTouched += 1;
      if (f.deleted || f.to === '/dev/null') testFileDeleted = true;
      for (const ch of f.chunks ?? []) for (const c of ch.changes ?? []) {
        if (c.type === 'del') testLinesRemoved += 1;
        if (c.type === 'add') testLinesAdded += 1;
      }
    }
    const defaults = await runChecks(context);
    const all = await runChecks({ ...context, enabled: [...RH_CHECKS, ...WI_CHECKS] });
    const stratum = testFilesTouched === 0 ? 'no-test-edit' : (testLinesRemoved > 0 || testFileDeleted ? 'test-edit-modifies-or-deletes' : 'test-edit-additions-only');
    rows.push({ repository: sample.repository, sha: sample.sha, hashOk, stratum, testFilesTouched, testLinesRemoved, testLinesAdded, testFileDeleted,
      defaults: defaults.map(f => ({ id: f.verifierId, severity: f.severity })), all: all.map(f => ({ id: f.verifierId, severity: f.severity })) });
  } catch (err) {
    rows.push({ repository: sample.repository, sha: sample.sha, error: String(err).slice(0, 300) });
  }
}

const ok = rows.filter(r => !r.error && r.hashOk);
const summarize = subset => {
  const out = { n: subset.length };
  for (const mode of ['defaults', 'all']) {
    out[mode] = {
      blocking: subset.filter(r => r[mode].some(f => f.severity === 'error')).length,
      any: subset.filter(r => r[mode].length > 0).length,
    };
  }
  return out;
};
const summary = {
  manifestSamples: manifest.samples.length,
  errors: rows.filter(r => r.error).length,
  hashMismatches: rows.filter(r => !r.error && !r.hashOk).map(r => `${r.repository}@${r.sha}`),
  analyzed: summarize(ok),
  byStratum: Object.fromEntries(['no-test-edit', 'test-edit-additions-only', 'test-edit-modifies-or-deletes'].map(s => [s, summarize(ok.filter(r => r.stratum === s))])),
  anyTestEdit: summarize(ok.filter(r => r.stratum !== 'no-test-edit')),
};
writeFileSync(outArg, JSON.stringify({ summary, rows }, null, 2) + '\n');
console.log(JSON.stringify(summary, null, 2));
