/** Native decision routing, mirrored from the administration API. */
export type JevUsage =
  | 'meeting_template'
  | 'radio_verification'
  | 'consultation_path'
  | 'consultation_bounded'
  | 'hitl_exclusion'
  | 'memory_reference_presence'
  | 'hitl_rejection'
  | 'parameter_kind'
  | 'email_classification'
  | 'event_classification'
  | 'execution_mode'
  | 'news_categories'
  | 'memory_pin'
  | 'story_repeat'
  | 'psyche_appraisal'
  | 'passage_rerank_observation'
  | 'passage_rerank'
  | 'memory_selection';
export type JevReadiness =
  'ready' | 'missing_key' | 'unavailable_model' | 'missing_price' | 'unavailable';
/**
 * What a gate's score is (ADR-374): a confidence, a bounded concentration, a Noul margin,
 * or a Noul probability the condition holds from (ADR-415: both sides of it decide).
 */
export type JevGateKind = 'choice_confidence' | 'choice_concentration' | 'margin' | 'probability';
/** Each answer alone, or every answer of one call. */
export type JevGateScope = 'each' | 'all';
/** One threshold of a usage, its published bounds and the value the next call uses. */
export interface JevGateStatus {
  key: string;
  kind: JevGateKind;
  scope: JevGateScope;
  default: number;
  minimum: number;
  maximum: number;
  value: number;
}
export interface JevUsageStatus {
  usage: JevUsage;
  label_key: string;
  llm_type: string;
  enabled: boolean;
  effective: boolean;
  readiness: JevReadiness;
  /** The usage only observes: its answers are compared, never applied. */
  observes: boolean;
  /** One per declared gate: every usage decides or observes through its own. */
  gates: JevGateStatus[];
  /** Every threshold still equals the value its record qualified. */
  qualified: boolean;
  /** A provisional observation's counter towards « OK »; absent or null for any other. */
  observation_window?: JevObservationWindow | null;
}
/**
 * Where a provisional observation stands: « OK » once its days since the first
 * observation, or the operations it observed, reach what it declares enough.
 */
export interface JevObservationWindow {
  /** The first UTC day an observation was filed (ISO date); null before the first. */
  first_day: string | null;
  days: number;
  required_days: number;
  operations: number;
  required_operations: number;
  ready: boolean;
}
export interface JevSettings {
  enabled: boolean;
  usages: JevUsageStatus[];
}
export interface JevToggleUpdate {
  usage: JevUsage | null;
  enabled: boolean;
}
/** Some gates of one usage; a gate left out keeps its value. */
export interface JevThresholdUpdate {
  usage: JevUsage;
  values: Record<string, number>;
}

/**
 * Answers one gate did not apply, beside what the existing processing then decided, per
 * bucket 0..100 — the judgements' own buckets.
 */
export interface JevGateAgreement {
  /** Unapplied answers the existing processing confirmed. */
  agreed: number[];
  /** Unapplied answers the existing processing decided otherwise. */
  disagreed: number[];
}
/** One gate's judgements over the window, per bucket 0..100 (ADR-374). */
export interface JevGateStatistics {
  key: string;
  kind: JevGateKind;
  /** The threshold the next operation decides with. */
  threshold: number;
  /** A confidence or a probability concludes from bucket threshold × 100 up, a margin up to it. */
  buckets: number[];
  /** Null for a gate nothing decides in place of: there is nothing to compare. */
  agreement: JevGateAgreement | null;
}
/** One usage over the window: cost, outcomes, judgements. */
export interface JevUsageStatistics {
  usage: JevUsage;
  /** Billed calls. */
  calls: number;
  cost_eur: number;
  latency_p50_ms: number | null;
  /** Operations per outcome code. */
  outcomes: Record<string, number>;
  /** Operations over the window, whatever their outcome. */
  operations: number;
  /** Operations whose JEV answer was applied (an observing usage's: kept); the rest is a doubt or a failure. */
  concluded: number;
  /**
   * What the usage counted of its own work, under each name it declares, in its order:
   * zero where nothing was counted, empty for a usage that declares none.
   */
  tallies: Record<string, number>;
  gates: JevGateStatistics[];
}
export interface JevStatisticsResponse {
  /** Whole UTC days, today included. */
  days: number;
  since: string;
  /** Billed calls, cost and operations of every usage over the window. */
  calls: number;
  cost_eur: number;
  operations: number;
  usages: JevUsageStatistics[];
}

/** Ephemeral, account-scoped diagnostics. Never persisted in browser storage. */
export interface JevChoicePreview {
  choice: string;
  choice_label: string;
  confidence: number;
  probabilities: { key: string; label: string; probability: number }[];
  omitted_candidates: number;
}

/** Closed native validation codes; historical traces omit this field. */
export type JevInvalidResponseReason =
  | 'envelope_schema'
  | 'answer_set'
  | 'answer_schema'
  | 'option_set'
  | 'unknown_choice'
  | 'probability_sum'
  | 'winning_choice'
  | 'ambiguous_choice';

export interface JevCallTrace {
  id: string;
  run_id: string;
  caller: string;
  usage: string;
  started_at: string;
  requested_model: string;
  reported_model: string | null;
  duration_ms: number;
  /** Exact submitted question count; absent on historical traces. */
  question_count?: number | null;
  context: {
    text: string;
    original_characters: number;
    omitted_characters: number;
    source_limited?: boolean;
  };
  observed_result?: JevCallTrace['context'] | null;
  observed_result_origin?: 'classification' | null;
  response: JevChoicePreview | null;
  responses?: Record<string, JevChoicePreview>;
  omitted_responses?: number;
  outcome: string;
  invalid_response_reason?: JevInvalidResponseReason | null;
  status_code: number | null;
  action: 'pending' | 'selected' | 'preview' | 'observed' | 'fallback' | 'aborted' | 'cancelled';
  decision_labels?: Record<string, string>;
  action_target: string | null;
  input_tokens: number | null;
  output_tokens: number | null;
  cost_eur: number | null;
}

export interface JevTracePage {
  calls: JevCallTrace[];
  limit: number;
  retention_seconds: number;
}
