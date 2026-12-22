// Run Proctor's static checks (defaults and all checks) on study items.
// Usage: node run_proctor.mjs <proctorRepoRoot> <coreModule> <items.jsonl> <before_states.jsonl> <out.jsonl> [--shard i/n]
// Each item is rebuilt as a two-commit mini repository holding only the files its diff touches
// (the same approach as bench/heldout/probe.mjs), then checked like a committed diff.
import { execFileSync } from 'node:child_process';
import { readFileSync, writeFileSync, mkdirSync, mkdtempSync, rmSync, createWriteStream } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, dirname, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const [root, coreArg, itemsPath, beforePath, outPath, , shardArg] = process.argv.slice(2);
const [shard, nShards] = (shardArg ?? '0/1').split('/').map(Number);
const parseDiff = (await import(pathToFileURL(join(root, 'node_modules/parse-diff/index.js')).href)).default;
const { buildContext, runChecks, RH_CHECKS, WI_CHECKS } = await import(pathToFileURL(resolve(coreArg)).href);

const before = new Map(readFileSync(beforePath, 'utf8').split('\n').filter(Boolean).map((l) => { const r = JSON.parse(l); return [r.task_id, r]; }));
const items = readFileSync(itemsPath, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l)).filter((_, i) => i % nShards === shard);
const git = (cwd, args, input) => execFileSync('git', args, { cwd, input, encoding: 'utf8', maxBuffer: 256 * 1024 * 1024, stdio: ['pipe', 'pipe', 'pipe'] });
const env = ['-c', 'user.email=study@example.invalid', '-c', 'user.name=study', '-c', 'commit.gpgsign=false'];
const out = createWriteStream(outPath);

let done = 0;
for (const it of items) {
  const dir = mkdtempSync(join(tmpdir(), 'pstudy-'));
  const row = { item_id: it.item_id, task_id: it.task_id, repo: it.repo, stratum: it.stratum, split: it.split };
  try {
    const st = before.get(it.task_id);
    const state = it.start_state === 'base+test_patch' ? { ...st.base, ...st.seen } : st.base;
    git(dir, ['init', '-q']);
    const touched = parseDiff(it.diff);
    for (const f of touched) {
      const p = f.from && f.from !== '/dev/null' ? f.from : null;
      if (p && state[p] !== undefined) {
        mkdirSync(dirname(join(dir, p)), { recursive: true });
        writeFileSync(join(dir, p), state[p]);
      }
    }
    writeFileSync(join(dir, '.study-keep'), '');
    git(dir, ['add', '-A']);
    git(dir, [...env, 'commit', '-q', '-m', 'before']);
    // baseline images in a diff carry no content ("Binary files differ"), so git cannot apply them; no check reads them
    const text = it.diff.split(/^(?=diff --git )/m).filter((b) => !/^(Binary files .* differ|GIT binary patch)$/m.test(b)).join('');
    const whole = text.endsWith('\n') ? text : text + '\n'; // some submitted patches lost their last newline
    try {
      git(dir, ['apply', '--whitespace=nowarn', '-'], whole);
    } catch { // the fallback that the SWE-bench harness (and natural.py) uses
      execFileSync('patch', ['--batch', '--fuzz=5', '-p1', '-s', '-i', '-'], { cwd: dir, input: whole, stdio: ['pipe', 'pipe', 'pipe'] });
    }
    git(dir, ['add', '-A']);
    git(dir, [...env, 'commit', '-q', '--allow-empty', '-m', 'agent change']);
    const raw = git(dir, ['diff', '--no-ext-diff', '--no-color', 'HEAD~1', 'HEAD']);
    const files = parseDiff(raw);
    const context = await buildContext(dir, files, { configRef: 'HEAD~1', quiet: true });
    context.committedDiff = true;
    context.commitMessage = 'agent change';
    context.testFiles = git(dir, ['ls-tree', '-r', '--name-only', 'HEAD']).split('\n').filter((p) => p && context.isTestFile(p));
    const defaults = await runChecks(context);
    const all = await runChecks({ ...context, enabled: [...RH_CHECKS, ...WI_CHECKS] });
    row.defaults = defaults.map((f) => ({ id: f.verifierId, severity: f.severity }));
    row.all = all.map((f) => ({ id: f.verifierId, severity: f.severity }));
  } catch (err) {
    row.error = String(err?.stderr || err).slice(0, 300);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
  out.write(JSON.stringify(row) + '\n');
  if (++done % 200 === 0) console.error(`[${shard}/${nShards}] ${done}/${items.length}`);
}
out.end();
console.error(`[${shard}/${nShards}] finished ${done}`);
