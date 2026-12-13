/**
 * The metadata of a proactive interest message, and its runtime type guard.
 *
 * A proactive interest is drawn by `ChatMessage` like every message LIA starts, its
 * feedback by `ProactiveFeedbackButtons` (`interests.feedback`). The dedicated card that
 * once lived beside this guard was never rendered and is gone (2026-11-24).
 */

/** Proactive interest notification metadata, as `NotificationDispatcher` sends it. */
export interface InterestNotificationMetadata {
  type: 'proactive_interest';
  target_id: string;
  feedback_enabled: boolean;
  /** Where the message's matter comes from; `llm_reflection` is a note written without any article. */
  source?: 'brave' | 'perplexity' | 'searxng' | 'llm_reflection';
  article_url?: string;
  citations?: string[];
  sent_at?: string;
  run_id?: string;
}

/**
 * Whether a message's metadata is a proactive interest's.
 *
 * @param value - The metadata a message carries.
 * @returns True when every required field is present and correctly typed.
 */
export function isInterestNotificationMetadata(
  value: unknown
): value is InterestNotificationMetadata {
  if (!value || typeof value !== 'object') return false;
  const meta = value as Record<string, unknown>;
  return (
    meta.type === 'proactive_interest' &&
    typeof meta.target_id === 'string' &&
    meta.target_id.length > 0 &&
    typeof meta.feedback_enabled === 'boolean'
  );
}
