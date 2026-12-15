import { hashAdapterContent } from './manifest.js';
import type { AgentAdapter } from './registry.js';

// Raw canonical SKILL.md hashes: v1.0-1.9 (v1.9.0), v1.10-1.11 (b77220d), v1.12-1.13 (2f3810a).
const LEGACY_RULESET_HASHES: Record<string, true> = {
  'ef0354fd3cd973f1a5e2a0aa228b8f4025392f5de8c04fcc1da27be46687a483': true,
  '2d555d0948f9471f72a1944b06758e557c3d71325a06c5314e9492b7a8f2042b': true,
  'd4ea76bfa6045d95badd22e9214154a6a8d033d35e75ce95c441583e1d29d6f2': true,
};

/** Recognize exact dedicated rulesets released before adapter hashes were recorded. */
export function isLegacyRuleset(adapter: AgentAdapter, existing: string): boolean {
  if (adapter.shared) return false;

  const normalized = existing.replace(/\r\n/g, '\n');
  const prefix = (adapter.transform?.('') ?? '').replace(/\r\n/g, '\n');
  if (!normalized.startsWith(prefix)) return false;

  return LEGACY_RULESET_HASHES[hashAdapterContent(normalized.slice(prefix.length))] === true;
}
