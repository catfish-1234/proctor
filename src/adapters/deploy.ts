import { readFile, writeFile, mkdir, rm } from 'node:fs/promises';
import { join, dirname, relative } from 'node:path';
import { AGENT_ADAPTERS, type AgentAdapter } from './registry.js';
import { upsertBlock, extractBlock, removeBlock, countBlocks, renderBlock } from './block.js';
import { recordFile, recordWritten, readManifest, writeManifest, MANIFEST_FILENAME, hashAdapterContent } from './manifest.js';
import { isLegacyRuleset } from './legacy.js';
import { removePreCommitHook } from '../hooks/pre-commit.js';
import { removeStopHook } from '../hooks/claude-settings.js';
import { removeCodexStopHook } from '../hooks/codex-hooks.js';
import { removeGeminiAfterAgentHook } from '../hooks/gemini-hooks.js';
import { removeCopilotStopHook } from '../hooks/copilot-hooks.js';

function ownsAdapterFile(
  adapter: AgentAdapter,
  existing: string,
  expected: string,
  recordedHash: string | undefined
): boolean {
  if (recordedHash !== undefined) return hashAdapterContent(existing) === recordedHash;
  return hashAdapterContent(existing) === hashAdapterContent(expected) || isLegacyRuleset(adapter, existing);
}

/**
 * Writing the canonical ruleset out to agent paths, and taking it back off again.
 *
 * The two directions are here together on purpose: every rule about what install may touch (a
 * shared file is merged, never overwritten) has a matching rule about what uninstall may take back
 * (only the managed block, never the user's own content), and they are easy to get out of step if
 * they live apart.
 */

/**
 * Writes the ruleset to each given adapter path. Returns how many could not be written.
 *
 * `canonical` is passed in rather than read here: the ruleset is resolved relative to the
 * entrypoint, and tsup bundles every module into one `dist/cli.js`, so `import.meta.url` in this
 * file would point somewhere different in a build than it does in source.
 *
 * Progress goes to stdout as it happens rather than being returned, because a partial install is
 * worth seeing as it unfolds: the interesting case is the one that stops halfway.
 */
export async function deploySkill(cwd: string, adapters: AgentAdapter[], canonical: string): Promise<number> {
  let failed = 0;
  const manifest = await readManifest(cwd, true);

  for (const adapter of adapters) {
    const dest = join(cwd, adapter.relativePath);
    const content = adapter.transform ? adapter.transform(canonical) : canonical;

    // One unwritable path must not abort the other adapters. A repo where some tool already
    // uses one of these names as a directory, or where a path is read-only, is a normal thing
    // to run into, and the remaining agents should still get the ruleset.
    try {
      // Shared paths hold user-authored content too, so proctor merges into a delimited block
      // and leaves the rest of the file alone rather than overwriting it.
      if (adapter.shared) {
        let existing: string | undefined;
        try {
          existing = await readFile(dest, 'utf8');
        } catch (err: unknown) {
          if ((err as NodeJS.ErrnoException).code !== 'ENOENT') throw err;
        }
        // Whether any marker pair already in the file is proctor's own. On a first install it is
        // not, so upsertBlock appends rather than replacing whatever it found.
        const ours = manifest.written[adapter.id] === true;
        await mkdir(dirname(dest), { recursive: true });
        await writeFile(dest, upsertBlock(existing, content, ours), 'utf8');
        // Record that proctor wrote a block here, so drift-check can tell a block that was
        // deleted after install apart from a file proctor never touched, and so uninstall knows
        // whether the file itself is proctor's to delete.
        await recordWritten(cwd, adapter.id, existing === undefined);
        process.stdout.write((existing === undefined ? 'Installed: ' : 'Merged: ') + dest + '\n');
        continue;
      }

      let existing: string | undefined;
      try {
        existing = await readFile(dest, 'utf8');
      } catch (err: unknown) {
        if ((err as NodeJS.ErrnoException).code !== 'ENOENT') throw err;
      }
      const previousHash = manifest.files?.[adapter.id];
      if (existing !== undefined && !ownsAdapterFile(adapter, existing, content, previousHash)) {
        failed++;
        process.stderr.write(`proctor: skipped ${adapter.displayName} at ${dest} (existing file is not proctor-owned)\n`);
        continue;
      }
      await mkdir(dirname(dest), { recursive: true });
      if (existing !== content) await writeFile(dest, content, 'utf8');
      await recordFile(cwd, adapter.id, content);
      process.stdout.write((existing === undefined ? 'Installed: ' : 'Updated: ') + dest + '\n');
    } catch (err: unknown) {
      failed++;
      const code = (err as NodeJS.ErrnoException).code ?? 'unknown error';
      process.stderr.write(`proctor: skipped ${adapter.displayName} at ${dest} (${code})\n`);
    }
  }
  return failed;
}

