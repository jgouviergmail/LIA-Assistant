/**
 * The learned habits' wire contract (`GET /habits`, ADR-214), mirrored from the API's schemas:
 * what the panel draws and what a fixture may answer, without the hook that reads it.
 */

export type HabitVerdict = 'windows' | 'diffuse' | 'none' | 'insufficient' | 'sparse';

export type HabitStatus = 'active' | 'paused' | 'blocked';
export type HabitKind = 'active_window' | 'recurring_request';

export interface HabitWindow {
  start_hour: number;
  /** Exclusive end hour — may wrap past midnight. */
  end_hour: number;
  presence: number;
}

export interface HabitsProfileClass {
  verdict: HabitVerdict;
  windows: HabitWindow[];
  n_eff: number;
  /** Effective days required before claims — published so the unlock is quantified. */
  required_n_eff: number;
  /** The presence a window must REALLY reach for this class — published
   *  because it is enforced (ADR-184; Wilson floor dominates at low n_eff). */
  effective_presence_min: number;
  /** Weighted per-hour day-presence, 24 values — heatmap source, present for every verdict. */
  bin_presence: number[];
}

export interface HabitsProfile {
  computed_at: string | null;
  weekday: HabitsProfileClass;
  weekend: HabitsProfileClass;
  active_days_fraction: number;
  sparse: boolean;
}

export interface Habit {
  id: string;
  kind: HabitKind;
  key: string;
  payload: Record<string, unknown>;
  status: HabitStatus;
  positive_signals: number;
  negative_signals: number;
  last_observed_at: string;
  created_at: string;
}

export interface HabitCandidate {
  /** Domain signature, e.g. "email+contact". */
  key: string;
  /** Distinct local days observed inside the recurrence window. */
  observed_days: number;
  /** Enforced existence threshold — published by the backend (ADR-184). */
  required_days: number;
  /** Provenance: typed turns, or rebuilt from durable history by the recompute
   * (stated on screen, never a different threshold — ADR-214 amendment). */
  origin: 'live' | 'seed';
}

export interface HabitsStreak {
  /** Consecutive active days ending today or yesterday (grace rule). */
  current: number;
  longest: number;
  milestone_reached: number | null;
  next_milestone: number | null;
}

export interface HabitsOverview {
  habits_enabled: boolean;
  profile: HabitsProfile;
  /** Ledger-derived streaks (Lot 1-A4) — display only. */
  streak: HabitsStreak;
  habits: Habit[];
  /** Recurrence signatures under observation (capped server-side). */
  candidates: HabitCandidate[];
  /** Candidates beyond the display cap — a cap is stated, never silent. */
  candidates_more: number;
  /** Whether this instance lets LIA show a habit proposal under a chat answer
   * (RECURRENCE_SUGGESTION_ENABLED, ADR-375). Learning and the proposals in
   * Alerts do not depend on it; the panel says so (ADR-184). */
  chat_suggestions_enabled: boolean;
}
