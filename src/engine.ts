import type { ParsedFile } from './diff.js';
import type { ApprovedTestChange, Context, Finding, Severity } from './types.js';
import { VERIFIERS } from './verifiers/registry.js';
import { safeMatcher } from './glob.js';

const norm = (p: string) => p.replace(/\\/g, '/');

/**
 * runChecks: run Verifier[] -> aggregate Findings. Takes the
 * already-built Context (which owns the discovered diff via context.files),
 * runs every registry Verifier whose id is enabled, aggregates + filters the
 * resulting Finding[].
 */
export async function runChecks(context: Context): Promise<Finding[]> {
  const activeVerifiers = VERIFIERS.filter(v => context.enabled.includes(v.id));
  // A verifier failure means the repository was not checked. Treating that as zero findings mints
  // an honest pass from missing evidence, contradicting the pre-commit hook's fail-closed contract.
  // Optional AI failures are caught inside RH004/RH005, where deterministic results remain usable;
  // an uncaught verifier failure is infrastructure failure and must propagate.
  const raw = (await Promise.all(activeVerifiers.map(v => Promise.resolve(v.run(context))))).flat();
  const afterSuppression = applySuppression(raw, context.files);
  const afterIgnore = applyIgnorePatterns(afterSuppression, context.ignorePatterns ?? []);
  const afterOverrides = applySeverityOverrides(afterIgnore, context.severity ?? {});
  // Approvals run last so an explicit human approval wins over a config severity override.
  return applyApprovals(afterOverrides, context.approvedTestChanges ?? []);
}


/**
 * `proctor-ignore: <ID> reason: ...` suppression. Scoped to the diff chunk containing the
 * flagged line, not just the single line right above it.
 *
 * Only a marker on an unchanged ('normal') context line counts, one that already existed in the
 * base version, before this diff. A marker introduced in the SAME diff as the change it excuses
 * (whether an 'add' line above the flagged code, a few lines away in the same hunk, or an inline
 * trailing comment on the flagged line itself) does NOT suppress. This closes a self-approval
 * loophole: nothing previously distinguished "a human pre-declared this exception" from "the same
 * agent that just made the cheat also typed a plausible-sounding excuse for it in the same
 * breath." Requiring the marker to predate the diff means a genuine exception has to be committed
 * BEFORE the change it justifies, in a prior, separate turn/commit, which a same-commit
 * self-approval can't fabricate after the fact. This is a deliberate behavior change (see
 * README's "Inline suppression" section); it was previously permissive by design and is now
 * strict by design.
 *
 * Still chunk-scoped, not file-scoped: a marker in an unrelated hunk of the same file shouldn't
 * silence a finding it wasn't written for.
 */
