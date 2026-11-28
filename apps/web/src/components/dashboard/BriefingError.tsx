'use client';

import { useState } from 'react';
import { AlertTriangle, RefreshCw } from '@/lib/icons';
import { useTranslation } from 'react-i18next';
import { Card, CardContent } from '@/components/ui/card';
import { RetryButton } from '@/components/ui/retry-button';

interface BriefingErrorProps {
  /** Reads the briefing again; settles once that read has landed or failed. */
  onRetry: () => Promise<void>;
}

/**
 * Page-level fallback when the initial GET /briefing/today fails entirely
 * (network down, backend 5xx, etc.). The card-level errors are handled inside
 * <BriefingCard /> instead.
 *
 * The failure stays said while its retry reads: the Retry says so and refuses another press.
 * Once the briefing is read, the fallback leaves, and the keyboard its Retry held goes on.
 */
export function BriefingError({ onRetry }: BriefingErrorProps) {
  const { t } = useTranslation();
  const [retrying, setRetrying] = useState(false);
  async function retry() {
    setRetrying(true);
    try {
      await onRetry();
    } finally {
      setRetrying(false);
    }
  }
  return (
    <Card variant="elevated" status="error" className="max-w-md mx-auto">
      <CardContent className="p-6 flex flex-col items-center text-center gap-4">
        <div className="flex h-12 w-12 items-center justify-center rounded-full bg-destructive/10">
          <AlertTriangle className="h-6 w-6 text-destructive" />
        </div>
        <div className="space-y-1">
          <h2 className="text-base font-semibold">{t('dashboard.briefing.errors.page_title')}</h2>
          <p className="text-sm text-muted-foreground">
            {t('dashboard.briefing.errors.page_description')}
          </p>
        </div>
        <RetryButton variant="default" size="sm" busy={retrying} onRetry={() => void retry()}>
          <RefreshCw className="h-4 w-4" />
          {t('dashboard.briefing.errors.retry')}
        </RetryButton>
      </CardContent>
    </Card>
  );
}
