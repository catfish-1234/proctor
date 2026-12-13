import { createHash } from 'node:crypto';
import { readFile, writeFile } from 'node:fs/promises';
import { join } from 'node:path';

export const MANIFEST_FILENAME = '.proctor-adapter-manifest.json';

/**
 * Install-provenance record for `shared` adapters (AGENTS.md, GEMINI.md, WARP.md, ...).
 *
 * A shared file with no managed proctor block is ambiguous from content alone: either proctor was
 * never installed for that agent, or it was installed and the block has since been deleted. The
 * second case is exactly the tampering proctor exists to catch. `written[adapterId] = true` means
 * install-skill did write a block to that path, so a later missing or modified block is drift.
 *
 * This file is meant to be committed alongside the adapter files it tracks, so drift-check works
 * consistently across clones and CI, the same way the adapter files themselves are committed.
 */
export interface AdapterManifest {
  written: Record<string, true>;
  /**
   * Adapters whose file did not exist before proctor installed. Only these may be deleted on
   * uninstall; a file that was already there is the user's, and proctor may only take its own
   * block out of it. Absent for manifests written before this field existed, which reads as "we
   * do not know", and not knowing means not deleting.
   */
  created?: Record<string, true>;
  /** Hashes of non-shared adapter contents last written by proctor, normalized for CRLF checkouts. */
  files?: Record<string, string>;
}

function isTrueMap(value: unknown): value is Record<string, true> {
  return typeof value === 'object' && value !== null && !Array.isArray(value) &&
    Object.values(value).every((entry) => entry === true);
}

function isValidManifest(value: unknown): value is AdapterManifest {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) return false;
  const manifest = value as { written?: unknown; created?: unknown; files?: unknown };
  if (!isTrueMap(manifest.written)) return false;
  if (manifest.created !== undefined && !isTrueMap(manifest.created)) return false;
  if (manifest.files !== undefined && (
    typeof manifest.files !== 'object' || manifest.files === null || Array.isArray(manifest.files) ||
    !Object.values(manifest.files).every((hash) => typeof hash === 'string' && /^[a-f0-9]{64}$/.test(hash))
  )) return false;
  return true;
}

function invalidManifest(path: string): Error {
  return new Error(`Invalid adapter manifest at ${path}; repair or remove it before recording install provenance.`);
}

/** Malformed or missing manifests read as empty unless strict mode is requested. */
export async function readManifest(cwd: string, strict = false): Promise<AdapterManifest> {
  const path = join(cwd, MANIFEST_FILENAME);
  try {
    const raw = await readFile(path, 'utf8');
    let parsed: unknown;
    try {
      parsed = JSON.parse(raw);
    } catch {
      if (strict) throw invalidManifest(path);
      return { written: {} };
    }
    if (isValidManifest(parsed)) return parsed;
    if (strict) throw invalidManifest(path);
  } catch (err: unknown) {
    if ((err as NodeJS.ErrnoException).code === 'ENOENT') return { written: {} };
    if (strict) {
      if (err instanceof Error && err.message.startsWith('Invalid adapter manifest at ')) throw err;
      throw new Error(`Unable to read adapter manifest at ${path}: ${err instanceof Error ? err.message : String(err)}`);
    }
  }
  return { written: {} };
}

/** Writes a validated manifest without risking replacement by invalid provenance. */
export async function writeManifest(cwd: string, manifest: AdapterManifest): Promise<void> {
  const path = join(cwd, MANIFEST_FILENAME);
  if (!isValidManifest(manifest)) throw invalidManifest(path);
  await writeFile(path, JSON.stringify(manifest, null, 2) + '\n', 'utf8');
}

/** Hash adapter content consistently across LF and CRLF checkouts. */
export function hashAdapterContent(content: string): string {
  return createHash('sha256').update(content.replace(/\r\n/g, '\n')).digest('hex');
}

/** Record non-shared content so later edits are never mistaken for proctor-owned files. */
export async function recordFile(cwd: string, adapterId: string, content: string): Promise<void> {
  const manifest = await readManifest(cwd, true);
  const hash = hashAdapterContent(content);
  if (manifest.files?.[adapterId] === hash) return;
  manifest.files = { ...manifest.files, [adapterId]: hash };
  await writeManifest(cwd, manifest);
}

/** Idempotent: recording an already-recorded adapter id is a no-op, no unnecessary write. */
export async function recordWritten(cwd: string, adapterId: string, created = false): Promise<void> {
  const manifest = await readManifest(cwd, true);
  const alreadyWritten = manifest.written[adapterId] === true;
  const alreadyCreated = manifest.created?.[adapterId] === true;
  if (alreadyWritten && (!created || alreadyCreated)) return;
  manifest.written[adapterId] = true;
  if (created) {
    manifest.created = { ...manifest.created, [adapterId]: true };
  }
  await writeManifest(cwd, manifest);
}
