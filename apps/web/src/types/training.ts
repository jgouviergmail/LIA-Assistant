/** Private training contracts. Fiction has no ordinary chat or learning destination. */
import type { LiveVendorBill } from '@/lib/live/types';
import type {
  DebriefRecord,
  DrillAnswer,
  DrillSet,
  ImmersionProfile,
  InlineNote,
  LanguageHelpRecord,
  LanguageHelpRequest,
  SituationCardView,
  VenueId,
} from './language';
export type TrainingPhase = 'preparing' | 'practising' | 'paused' | 'review' | 'closed';
export type TheatreScenario = 'boundary' | 'help' | 'feedback' | 'disagreement' | 'custom';
export type TrainingAction = 'start' | 'pause' | 'resume' | 'stop' | 'close';

export type TrainingFeature = 'theatre' | 'language';
/** Every LIA language can be practised, French included. */
export type PracticeLanguage = TrainingExchangeLanguage;
/** A venue of the quarter, where the World opens the Language Quarter. */
export type LanguageVenue = VenueId;
export interface TrainingPreparation {
  title: string;
  goal: string;
  context: string;
  scenario: TheatreScenario;
  immersion?: ImmersionProfile;
  resistance: 'benevolent' | 'gentle' | 'balanced' | 'firm' | 'hostile';
  situation: string;
  opener: 'person' | 'actor';
  documents: TrainingDocument[];
  research_before: boolean;
  research_during: boolean;
  /** The language of the EXCHANGES alone; null follows the person's own. The review never does. */
  exchange_language: TrainingExchangeLanguage | null;
}
/** A language the counterpart may speak: the API's six canonical codes. */
export type TrainingExchangeLanguage = 'fr' | 'en' | 'es' | 'de' | 'it' | 'zh-CN';
export interface TrainingDocument {
  name: string;
  text: string;
}
export type TrainingResearchPurpose = 'research_before' | 'research_during';
export type TrainingPurpose = 'actor' | 'prepare' | 'feedback' | 'help' | TrainingResearchPurpose;
export interface TrainingResearchRecord {
  execution_id: string;
  purpose: TrainingResearchPurpose;
  created_at: string;
  input_digest: string;
  draft: string | null;
  evidence_count: number;
  status: 'used' | 'empty' | 'unavailable' | 'not_needed';
  query: string | null;
  provider: 'brave' | 'searxng' | null;
  sources: Array<{ title: string; url: string; excerpt: string }>;
}
export interface TrainingSource {
  ticket_id: string;
  digest: string;
}
export interface TrainingSourcePreview extends TrainingSource {
  text: string;
}
export interface TrainingEvidence {
  id: string;
  sequence: number;
  speaker: 'person' | 'actor';
  confirmed_from?: string | null;
  provenance: 'typed' | 'generated' | 'transcribed' | 'authored';
  text: string;
  created_at: string;
  live?: TrainingLiveOrigin | null;
  /** A generated reply only: the earliest turns its model's window could not hold; absent when none. */
  omitted_turns?: number;
}
export interface TrainingLiveOrigin {
  session_id: string;
  generation: number;
  segment_id: string;
  sequence: number;
  status: 'complete' | 'partial' | 'interrupted' | 'missing';
  finality: 'provider_turn_complete' | 'client_quiet' | 'connection_end';
  playback: 'played' | 'not_played' | 'unknown';
}
export interface TrainingLiveSegment extends Omit<TrainingLiveOrigin, 'session_id' | 'generation'> {
  speaker: 'person' | 'actor';
  text: string;
}
export interface TrainingLiveStatus {
  vendor_bill?: LiveVendorBill | null;
  personal_usage?: TrainingPersonalLiveUsage | null;
  session_id: string;
  attempt_id: string;
  generation: number;
  phase: 'running' | 'draining' | 'recovering' | 'closed';
  revoked: boolean;
  closed_at: string | null;
}
export interface TrainingObservation {
  evidence_id: string;
  quote: string;
  criterion:
    | 'clarity'
    | 'boundary'
    | 'acknowledgement'
    | 'next_step'
    | 'request'
    | 'clarification'
    | 'confirmation';
  comment: string;
}
export interface TrainingFeedback {
  execution_id: string;
  created_at: string;
  /** The turns the coach read, exactly. */
  evidence_ids: string[];
  /** The earliest turns the coach could not read (its window); absent when none. */
  omitted_turns?: number;
  evidence_revision: number;
  policy_version: string;
  slot: 'theatre_actor' | 'theatre_feedback' | 'language_coach';
  feedback: {
    overall_assessment?: string;
    observations: TrainingObservation[];
    alternative: string;
    next_goal: string;
  };
}
export interface TrainingAttempt {
  id: string;
  usage: TrainingUsage;
  opening_claimed: boolean;
  feature: TrainingFeature;
  /** Language: the coach's answers to the help asked for, outside the dialogue. */
  help?: LanguageHelpRecord[];
  /** Language: the situation card, without the partner's private brief. */
  card?: SituationCardView | null;
  /** Language: an exercise set and the learner's graded answers. */
  drill?: DrillSet | null;
  drill_answers?: DrillAnswer[];
  /** Language: private notes on learner turns, never dialogue. */
  inline_notes?: InlineNote[];
  /** Language: validated debriefs and what each kept in the notebook. */
  debriefs?: DebriefRecord[];
  modality: 'written' | 'live';
  live_generation: number;
  exercise_id: string;
  parent_attempt_id: string | null;
  inherited_evidence_count: number;
  revision: number;
  policy_version: string;
  phase: TrainingPhase;
  created_at: string;
  /** Absent when the rehearsal is kept until its owner deletes it. */
  expires_at: string | null;
  started_at: string | null;
  preparation: TrainingPreparation;
  notes: string;
  source: TrainingSourcePreview | null;
  evidence: TrainingEvidence[];
  feedback: TrainingFeedback[];
  research: TrainingResearchRecord[];
}
export interface TrainingUsage {
  personal_live?: TrainingPersonalLiveUsage[];
  recorded_runs: number;
  pending_runs: number;
  unavailable_runs: number;
  prompt_tokens: number;
  completion_tokens: number;
  cached_tokens: number;
  cost_eur: string;
}
export interface TrainingPersonalLiveUsage {
  session_id: string;
  provider: string;
  tokens: number | null;
  cost_eur: string | null;
  /** The amount is the LLM's share alone: the provider stated no total. */
  cost_partial?: boolean;
  seconds: number;
  finalized: boolean;
}
export interface TrainingGrant {
  resource_id: string;
  grant: string;
  expires_at: string;
}
export interface TrainingRevision {
  command_id: string;
  revision: number;
}
/** One history entry to delete: a rehearsal (its saved selection stays) or a saved selection. */
export interface TrainingEraseItem {
  kind: 'attempt' | 'saved';
  id: string;
  revision: number;
}
export interface TrainingBulkErase {
  command_id: string;
  items: TrainingEraseItem[];
}
export interface TrainingCreate {
  command_id: string;
  resource_id: string;
  grant: string;
  preparation: TrainingPreparation;
  source: TrainingSource | null;
  checkpoint_id: string | null;
  modality?: 'written' | 'live';
  saved_goal?: { id: string; revision: number } | null;
}
export interface TrainingEdit extends TrainingRevision {
  preparation: TrainingPreparation;
  source: TrainingSource | null;
  /** A new modality before the start; absent keeps the current one. */
  modality?: 'written' | 'live';
}
export interface TrainingNotesRequest extends TrainingRevision {
  notes: string;
}
export interface TrainingControl extends TrainingRevision {
  action: TrainingAction;
}
export interface TrainingCheckpoint extends TrainingRevision {
  watermark: number;
}
export interface TrainingRunRequest extends TrainingRevision {
  opening?: boolean;
  purpose: TrainingPurpose;
  text: string | null;
  /** Language: what the person asks the coach, for « help » alone. */
  help?: LanguageHelpRequest | null;
  wait_seconds: number;
}
export interface TrainingReceipt extends TrainingRevision {
  resource_id: string;
  replayed: boolean;
  execution_id: string | null;
  checkpoint_id: string | null;
}
export interface TrainingRun {
  id: string;
  attempt_id: string;
  phase: 'reserved' | 'running' | 'closed';
  outcome: 'answered' | 'revoked' | 'cancelled' | 'failed' | 'not_sent' | 'unknown' | null;
  failure_code: string | null;
  revoked: boolean;
  usage_state: 'pending' | 'available' | 'unavailable' | 'not_sent';
  cost_eur: string | null;
  decision_available: boolean;
}
export interface TrainingOffer {
  available: boolean;
  wait_seconds: number;
  payer: 'instance';
  reason: string | null;
}
export interface TrainingWorkspace {
  practice_languages: PracticeLanguage[];
  server_now: string;
  can_create: boolean;
  actor: TrainingOffer;
  feedback: TrainingOffer;
  research: TrainingOffer & {
    provider: 'brave' | 'searxng' | null;
    during_live_available: boolean;
  };
  live: {
    available: boolean;
    provider: string | null;
    model: string | null;
    transport: 'websocket' | 'webrtc';
    reason: string | null;
    payer: 'personal_connector';
  };
  unfinished_live: TrainingLiveStatus | null;
  active_attempt_id: string | null;
  /** Language Quarter: the open session of each practised language. */
  active_attempts?: Partial<Record<PracticeLanguage, string>>;
  unfinished_run: TrainingRun | null;
  history: Array<
    Pick<TrainingAttempt, 'id' | 'revision' | 'usage' | 'exercise_id' | 'phase' | 'created_at'> & {
      title: string;
      kind: 'attempt' | 'saved';
      saved_outcome_id: string | null;
      saved_revision: number | null;
      expires_at: string | null;
    }
  >;
  history_total: number;
  history_offset: number;
  history_limit: number;
  bounds: {
    title_chars: number;
    goal_chars: number;
    context_chars: number;
    documents_count: number;
    document_bytes: number;
    document_chars: number;
    documents_chars: number;
    document_extensions: string[];
    message_chars: number;
    notes_chars: number;
    retention_seconds: number;
    lineage_depth: number;
    checkpoints_per_attempt: number;
    turns_per_attempt: number;
    saved_outcomes: number;
    saved_quote_chars: number;
    feedback_items: number;
    feedback_chars: number;
    mail_handoff_seconds: number;
    mail_handoffs: number;
    mail_body_chars: number;
    poll_seconds: number;
    /** Language: notebook entries a review conversation brings back, at most. */
    review_targets: number;
    /** Language: what an exercise set works on, at most this many characters. */
    language_focus_chars: number;
    /** Language: one answer to an exercise item, at most this many characters. */
    language_answer_chars: number;
    /** Language: a question asked to the coach, at most this many characters. */
    help_question_chars: number;
  };
}
export interface TheatrePreparationSeed {
  preparation: TrainingPreparation;
  source: TrainingSourcePreview | null;
  checkpoint_id: string | null;
  modality?: 'written' | 'live';
  saved_goal?: { id: string; revision: number } | null;
}

