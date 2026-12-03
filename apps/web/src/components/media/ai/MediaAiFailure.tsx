'use client';

/**
 * A click of the section's AI that got no answer: what happened, in the page's words, and a
 * way to ask again. Announced where it appears; its Retry hands the keyboard on when it leaves.
 */

import { useTranslation } from 'react-i18next';
import { RetryButton } from '@/components/ui/retry-button';
import { RefreshCw } from '@/lib/icons';
import { mediaAiRefusal } from '@/lib/media/ai-errors';

interface MediaAiFailureProps {
  error: unknown;
  /** Asking again: offered only when another click may get past the refusal. */
  onRetry: () => void;
  retrying: boolean;
  canRetry?: boolean;
}

export function MediaAiFailure({ error, onRetry, retrying, canRetry = true }: MediaAiFailureProps) {
  const { t } = useTranslation();
  const refusal = mediaAiRefusal(error);
  return (
    <div
      role="status"
      className="flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3 text-sm"
    >
      <span>{t(refusal.key, refusal.values ?? {})}</span>
      {canRetry && refusal.retryable ? (
        <RetryButton size="sm" busy={retrying} onRetry={onRetry}>
          <RefreshCw className="h-4 w-4" aria-hidden="true" />
          {t('media.ai.retry')}
        </RetryButton>
      ) : null}
    </div>
  );
}
