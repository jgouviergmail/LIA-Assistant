'use client';

/**
 * The person's exchange history (ADR-416): the fourth part of the memory screen.
 *
 * The weak memory: what was said in their discussions, by them and by LIA, kept
 * beyond a reset or a deletion and erased by its age alone. Folded, the part says how
 * much it holds and for how long; open, the person decides three things — whether it
 * is kept, for how many days, and to empty it — and reads what it holds
 * (`ExchangeList`). Every figure shown is the API's own answer: the switch, the count
 * with its bounds (published because enforced, ADR-184) and the exact number of
 * exchanges kept.
 */
import { useState } from 'react';
import { toast } from 'sonner';

import { DaysCountField } from '@/components/settings/DaysCountField';
import { ExchangeList } from '@/components/settings/ExchangeList';
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Disclosure } from '@/components/ui/disclosure';
import { RetryButton } from '@/components/ui/retry-button';
import { Switch } from '@/components/ui/switch';
import { useExchangeHistory } from '@/hooks/useExchangeHistory';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { formatNumber } from '@/lib/format';
import { MessagesSquare, Trash2 } from '@/lib/icons';

export interface ExchangeHistorySettingsProps {
  lng: Language;
}

/**
 * The history's part once its settings are read; a failed read is said, with its
 * retry; a first read on its way shows nothing yet.
 */
export function ExchangeHistorySettings({ lng }: ExchangeHistorySettingsProps) {
  const { t } = useTranslation(lng);
  const {
    history,
    failed,
    retrying,
    retry,
    switching,
    saving,
    erasing,
    setEnabled,
    setRetentionDays,
    erase,
  } = useExchangeHistory();
  const [confirming, setConfirming] = useState(false);

  if (!history) {
    if (!failed) return null;
    return (
      <Card surface="nested" variant="flat" className="flex items-center justify-between gap-3 p-3">
        <p role="alert" className="text-sm text-destructive">
          {t('memories.exchanges.load_error')}
        </p>
        <RetryButton size="sm" busy={retrying} onRetry={retry}>
          {t('common.retry')}
        </RetryButton>
      </Card>
    );
  }

  const bounds = { min: history.retention_days_min, max: history.retention_days_max };
  const written = { min: formatNumber(bounds.min, lng), max: formatNumber(bounds.max, lng) };
  const kept = { count: history.total, formatted: formatNumber(history.total, lng) };

  const handleSwitch = async (enabled: boolean) => {
    try {
      await setEnabled(enabled);
      toast.success(
        t(enabled ? 'memories.exchanges.enabled_success' : 'memories.exchanges.disabled_success')
      );
    } catch {
      toast.error(t('memories.exchanges.switch_error'));
    }
  };

  const handleSave = async (days: number) => {
    try {
      await setRetentionDays(days);
      toast.success(t('memories.exchanges.saved'));
    } catch {
      toast.error(t('memories.exchanges.save_error'));
    }
  };

  const handleErase = async () => {
    try {
      await erase();
      toast.success(t('memories.exchanges.erased'));
    } catch {
      toast.error(t('memories.exchanges.erase_error'));
    }
  };

  return (
    <Disclosure
      surface="nested"
      icon={MessagesSquare}
      title={t('memories.exchanges.title')}
      description={
        history.enabled
          ? t('memories.exchanges.summary', {
              count: history.retention_days,
              formatted: formatNumber(history.retention_days, lng),
            })
          : t('memories.exchanges.summary_off')
      }
      badge={kept.formatted}
    >
      <div className="space-y-3">
        <p className="text-xs text-muted-foreground">{t('memories.exchanges.description')}</p>
        <div className="flex items-center justify-between gap-3">
          <p className="text-sm">{t('memories.exchanges.keep_label')}</p>
          <Switch
            checked={history.enabled}
            onCheckedChange={enabled => void handleSwitch(enabled)}
            busy={switching}
            aria-label={t('memories.exchanges.keep_label')}
          />
        </div>
        {!history.enabled && (
          <p className="text-xs text-warning">{t('memories.exchanges.off_note')}</p>
        )}
        <DaysCountField
          lng={lng}
          days={history.retention_days}
          bounds={bounds}
          saving={saving}
          label={t('memories.exchanges.days_label')}
          help={t('memories.exchanges.days_help', written)}
          invalid={t('memories.exchanges.days_invalid', written)}
          shorterNote={t('memories.exchanges.shorter_note')}
          onSave={days => void handleSave(days)}
        />
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-sm text-muted-foreground">
            {history.total === 0
              ? t('memories.exchanges.empty')
              : t('memories.exchanges.total', kept)}
          </p>
          {/* Busy, never disabled, while the erasure runs: the confirmation hands the
              focus back to this control as it closes. Nothing left to erase — what that
              very erasure brings — is refused, never disabled. */}
          <Button
            type="button"
            variant="destructive"
            isLoading={erasing}
            aria-disabled={history.total === 0 || undefined}
            onClick={() => {
              if (!erasing && history.total > 0) setConfirming(true);
            }}
          >
            <Trash2 className="mr-1 h-4 w-4" aria-hidden="true" />
            {t('memories.exchanges.erase')}
          </Button>
        </div>
        {/* What the history holds, read again in place when its size changes. An empty
            history has nothing to list or to search: the line above has said so. */}
        {history.total > 0 && (
          <ExchangeList
            lng={lng}
            revision={history.total}
            searchBounds={{ min: history.search_min_chars, max: history.search_max_chars }}
          />
        )}
      </div>
      <AlertDialog open={confirming} onOpenChange={setConfirming}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t('memories.exchanges.erase_confirm_title')}</AlertDialogTitle>
            <AlertDialogDescription>
              {t('memories.exchanges.erase_confirm_description', kept)}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t('common.cancel')}</AlertDialogCancel>
            <AlertDialogAction onClick={() => void handleErase()} variant="destructive">
              <Trash2 className="mr-1 h-4 w-4" aria-hidden="true" />
              {t('memories.exchanges.erase_confirm_action')}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </Disclosure>
  );
}
