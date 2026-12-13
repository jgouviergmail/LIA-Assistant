/**
 * Operations (ADR-408): what the administration screen reads of the Claude CLI
 * on a host, and the decisions that need no server.
 *
 * The contract is the API's (`/admin/devops`). A code the server states — a
 * failure, a kind, a state — arrives beside its sentence, or is worded here by
 * its key with the raw word as a fallback: a member this build does not know
 * yet is shown as itself, never as an error of the whole screen.
 */

import { formatNumber } from '@/lib/format';
import type { Language } from '@/i18n/settings';
import type { BadgeTone } from '@/lib/status-tone';

export type CredentialKind = 'oauth_token' | 'api_key';

/** A host the deployment declares: named, never located. */
export interface OperationsServer {
  name: string;
  description: string;
  transport: string;
}

/** The state of what the CLI signs in with — never its value. */
export interface CredentialState {
  configured: boolean;
  kind: CredentialKind | null;
  source: 'database' | 'environment' | null;
  /** Whether a host's kit can carry it. */
  usable: boolean;
  updated_at: string | null;
}

/** What a credential is held to, published by the server that enforces it. */
export interface CredentialRule {
  min_chars: number;
  max_chars: number;
  pattern: string;
}

export interface OperationsWaiting {
  open: number;
  oldest_open_seconds: number;
  untold: number;
}

export interface OperationsOverview {
  servers: OperationsServer[];
  declaration_defect: string | null;
  defect_fields: string[];
  credential: CredentialState;
  credential_rule: CredentialRule;
  waiting: OperationsWaiting;
  /** How long a request that acts on a host may take before the API answers. */
  host_act_wait_seconds: number;
}

export interface SelfTestRecord {
  passed: boolean;
  checks: Record<string, boolean>;
  not_attempted: string[];
  cli_version: string | null;
  error_code: string | null;
  reason: string | null;
  at: string | null;
}

export interface HardRule {
  rule: string;
  reason: string;
}

/** What a host's kit says of itself, or why it could not be read. */
export interface HostStatus {
  server: string;
  error_code: string | null;
  reason: string | null;
  kit: string | null;
  cli_version: string | null;
  pinned_cli_version: string | null;
  ready: boolean;
  busy: boolean;
  selftest: SelfTestRecord | null;
  read_rules: string[];
  hard_rules: HardRule[];
}

export interface SelfTestResult {
  state: string;
  error_code: string | null;
  reason: string | null;
  run_id: string | null;
  checks: Record<string, boolean>;
  not_attempted: string[];
}

export interface CliUpdateResult {
  state: string;
  error_code: string | null;
  reason: string | null;
  before: string | null;
  after: string | null;
  detail: string;
}

/** One run in the journal's list: facts, never its words. */
export interface RunLine {
  id: string;
  server: string;
  kind: string;
  status: string;
  error_code: string | null;
  reason: string | null;
  commands_count: number;
  denied_count: number;
  duration_ms: number | null;
  created_at: string;
  ended_at: string | null;
  followed: boolean;
  told: boolean;
}

export interface RunPage {
  items: RunLine[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface RunCommand {
  command: string;
  description: string;
  outcome: string;
}

export interface RunDenied {
  command: string;
  description: string;
  approvable: boolean;
  rule: string | null;
  reason: string | null;
}

/** One run opened: its facts and its words. */
export interface RunDetail extends RunLine {
  task: string;
  session_id: string | null;
  cli_version: string | null;
  model: string | null;
  content_unreadable: boolean;
  report: string;
  commands: RunCommand[];
  denied: RunDenied[];
  refused_tools: string[];
  stderr_tail: string;
  selftest_checks: Record<string, boolean> | null;
}

export interface RunClose {
  outcome: string;
}

export const OPERATIONS_PATH = '/admin/devops';

/** What the page allows the network on top of the API's own wait for a host. */
const HOST_ACT_MARGIN_MS = 10_000;

/**
 * How long the page waits for an act on a host: as long as the API says it may
 * take, plus the network's margin. Cut earlier, a self-test or an update that
 * is still under way would read as a failure.
 */
export function hostActTimeoutMs(apiWaitSeconds: number): number {
  return Math.ceil(apiWaitSeconds * 1000) + HOST_ACT_MARGIN_MS;
}

export function hostPath(name: string): string {
  return `${OPERATIONS_PATH}/servers/${encodeURIComponent(name)}`;
}

export function runPath(id: string): string {
  return `${OPERATIONS_PATH}/runs/${encodeURIComponent(id)}`;
}

/** Why a typed credential cannot be sent; null when the server may be asked. */
export type CredentialProblem = 'empty' | 'too_short' | 'too_long' | 'characters';

/**
 * What a person can see for themselves before the server is asked. The rule is
 * the server's own, read from the overview: the form checks what the API then
 * enforces, and the API stays the authority.
 */
export function credentialProblem(typed: string, rule: CredentialRule): CredentialProblem | null {
  const value = typed.trim();
  if (value === '') return 'empty';
  if (value.length < rule.min_chars) return 'too_short';
  if (value.length > rule.max_chars) return 'too_long';
  let carried: RegExp;
  try {
    carried = new RegExp(`^(?:${rule.pattern})$`);
  } catch {
    // A rule this browser cannot read is the server's to apply.
    return null;
  }
  return carried.test(value) ? null : 'characters';
}

/** Where a host stands, as one state the card leads with. */
export type HostHealth = 'unreadable' | 'ready' | 'selftest_failed' | 'selftest_owed';

/**
 * A host is ready once THIS kit passed its self-test on THIS CLI — the host's
 * own verdict (`ready`). Not ready, the last test says which: one that failed
 * is a failure; none, or one that passed for another kit or CLI, is a proof
 * the host still owes.
 */
export function hostHealth(host: HostStatus): HostHealth {
  if (host.error_code !== null) return 'unreadable';
  if (host.ready) return 'ready';
  return host.selftest !== null && !host.selftest.passed ? 'selftest_failed' : 'selftest_owed';
}

const HOST_TONE: Record<HostHealth, BadgeTone> = {
  unreadable: 'destructive',
  ready: 'success',
  selftest_failed: 'destructive',
  // Nothing is broken: a proof is owed, and runs by itself before the next task.
  selftest_owed: 'warning',
};

export function hostHealthTone(health: HostHealth): BadgeTone {
  return HOST_TONE[health];
}

/** The checks of a self-test that did not hold, by name. */
export function failedChecks(checks: Record<string, boolean>): string[] {
  return Object.keys(checks).filter(name => !checks[name]);
}

/** Whether the installed CLI is another version than the one the kit was measured on. */
export function offMeasuredVersion(host: HostStatus): boolean {
  return (
    host.pinned_cli_version !== null &&
    host.cli_version !== null &&
    host.pinned_cli_version !== host.cli_version
  );
}

/** Whether a run is still open: no verdict closed it. */
export function isOpenRun(run: Pick<RunLine, 'status'>): boolean {
  return run.status === 'starting' || run.status === 'running';
}

/** A run's wall-clock time: « 9 s », « 5 min 12 s ». */
export function runDuration(milliseconds: number, lng: Language): string {
  const seconds = Math.max(0, Math.round(milliseconds / 1000));
  if (seconds < 60) return `${formatNumber(seconds, lng)} s`;
  return `${formatNumber(Math.floor(seconds / 60), lng)} min ${String(seconds % 60).padStart(2, '0')} s`;
}
