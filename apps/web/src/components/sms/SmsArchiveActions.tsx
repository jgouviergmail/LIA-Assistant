'use client';

import { CalendarDays, RefreshCw, Users } from '@/lib/icons';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { PRESSED_FILL_CLASS } from '@/components/ui/button-variants';
import { HeaderActions } from '@/components/ui/section-header';
import { cn } from '@/lib/utils';
import { WORKBENCH_HEADER_WORDED_ICON, WORKBENCH_HEADER_WORDS } from '@/lib/workbench/tools';
import type { SmsArchiveMode } from '@/types/sms';
import { SmsIdentityRefresh } from './SmsIdentityRefresh';

/**
 * The same archive actions for the page and its standalone presentation.
 *
 * On a tool's header row (`compact`, « Tools ») they are squares at the row's start, their words
 * for the ear and, from `xl`, for the eye too — as every tool's « Refresh » (owner, 2026-12-05).
 * Standing alone, under the page's own title, they keep their words.
 */
export function SmsArchiveActions({
  onRefresh,
  refreshing = false,
  compact = false,
}: {
  onRefresh: () => void;
  refreshing?: boolean;
  /** Drawn on a tool's header row. */
  compact?: boolean;
}) {
  const { t } = useTranslation();
  const label = t('common.refresh');
  const refresh = (
    <Button
      variant="outline"
      size={compact ? 'sm' : 'default'}
      className={compact ? WORKBENCH_HEADER_WORDED_ICON : undefined}
      title={compact ? label : undefined}
      aria-disabled={refreshing || undefined}
      onClick={() => {
        if (!refreshing) onRefresh();
      }}
    >
      <RefreshCw
        className={cn('h-4 w-4', refreshing && 'motion-safe:animate-spin')}
        aria-hidden="true"
      />
      <span className={compact ? WORKBENCH_HEADER_WORDS : undefined}>{label}</span>
    </Button>
  );
  if (compact) {
    return (
      <>
        {refresh}
        <SmsIdentityRefresh compact />
      </>
    );
  }
  return (
    <HeaderActions>
      {refresh}
      <SmsIdentityRefresh />
    </HeaderActions>
  );
}

const VIEW_ICONS = { day: CalendarDays, sender: Users } as const;

/**
 * « By day » and « By sender », two toggles of the header row right of « Refresh names » (owner,
 * 2026-12-05): on a tool's row (`compact`) squares whose words are for the ear and, from `xl`,
 * for the eye, as the re-reads beside them; worded under the page's own title. The pressed one is
 * filled from its `aria-pressed`, so the look cannot drift from the state.
 */
export function SmsArchiveViews({
  mode,
  onChange,
  compact = false,
}: {
  mode: SmsArchiveMode;
  onChange: (mode: SmsArchiveMode) => void;
  /** Drawn on a tool's header row. */
  compact?: boolean;
}) {
  const { t } = useTranslation();
  return (
    <span role="group" aria-label={t('sms.views')} className="flex items-center gap-2">
      {(['day', 'sender'] as const).map(value => {
        const Icon = VIEW_ICONS[value];
        const label = t(`sms.by_${value}`);
        return (
          <Button
            key={value}
            type="button"
            variant="outline"
            size={compact ? 'sm' : 'default'}
            aria-pressed={mode === value}
            className={cn(compact && WORKBENCH_HEADER_WORDED_ICON, PRESSED_FILL_CLASS)}
            title={compact ? label : undefined}
            onClick={() => onChange(value)}
          >
            <Icon className="h-4 w-4" aria-hidden="true" />
            <span className={compact ? WORKBENCH_HEADER_WORDS : undefined}>{label}</span>
          </Button>
        );
      })}
    </span>
  );
}
