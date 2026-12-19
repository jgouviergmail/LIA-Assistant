'use client';

/**
 * Settings › Feed (ADR-422): how often the feed updates, how far back it goes, which kinds it
 * shows — a kind switched off is never read —, the colour each kind's cards wear
 * (`FeedGroundChoices`), and the cards the person removed, to put back.
 *
 * Every choice saves itself; only the control that saves is busy (`aria-busy`, refusing a second
 * press while focused). A failed save is said under the choices, which keep the server's last
 * answer. The removed cards are read apart: a failed read is said, never shown as « none », and a
 * card put back hands the keyboard to the one now at its place (`useFocusKeeper`).
 */
import { useRef } from 'react';

import { FeedGroundChoices } from '@/components/settings/FeedGroundChoices';
import { SettingsSection } from '@/components/settings/SettingsSection';
import { Alert } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { FilterChip } from '@/components/ui/filter-chip';
import { FormSection } from '@/components/ui/form-section';
import { OptionCard } from '@/components/ui/option-card';
import { ReadFailure } from '@/components/ui/read-failure';
import { Skeleton } from '@/components/ui/skeleton';
import { useFeedPreferences } from '@/hooks/useFeedPreferences';
import { focusKeyProps, useFocusKeeper } from '@/hooks/useFocusKeeper';
import { useTranslation } from '@/i18n/client';
import { FEED_KIND_LOOK } from '@/lib/feed/kinds';
import {
  FEED_DEPTH_DAYS,
  FEED_KINDS,
  FEED_REFRESH_MINUTES,
  type FeedKind,
} from '@/lib/feed/schemas';
import { feedCardKey } from '@/lib/feed/view';
import { EyeOff, History, RefreshCw, Rows3, SlidersHorizontal } from '@/lib/icons';
import type { BaseSettingsProps } from '@/types/settings';

export function FeedSettings({ lng }: BaseSettingsProps) {
  const { t } = useTranslation(lng);
  const { preferences, dismissed, saving, restoring, failed, save, restore } = useFeedPreferences();
  const current = preferences.data;
  const hidden = new Set<FeedKind>(current?.hidden_kinds ?? []);
  const removedList = useRef<HTMLDivElement>(null);
  const noneLeft = useRef<HTMLParagraphElement>(null);
  useFocusKeeper(removedList, { fallbacks: () => [noneLeft.current] });

  const toggle = (kind: FeedKind) => {
    const next = hidden.has(kind) ? [...hidden].filter(other => other !== kind) : [...hidden, kind];
    void save({ hidden_kinds: FEED_KINDS.filter(each => next.includes(each)) }, kind);
  };

  return (
    <SettingsSection
      value="feed"
      icon={Rows3}
      title={t('feed.settings.title')}
      description={t('feed.settings.description')}
    >
      <ReadFailure
        reads={current ? [] : [preferences]}
        message={t('feed.settings.read_failed')}
        retryLabel={t('common.retry')}
        onRecovered={() => undefined}
      />
      {!current ? (
        preferences.error ? null : (
          <Skeleton className="h-40 w-full rounded-surface" />
        )
      ) : (
        <div className="space-y-6">
          {failed ? <Alert variant="error">{t('feed.settings.save_failed')}</Alert> : null}
          <FormSection icon={RefreshCw} title={t('feed.settings.refresh.label')}>
            <div className="grid gap-2 sm:grid-cols-3">
              {FEED_REFRESH_MINUTES.map(minutes => (
                <OptionCard
                  key={minutes}
                  announce="current"
                  selected={current.refresh_minutes === minutes}
                  aria-disabled={saving !== null || undefined}
                  aria-busy={
                    (saving === 'refresh' && current.refresh_minutes !== minutes) || undefined
                  }
                  onClick={() => {
                    if (current.refresh_minutes !== minutes) {
                      void save({ refresh_minutes: minutes }, 'refresh');
                    }
                  }}
                  title={t(`feed.settings.refresh.options.${minutes}`)}
                />
              ))}
            </div>
          </FormSection>
          <FormSection icon={History} title={t('feed.settings.depth.label')}>
            <div className="grid gap-2 sm:grid-cols-4">
              {FEED_DEPTH_DAYS.map(days => (
                <OptionCard
                  key={days}
                  announce="current"
                  selected={current.depth_days === days}
                  aria-disabled={saving !== null || undefined}
                  aria-busy={(saving === 'depth' && current.depth_days !== days) || undefined}
                  onClick={() => {
                    if (current.depth_days !== days) void save({ depth_days: days }, 'depth');
                  }}
                  title={t(`feed.settings.depth.options.${days}`)}
                />
              ))}
            </div>
          </FormSection>
          <FormSection icon={SlidersHorizontal} title={t('feed.settings.kinds.label')}>
            <p className="mb-3 text-sm text-muted-foreground">
              {t('feed.settings.kinds.description')}
            </p>
            <div className="flex flex-wrap gap-2">
              {FEED_KINDS.map(kind => (
                <FilterChip
                  key={kind}
                  active={!hidden.has(kind)}
                  busy={saving === kind}
                  icon={FEED_KIND_LOOK[kind].icon}
                  label={t(`feed.kinds.${kind}`)}
                  onToggle={() => toggle(kind)}
                  size="compact"
                />
              ))}
            </div>
          </FormSection>
          <FeedGroundChoices
            lng={lng}
            grounds={current.grounds}
            saving={saving}
            onChoose={(kind, ground) =>
              void save({ grounds: { [kind]: ground } }, `ground:${kind}`)
            }
          />
          <FormSection icon={EyeOff} title={t('feed.settings.dismissed.label')}>
            <ReadFailure
              reads={dismissed.data ? [] : [dismissed]}
              message={t('feed.settings.read_failed')}
              retryLabel={t('common.retry')}
              onRecovered={() => undefined}
            />
            <div ref={removedList}>
              {!dismissed.data ? (
                dismissed.error ? null : (
                  <Skeleton className="h-16 w-full rounded-lg" />
                )
              ) : dismissed.data.cards.length > 0 ? (
                <ul className="divide-y rounded-lg border">
                  {dismissed.data.cards.map(card => {
                    const key = feedCardKey(card);
                    const Icon = FEED_KIND_LOOK[card.kind].icon;
                    return (
                      <li
                        key={key}
                        {...focusKeyProps('feed-removed', key)}
                        className="flex items-center gap-3 px-3 py-2"
                      >
                        <Icon
                          aria-hidden="true"
                          className="size-4 shrink-0 text-muted-foreground"
                        />
                        <span className="min-w-0 flex-1 truncate text-sm">
                          {card.title.trim() || t(`feed.kinds.${card.kind}`)}
                        </span>
                        <Button
                          variant="ghost"
                          size="sm"
                          isLoading={restoring === key}
                          aria-disabled={(restoring !== null && restoring !== key) || undefined}
                          onClick={() => void restore(card)}
                        >
                          {t('feed.settings.dismissed.restore')}
                        </Button>
                      </li>
                    );
                  })}
                </ul>
              ) : (
                <p ref={noneLeft} tabIndex={-1} className="text-sm text-muted-foreground">
                  {t('feed.settings.dismissed.empty')}
                </p>
              )}
            </div>
          </FormSection>
        </div>
      )}
    </SettingsSection>
  );
}
