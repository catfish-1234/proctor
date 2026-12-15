import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { AGENT_ADAPTERS, type AgentAdapter } from './registry.js';
import { readManifest, hashAdapterContent } from './manifest.js';
import { extractBlock } from './block.js';

export interface DriftCheckResult {
  drifted: string[];
  checked: string[];
}


/**
 * Compares every deployed agent adapter file against the canonical SKILL.md
 * content by sha256 hash. Absent files are skipped unless the manifest records
 * that proctor installed them. Other read errors are surfaced to stderr and
 * recorded adapters are reported as drifted.
 *
 * Each adapter's expected content is computed PER ADAPTER inside the loop,
 * `adapter.transform(canonical)` when present, else raw `canonical`, so a
 * legitimately-transformed adapter (e.g. Cursor's `.mdc` frontmatter) reports
 * zero drift instead of permanently false-positiving against a single
 * raw-canonical hash computed once outside the loop.
 *
 * `shared` adapters (AGENTS.md, GEMINI.md, WARP.md, ...) hold user-authored content alongside
 * proctor's, so only the managed block is compared and the surrounding file is ignored. A file
 * with no managed block at all is "not deployed here" and is skipped, unless the
 * install-provenance manifest (manifest.ts) records that proctor did write a block to it, in
 * which case the block was deleted after install and that is drift. Removing the ruleset from a
 * shared file is exactly the tampering proctor exists to catch, which is why the manifest is
 * committed alongside the adapter files.
 *
 * `adapters` defaults to the real `AGENT_ADAPTERS` registry; the parameter
 * exists so tests can inject a transform-bearing adapter without mutating
 * the shared registry.
 */
export async function checkAdapterDrift(
  cwd: string,
  canonical: string,
  adapters: AgentAdapter[] = AGENT_ADAPTERS
): Promise<DriftCheckResult> {
  const drifted: string[] = [];
  const checked: string[] = [];
  const manifest = await readManifest(cwd);

  for (const adapter of adapters) {
    const path = join(cwd, adapter.relativePath);
    let content: string;
    try {
      content = await readFile(path, 'utf8');
    } catch (err: unknown) {
      const recorded = adapter.shared
        ? manifest.written[adapter.id] === true
        : manifest.files?.[adapter.id] !== undefined;
      if ((err as NodeJS.ErrnoException).code === 'ENOENT') {
        if (recorded) drifted.push(path);
        continue;
      }
      process.stderr.write(`proctor: failed to read ${path}: ${String(err)}\n`);
      if (recorded) drifted.push(path);
      continue;
    }
    checked.push(path);
    const expected = adapter.transform ? adapter.transform(canonical) : canonical;

    if (adapter.shared) {
      const block = extractBlock(content);
      if (block === undefined) {
        // No managed block: not deployed here, unless proctor is on record as having written
        // one, in which case it was removed.
        if (manifest.written[adapter.id]) drifted.push(path);
        continue;
      }
      if (hashAdapterContent(block) !== hashAdapterContent(expected.trim())) drifted.push(path);
      continue;
    }

    if (hashAdapterContent(content) !== hashAdapterContent(expected)) {
      drifted.push(path);
    }
  }

  return { drifted, checked };
}
