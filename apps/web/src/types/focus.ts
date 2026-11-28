/** Private Focus wire contract. Shared views deliberately have no private content fields. */
export type FocusPhase = 'prepared' | 'active' | 'paused' | 'ended' | 'stopped' | 'discarded';
export interface FocusContent {
  intention: string;
  recap: string;
  next_step: string;
  self_report: 'unset' | 'progress' | 'finished' | 'difficult';
}
export interface CoachAnswer {
  suggestion: string;
  next_step: string;
}
export interface FocusSession {
  id: string;
  title: string;
}
export interface FocusResumeSource {
  kind: 'interval' | 'outcome';
  id: string;
  revision: number;
}
export interface FocusDuration {
  elapsed_seconds: number;
  planned_seconds: number;
}
export interface FocusInterval {
  duration: FocusDuration | null;
  session: FocusSession;
  created_at: string;
  saved: boolean;
  id: string;
  revision: number;
  phase: FocusPhase;
  reason: string | null;
  duration_seconds: number;
  started_at: string | null;
  deadline_at: string | null;
  paused_at: string | null;
  ended_at: string | null;
  /** Absent when the session is kept until its owner deletes it. */
  expires_at: string | null;
  ticket_id: string | null;
  content: FocusContent | null;
}
export interface FocusOutcome {
  duration: FocusDuration | null;
  session: FocusSession;
  interval_id: string | null;
  id: string;
  revision: number;
  created_at: string;
  content: FocusContent;
  ticket_id: string | null;
  coach: CoachAnswer | null;
}
export interface FocusAttempt {
  id: string;
  interval_id: string;
  purpose: 'prepare' | 'help' | 'recap' | null;
  run_id: string;
  phase: string;
  outcome: string;
  revoked: boolean;
  usage_state: string;
  decision_available: boolean;
  cost_eur: number | null;
  answer: CoachAnswer | null;
  expires_at: string | null;
}
export interface FocusWorkspace {
  server_now: string;
  can_create: boolean;
  can_coach: boolean;
  intervals: FocusInterval[];
  current: FocusInterval | null;
  history_total: number;
  history_offset: number;
  history_limit: number;
  outcomes: FocusOutcome[];
  attempts: FocusAttempt[];
  bounds: {
    duration_min: number;
    duration_max: number;
    duration_default: number;
    coach_input_chars: number;
    coach_wait_seconds: number;
    resume_seconds: number;
    intention_chars: number;
    note_chars: number;
    saved_max: number;
    poll_seconds: number;
  };
}
export interface FocusGrant {
  resource_id: string;
  grant: string;
  expires_at: string;
}
/** One history entry to delete: a session with its kept recap, or a recap alone. */
export type FocusEraseItem =
  | { kind: 'interval'; id: string; revision: number }
  | { kind: 'outcome'; id: string };
export interface FocusBulkErase {
  command_id: string;
  items: FocusEraseItem[];
}
export interface FocusReceipt {
  command_id: string;
  resource_id: string;
  result_id: string;
  revision: number;
  replayed: boolean;
}
export interface FocusCreate extends Pick<FocusGrant, 'resource_id' | 'grant'> {
  resume_from?: FocusResumeSource;
  command_id: string;
  duration_seconds: number;
  ticket_id: string | null;
  content: FocusContent;
}
export interface FocusCommand {
  duration_seconds?: number;
  delete_saved?: boolean;
  command_id: string;
  revision: number;
  action: 'start' | 'pause' | 'resume' | 'finish' | 'stop' | 'discard' | 'edit' | 'save' | 'delete';
  content?: FocusContent;
  coach_attempt_id?: string;
}
export interface CoachRequest {
  wait_seconds: number;
  command_id: string;
  revision: number;
  purpose: 'prepare' | 'help' | 'recap';
  selected_text: string;
  consent: boolean;
  ticket_id: string | null;
  ticket_digest: string | null;
}
export interface FocusSource {
  ticket_id: string;
  text: string;
  digest: string;
}
export interface FocusRhythm {
  id: string;
  revision: number;
  state: string;
  membership: 'invited' | 'joined';
  duration_seconds: number;
  deadline_at: string | null;
  valid_until: string;
  admission_closed: boolean;
  participants: { id: string; name: string; organizer: boolean }[];
}
export interface FocusShared {
  server_now: string;
  rhythms: FocusRhythm[];
}
export interface RhythmCreate extends Pick<FocusGrant, 'resource_id' | 'grant'> {
  command_id: string;
  interval_id: string;
  interval_revision: number;
  future_admissions: boolean;
}
export interface RhythmCommand {
  command_id: string;
  revision: number;
  action: 'invite' | 'admit' | 'participate' | 'leave';
  peer_id?: string;
  interval_id?: string;
  interval_revision?: number;
  future_admissions?: boolean;
}
export const EMPTY_FOCUS_CONTENT: FocusContent = {
  intention: '',
  recap: '',
  next_step: '',
  self_report: 'unset',
};

export interface FocusPreparationSeed {
  session_title?: string;
  resume_from?: FocusResumeSource;
  intention: string;
  duration_seconds: number;
  ticket_id: string | null;
}
