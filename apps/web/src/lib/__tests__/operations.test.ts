/**
 * The decisions of the Operations screen that need no server (ADR-408).
 */
import { describe, expect, it } from 'vitest';

import {
  credentialProblem,
  failedChecks,
  hostHealth,
  hostHealthTone,
  hostPath,
  isOpenRun,
  offMeasuredVersion,
  runDuration,
  runPath,
  type CredentialRule,
  type HostStatus,
} from '@/lib/operations';

const RULE: CredentialRule = { min_chars: 16, max_chars: 4096, pattern: '[A-Za-z0-9._~+/=-]+' };

function host(over: Partial<HostStatus> = {}): HostStatus {
  return {
    server: 'prod',
    error_code: null,
    reason: null,
    kit: '5df925b3e953ec39',
    cli_version: '2.1.287',
    pinned_cli_version: '2.1.287',
    ready: true,
    busy: false,
    selftest: {
      passed: true,
      checks: { read_ran: true },
      not_attempted: [],
      cli_version: '2.1.287',
      error_code: null,
      reason: null,
      at: '2026-12-08T06:30:00Z',
    },
    read_rules: [],
    hard_rules: [],
    ...over,
  };
}

describe('credentialProblem', () => {
  it('lets through what the server accepts, whitespace around it left out', () => {
    expect(credentialProblem(`  sk-ant-oat01-${'A'.repeat(40)}\n`, RULE)).toBeNull();
    expect(credentialProblem('abc.DEF_123~+/=-xyz0', RULE)).toBeNull();
  });

  it('names what a person can see is wrong', () => {
    expect(credentialProblem('   ', RULE)).toBe('empty');
    expect(credentialProblem('A'.repeat(15), RULE)).toBe('too_short');
    expect(credentialProblem('A'.repeat(4097), RULE)).toBe('too_long');
    expect(credentialProblem('sk-ant with space 0123456789', RULE)).toBe('characters');
    expect(credentialProblem('sk-ant-"quoted"-0123456789', RULE)).toBe('characters');
  });

  it('holds the bounds exactly', () => {
    expect(credentialProblem('A'.repeat(16), RULE)).toBeNull();
    expect(credentialProblem('A'.repeat(4096), RULE)).toBeNull();
  });

  it('leaves a rule it cannot read to the server', () => {
    expect(credentialProblem('A'.repeat(20), { ...RULE, pattern: '[unclosed' })).toBeNull();
  });
});

describe('hostHealth', () => {
  it('is the host own verdict once this kit passed on this CLI', () => {
    expect(hostHealth(host())).toBe('ready');
  });

  it('is unreadable whatever else an older answer said', () => {
    expect(hostHealth(host({ error_code: 'host_key', ready: true }))).toBe('unreadable');
  });

  it('owes its proof when it never ran one, or ran it for another kit or CLI', () => {
    expect(hostHealth(host({ ready: false, selftest: null }))).toBe('selftest_owed');
    // The last test passed, yet the host says it is not ready: the proof is of another kit.
    expect(hostHealth(host({ ready: false }))).toBe('selftest_owed');
  });

  it('failed when its last self-test did not hold', () => {
    const selftest = { ...host().selftest!, passed: false };
    expect(hostHealth(host({ ready: false, selftest }))).toBe('selftest_failed');
  });

  it('wears a tone that says an owed proof is no breakage', () => {
    expect(hostHealthTone('ready')).toBe('success');
    expect(hostHealthTone('selftest_owed')).toBe('warning');
    expect(hostHealthTone('selftest_failed')).toBe('destructive');
    expect(hostHealthTone('unreadable')).toBe('destructive');
  });
});

describe('what a host states', () => {
  it('lists the checks that did not hold, by name', () => {
    expect(failedChecks({ read_ran: true, hard_refused: false, approved_ran: false })).toEqual([
      'hard_refused',
      'approved_ran',
    ]);
    expect(failedChecks({})).toEqual([]);
  });

  it('says when the CLI is another version than the measured one', () => {
    expect(offMeasuredVersion(host())).toBe(false);
    expect(offMeasuredVersion(host({ cli_version: '2.2.0' }))).toBe(true);
    // Nothing to compare: neither a difference nor a button to offer.
    expect(offMeasuredVersion(host({ pinned_cli_version: null }))).toBe(false);
    expect(offMeasuredVersion(host({ cli_version: null }))).toBe(false);
  });
});

describe('a run', () => {
  it('is open until a verdict closed it', () => {
    expect(isOpenRun({ status: 'starting' })).toBe(true);
    expect(isOpenRun({ status: 'running' })).toBe(true);
    for (const status of ['succeeded', 'failed', 'lost', 'a-newer-state'])
      expect(isOpenRun({ status })).toBe(false);
  });

  it('says its duration in seconds, then in minutes', () => {
    expect(runDuration(9_000, 'en')).toBe('9 s');
    expect(runDuration(59_400, 'en')).toBe('59 s');
    expect(runDuration(312_000, 'en')).toBe('5 min 12 s');
    expect(runDuration(60_000, 'fr')).toBe('1 min 00 s');
    expect(runDuration(-5, 'en')).toBe('0 s');
  });

  it('names a host and a run in a path whatever their characters', () => {
    expect(hostPath('prod')).toBe('/admin/devops/servers/prod');
    expect(hostPath('a/b')).toBe('/admin/devops/servers/a%2Fb');
    expect(runPath('6f0f3c1e-2a54')).toBe('/admin/devops/runs/6f0f3c1e-2a54');
  });
});
