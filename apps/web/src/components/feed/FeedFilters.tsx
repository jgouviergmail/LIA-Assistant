'use client';

/**
 * The feed's filter: ONE kind at a time, or all (ADR-422), folded behind « Filters » at every
 * width like the other lists' narrowings (`ListFilters`, owner 2026-12-14: up to twenty kinds
 * otherwise push the cards down, a phone first). Folded, it names the kind chosen.
 *
 * A chip per kind that has cards, with how many — a kind not offered has none (owner decision
 * 2026-12-14), nor a kind whose cards are all gone, unless it is the one chosen. The chips wrap:
 * no horizontal scroll on a phone. The counts follow the search; a kind chosen keeps the
 * filter in view even when it is the only kind left, so it can always be taken back.
 */
import { useTranslation } from 'react-i18next';

import { FilterChip } from '@/components/ui/filter-chip';
import { ListFilters } from '@/components/ui/list-toolbar';
import { FEED_KIND_LOOK } from '@/lib/feed/kinds';
import { FEED_KINDS, type FeedKind } from '@/lib/feed/schemas';

export interface FeedFiltersProps {
  /** How many cards of each kind the feed holds. */
  counts: ReadonlyMap<FeedKind, number>;
  value: FeedKind | null;
  onChange: (kind: FeedKind | null) => void;
}

export function FeedFilters({ counts, value, onChange }: FeedFiltersProps) {
  const { t } = useTranslation();
  const kinds = FEED_KINDS.filter(kind => (counts.get(kind) ?? 0) > 0 || kind === value);
  // One kind, and none chosen: nothing to narrow. A kind chosen stays in view to be undone.
  if (kinds.length < 2 && value === null) return null;
  return (
    <ListFilters active={value ? [t(`feed.kinds.${value}`)] : []} collapse="always">
      <div role="group" aria-label={t('feed.filter.label')} className="flex flex-wrap gap-2">
        <FilterChip
          active={value === null}
          label={t('feed.filter.all')}
          onToggle={() => onChange(null)}
          size="compact"
        />
        {kinds.map(kind => (
          <FilterChip
            key={kind}
            active={value === kind}
            icon={FEED_KIND_LOOK[kind].icon}
            label={t(`feed.kinds.${kind}`)}
            trail={<span className="tabular-nums">{counts.get(kind) ?? 0}</span>}
            onToggle={() => onChange(value === kind ? null : kind)}
            size="compact"
          />
        ))}
      </div>
    </ListFilters>
  );
}
