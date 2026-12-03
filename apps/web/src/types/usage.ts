/** What a section's model work cost its reader today (`domains/shared/usage_today.py`). */

/** Who started the work: the section on its own, or a gesture of the reader's. */
export type UsageTrigger = 'automatic' | 'asked';

export interface UsageLine {
  /** The section's function, in its own closed vocabulary. */
  feature: string;
  trigger: UsageTrigger;
  calls: number;
  input_tokens: number;
  output_tokens: number;
  /** A decimal amount, as text: never parsed for arithmetic, only shown. */
  cost_eur: string;
}

export interface UsageToday {
  day_start: string;
  /** The instant the next day starts from zero: the day the allowances are counted on. */
  resets_at: string;
  lines: UsageLine[];
  calls: number;
  input_tokens: number;
  output_tokens: number;
  cost_eur: string;
  /** The section's own daily allowance for this account, where it has one. */
  allowance_eur: string | null;
}