export interface TrainingSelectedObservation {
  index: number;
  comment: string;
  quote: string | null;
}
export interface TrainingSelectedWords {
  observations: TrainingSelectedObservation[];
  wording: string;
  next_goal: string;
  notes: string;
  overall_assessment: string;
}
export interface TrainingSaveSelection extends TrainingSelectedWords, TrainingRevision {
  saved_revision: number | null;
  feedback_execution_id: string | null;
}
export interface TrainingSavedOutcome {
  id: string;
  revision: number;
  exercise_id: string;
  origin_attempt_ref: string;
  origin_created_at: string;
  origin_modality: 'written' | 'live';
  created_at: string;
  updated_at: string;
  content: {
    title: string;
    observations: Array<
      Pick<TrainingObservation, 'criterion' | 'comment'> & { quote: string | null }
    >;
    wording: string;
    next_goal: string;
    notes: string;
    overall_assessment: string;
  };
  usage: TrainingUsage;
}
export interface TrainingMailHandoff {
  id: string;
  state: 'ready' | 'running' | 'saved' | 'unknown';
  body: string | null;
  html?: string | null;
  expires_at: string;
  server_now: string;
  draft_id: string | null;
  poll_seconds: number;
}

export interface TrainingMailComposition {
  id: string;
  owner_id: string;
  expires_at: string;
  server_now: string;
  poll_seconds: number;
}
export type TrainingMailImportStatus =
  | 'ready'
  | 'checking'
  | 'withdrawn'
  | 'saved'
  | 'unknown'
  | 'unavailable';
export interface TrainingMailImportAuthority {
  status: TrainingMailImportStatus;
  canSave: boolean;
  withdrawn: boolean;
  refresh: () => Promise<void>;
}
