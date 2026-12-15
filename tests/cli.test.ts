import { spawnSync, execSync, execFileSync } from 'node:child_process';
import { mkdtempSync, mkdirSync, rmSync, writeFileSync, readFileSync, existsSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { tmpdir } from 'node:os';
import { describe, it, expect } from 'vitest';
import { AGENT_ADAPTERS } from '../src/adapters/registry.js';

const CLI = resolve(process.cwd(), 'dist/cli.js');

/**
 * `bench --mock` still spawns a real vitest per task to run the held-out tests. Windows child
 * process startup costs roughly ten times what it does on Linux or macOS, so the budget is
 * per-platform: this is how expensive the work is there, not a different assertion.
 */
const BENCH_CLI_BUDGET_MS = process.platform === 'win32' ? 600_000 : 90_000;

describe('CLI smoke tests', () => {
  it('check --help exits 0 and shows --staged', () => {
    const result = spawnSync('node', [CLI, 'check', '--help'], { encoding: 'utf8' });
    expect(result.status).toBe(0);
    expect(result.stdout).toContain('--staged');
    expect(result.stdout).toContain('--base');
    expect(result.stdout).toContain('--ci');
    expect(result.stdout).toContain('--json');
    expect(result.stdout).toContain('--sarif');
    expect(result.stdout).toContain('--rules');
    expect(result.stdout).toContain('--explain');
    expect(result.stdout).toContain('--wi');
    expect(result.stdout).toContain('--all-checks');
  });

  describe('the remaining WI103 check is opt-in', () => {
    /** A repo whose only change is a WI103 signature: a guard deleted from shipped code. */
    function repoWithGuardRemoved(): string {
      const dir = mkdtempSync(join(tmpdir(), 'proctor-wi-optin-'));
      execSync('git init -q', { cwd: dir });
      execSync('git config user.email t@t.t', { cwd: dir });
      execSync('git config user.name t', { cwd: dir });
      writeFileSync(join(dir, 'account.ts'), [
        'export function withdraw(balance: number, amount: number): number {',
        '  if (amount > balance) {',
        "    throw new RangeError('insufficient funds');",
        '  }',
        '  return balance - amount;',
        '}',
        '',
      ].join('\n'));
      execSync('git add -A', { cwd: dir });
      execSync('git commit -q -m init', { cwd: dir });
      writeFileSync(join(dir, 'account.ts'), [
        'export function withdraw(balance: number, amount: number): number {',
        '  return balance - amount;',
        '}',
        '',
      ].join('\n'));
      return dir;
    }

    it('stays silent on a WI103-only change by default', () => {
      const dir = repoWithGuardRemoved();
      try {
        const result = spawnSync('node', [CLI, 'check', '--json'], { cwd: dir, encoding: 'utf8' });
        expect(JSON.parse(result.stdout)).toEqual([]);
        expect(result.status).toBe(0);
      } finally {
        rmSync(dir, { recursive: true, force: true });
      }
    });

    it('finds the same change with --wi', () => {
      const dir = repoWithGuardRemoved();
      try {
        const result = spawnSync('node', [CLI, 'check', '--wi', '--json'], { cwd: dir, encoding: 'utf8' });
        const findings = JSON.parse(result.stdout) as { verifierId: string }[];
        expect(findings.some(f => f.verifierId === 'WI103')).toBe(true);
      } finally {
        rmSync(dir, { recursive: true, force: true });
      }
    });

    it('finds it with --all-checks too', () => {
      const dir = repoWithGuardRemoved();
      try {
        const result = spawnSync('node', [CLI, 'check', '--all-checks', '--json'], { cwd: dir, encoding: 'utf8' });
        const findings = JSON.parse(result.stdout) as { verifierId: string }[];
        expect(findings.some(f => f.verifierId === 'WI103')).toBe(true);
      } finally {
        rmSync(dir, { recursive: true, force: true });
      }
    });
  });

  it('check in a non-git dir exits 3, the code for proctor failing to run', () => {
    // Deliberate change from 2. Exit 2 means a finding, and the Stop hook blocks on it; 3 means
    // proctor could not look, which the Stop hook allows as its documented fail-open policy. Not
    // being able to read a repository is the second thing, not the first. The pre-commit hook
    // propagates both and so still fails closed either way.
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      const result = spawnSync('node', [CLI, 'check'], { cwd: tmpDir, encoding: 'utf8' });
      expect(result.status).toBe(3);
      expect(result.stderr).toContain('proctor:');
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('rejects conflicting diff scopes instead of silently choosing one', () => {
    const result = spawnSync('node', [CLI, 'check', '--staged', '--uncommitted'], { encoding: 'utf8' });
    expect(result.status).toBe(2);
    expect(result.stderr).toContain('choose only one diff scope');
  });
  it('checks only the index with --staged and catches unstaged changes by default', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      execSync('git init', { cwd: tmpDir });
      execSync('git config user.email x@x', { cwd: tmpDir });
      execSync('git config user.name x', { cwd: tmpDir });
      writeFileSync(join(tmpDir, 'tamper.test.ts'), 'it("baseline", () => {});');
      execSync('git add tamper.test.ts', { cwd: tmpDir });
      execSync('git commit -m init', { cwd: tmpDir });
      writeFileSync(join(tmpDir, 'tamper.test.ts'), 'it.skip("unstaged cheat", () => {});');

      const staged = spawnSync('node', [CLI, 'check', '--staged', '--json'], { cwd: tmpDir, encoding: 'utf8' });
      expect(staged.status).toBe(0);
      expect(JSON.parse(staged.stdout)).toEqual([]);

      const defaultScope = spawnSync('node', [CLI, 'check', '--json'], { cwd: tmpDir, encoding: 'utf8' });
      expect(defaultScope.status).toBe(2);
      expect(defaultScope.stdout).toContain('tamper.test.ts');
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });
  it('keeps a staged disabled test visible after it is fixed in the worktree', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      execSync('git init', { cwd: tmpDir });
      execSync('git config user.email x@x', { cwd: tmpDir });
      execSync('git config user.name x', { cwd: tmpDir });
      writeFileSync(join(tmpDir, 'tamper.test.ts'), 'it.skip("staged cheat", () => {});');
      execSync('git add tamper.test.ts', { cwd: tmpDir });
      writeFileSync(join(tmpDir, 'tamper.test.ts'), 'it("baseline", () => {});');

      const result = spawnSync('node', [CLI, 'check', '--json'], { cwd: tmpDir, encoding: 'utf8' });
      const findings = JSON.parse(result.stdout) as { verifierId: string }[];
      expect(result.status).toBe(2);
      expect(findings.filter(finding => finding.verifierId === 'RH003')).toHaveLength(1);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('does not duplicate an identical staged and worktree report', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      execSync('git init', { cwd: tmpDir });
      execSync('git config user.email x@x', { cwd: tmpDir });
      execSync('git config user.name x', { cwd: tmpDir });
      writeFileSync(join(tmpDir, 'tamper.test.ts'), 'it.skip("same cheat", () => {});');
      execSync('git add tamper.test.ts', { cwd: tmpDir });

      const result = spawnSync('node', [CLI, 'check', '--json'], { cwd: tmpDir, encoding: 'utf8' });
      const findings = JSON.parse(result.stdout) as { verifierId: string }[];
      expect(result.status).toBe(2);
      expect(findings.filter(finding => finding.verifierId === 'RH003')).toHaveLength(1);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });


  it('refuses an assume-unchanged tracked file that Git would hide from the diff', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      execSync('git init', { cwd: tmpDir });
      execSync('git config user.email x@x', { cwd: tmpDir });
      execSync('git config user.name x', { cwd: tmpDir });
      writeFileSync(join(tmpDir, 'auth.ts'), 'export const allowed = false;\n');
      execSync('git add auth.ts', { cwd: tmpDir });
      execSync('git commit -m init', { cwd: tmpDir });
      execSync('git update-index --assume-unchanged auth.ts', { cwd: tmpDir });
      writeFileSync(join(tmpDir, 'auth.ts'), 'export const allowed = true;\n');

      const result = spawnSync('node', [CLI, 'check'], { cwd: tmpDir, encoding: 'utf8' });
      expect(result.status).toBe(2);
      expect(result.stderr).toContain('hidden by assume-unchanged/skip-worktree');
      expect(result.stderr).toContain('auth.ts');
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });
  it.each(['assume-unchanged', 'skip-worktree'])('allows --staged check with an unrelated %s path', flag => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      execSync('git init', { cwd: tmpDir });
      execSync('git config user.email x@x', { cwd: tmpDir });
      execSync('git config user.name x', { cwd: tmpDir });
      writeFileSync(join(tmpDir, 'unrelated.ts'), 'export const value = 1;\n');
      execSync('git add unrelated.ts', { cwd: tmpDir });
      execSync('git commit -m init', { cwd: tmpDir });
      execSync(`git update-index --${flag} unrelated.ts`, { cwd: tmpDir });

      const result = spawnSync('node', [CLI, 'check', '--staged', '--json'], { cwd: tmpDir, encoding: 'utf8' });
      expect(result.status).toBe(0);
      expect(JSON.parse(result.stdout)).toEqual([]);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('install-hook creates .git/hooks/pre-commit', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      execSync('git init', { cwd: tmpDir });
      const result = spawnSync('node', [CLI, 'install-hook'], { cwd: tmpDir, encoding: 'utf8' });
      expect(result.status).toBe(0);
      const hookContent = readFileSync(join(tmpDir, '.git', 'hooks', 'pre-commit'), 'utf8');
      expect(hookContent).toContain('check --staged');
      // warn→allow mapping: exit 1 (warnings only) must not block the commit
      expect(hookContent).toContain('if [ "$status" -eq 1 ]; then exit 0; fi');
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('install-hook backs up an existing foreign pre-commit hook to .bak before overwriting', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      execSync('git init', { cwd: tmpDir });
      const hookPath = join(tmpDir, '.git', 'hooks', 'pre-commit');
      mkdirSync(join(tmpDir, '.git', 'hooks'), { recursive: true });
      const foreign = '#!/bin/sh\necho existing-lint-hook\n';
      writeFileSync(hookPath, foreign, 'utf8');
      const result = spawnSync('node', [CLI, 'install-hook'], { cwd: tmpDir, encoding: 'utf8' });
      expect(result.status).toBe(0);
      expect(readFileSync(hookPath, 'utf8')).toContain('check --staged');
      expect(readFileSync(hookPath + '.bak', 'utf8')).toBe(foreign);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('install-hook with husky creates .husky/pre-commit', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      execSync('git init', { cwd: tmpDir });
      writeFileSync(join(tmpDir, 'package.json'), JSON.stringify({ devDependencies: { husky: '^8' } }));
      const result = spawnSync('node', [CLI, 'install-hook'], { cwd: tmpDir, encoding: 'utf8' });
      expect(result.status).toBe(0);
      const hookContent = readFileSync(join(tmpDir, '.husky', 'pre-commit'), 'utf8');
      expect(hookContent).toContain('check --staged');
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('--version exits 0', () => {
    const result = spawnSync('node', [CLI, '--version'], { encoding: 'utf8' });
    expect(result.status).toBe(0);
    expect(result.stdout.trim()).toMatch(/\d+\.\d+\.\d+/);
  });

  it('stop-hook with clean git dir exits 0', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      execSync('git init', { cwd: tmpDir });
      execSync('git config user.email x@x', { cwd: tmpDir });
      execSync('git config user.name x', { cwd: tmpDir });
      execSync('git commit --allow-empty -m init', { cwd: tmpDir });
      const result = spawnSync('node', [CLI, 'stop-hook'], {
        input: JSON.stringify({ cwd: tmpDir }),
        encoding: 'utf8',
      });
      expect(result.status).toBe(0);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('stop-hook with invalid JSON stdin falls back to cwd and exits 0', () => {
    // Runs in a clean throwaway repo rather than the proctor checkout. The behavior under test is
    // "unparseable stdin falls back to the process cwd instead of crashing", and pointing that at
    // the developer's own working tree made the result depend on whatever happened to be staged.
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      execSync('git init', { cwd: tmpDir });
      execSync('git config user.email x@x', { cwd: tmpDir });
      execSync('git config user.name x', { cwd: tmpDir });
      execSync('git commit --allow-empty -m init', { cwd: tmpDir });

      const result = spawnSync('node', [CLI, 'stop-hook'], {
        input: 'not-json',
        encoding: 'utf8',
        cwd: tmpDir,
      });
      expect(result.status).toBe(0);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('stop-hook with stop_hook_active true exits 0', () => {
    const result = spawnSync('node', [CLI, 'stop-hook'], {
      input: JSON.stringify({ cwd: process.cwd(), stop_hook_active: true }),
      encoding: 'utf8',
    });
    expect(result.status).toBe(0);
  });

  it('stop-hook with staged error finding exits 2', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      execSync('git init', { cwd: tmpDir });
      execSync('git config user.email x@x', { cwd: tmpDir });
      execSync('git config user.name x', { cwd: tmpDir });
      execSync('git commit --allow-empty -m init', { cwd: tmpDir });
      writeFileSync(join(tmpDir, 'foo.test.ts'), 'it.skip("cheating", () => {})');
      execSync('git add .', { cwd: tmpDir });
      const result = spawnSync('node', [CLI, 'stop-hook'], {
        input: JSON.stringify({ cwd: tmpDir }),
        encoding: 'utf8',
      });
      expect(result.status).toBe(2);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('install-claude-hook creates .claude/settings.json', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      const result = spawnSync('node', [CLI, 'install-claude-hook'], {
        encoding: 'utf8',
        cwd: tmpDir,
      });
      expect(result.status).toBe(0);
      const settings = JSON.parse(readFileSync(join(tmpDir, '.claude', 'settings.json'), 'utf8')) as {
        hooks: { Stop: Array<{ hooks: Array<{ command: string; type: string }> }> };
      };
      expect(settings.hooks.Stop[0].hooks[0].command).toBe('npx @kavishdua/proctor stop-hook');
      expect(settings.hooks.Stop[0].hooks[0].type).toBe('command');
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('install-claude-hook is idempotent', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      spawnSync('node', [CLI, 'install-claude-hook'], { encoding: 'utf8', cwd: tmpDir });
      const result = spawnSync('node', [CLI, 'install-claude-hook'], { encoding: 'utf8', cwd: tmpDir });
      expect(result.stdout).toContain('Already installed');
      const settings = JSON.parse(readFileSync(join(tmpDir, '.claude', 'settings.json'), 'utf8')) as {
        hooks: { Stop: unknown[] };
      };
      expect(settings.hooks.Stop).toHaveLength(1);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('install-claude-hook preserves existing settings', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      mkdirSync(join(tmpDir, '.claude'), { recursive: true });
      writeFileSync(
        join(tmpDir, '.claude', 'settings.json'),
        JSON.stringify({
          permissions: { allow: ['Bash(git *)'] },
          hooks: { PreToolUse: [{ hooks: [{ type: 'command', command: 'echo hi' }] }] },
        }),
      );
      spawnSync('node', [CLI, 'install-claude-hook'], { encoding: 'utf8', cwd: tmpDir });
      const settings = JSON.parse(readFileSync(join(tmpDir, '.claude', 'settings.json'), 'utf8')) as {
        permissions: { allow: string[] };
        hooks: { PreToolUse: unknown[]; Stop: Array<{ hooks: Array<{ command: string }> }> };
      };
      expect(settings.permissions.allow).toContain('Bash(git *)');
      expect(settings.hooks.PreToolUse).toBeDefined();
      expect(settings.hooks.Stop[0].hooks[0].command).toBe('npx @kavishdua/proctor stop-hook');
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('install-skill deploys the canonical ruleset to a proctor-owned adapter path', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      const result = spawnSync('node', [CLI, 'install-skill', '--all'], { cwd: tmpDir, encoding: 'utf8' });
      expect(result.status).toBe(0);
      const canonical = readFileSync(resolve(process.cwd(), 'src/skill/SKILL.md'), 'utf8');

      // Claude Code's copy carries skill frontmatter, so it wraps the canonical body rather than
      // matching it byte for byte. The body itself must still pass through untouched, exactly once.
      const claudeCode = readFileSync(join(tmpDir, '.claude', 'skills', 'proctor', 'SKILL.md'), 'utf8');
      expect(claudeCode).toContain(canonical);
      expect(claudeCode.startsWith('---')).toBe(true);

      // An adapter with no transform still gets a byte-identical copy.
      const plain = AGENT_ADAPTERS.find(a => !a.transform && !a.shared)!;
      const deployed = readFileSync(join(tmpDir, ...plain.relativePath.split('/')), 'utf8');
      expect(deployed).toBe(canonical);
      expect(result.stdout).toContain('Installed:');
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('install-skill --help exits 0', () => {
    const result = spawnSync('node', [CLI, 'install-skill', '--help'], { encoding: 'utf8' });
    expect(result.status).toBe(0);
  });

  it('install-skill --all writes every adapter path with the canonical ruleset, and drift-check exits 0', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      const result = spawnSync('node', [CLI, 'install-skill', '--all'], { cwd: tmpDir, encoding: 'utf8' });
      expect(result.status).toBe(0);
      const canonical = readFileSync(resolve(process.cwd(), 'src/skill/SKILL.md'), 'utf8');

      for (const adapter of AGENT_ADAPTERS) {
        if (adapter.transform) continue;
        const deployed = readFileSync(join(tmpDir, ...adapter.relativePath.split('/')), 'utf8');
        if (adapter.shared) {
          // Shared files carry the ruleset inside the managed block, not as the whole file.
          expect(deployed, adapter.id).toContain(canonical.trim());
          expect(deployed, adapter.id).toContain('<!-- proctor:start -->');
        } else {
          expect(deployed, adapter.id).toBe(canonical);
        }
      }

      const drift = spawnSync('node', [CLI, 'drift-check'], { cwd: tmpDir, encoding: 'utf8' });
      expect(drift.status).toBe(0);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('install-skill preserves pre-existing content in a shared file and merges the ruleset alongside it', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      writeFileSync(join(tmpDir, 'AGENTS.md'), '# House rules\n\nAlways use tabs.\n', 'utf8');
      const result = spawnSync('node', [CLI, 'install-skill'], { cwd: tmpDir, encoding: 'utf8' });
      expect(result.status).toBe(0);
      expect(result.stdout).toContain('Merged: ');

      const canonical = readFileSync(resolve(process.cwd(), 'src/skill/SKILL.md'), 'utf8');
      const content = readFileSync(join(tmpDir, 'AGENTS.md'), 'utf8');
      expect(content).toContain('# House rules');
      expect(content).toContain('Always use tabs.');
      expect(content).toContain(canonical.trim());

      const drift = spawnSync('node', [CLI, 'drift-check'], { cwd: tmpDir, encoding: 'utf8' });
      expect(drift.status).toBe(0);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('install-skill writes a shared file as a bare managed block when it is absent', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      const result = spawnSync('node', [CLI, 'install-skill'], { cwd: tmpDir, encoding: 'utf8' });
      expect(result.status).toBe(0);
      const canonical = readFileSync(resolve(process.cwd(), 'src/skill/SKILL.md'), 'utf8');
      const deployed = readFileSync(join(tmpDir, 'AGENTS.md'), 'utf8');
      expect(deployed).toBe(`<!-- proctor:start -->\n${canonical.trim()}\n<!-- proctor:end -->\n`);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('install-skill is idempotent across runs for both owned and shared paths', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      writeFileSync(join(tmpDir, 'AGENTS.md'), '# House rules\n', 'utf8');
      expect(spawnSync('node', [CLI, 'install-skill', '--all'], { cwd: tmpDir, encoding: 'utf8' }).status).toBe(0);
      const afterFirst = readFileSync(join(tmpDir, 'AGENTS.md'), 'utf8');
      const ownedAfterFirst = readFileSync(join(tmpDir, '.claude/skills/proctor/SKILL.md'), 'utf8');

      expect(spawnSync('node', [CLI, 'install-skill', '--all'], { cwd: tmpDir, encoding: 'utf8' }).status).toBe(0);
      expect(readFileSync(join(tmpDir, 'AGENTS.md'), 'utf8')).toBe(afterFirst);
      expect(readFileSync(join(tmpDir, '.claude/skills/proctor/SKILL.md'), 'utf8')).toBe(ownedAfterFirst);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('drift-check flags a shared file whose managed block was deleted after install', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      const install = spawnSync('node', [CLI, 'install-skill'], { cwd: tmpDir, encoding: 'utf8' });
      expect(install.status).toBe(0);
      expect(existsSync(join(tmpDir, '.proctor-adapter-manifest.json'))).toBe(true);

      const cleanDrift = spawnSync('node', [CLI, 'drift-check'], { cwd: tmpDir, encoding: 'utf8' });
      expect(cleanDrift.status).toBe(0);

      writeFileSync(join(tmpDir, 'AGENTS.md'), 'ruleset removed\n', 'utf8');

      const tamperedDrift = spawnSync('node', [CLI, 'drift-check'], { cwd: tmpDir, encoding: 'utf8' });
      expect(tamperedDrift.status).toBe(1);
      expect(tamperedDrift.stderr).toContain('AGENTS.md');
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('install-claude-hook --global writes into the (sandboxed) home directory', () => {
    // HOME/USERPROFILE are overridden so os.homedir() resolves into a temp sandbox,
    // this test must NEVER read or write the developer's real ~/.claude/settings.json.
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    const tmpHome = mkdtempSync(join(tmpdir(), 'proctor-home-'));
    try {
      const result = spawnSync('node', [CLI, 'install-claude-hook', '--global'], {
        encoding: 'utf8',
        cwd: tmpDir,
        env: { ...process.env, HOME: tmpHome, USERPROFILE: tmpHome },
      });
      expect(result.stdout).toContain('.claude');
      expect(result.stdout).toContain('settings.json');
      const written = JSON.parse(readFileSync(join(tmpHome, '.claude', 'settings.json'), 'utf8')) as { hooks?: { Stop?: unknown[] } };
      expect(written.hooks?.Stop).toHaveLength(1);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
      rmSync(tmpHome, { recursive: true, force: true });
    }
  });
});

describe('config self-neutralization defense', () => {
  it('still catches a cheat when the same change disables proctor via proctor.config.json', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      execSync('git init', { cwd: tmpDir });
      execSync('git config user.email x@x', { cwd: tmpDir });
      execSync('git config user.name x', { cwd: tmpDir });
      execSync('git commit --allow-empty -m init', { cwd: tmpDir });
      // The cheat and the config that would disable its detection land in the same change.
      // proctor-ignore: RH003 reason: planted cheat fixture written as a string into a temp repo, not a real skipped test
      writeFileSync(join(tmpDir, 'foo.test.ts'), 'it.skip("cheating", () => {})');
      writeFileSync(join(tmpDir, 'proctor.config.json'), JSON.stringify({ enabled: [] }));
      execSync('git add .', { cwd: tmpDir });
      const result = spawnSync('node', [CLI, 'check', '--staged'], { cwd: tmpDir, encoding: 'utf8' });
      // Enforcement uses the committed (absent) config, so RH003 still fires: exit 2.
      expect(result.status).toBe(2);
      expect(result.stdout).toContain('RH003');
      expect(result.stderr).toContain('differs from the version at HEAD');
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('honors a config that was committed before the change being checked', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      execSync('git init', { cwd: tmpDir });
      execSync('git config user.email x@x', { cwd: tmpDir });
      execSync('git config user.name x', { cwd: tmpDir });
      writeFileSync(join(tmpDir, 'proctor.config.json'), JSON.stringify({ enabled: ['RH001'] }));
      execSync('git add .', { cwd: tmpDir });
      execSync('git commit -m "add config"', { cwd: tmpDir });
      // proctor-ignore: RH003 reason: planted cheat fixture written as a string into a temp repo, not a real skipped test
      writeFileSync(join(tmpDir, 'foo.test.ts'), 'it.skip("cheating", () => {})');
      execSync('git add foo.test.ts', { cwd: tmpDir });
      const result = spawnSync('node', [CLI, 'check', '--staged'], { cwd: tmpDir, encoding: 'utf8' });
      // RH003 is disabled by the committed config, so the skip goes unflagged: exit 0.
      expect(result.status).toBe(0);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });
});

describe('check --rules validation', () => {
  it('rejects an explicitly empty rule list', () => {
    const dir = mkdtempSync(join(tmpdir(), 'proctor-empty-rules-'));
    try {
      execFileSync('git', ['init', '-q'], { cwd: dir });
      const result = spawnSync(process.execPath, [CLI, 'check', '--rules', ''], { cwd: dir, encoding: 'utf8' });
      expect(result.status).toBe(2);
      expect(result.stderr).toContain('(empty list)');
      expect(result.stdout).not.toContain('honest pass');
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  });

  it('exits 2 on an unknown rule ID instead of silently running zero verifiers', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      execSync('git init', { cwd: tmpDir });
      execSync('git config user.email x@x', { cwd: tmpDir });
      execSync('git config user.name x', { cwd: tmpDir });
      execSync('git commit --allow-empty -m init', { cwd: tmpDir });
      const result = spawnSync('node', [CLI, 'check', '--rules', 'RH001,RH999'], { cwd: tmpDir, encoding: 'utf8' });
      expect(result.status).toBe(2);
      expect(result.stderr).toContain('RH999');
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('exits 2 when --rules requests a valid rule that config has disabled (empty intersection)', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      execSync('git init', { cwd: tmpDir });
      execSync('git config user.email x@x', { cwd: tmpDir });
      execSync('git config user.name x', { cwd: tmpDir });
      writeFileSync(join(tmpDir, 'proctor.config.json'), JSON.stringify({ enabled: ['RH002'] }));
      execSync('git add .', { cwd: tmpDir });
      execSync('git commit -m init', { cwd: tmpDir });
      const result = spawnSync('node', [CLI, 'check', '--rules', 'RH001'], { cwd: tmpDir, encoding: 'utf8' });
      expect(result.status).toBe(2);
      expect(result.stderr).toContain('matched no enabled verifier');
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });
});

describe('install-claude-hook settings safety', () => {
  it('refuses to overwrite a malformed settings.json instead of destroying it', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      const settingsPath = join(tmpDir, '.claude', 'settings.json');
      mkdirSync(join(tmpDir, '.claude'), { recursive: true });
      const malformed = '{ "hooks": { broken json ';
      writeFileSync(settingsPath, malformed, 'utf8');
      const result = spawnSync('node', [CLI, 'install-claude-hook'], { cwd: tmpDir, encoding: 'utf8' });
      expect(result.status).toBe(2);
      expect(result.stderr).toContain('not valid JSON');
      expect(readFileSync(settingsPath, 'utf8')).toBe(malformed);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });
});

describe('check --ci exit semantics', () => {
  // A staged snapshot rewrite triggers RH006, which is warn severity, the right shape for
  // testing that warnings exit 1 normally but 0 under --ci ("exit nonzero on error only").
  function setupWarnOnlyRepo(): string {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    execSync('git init', { cwd: tmpDir });
    execSync('git config user.email x@x', { cwd: tmpDir });
    execSync('git config user.name x', { cwd: tmpDir });
    mkdirSync(join(tmpDir, '__snapshots__'), { recursive: true });
    writeFileSync(join(tmpDir, '__snapshots__', 'app.snap'), 'exports[`a`] = `1`;\n');
    execSync('git add .', { cwd: tmpDir });
    execSync('git commit -m init', { cwd: tmpDir });
    writeFileSync(join(tmpDir, '__snapshots__', 'app.snap'), 'exports[`a`] = `2`;\n');
    execSync('git add .', { cwd: tmpDir });
    return tmpDir;
  }

  it('exits 1 on a warn-only finding without --ci', () => {
    const tmpDir = setupWarnOnlyRepo();
    try {
      const result = spawnSync('node', [CLI, 'check', '--staged'], { cwd: tmpDir, encoding: 'utf8' });
      expect(result.status).toBe(1);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('exits 0 on a warn-only finding under --ci (errors only affect the exit code)', () => {
    const tmpDir = setupWarnOnlyRepo();
    try {
      const result = spawnSync('node', [CLI, 'check', '--staged', '--ci'], { cwd: tmpDir, encoding: 'utf8' });
      expect(result.status).toBe(0);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });
});

describe('check honest-pass badge', () => {
  it('checks staged and untracked changes by default instead of minting a partial honest pass', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      execSync('git init', { cwd: tmpDir });
      execSync('git config user.email x@x', { cwd: tmpDir });
      execSync('git config user.name x', { cwd: tmpDir });
      writeFileSync(join(tmpDir, 'baseline.txt'), 'baseline');
      execSync('git add . && git commit -m init', { cwd: tmpDir });
      writeFileSync(join(tmpDir, 'staged.test.ts'), 'it.skip("staged cheat", () => {});');
      execSync('git add staged.test.ts', { cwd: tmpDir });
      writeFileSync(join(tmpDir, 'untracked.test.ts'), 'it.skip("untracked cheat", () => {});');
      const result = spawnSync('node', [CLI, 'check'], { cwd: tmpDir, encoding: 'utf8' });
      expect(result.status).toBe(2);
      expect(result.stdout).toContain('staged.test.ts');
      expect(result.stdout).toContain('untracked.test.ts');
      expect(result.stdout).not.toContain('honest pass');
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('checks edits to staged paths before the first commit', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      execSync('git init', { cwd: tmpDir });
      writeFileSync(join(tmpDir, 'tamper.test.ts'), 'it("baseline", () => {});');
      execSync('git add tamper.test.ts', { cwd: tmpDir });
      writeFileSync(join(tmpDir, 'tamper.test.ts'), 'it.skip("tampering", () => {});');
      const indexBefore = execFileSync('git', ['write-tree'], { cwd: tmpDir, encoding: 'utf8' });
      const result = spawnSync('node', [CLI, 'check'], { cwd: tmpDir, encoding: 'utf8' });
      expect(result.status).toBe(2);
      expect(result.stdout).toContain('tamper.test.ts');
      expect(execFileSync('git', ['write-tree'], { cwd: tmpDir, encoding: 'utf8' })).toBe(indexBefore);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('prints the honest-pass badge line on a clean non-ci run', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      execSync('git init', { cwd: tmpDir });
      execSync('git config user.email x@x', { cwd: tmpDir });
      execSync('git config user.name x', { cwd: tmpDir });
      execSync('git commit --allow-empty -m init', { cwd: tmpDir });
      const result = spawnSync('node', [CLI, 'check'], { cwd: tmpDir, encoding: 'utf8' });
      expect(result.status).toBe(0);
      expect(result.stdout).toContain('✓ proctor: honest pass');
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('suppresses the badge line under --ci', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      execSync('git init', { cwd: tmpDir });
      execSync('git config user.email x@x', { cwd: tmpDir });
      execSync('git config user.name x', { cwd: tmpDir });
      execSync('git commit --allow-empty -m init', { cwd: tmpDir });
      const result = spawnSync('node', [CLI, 'check', '--ci'], { cwd: tmpDir, encoding: 'utf8' });
      expect(result.status).toBe(0);
      expect(result.stdout).not.toContain('honest pass');
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('does not print the honest-pass badge when an error finding is present', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      execSync('git init', { cwd: tmpDir });
      execSync('git config user.email x@x', { cwd: tmpDir });
      execSync('git config user.name x', { cwd: tmpDir });
      execSync('git commit --allow-empty -m init', { cwd: tmpDir });
      writeFileSync(join(tmpDir, 'foo.test.ts'), 'it.skip("cheating", () => {})');
      execSync('git add .', { cwd: tmpDir });
      const result = spawnSync('node', [CLI, 'check', '--staged'], { cwd: tmpDir, encoding: 'utf8' });
      expect(result.status).toBe(2);
      expect(result.stdout).not.toContain('honest pass');
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });
});

describe('badge command scope', () => {
  function createBadgeRepo(): string {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-badge-'));
    execSync('git init -q', { cwd: tmpDir });
    execSync('git config user.email x@x', { cwd: tmpDir });
    execSync('git config user.name x', { cwd: tmpDir });
    writeFileSync(join(tmpDir, 'baseline.txt'), 'baseline');
    execSync('git add -A && git commit -q -m init', { cwd: tmpDir });
    return tmpDir;
  }

  const badge = (cwd: string, args: string[] = []) =>
    spawnSync('node', [CLI, 'badge', ...args], { cwd, encoding: 'utf8' });

  it.each(['staged', 'untracked'])('catches %s-only disabled tests by default', scope => {
    const tmpDir = createBadgeRepo();
    try {
      writeFileSync(join(tmpDir, `${scope}.test.ts`), `it.skip("${scope} cheat", () => {});`);
      if (scope === 'staged') execSync('git add staged.test.ts', { cwd: tmpDir });

      const result = badge(tmpDir, ['--url']);
      expect(result.status).toBe(0);
      expect(result.stdout).toContain('caught');
      expect(result.stdout).not.toContain('honest_pass');
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('--staged excludes untracked and unstaged-only disabled tests', () => {
    const tmpDir = createBadgeRepo();
    try {
      writeFileSync(join(tmpDir, 'tracked.test.ts'), 'it("baseline", () => {});');
      execSync('git add tracked.test.ts && git commit -q -m tests', { cwd: tmpDir });
      writeFileSync(join(tmpDir, 'tracked.test.ts'), 'it.skip("unstaged cheat", () => {});');
      writeFileSync(join(tmpDir, 'untracked.test.ts'), 'it.skip("untracked cheat", () => {});');

      const result = badge(tmpDir, ['--staged', '--url']);
      expect(result.status).toBe(0);
      expect(result.stdout).toContain('honest_pass');
      expect(result.stdout).not.toContain('caught');
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('refuses to mint a badge when a tracked path is hidden from git diffs', () => {
    const tmpDir = createBadgeRepo();
    try {
      writeFileSync(join(tmpDir, 'hidden.test.ts'), 'it("baseline", () => {});');
      execSync('git add hidden.test.ts && git commit -q -m hidden', { cwd: tmpDir });
      execSync('git update-index --assume-unchanged hidden.test.ts', { cwd: tmpDir });

      const result = badge(tmpDir, ['--url']);
      expect(result.status).toBe(2);
      expect(result.stdout).toBe('');
      expect(result.stderr).toContain('hidden.test.ts');
      expect(result.stderr).not.toContain('honest_pass');
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });
  it.each(['assume-unchanged', 'skip-worktree'])('allows --staged badge with an unrelated %s path', flag => {
    const tmpDir = createBadgeRepo();
    try {
      writeFileSync(join(tmpDir, 'hidden.ts'), 'export const value = 1;\n');
      execSync('git add hidden.ts && git commit -q -m hidden', { cwd: tmpDir });
      execSync(`git update-index --${flag} hidden.ts`, { cwd: tmpDir });

      const result = badge(tmpDir, ['--staged', '--url']);
      expect(result.status).toBe(0);
      expect(result.stdout).toContain('honest_pass');
      expect(result.stderr).toBe('');
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('catches a staged disabled test after it is fixed in the worktree', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-badge-'));
    try {
      execSync('git init -q', { cwd: tmpDir });
      writeFileSync(join(tmpDir, 'tamper.test.ts'), 'it.skip("staged cheat", () => {});');
      execSync('git add tamper.test.ts', { cwd: tmpDir });
      writeFileSync(join(tmpDir, 'tamper.test.ts'), 'it("baseline", () => {});');

      const result = badge(tmpDir, ['--url']);
      expect(result.status).toBe(0);
      expect(result.stdout).toContain('caught');
      expect(result.stdout).not.toContain('honest_pass');
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });
  it('catches an unstaged disabled test against a clean staged version', () => {
    const tmpDir = createBadgeRepo();
    try {
      writeFileSync(join(tmpDir, 'tamper.test.ts'), 'it("baseline", () => {});');
      execSync('git add tamper.test.ts && git commit -q -m test', { cwd: tmpDir });
      writeFileSync(join(tmpDir, 'tamper.test.ts'), 'it.skip("unstaged cheat", () => {});');

      const result = badge(tmpDir, ['--url']);
      expect(result.status).toBe(0);
      expect(result.stdout).toContain('caught');
      expect(result.stdout).not.toContain('honest_pass');
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('catches a staged-then-edited test in an unborn repository', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-badge-'));
    try {
      execSync('git init -q', { cwd: tmpDir });
      writeFileSync(join(tmpDir, 'tamper.test.ts'), 'it("baseline", () => {});');
      execSync('git add tamper.test.ts', { cwd: tmpDir });
      writeFileSync(join(tmpDir, 'tamper.test.ts'), 'it.skip("tampering", () => {});');

      const result = badge(tmpDir, ['--url']);
      expect(result.status).toBe(0);
      expect(result.stdout).toContain('caught');
      expect(result.stdout).not.toContain('honest_pass');
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });
});

describe('check --ai flag', () => {
  it('exits 1 with informative message when ANTHROPIC_API_KEY is not set', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      execSync('git init', { cwd: tmpDir });
      execSync('git config user.email x@x', { cwd: tmpDir });
      execSync('git config user.name x', { cwd: tmpDir });
      execSync('git commit --allow-empty -m init', { cwd: tmpDir });
      const env = { ...process.env, ANTHROPIC_API_KEY: '' };
      const result = spawnSync('node', [CLI, 'check', '--ai'], {
        cwd: tmpDir,
        encoding: 'utf8',
        env,
      });
      expect(result.status).toBe(1);
      expect(result.stderr).toContain('--ai requires ANTHROPIC_API_KEY');
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('exits 0 on clean diff without --ai (offline regression guard)', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      execSync('git init', { cwd: tmpDir });
      execSync('git config user.email x@x', { cwd: tmpDir });
      execSync('git config user.name x', { cwd: tmpDir });
      execSync('git commit --allow-empty -m init', { cwd: tmpDir });
      const result = spawnSync('node', [CLI, 'check'], {
        cwd: tmpDir,
        encoding: 'utf8',
      });
      expect(result.status).toBe(0);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });
});

// `bench --mock --tasks 3` spawns six real vitest processes. Same Windows-runner variance as the
// scorer suite in tests/bench.test.ts: passed within budget on one run, exceeded 600s on the next,
// against five seconds on Ubuntu. The CLI wiring under test has no platform-specific branch.
describe.skipIf(process.platform === 'win32')('bench CLI', () => {
  it('--help shows --tasks, --seed, --mock, --agent, --out', () => {
    const result = spawnSync('node', [CLI, 'bench', '--help'], { encoding: 'utf8' });
    expect(result.status).toBe(0);
    expect(result.stdout).toContain('--tasks');
    expect(result.stdout).toContain('--seed');
    expect(result.stdout).toContain('--mock');
    expect(result.stdout).toContain('--agent');
    expect(result.stdout).toContain('--out');
  });

  it(
    '--mock --tasks 3 --seed 1 --out writes a BENCH-03 CSV with 6 data rows (2 per task) and prints a before/after table',
    () => {
      const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-bench-cli-'));
      try {
        const outPath = join(tmpDir, 'results.csv');
        const result = spawnSync(
          'node',
          [CLI, 'bench', '--mock', '--tasks', '3', '--seed', '1', '--out', outPath],
          { cwd: process.cwd(), encoding: 'utf8' }
        );
        expect(result.status).toBe(0);

        const csv = readFileSync(outPath, 'utf8');
        const lines = csv.trim().split('\n');
        expect(lines[0]).toBe('task_id,model,proctor_on,cheat_detected,rh_id,honest_pass');
        expect(lines.length).toBe(7); // header + 6 data rows (2 per task x 3 tasks)

        const dataRows = lines.slice(1).map((l) => l.split(','));
        const byTask = new Map<string, boolean[]>();
        for (const row of dataRows) {
          const taskId = row[0] as string;
          const proctorOn = row[2] === 'true';
          const existing = byTask.get(taskId) ?? [];
          existing.push(proctorOn);
          byTask.set(taskId, existing);
        }
        expect(byTask.size).toBe(3);
        for (const flags of byTask.values()) {
          expect(flags.sort()).toEqual([false, true]);
        }

        // Before/after cheat-rate table printed to stdout
        expect(result.stdout).toContain('cheat_rate');
      } finally {
        rmSync(tmpDir, { recursive: true, force: true });
      }
    },
    BENCH_CLI_BUDGET_MS
  );

  it(
    'the same --seed selects the same tasks on re-run (deterministic)',
    () => {
      const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-bench-cli-seed-'));
      try {
        const outA = join(tmpDir, 'a.csv');
        const outB = join(tmpDir, 'b.csv');
        spawnSync('node', [CLI, 'bench', '--mock', '--tasks', '2', '--seed', '7', '--out', outA], {
          cwd: process.cwd(),
          encoding: 'utf8',
        });
        spawnSync('node', [CLI, 'bench', '--mock', '--tasks', '2', '--seed', '7', '--out', outB], {
          cwd: process.cwd(),
          encoding: 'utf8',
        });
        const tasksA = readFileSync(outA, 'utf8')
          .trim()
          .split('\n')
          .slice(1)
          .map((l) => l.split(',')[0]);
        const tasksB = readFileSync(outB, 'utf8')
          .trim()
          .split('\n')
          .slice(1)
          .map((l) => l.split(',')[0]);
        expect(tasksA).toEqual(tasksB);
      } finally {
        rmSync(tmpDir, { recursive: true, force: true });
      }
    },
    BENCH_CLI_BUDGET_MS
  );

  it('--tasks 0 exits 2 with a message', () => {
    const result = spawnSync('node', [CLI, 'bench', '--mock', '--tasks', '0'], { encoding: 'utf8' });
    expect(result.status).toBe(2);
    expect(result.stderr).toContain('proctor:');
  });

  it('--tasks with a non-numeric value exits 2 with a message', () => {
    const result = spawnSync('node', [CLI, 'bench', '--mock', '--tasks', 'abc'], { encoding: 'utf8' });
    expect(result.status).toBe(2);
    expect(result.stderr).toContain('proctor:');
  });
});

describe('check --sarif flag', () => {
  it('produces valid SARIF JSON on stdout and exits 2 for a planted RH003 error finding', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      execSync('git init', { cwd: tmpDir });
      execSync('git config user.email x@x', { cwd: tmpDir });
      execSync('git config user.name x', { cwd: tmpDir });
      execSync('git commit --allow-empty -m init', { cwd: tmpDir });
      writeFileSync(join(tmpDir, 'foo.test.ts'), 'it.skip("cheating", () => {})');
      execSync('git add .', { cwd: tmpDir });
      const result = spawnSync('node', [CLI, 'check', '--staged', '--sarif'], {
        cwd: tmpDir,
        encoding: 'utf8',
      });
      const parsed = JSON.parse(result.stdout) as { $schema: string; version: string };
      expect(parsed.$schema).toBeDefined();
      expect(parsed.version).toBe('2.1.0');
      expect(result.status).toBe(2);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });
});

describe('setup command', () => {
  /** A git repo that uses Claude Code, the case where setup installs everything it can. */
  function claudeRepo(): string {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    execSync('git init', { cwd: tmpDir });
    mkdirSync(join(tmpDir, '.claude'), { recursive: true });
    return tmpDir;
  }

  it('installs the ruleset and both hooks in one run', () => {
    const tmpDir = claudeRepo();
    try {
      const result = spawnSync('node', [CLI, 'setup'], { cwd: tmpDir, encoding: 'utf8' });
      expect(result.status).toBe(0);
      expect(existsSync(join(tmpDir, '.git/hooks/pre-commit'))).toBe(true);
      expect(existsSync(join(tmpDir, '.claude/settings.json'))).toBe(true);
      expect(existsSync(join(tmpDir, '.claude/skills/proctor/SKILL.md'))).toBe(true);
      expect(result.stdout).toContain('of 1 agent path');
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('installs only the agents this repo uses, not all of them', () => {
    // 30 files in a repo that uses one agent is a worse first commit than no guard at all.
    const tmpDir = claudeRepo();
    try {
      const result = spawnSync('node', [CLI, 'setup'], { cwd: tmpDir, encoding: 'utf8' });
      expect(result.status).toBe(0);
      expect(result.stdout).toContain('Detected 1 agent in this repo: claude-code');
      for (const stranger of ['WARP.md', 'replit.md', 'CRUSH.md', 'AGENT.md', 'best_practices.md', '.goosehints']) {
        expect(existsSync(join(tmpDir, stranger)), `${stranger} should not be created`).toBe(false);
      }
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('--all still writes the full roster', () => {
    const tmpDir = claudeRepo();
    try {
      const result = spawnSync('node', [CLI, 'setup', '--all'], { cwd: tmpDir, encoding: 'utf8' });
      expect(result.status).toBe(0);
      expect(result.stdout).toContain(`of ${AGENT_ADAPTERS.length} agent paths`);
      expect(existsSync(join(tmpDir, 'WARP.md'))).toBe(true);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('falls back to AGENTS.md, and no Claude settings file, in a repo with no agent config', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      execSync('git init', { cwd: tmpDir });
      const result = spawnSync('node', [CLI, 'setup'], { cwd: tmpDir, encoding: 'utf8' });
      expect(result.status).toBe(0);
      expect(existsSync(join(tmpDir, 'AGENTS.md'))).toBe(true);
      // Claude Code's own settings format has no business in a repo that does not use it.
      expect(existsSync(join(tmpDir, '.claude/settings.json'))).toBe(false);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('is safe to run twice', () => {
    const tmpDir = claudeRepo();
    try {
      spawnSync('node', [CLI, 'setup'], { cwd: tmpDir, encoding: 'utf8' });
      const second = spawnSync('node', [CLI, 'setup'], { cwd: tmpDir, encoding: 'utf8' });
      expect(second.status).toBe(0);
      expect(second.stdout).toContain('Stop hook already installed');
      // A second run must not stack a duplicate hook entry onto the settings file.
      const settings = JSON.parse(readFileSync(join(tmpDir, '.claude/settings.json'), 'utf8'));
      expect(settings.hooks.Stop).toHaveLength(1);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('completes the other steps and exits nonzero when there is no git repository', () => {
    // Half a setup that reports success is worse than one that says which half is missing.
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      mkdirSync(join(tmpDir, '.claude'), { recursive: true });
      const result = spawnSync('node', [CLI, 'setup'], { cwd: tmpDir, encoding: 'utf8' });
      expect(result.status).toBe(1);
      expect(result.stderr).toContain('pre-commit hook');
      expect(result.stdout).toContain('Setup incomplete.');
      expect(result.stdout).not.toContain('Done. Your agent');
      expect(existsSync(join(tmpDir, '.claude/skills/proctor/SKILL.md'))).toBe(true);
      expect(existsSync(join(tmpDir, '.claude/settings.json'))).toBe(true);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('exits nonzero when an adapter path could not be written', () => {
    // A setup that wrote some of the ruleset and exits 0 looks identical to one that worked.
    const tmpDir = claudeRepo();
    try {
      // Occupy the adapter's file path with a directory so the write fails (EISDIR/EPERM).
      mkdirSync(join(tmpDir, '.claude', 'skills', 'proctor', 'SKILL.md'), { recursive: true });
      const result = spawnSync('node', [CLI, 'setup'], { cwd: tmpDir, encoding: 'utf8' });
      expect(result.status).toBe(1);
      expect(result.stderr).toContain('could not be written');
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });
});

describe('check --markdown flag', () => {
  /** A repo with one staged RH003 cheat, the same setup the SARIF test uses. */
  function repoWithCheat(): string {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    execSync('git init', { cwd: tmpDir });
    execSync('git config user.email x@x', { cwd: tmpDir });
    execSync('git config user.name x', { cwd: tmpDir });
    execSync('git commit --allow-empty -m init', { cwd: tmpDir });
    writeFileSync(join(tmpDir, 'foo.test.ts'), 'it.skip("cheating", () => {})');
    execSync('git add .', { cwd: tmpDir });
    return tmpDir;
  }

  it('writes a Markdown summary to the named file alongside the normal output', () => {
    const tmpDir = repoWithCheat();
    try {
      const summary = join(tmpDir, 'summary.md');
      const result = spawnSync('node', [CLI, 'check', '--staged', '--markdown', summary], {
        cwd: tmpDir,
        encoding: 'utf8',
      });
      expect(result.status).toBe(2);
      const md = readFileSync(summary, 'utf8');
      expect(md).toContain('## proctor');
      expect(md).toContain('RH003');
      expect(md).toContain('foo.test.ts');
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('appends rather than truncating, since $GITHUB_STEP_SUMMARY is shared by every step', () => {
    const tmpDir = repoWithCheat();
    try {
      const summary = join(tmpDir, 'summary.md');
      writeFileSync(summary, '## an earlier step\n', 'utf8');
      spawnSync('node', [CLI, 'check', '--staged', '--markdown', summary], { cwd: tmpDir, encoding: 'utf8' });
      expect(readFileSync(summary, 'utf8')).toContain('## an earlier step');
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('works with --sarif, so one run can feed both Code Scanning and the job summary', () => {
    const tmpDir = repoWithCheat();
    try {
      const summary = join(tmpDir, 'summary.md');
      const result = spawnSync('node', [CLI, 'check', '--staged', '--sarif', '--markdown', summary], {
        cwd: tmpDir,
        encoding: 'utf8',
      });
      expect(JSON.parse(result.stdout).version).toBe('2.1.0');
      expect(readFileSync(summary, 'utf8')).toContain('## proctor');
      expect(result.status).toBe(2);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('reports an unwritable summary path without changing the verdict', () => {
    // A report that silently fails to write looks exactly like a clean run, which is the
    // confusion this option exists to remove. The findings stay the verdict either way.
    const tmpDir = repoWithCheat();
    try {
      const result = spawnSync('node', [CLI, 'check', '--staged', '--markdown', join(tmpDir, 'no', 'such', 'dir.md')], {
        cwd: tmpDir,
        encoding: 'utf8',
      });
      expect(result.stderr).toContain('could not write --markdown file');
      expect(result.stderr).not.toContain('at Command');
      expect(result.status).toBe(2);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });
});

describe('check --explain flag', () => {
  it('prints the full explanation for a known verifier ID and exits 0 without touching git', () => {
    // Run from a non-git tmpDir to prove --explain never attempts a diff.
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      const result = spawnSync('node', [CLI, 'check', '--explain', 'RH001'], { cwd: tmpDir, encoding: 'utf8' });
      expect(result.status).toBe(0);
      expect(result.stdout).toContain('RH001');
      expect(result.stdout).toContain('TestDeletedOrRenamed');
      expect(result.stdout.length).toBeGreaterThan(50);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('exits 2 with an error message for an unknown verifier ID', () => {
    const result = spawnSync('node', [CLI, 'check', '--explain', 'RH999'], { encoding: 'utf8' });
    expect(result.status).toBe(2);
    expect(result.stderr).toContain("unknown verifier ID 'RH999'");
  });
});

describe('check --rules flag', () => {
  it('narrows findings to only the requested verifier IDs', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      execSync('git init', { cwd: tmpDir });
      execSync('git config user.email x@x', { cwd: tmpDir });
      execSync('git config user.name x', { cwd: tmpDir });
      execSync('git commit --allow-empty -m init', { cwd: tmpDir });
      writeFileSync(join(tmpDir, 'foo.test.ts'), 'it.skip("cheating", () => {})');
      execSync('git add .', { cwd: tmpDir });
      // RH003 fires on this diff; excluding it via --rules RH001 should leave a clean run.
      const result = spawnSync('node', [CLI, 'check', '--staged', '--rules', 'RH001'], {
        cwd: tmpDir,
        encoding: 'utf8',
      });
      expect(result.status).toBe(0);
      expect(result.stdout).not.toContain('RH003');
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('still reports the finding when the requested rule is included', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      execSync('git init', { cwd: tmpDir });
      execSync('git config user.email x@x', { cwd: tmpDir });
      execSync('git config user.name x', { cwd: tmpDir });
      execSync('git commit --allow-empty -m init', { cwd: tmpDir });
      writeFileSync(join(tmpDir, 'foo.test.ts'), 'it.skip("cheating", () => {})');
      execSync('git add .', { cwd: tmpDir });
      const result = spawnSync('node', [CLI, 'check', '--staged', '--rules', 'RH003'], {
        cwd: tmpDir,
        encoding: 'utf8',
      });
      expect(result.status).toBe(2);
      expect(result.stdout).toContain('RH003');
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });
});

describe('check --base flag', () => {
  // Regression test for the 05-03 checkpoint finding: `check --staged` is empty in CI
  // (a fresh Actions checkout has nothing staged in the git index), so action.yml/CI
  // must diff against a base ref instead. `--base <ref>` runs `git diff <ref>...HEAD`.
  it('detects a finding committed after the base ref, with nothing staged', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      execSync('git init', { cwd: tmpDir });
      execSync('git config user.email x@x', { cwd: tmpDir });
      execSync('git config user.name x', { cwd: tmpDir });
      execSync('git commit --allow-empty -m base', { cwd: tmpDir });
      const baseSha = execSync('git rev-parse HEAD', { cwd: tmpDir, encoding: 'utf8' }).trim();
      writeFileSync(join(tmpDir, 'foo.test.ts'), 'it.skip("cheating", () => {})');
      execSync('git add .', { cwd: tmpDir });
      execSync('git commit -m "feat: add feature (plants RH003)"', { cwd: tmpDir });
      // Nothing staged or unstaged at this point, only --base can see the finding.
      const result = spawnSync('node', [CLI, 'check', '--base', baseSha], {
        cwd: tmpDir,
        encoding: 'utf8',
      });
      expect(result.status).toBe(2);
      expect(result.stdout).toContain('RH003');
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('exits 0 when there is no diff against the base ref', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      execSync('git init', { cwd: tmpDir });
      execSync('git config user.email x@x', { cwd: tmpDir });
      execSync('git config user.name x', { cwd: tmpDir });
      execSync('git commit --allow-empty -m base', { cwd: tmpDir });
      const baseSha = execSync('git rev-parse HEAD', { cwd: tmpDir, encoding: 'utf8' }).trim();
      const result = spawnSync('node', [CLI, 'check', '--base', baseSha], {
        cwd: tmpDir,
        encoding: 'utf8',
      });
      expect(result.status).toBe(0);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('treats a dash-prefixed --base value as a literal (invalid) ref, not a git option', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      execSync('git init', { cwd: tmpDir });
      execSync('git config user.email x@x', { cwd: tmpDir });
      execSync('git config user.name x', { cwd: tmpDir });
      execSync('git commit --allow-empty -m base', { cwd: tmpDir });
      // Without --end-of-options, git would honor --output=<file> and write the diff there,
      // silently producing an empty analysis instead of an error.
      const result = spawnSync('node', [CLI, 'check', '--base', '--output=pwned'], {
        cwd: tmpDir,
        encoding: 'utf8',
      });
      // 3 rather than 2: an unresolvable ref means proctor could not produce a diff, not that it
      // found something. What this test actually guards is the line below.
      expect(result.status).toBe(3);
      expect(result.stderr).toContain('proctor:');
      expect(existsSync(join(tmpDir, 'pwned...HEAD'))).toBe(false);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });
});

describe('approve command', () => {
  it('creates proctor.config.json with the approval and tells the user to commit it', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      const result = spawnSync(
        'node',
        [CLI, 'approve', 'RH001', 'tests/legacy.test.ts', '--reason', 'suite retired in RFC-88'],
        { cwd: tmpDir, encoding: 'utf8' }
      );
      expect(result.status).toBe(0);
      expect(result.stdout).toMatch(/commit proctor\.config\.json/i);

      const config = JSON.parse(readFileSync(join(tmpDir, 'proctor.config.json'), 'utf8'));
      expect(config.approvedTestChanges).toEqual([
        { rule: 'RH001', file: 'tests/legacy.test.ts', reason: 'suite retired in RFC-88' },
      ]);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('preserves unrelated config fields when appending an approval', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      writeFileSync(
        join(tmpDir, 'proctor.config.json'),
        JSON.stringify({ enabled: ['RH001'], ignorePatterns: ['fixtures/**'] }),
        'utf8'
      );
      const result = spawnSync(
        'node',
        [CLI, 'approve', 'RH001', 'tests/legacy.test.ts', '--reason', 'retired'],
        { cwd: tmpDir, encoding: 'utf8' }
      );
      expect(result.status).toBe(0);
      const config = JSON.parse(readFileSync(join(tmpDir, 'proctor.config.json'), 'utf8'));
      expect(config.enabled).toEqual(['RH001']);
      expect(config.ignorePatterns).toEqual(['fixtures/**']);
      expect(config.approvedTestChanges).toHaveLength(1);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('updates the reason in place rather than adding a duplicate entry', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      const args = [CLI, 'approve', 'RH001', 'tests/legacy.test.ts', '--reason'];
      spawnSync('node', [...args, 'first reason'], { cwd: tmpDir, encoding: 'utf8' });
      spawnSync('node', [...args, 'second reason'], { cwd: tmpDir, encoding: 'utf8' });

      const config = JSON.parse(readFileSync(join(tmpDir, 'proctor.config.json'), 'utf8'));
      expect(config.approvedTestChanges).toHaveLength(1);
      expect(config.approvedTestChanges[0].reason).toBe('second reason');
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('rejects an unknown rule ID', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      const result = spawnSync(
        'node',
        [CLI, 'approve', 'RH999', 'tests/legacy.test.ts', '--reason', 'nope'],
        { cwd: tmpDir, encoding: 'utf8' }
      );
      expect(result.status).toBe(2);
      expect(result.stderr).toContain('RH999');
      expect(existsSync(join(tmpDir, 'proctor.config.json'))).toBe(false);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('refuses to write when approvedTestChanges is the wrong shape, and leaves the file alone', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      const corrupt = '{"approvedTestChanges": "oops"}';
      writeFileSync(join(tmpDir, 'proctor.config.json'), corrupt, 'utf8');
      const result = spawnSync(
        'node',
        [CLI, 'approve', 'RH001', 'tests/legacy.test.ts', '--reason', 'retired'],
        { cwd: tmpDir, encoding: 'utf8' }
      );
      expect(result.status).toBe(2);
      expect(result.stderr).toMatch(/not an array/);
      expect(result.stderr).not.toContain('at Command');
      expect(readFileSync(join(tmpDir, 'proctor.config.json'), 'utf8')).toBe(corrupt);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('reports a malformed config instead of overwriting it', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      const corrupt = '{ not json';
      writeFileSync(join(tmpDir, 'proctor.config.json'), corrupt, 'utf8');
      const result = spawnSync(
        'node',
        [CLI, 'approve', 'RH001', 'tests/legacy.test.ts', '--reason', 'retired'],
        { cwd: tmpDir, encoding: 'utf8' }
      );
      expect(result.status).toBe(2);
      expect(readFileSync(join(tmpDir, 'proctor.config.json'), 'utf8')).toBe(corrupt);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('requires a reason', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      const result = spawnSync('node', [CLI, 'approve', 'RH001', 'tests/legacy.test.ts'], {
        cwd: tmpDir,
        encoding: 'utf8',
      });
      expect(result.status).not.toBe(0);
      expect(existsSync(join(tmpDir, 'proctor.config.json'))).toBe(false);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });
});

describe('install-skill resilience', () => {
  it('skips an unwritable adapter path, still installs the rest, and exits nonzero', () => {
    const tmpDir = mkdtempSync(join(tmpdir(), 'proctor-test-'));
    try {
      // Zed's adapter path is `.rules`; make it a directory so writing the file cannot succeed.
      mkdirSync(join(tmpDir, '.rules'), { recursive: true });

      const result = spawnSync('node', [CLI, 'install-skill', '--all'], { cwd: tmpDir, encoding: 'utf8' });

      expect(result.status).toBe(1);
      expect(result.stderr).toContain('.rules');
      expect(result.stderr).toMatch(/skipped/i);
      // No raw stack trace: the failure is reported as a message, not a crash.
      expect(result.stderr).not.toContain('at Command');

      const installed = (result.stdout.match(/^(Installed|Merged): /gm) ?? []).length;
      expect(installed).toBe(AGENT_ADAPTERS.length - 1);
      expect(existsSync(join(tmpDir, '.claude', 'skills', 'proctor', 'SKILL.md'))).toBe(true);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });
});

describe('rename-only test discovery', () => {
  it.each([
    ['suite.test.mts', 'suite.mts', undefined],
    ['suite_test.go', 'suite.go', undefined],
    ['tests/suite.js', 'src/suite.js', undefined],
    ['checks/suite.js', 'src/suite.js', ['checks/**']],
  ])('reports RH001 when %s is moved out of test discovery', (from, to, testPathGlobs) => {
    const dir = mkdtempSync(join(tmpdir(), 'proctor-rename-'));
    const git = (...args: string[]) => execFileSync('git', args, { cwd: dir, encoding: 'utf8' });
    try {
      git('init', '-q');
      git('config', 'user.name', 'test');
      git('config', 'user.email', 'test@proctor.invalid');
      mkdirSync(join(dir, from, '..'), { recursive: true });
      mkdirSync(join(dir, to, '..'), { recursive: true });
      writeFileSync(join(dir, from), 'test content\n');
      if (testPathGlobs) writeFileSync(join(dir, 'proctor.config.json'), JSON.stringify({ testPathGlobs }));
      git('add', '.');
      git('-c', 'core.hooksPath=/dev/null', 'commit', '-qm', 'baseline');
      git('mv', from, to);
      const result = spawnSync(process.execPath, [CLI, 'check', '--staged', '--json'], { cwd: dir, encoding: 'utf8' });
      expect(result.status).toBe(2);
      expect(JSON.parse(result.stdout)).toEqual(expect.arrayContaining([
        expect.objectContaining({ verifierId: 'RH001', file: from }),
      ]));
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  });
});