function applySuppression(findings: Finding[], files: ParsedFile[]): Finding[] {
  return findings.filter(finding => {
    const findingPath = norm(finding.file);
    if (!findingPath) return true;

    let matchedFile: ParsedFile | undefined;
    for (const file of files) {
      const path = norm(file.deleted || file.to === '/dev/null' ? file.from ?? '' : file.to ?? '');
      if (path !== findingPath) continue;
      if (matchedFile) return true;
      matchedFile = file;
    }
    if (!matchedFile) {
      for (const file of files) {
        const path = norm(file.deleted || file.to === '/dev/null' ? file.from ?? '' : file.to ?? '');
        if (!path || !(path.endsWith('/' + findingPath) || findingPath.endsWith('/' + path))) continue;
        if (matchedFile) return true;
        matchedFile = file;
      }
    }
    if (!matchedFile) return true;

    // Verifier line numbers are not universally on the same side of a diff. RH001 reports
    // deletions in old-file coordinates; RH003 reports changed and surviving lines in new-file
    // coordinates. Unknown verifiers are handled only when one chunk is unambiguous.
    const side = finding.verifierId === 'RH001' ? 'old'
      : finding.verifierId === 'RH003' ? 'new'
        : undefined;
    const matchesCoordinate = (chunk: ParsedFile['chunks'][number], coordinate: 'old' | 'new') =>
      chunk.changes.some(change => coordinate === 'old'
        ? change.type === 'del' && change.ln === finding.line
          || change.type === 'normal' && change.ln1 === finding.line
        : change.type === 'add' && change.ln === finding.line
          || change.type === 'normal' && change.ln2 === finding.line);
    let relevantChunk: ParsedFile['chunks'][number] | undefined;
    for (const chunk of matchedFile.chunks) {
      const matches = side
        ? matchesCoordinate(chunk, side)
        : matchesCoordinate(chunk, 'old') || matchesCoordinate(chunk, 'new');
      if (!matches) continue;
      if (relevantChunk) return true;
      relevantChunk = chunk;
    }
    if (!relevantChunk) return true;

    for (const change of relevantChunk.changes) {
      // Only a pre-existing, unchanged context line counts. 'add' means the marker was
      // introduced in this same diff (self-approval, does not suppress). 'del' means the
      // justification was removed (or a pre-planted marker is being used to mask a file
      // deletion). Also does not suppress.
      if (change.type !== 'normal') continue;
      const content = change.content.replace(/^[ +-]/, '');
      const m = /proctor-ignore:\s*(\S+)\s+reason:\s*(.+)/.exec(content);
      if (m && m[1] === finding.verifierId && m[2]?.trim()) return false; // suppress
    }
    return true; // keep
  });
}

/**
 * `dot: true` on every glob match in this file, and it is load-bearing.
 *
 * Picomatch does not match a leading dot with `*` unless told to, so `fixtures/**` silently failed
 * to cover `fixtures/x/.gitignore`, and this repository's own `ignorePatterns` did not do what it
 * plainly says. Nobody noticed until a check started reporting dotfiles, because until then no
 * finding had ever landed on one. The same applies to approvals: `src/**` should approve
 * `src/.eslintrc` too, and an approval that silently does not apply is worse than one that is
 * rejected, since the person who wrote it believes it took effect.
 */
const GLOB_OPTIONS = { dot: true } as const;

function applyIgnorePatterns(findings: Finding[], patterns: string[]): Finding[] {
  if (patterns.length === 0 || findings.length === 0) return findings;
  const matchesIgnoredPath = safeMatcher(patterns, GLOB_OPTIONS);
  return findings.filter(f => !matchesIgnoredPath(norm(f.file)));
}

/**
 * Applies `approvedTestChanges` from the committed config.
 *
 * This is the escape hatch for a genuine test change: the test really did need to go, or to be
 * rewritten, and someone decided that on purpose. A matching approval drops the finding to `info`
 * so it stops blocking the commit or the agent turn.
 *
 * It deliberately does NOT drop the finding. An approved finding still prints, still lands in
 * `--json` and `--sarif`, still becomes a PR annotation, and still withholds the honest-pass
 * badge. So the worst an approval can do is make a real cheat non-blocking and fully visible to
 * whoever reviews the change, which is a very different thing from making it disappear. Combined
 * with approvals being read from the committed config, a change cannot quietly approve itself.
 */
function applyApprovals(findings: Finding[], approvals: ApprovedTestChange[]): Finding[] {
  if (approvals.length === 0) return findings;
  return findings.map(f => {
    const path = norm(f.file);
    const match = approvals.find(
      a => a.rule === f.verifierId && (norm(a.file) === path || safeMatcher(norm(a.file), GLOB_OPTIONS)(path)),
    );
    if (!match) return f;
    return { ...f, severity: 'info' as Severity, approved: true as const, approvalReason: match.reason };
  });
}

function applySeverityOverrides(findings: Finding[], overrides: Record<string, Severity>): Finding[] {
  if (Object.keys(overrides).length === 0) return findings;
  return findings.map(f => (overrides[f.verifierId] ? { ...f, severity: overrides[f.verifierId]! } : f));
}
