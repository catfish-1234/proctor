import { mkdtempSync, rmSync, writeFileSync, readFileSync, existsSync } from 'node:fs';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { describe, it, expect } from 'vitest';
import { readManifest, recordFile, recordWritten, MANIFEST_FILENAME, writeManifest } from '../src/adapters/manifest.js';

describe('adapter install-provenance manifest', () => {
  it('reads as empty when the manifest file does not exist', async () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      const manifest = await readManifest(tmpDir);
      expect(manifest).toEqual({ written: {} });
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('reads as empty (not a crash) when the manifest file is malformed JSON', async () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      writeFileSync(join(tmpDir, MANIFEST_FILENAME), 'not valid json {{{', 'utf8');
      const manifest = await readManifest(tmpDir);
      expect(manifest).toEqual({ written: {} });
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('reads as empty when the manifest file has the wrong shape (no written object)', async () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      writeFileSync(join(tmpDir, MANIFEST_FILENAME), JSON.stringify(['not', 'the', 'right', 'shape']), 'utf8');
      const manifest = await readManifest(tmpDir);
      expect(manifest).toEqual({ written: {} });
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('strict reads accept a missing manifest as empty', async () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      expect(await readManifest(tmpDir, true)).toEqual({ written: {} });
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('refuses to record provenance over conflict-marker content', async () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    const conflict = '<<<<<<< HEAD\\n{\\n=======\\n}\\n>>>>>>> branch\\n';
    try {
      writeFileSync(join(tmpDir, MANIFEST_FILENAME), conflict, 'utf8');
      await expect(recordWritten(tmpDir, 'qodo')).rejects.toThrow(/repair or remove it/);
      expect(readFileSync(join(tmpDir, MANIFEST_FILENAME), 'utf8')).toBe(conflict);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('refuses to write manifests with invalid provenance maps', async () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    const malformed = 'not valid json {{{';
    try {
      writeFileSync(join(tmpDir, MANIFEST_FILENAME), malformed, 'utf8');
      await expect(recordFile(tmpDir, 'codex', 'canonical content')).rejects.toThrow(/repair or remove it/);
      await expect(writeManifest(tmpDir, { written: {}, created: { qodo: false } } as never))
        .rejects.toThrow(/repair or remove it/);
      expect(readFileSync(join(tmpDir, MANIFEST_FILENAME), 'utf8')).toBe(malformed);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('records non-shared adapter content for ownership checks', async () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      await recordFile(tmpDir, 'codex', 'canonical content\n');
      const firstHash = (await readManifest(tmpDir)).files?.codex;
      await recordFile(tmpDir, 'codex', 'canonical content\r\n');
      const manifest = await readManifest(tmpDir);
      expect(manifest.files?.codex).toMatch(/^[a-f0-9]{64}$/);
      expect(manifest.files?.codex).toBe(firstHash);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('recordWritten creates the manifest file and marks the adapter id written', async () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      await recordWritten(tmpDir, 'qodo');
      expect(existsSync(join(tmpDir, MANIFEST_FILENAME))).toBe(true);
      const manifest = await readManifest(tmpDir);
      expect(manifest.written['qodo']).toBe(true);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('recordWritten is idempotent and preserves other adapter ids already recorded', async () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      await recordWritten(tmpDir, 'qodo');
      await recordWritten(tmpDir, 'another-guarded-adapter');
      await recordWritten(tmpDir, 'qodo'); // repeat, should be a no-op

      const manifest = await readManifest(tmpDir);
      expect(manifest.written['qodo']).toBe(true);
      expect(manifest.written['another-guarded-adapter']).toBe(true);
      expect(Object.keys(manifest.written)).toHaveLength(2);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('writes readable, stable JSON (trailing newline, 2-space indent)', async () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      await recordWritten(tmpDir, 'qodo');
      const raw = readFileSync(join(tmpDir, MANIFEST_FILENAME), 'utf8');
      expect(raw.endsWith('\n')).toBe(true);
      expect(raw).toContain('  "written"');
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });
});
