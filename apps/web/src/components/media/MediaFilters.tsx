'use client';

/**
 * A list's filters, folded behind ONE button (owner, 2026-11-11 and 2026-11-27).
 *
 * The person came for the list: the filters wait behind « Filters », which says how many
 * are applied; open, their choices WRAP, never scroll. What is applied is shown under the
 * bar as chips of its own, each taken away by a press, so nobody opens the panel to find
 * out why the list is short. A chip taken away hands the keyboard to the next one, else to
 * the button: the bar that holds them keeps it (`FILTERS_BUTTON_FOCUS`, `useFocusKeeper`).
 */

import type { ReactNode } from 'react';
import Link from 'next/link';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { FilterChip, chipVariants } from '@/components/ui/filter-chip';
import { focusKeyProps } from '@/hooks/useFocusKeeper';
import { languageOf } from '@/i18n/settings';
import { Heart, SlidersHorizontal, X } from '@/lib/icons';
import { settingsSectionHref } from '@/lib/settings-sections';

/** Where the keyboard goes when the last applied filter is taken away. */
export const FILTERS_BUTTON_FOCUS = '[data-focus-key="filters:button"]';

interface FiltersButtonProps {
  open: boolean;
  /** How many filters are applied. */
  count: number;
  /** The panel's id. */
  controls: string;
  onToggle: () => void;
}

export function FiltersButton({ open, count, controls, onToggle }: FiltersButtonProps) {
  const { t } = useTranslation();
  return (
    <Button
      variant="outline"
      aria-expanded={open}
      aria-controls={controls}
      onClick={onToggle}
      className="shrink-0 px-3"
      {...focusKeyProps('filters', 'button')}
    >
      <SlidersHorizontal aria-hidden="true" />
      {t('common.filters')}
      {count > 0 ? (
        <span className="inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-primary/15 px-1.5 text-xs font-semibold tabular-nums text-primary">
          {count}
          <span className="sr-only"> {t('media.filters.applied', { count })}</span>
        </span>
      ) : null}
    </Button>
  );
}

/** The filters' panel: its groups stacked, their chips wrapping. Closed, it is not drawn. */
export function FiltersPanel({
  id,
  open,
  children,
}: {
  id: string;
  open: boolean;
  children: ReactNode;
}) {
  const { t } = useTranslation();
  if (!open) return null;
  return (
    <div
      id={id}
      role="region"
      aria-label={t('common.filters')}
      className="space-y-3 rounded-surface border bg-card p-3 shadow-[var(--lia-shadow-sm)]"
    >
      {children}
    </div>
  );
}

/** One named group of choices; the chips wrap onto as many lines as they need. */
export function FilterGroup({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div role="group" aria-label={label}>
      <p className="mb-1.5 text-xs font-medium text-muted-foreground" aria-hidden="true">
        {label}
      </p>
      <div className="flex flex-wrap gap-1.5">{children}</div>
    </div>
  );
}

/** Whether two lists hold the same values, whatever their order. */
function sameValues<T>(left: readonly T[], right: readonly T[]): boolean {
  return left.length === right.length && left.every(value => right.includes(value));
}

/**
 * « My genres »: the genres the person prefers (Settings › Media), applied in one press.
 *
 * Pressed while exactly they are applied; a second press takes them away. A person who chose
 * none yet is shown where to choose them, never a filter that would filter nothing.
 */
export function MyGenresChip<T>({
  preferred,
  applied,
  onApply,
}: {
  /** The person's preferred genres, those this list can read. */
  preferred: readonly T[];
  applied: readonly T[];
  onApply: (genres: T[]) => void;
}) {
  const { t, i18n } = useTranslation();
  if (preferred.length === 0) {
    return (
      <Link
        href={settingsSectionHref(languageOf(i18n.language), 'media')}
        className={chipVariants({ size: 'compact', state: 'none' })}
      >
        <Heart aria-hidden="true" />
        {t('media.filters.my_genres_choose')}
      </Link>
    );
  }
  const active = sameValues(preferred, applied);
  return (
    <FilterChip
      size="compact"
      icon={Heart}
      active={active}
      label={t('media.filters.my_genres')}
      onToggle={() => onApply(active ? [] : [...preferred])}
    />
  );
}

export interface AppliedFilter {
  /** Stable across re-reads: what the keyboard follows. */
  key: string;
  label: string;
  onRemove: () => void;
}

/** What narrows the list, each filter a chip a press takes away; nothing applied, nothing drawn. */
export function AppliedFilters({
  filters,
  onClear,
}: {
  filters: readonly AppliedFilter[];
  onClear: () => void;
}) {
  const { t } = useTranslation();
  if (filters.length === 0) return null;
  return (
    <div
      role="group"
      aria-label={t('media.filters.applied_label')}
      className="flex flex-wrap items-center gap-1.5"
    >
      {filters.map(filter => (
        <FilterChip
          key={filter.key}
          size="compact"
          active
          label={filter.label}
          name={t('media.filters.remove', { name: filter.label })}
          trail={<X aria-hidden="true" />}
          onToggle={filter.onRemove}
          {...focusKeyProps('applied', filter.key)}
        />
      ))}
      <FilterChip
        size="compact"
        label={t('media.tv.filters.reset')}
        onToggle={onClear}
        {...focusKeyProps('applied', 'clear')}
      />
    </div>
  );
}