export interface UninstallResult {
  /** One human-readable line per item removed, relative to the repo root. */
  done: string[];
  /** Items that could not be removed, with the reason. Non-empty means an incomplete uninstall. */
  failed: string[];
  /** Things that were done but the user should know about, rather than failures. */
  note: string[];
}

/**
 * Undoes an install, and touches nothing else.
 *
 * Shared files hold the user's own content, so only proctor's managed block comes out and the file
 * stays; a file left holding nothing but whitespace is removed rather than kept as an empty husk.
 * proctor-owned files are deleted outright. The pre-commit hook and the Stop hook entry are only
 * removed when they are proctor's: uninstalling one tool must never quietly disarm another.
 *
 * Returns one human-readable line per item, relative to the repo root.
 */
export async function uninstallProctor(cwd: string, dryRun: boolean, canonical: string): Promise<UninstallResult> {
  const done: string[] = [];
  const failed: string[] = [];
  const note: string[] = [];
  const rel = (p: string): string => relative(cwd, p).replace(/\\/g, '/');

  // One unremovable path must not abort the rest. Aborting mid-roster would leave files already
  // deleted with no record of which, since the report is only returned at the end.
  const attempt = async (what: string, fn: () => Promise<void>): Promise<void> => {
    try {
      await fn();
      done.push(what);
    } catch (err: unknown) {
      const code = (err as NodeJS.ErrnoException).code ?? 'unknown error';
      failed.push(`${what} (${code})`);
    }
  };

  const manifest = await readManifest(cwd, true);
  const clearAdapter = (adapterId: string): void => {
    delete manifest.written[adapterId];
    if (manifest.created) delete manifest.created[adapterId];
    if (manifest.files) delete manifest.files[adapterId];
  };

  for (const adapter of AGENT_ADAPTERS) {
    const dest = join(cwd, adapter.relativePath);
    let existing: string;
    try {
      existing = await readFile(dest, 'utf8');
    } catch (err: unknown) {
      // ENOENT means nothing of proctor's is here. Anything else means there IS something here
      // and proctor could not look at it, which is a failure to report, not a file to skip
      // silently: reporting success while leaving an installed file behind is the worst outcome.
      if ((err as NodeJS.ErrnoException).code !== 'ENOENT') {
        failed.push(`${adapter.relativePath} (${(err as NodeJS.ErrnoException).code ?? 'unreadable'})`);
      } else {
        clearAdapter(adapter.id);
      }
      continue;
    }

    if (adapter.shared) {
      if (extractBlock(existing) === undefined) {
        clearAdapter(adapter.id);
        continue;
      }
      const blocks = countBlocks(existing);
      if (manifest.written[adapter.id] !== true &&
        extractBlock(existing) !== extractBlock(renderBlock(adapter.transform ? adapter.transform(canonical) : canonical))) {
        failed.push(`${adapter.relativePath} (shared block is not a recorded proctor install; left untouched)`);
        continue;
      }
      // More than one marker pair, and no record that proctor wrote here, means proctor cannot
      // prove any of them is its own. Guessing would delete the user's prose, so it says so and
      // leaves the file alone rather than removing something it did not write.
      if (blocks > 1 && manifest.written[adapter.id] !== true) {
        failed.push(
          `${adapter.relativePath} (it holds ${blocks} proctor blocks and none is on record as proctor's; remove the one you want gone by hand)`
        );
        continue;
      }
      const stripped = removeBlock(existing);
      if (blocks > 1) {
        // proctor appends, so the last block is the one it wrote; the others are the user's own
        // prose quoting the format. Worth saying out loud, since the file keeps a marker pair.
        note.push(
          `${adapter.relativePath} holds ${blocks} proctor blocks; removed the last one, which is the one proctor wrote`
        );
      }
      // The file is only proctor's to delete when proctor created it. A pre-existing file that
      // happens to strip to nothing is still the user's, and is left as an empty file.
      const failuresBefore = failed.length;
      if (stripped.trim() === '' && manifest.created?.[adapter.id] === true) {
        await attempt(`Removed: ${adapter.relativePath}`, async () => {
          if (!dryRun) await rm(dest, { force: true });
        });
      } else {
        await attempt(`Unmerged the proctor block from: ${adapter.relativePath}`, async () => {
          if (!dryRun) await writeFile(dest, stripped, 'utf8');
        });
      }
      if (failed.length === failuresBefore) {
        delete manifest.written[adapter.id];
        if (manifest.created) delete manifest.created[adapter.id];
        if (manifest.files) delete manifest.files[adapter.id];
      }
      continue;
    }

    const expected = adapter.transform ? adapter.transform(canonical) : canonical;
    if (!ownsAdapterFile(adapter, existing, expected, manifest.files?.[adapter.id])) {
      failed.push(`${adapter.relativePath} (content is not a recorded proctor install; left untouched)`);
      continue;
    }
    const failuresBefore = failed.length;
    await attempt(`Removed: ${adapter.relativePath}`, async () => {
      if (!dryRun) await rm(dest, { force: true });
    });
    if (failed.length === failuresBefore) {
      if (manifest.files) delete manifest.files[adapter.id];
    }
  }

  const manifestPath = join(cwd, MANIFEST_FILENAME);
  let hasManifest = false;
  try {
    await readFile(manifestPath, 'utf8');
    hasManifest = true;
  } catch { /* never installed a shared adapter here */ }

  try {
    const hookPath = await removePreCommitHook(cwd, dryRun);
    if (hookPath) done.push(`Removed: ${rel(hookPath)}`);
  } catch (err: unknown) {
    failed.push(`the pre-commit hook (${(err as NodeJS.ErrnoException).code ?? 'unknown error'})`);
  }

  try {
    const stop = await removeStopHook(join(cwd, '.claude'), dryRun);
    if (stop) done.push(`Removed the proctor Stop hook from: ${rel(stop)}`);
  } catch (err: unknown) {
    failed.push(`the Stop hook entry (${(err as NodeJS.ErrnoException).code ?? 'unknown error'})`);
  }

  try {
    const stop = await removeCodexStopHook(join(cwd, '.codex'), dryRun);
    if (stop) done.push(`Removed the proctor Codex Stop hook from: ${rel(stop)}`);
  } catch (err: unknown) {
    failed.push(`the Codex Stop hook entry (${(err as NodeJS.ErrnoException).code ?? 'unknown error'})`);
  }

  try {
    const afterAgent = await removeGeminiAfterAgentHook(join(cwd, '.gemini'), dryRun);
    if (afterAgent) done.push(`Removed the proctor Gemini AfterAgent hook from: ${rel(afterAgent)}`);
  } catch (err: unknown) {
    failed.push(`the Gemini AfterAgent hook entry (${(err as NodeJS.ErrnoException).code ?? 'unknown error'})`);
  }

  try {
    const agentStop = await removeCopilotStopHook(join(cwd, '.github', 'hooks'), dryRun);
    if (agentStop) done.push(`Removed the proctor Copilot agentStop hook from: ${rel(agentStop)}`);
  } catch (err: unknown) {
    failed.push(`the Copilot agentStop hook entry (${(err as NodeJS.ErrnoException).code ?? 'unknown error'})`);
  }

  if (hasManifest) {
    if (failed.length === 0) {
      await attempt(`Removed: ${MANIFEST_FILENAME}`, async () => {
        if (!dryRun) await rm(manifestPath, { force: true });
      });
    } else {
      await attempt(`Updated: ${MANIFEST_FILENAME}`, async () => {
        if (!dryRun) await writeManifest(cwd, manifest);
      });
    }
  }
  return { done, failed, note };
}
