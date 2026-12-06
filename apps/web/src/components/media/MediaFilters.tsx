'use client';

/**
 * The Media section's filters: the application's filter bar (`ui/filter-panel`, born here
 * and shared since 2026-12-01), plus the one control that is Media's own — « My genres ».
 */

import Link from 'next/link';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { PRESSED_FILL_CLASS } from '@/components/ui/button-variants';
import { FILTERS_BUTTON_FOCUS } from '@/components/ui/filter-panel';
import { languageOf } from '@/i18n/settings';
import { Heart } from '@/lib/icons';
import { settingsSectionHref } from '@/lib/settings-sections';
import { cn } from '@/lib/utils';

export {
  AppliedFilters,
  FILTERS_BUTTON_FOCUS,
  FilterField,
  FilterGroup,
  FiltersButton,
  FiltersPanel,
  type AppliedFilter,
} from '@/components/ui/filter-panel';

/**
 * Where the keyboard goes when what it held leaves a panel of titles: « Filters », else the view
 * the panel shows (its pressed mode) — never the search field, where typing would begin.
 *
 * @param region - The panel.
 */
export function panelFocusFallbacks(region: HTMLElement | null): (HTMLElement | null)[] {
  return [
    region?.querySelector<HTMLElement>(FILTERS_BUTTON_FOCUS) ?? null,
    region?.querySelector<HTMLElement>('[role="group"] button[aria-pressed="true"]') ?? null,
  ];
}

/** Whether two lists hold the same values, whatever their order. */
function sameValues<T>(left: readonly T[], right: readonly T[]): boolean {
  return left.length === right.length && left.every(value => right.includes(value));
}

/**
 * « My genres »: the genres the person prefers (Settings › Media), applied in one press.
 *
 * A square on the search's line, between the search and « Filters » (owner, 2026-12-05): a
 * person's own taste is the filter they reach for first, and it never folds into the panel.
 * Pressed while exactly they are applied, filled so the eye sees it; a second press takes them
 * away. A person who chose none yet is shown where to choose them, never a filter that would
 * filter nothing.
 */
export function MyGenresButton<T>({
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
    const label = t('media.filters.my_genres_choose');
    return (
      <Button asChild variant="outline" size="icon" className="shrink-0">
        <Link
          href={settingsSectionHref(languageOf(i18n.language), 'media')}
          aria-label={label}
          title={label}
        >
          <Heart aria-hidden="true" />
        </Link>
      </Button>
    );
  }
  const active = sameValues(preferred, applied);
  const label = t('media.filters.my_genres');
  return (
    <Button
      type="button"
      variant="outline"
      size="icon"
      aria-pressed={active}
      aria-label={label}
      title={label}
      onClick={() => onApply(active ? [] : [...preferred])}
      className={cn('shrink-0', PRESSED_FILL_CLASS)}
    >
      <Heart className={cn(active && 'fill-current')} aria-hidden="true" />
    </Button>
  );
}
