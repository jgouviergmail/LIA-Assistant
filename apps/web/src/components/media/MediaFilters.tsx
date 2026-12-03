'use client';

/**
 * The Media section's filters: the application's filter bar (`ui/filter-panel`, born here
 * and shared since 2026-12-01), plus the one chip that is Media's own — « My genres » — and
 * the line it stands on, outside the panel.
 */

import Link from 'next/link';
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { FilterChip, chipVariants } from '@/components/ui/filter-chip';
import { languageOf } from '@/i18n/settings';
import { Heart } from '@/lib/icons';
import { settingsSectionHref } from '@/lib/settings-sections';

export {
  AppliedFilters,
  FILTERS_BUTTON_FOCUS,
  FilterField,
  FilterGroup,
  FiltersButton,
  FiltersPanel,
  type AppliedFilter,
} from '@/components/ui/filter-panel';

/** Whether two lists hold the same values, whatever their order. */
function sameValues<T>(left: readonly T[], right: readonly T[]): boolean {
  return left.length === right.length && left.every(value => right.includes(value));
}

/**
 * The line under the search bar: what is one press away (« My genres »), then what narrows
 * the list. « My genres » stands on the page, never inside the folded panel (owner,
 * 2026-12-02): a person's own taste is the filter they reach for first.
 *
 * @param quick - The one-press choices, when the list on screen can take them.
 * @param children - The applied filters, which draw nothing when none is applied.
 */
export function QuickFilters({ quick, children }: { quick: ReactNode; children: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      {quick}
      {children}
    </div>
  );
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
