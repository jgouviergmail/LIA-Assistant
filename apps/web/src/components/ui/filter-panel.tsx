'use client';

/**
 * A list's filters, folded behind ONE button (owner, 2026-11-11 and 2026-11-27).
 *
 * The person came for the list: the filters wait behind « Filters », which says how many
 * are applied; open, their choices WRAP, never scroll. What is applied is shown under the
 * bar as chips of its own, each taken away by a press, so nobody opens the panel to find
 * out why the list is short. A chip taken away hands the keyboard to the next one, else to
 * the button: the bar that holds them keeps it (`FILTERS_BUTTON_FOCUS`, `useFocusKeeper`).
 *
 * Born in the Media section; shared since News reads its feed through the same bar
 * (2026-12-01). It names nothing of a domain: every word is the caller's, or `common.*`.
 */

import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { FilterChip } from '@/components/ui/filter-chip';
import { Label, TitleIcon } from '@/components/ui/label';
import { focusKeyProps } from '@/hooks/useFocusKeeper';
import { SlidersHorizontal, X, type LucideIcon } from '@/lib/icons';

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
        <>
          {/* The figure is for the eye; the name says it once, as a sentence, after a space
              of its own (« Filters 2 filters applied », never « Filters2 2 … »). A space
              between two boxes of a flex row draws nothing. */}{' '}
          <span className="inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-primary/15 px-1.5 text-xs font-semibold tabular-nums text-primary">
            <span aria-hidden="true">{count}</span>
            <span className="sr-only">{t('common.filters_applied', { count })}</span>
          </span>
        </>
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

/** A filter title's words: small and quiet, its icon in the theme colour before them. */
const FILTER_TITLE = 'mb-1.5 flex items-center gap-1.5 text-xs font-medium text-muted-foreground';

/**
 * One named group of choices; the chips wrap onto as many lines as they need. Its title
 * leads with its icon, as every filter's title does (owner request 2026-12-18).
 */
export function FilterGroup({
  icon,
  label,
  children,
}: {
  icon: LucideIcon;
  label: string;
  children: ReactNode;
}) {
  return (
    <div role="group" aria-label={label}>
      <p className={FILTER_TITLE} aria-hidden="true">
        <TitleIcon icon={icon} />
        {label}
      </p>
      <div className="flex flex-wrap gap-1.5">{children}</div>
    </div>
  );
}

/**
 * One field of the filters' panel, its label written as the groups' are, icon first. The
 * field keeps the width of what it holds: a list of four words is never stretched across a
 * desktop (owner, 2026-12-01).
 */
export function FilterField({
  icon,
  label,
  htmlFor,
  children,
}: {
  icon: LucideIcon;
  label: string;
  htmlFor: string;
  children: ReactNode;
}) {
  return (
    <div className="min-w-0">
      <Label htmlFor={htmlFor} icon={icon} className={FILTER_TITLE}>
        {label}
      </Label>
      {children}
    </div>
  );
}

export interface AppliedFilter {
  /** Stable across re-reads: what the keyboard follows. */
  key: string;
  label: string;
  /** A decorative picture before the label (a platform's logo). */
  lead?: ReactNode;
  onRemove: () => void;
}

/** What narrows the list, each filter a chip a press takes away; nothing applied, nothing drawn. */
export function AppliedFilters({
  filters,
  onClear,
  clearLabel,
}: {
  filters: readonly AppliedFilter[];
  onClear: () => void;
  /** What the last chip says (default: « reset the filters »). */
  clearLabel?: string;
}) {
  const { t } = useTranslation();
  if (filters.length === 0) return null;
  return (
    <div
      role="group"
      aria-label={t('common.filters_applied_label')}
      className="flex flex-wrap items-center gap-1.5"
    >
      {filters.map(filter => (
        <FilterChip
          key={filter.key}
          size="compact"
          active
          lead={filter.lead}
          label={filter.label}
          name={t('common.filters_remove', { name: filter.label })}
          trail={<X aria-hidden="true" />}
          onToggle={filter.onRemove}
          {...focusKeyProps('applied', filter.key)}
        />
      ))}
      <FilterChip
        size="compact"
        label={clearLabel ?? t('common.filters_reset')}
        onToggle={onClear}
        {...focusKeyProps('applied', 'clear')}
      />
    </div>
  );
}
