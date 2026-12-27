'use client';

/**
 * The search over every memory, at the head of the memory screen (owner request 2026-12-12).
 *
 * Words — as many characters as the API reads — replace the parts below with what they
 * find, part by part from the strongest memory to the weakest, then LIA's journal: each part
 * with the exact count of its matches (ADR-185), its rows the screen's own (a memory keeps
 * its acts, an exchange is read whole on demand), the words marked where they stand, and a
 * further page on demand. Fewer characters, or none, leave the parts as they were.
 */
import Link from 'next/link';
import { useRef, useState, type ReactNode } from 'react';

import { ExchangeRows } from '@/components/settings/ExchangeList';
import type { MemoryRowActs } from '@/components/settings/MemoryParts';
import { MemoryRow } from '@/components/settings/MemoryRow';
import { Badge } from '@/components/ui/badge';
import { LeavingButton } from '@/components/ui/leaving-button';
import { MarkedText } from '@/components/ui/marked-text';
import { RetryButton } from '@/components/ui/retry-button';
import { SearchInput } from '@/components/ui/search-input';
import { ListSkeleton } from '@/components/ui/skeleton';
import { useFocusKeeper } from '@/hooks/useFocusKeeper';
import type { Memory } from '@/hooks/useMemories';
import { useMemorySearch } from '@/hooks/useMemorySearch';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { formatNumber } from '@/lib/format';
import { BookOpen, Hourglass, History, Pin, ScrollText, type LucideIcon } from '@/lib/icons';
import { readWholeExchange } from '@/lib/memories/exchange-history';
import { writtenInstant } from '@/lib/memories/lifetimes';
import {
  SEARCH_PARTS,
  type MemorySearch as Found,
  type SearchedJournalEntry,
  type SearchPart,
} from '@/lib/memories/memory-search';
import { settingsSectionHref } from '@/lib/settings-sections';

export interface MemorySearchProps {
  lng: Language;
  /** The length the API reads a search by; unknown, no search is offered. */
  bounds: { min: number; max: number } | undefined;
  /** What changes when a memory did: what was found is read again in place. */
  revision: string | number;
  /** The present, in milliseconds, for the day a passing fact fades. */
  nowMs: number;
  /** What the person can do on a memory's row, as in its part. */
  acts: MemoryRowActs;
  /** The parts, shown while nothing is searched. */
  children: ReactNode;
}

const DAY: Intl.DateTimeFormatOptions = { dateStyle: 'medium' };

/** How each part is titled and drawn: the parts' own words and icons. */
const PART_LOOK: Record<SearchPart, { title: string; icon: LucideIcon }> = {
  directives: { title: 'memories.categories.procedural', icon: ScrollText },
  lasting: { title: 'memories.parts.lasting_title', icon: Pin },
  passing: { title: 'memories.lifetimes.title', icon: Hourglass },
  exchanges: { title: 'memories.exchanges.list.title', icon: History },
  journal: { title: 'journals.title', icon: BookOpen },
};

export function MemorySearch({ lng, bounds, revision, nowMs, acts, children }: MemorySearchProps) {
  const { t } = useTranslation(lng);
  const [typed, setTyped] = useState('');
  // Fewer characters than the API reads leave the parts, as an empty field does.
  const words = typed.trim();
  const search = bounds && words.length >= bounds.min ? words : '';
  const found = useMemorySearch(search, revision);

  return (
    <div className="space-y-3">
      {bounds && (
        <SearchInput
          aria-label={t('memories.search.label')}
          placeholder={t('memories.search.placeholder')}
          clearLabel={t('memories.search.clear')}
          maxLength={bounds.max}
          loading={search !== '' && found.loading}
          onSearchChange={setTyped}
        />
      )}
      {search === '' ? (
        children
      ) : (
        <Results lng={lng} words={search} nowMs={nowMs} acts={acts} search={found} />
      )}
    </div>
  );
}

interface ResultsProps {
  lng: Language;
  words: string;
  nowMs: number;
  acts: MemoryRowActs;
  search: ReturnType<typeof useMemorySearch>;
}

/** What the words found, every part that holds them, or the plain word that none does. */
function Results({ lng, words, nowMs, acts, search }: ResultsProps) {
  const { t } = useTranslation(lng);
  const region = useRef<HTMLElement>(null);
  // A row an act takes out of what was found hands the keyboard to its neighbour.
  useFocusKeeper(region);

  if (search.failed) {
    return (
      <div className="flex items-center justify-between gap-3 rounded-lg border border-border bg-card p-3">
        <p role="alert" className="text-sm text-destructive">
          {t('memories.search.load_error')}
        </p>
        <RetryButton size="sm" busy={search.refreshing} onRetry={search.retry}>
          {t('common.retry')}
        </RetryButton>
      </div>
    );
  }
  // The field's spinner announces the wait: the skeleton only holds the rows' place.
  if (!search.found) return <ListSkeleton rows={3} />;

  const { found } = search;
  const total = SEARCH_PARTS.reduce((sum, part) => sum + found[part].total, 0);
  return (
    <section
      ref={region}
      aria-label={t('memories.search.region')}
      aria-busy={search.refreshing || undefined}
      className="space-y-4"
    >
      <p role="status" className="text-sm text-muted-foreground">
        {total > 0
          ? t('memories.search.results', { count: total, formatted: formatNumber(total, lng) })
          : t('memories.search.none')}
      </p>
      {SEARCH_PARTS.filter(part => found[part].total > 0).map(part => (
        <Group key={part} lng={lng} part={part} found={found} search={search}>
          <PartRows lng={lng} part={part} found={found} words={words} nowMs={nowMs} acts={acts} />
        </Group>
      ))}
    </section>
  );
}

interface GroupProps {
  lng: Language;
  part: SearchPart;
  found: Found;
  search: ResultsProps['search'];
  children: ReactNode;
}

/** One part found: its title and exact count, its rows, and its further page on demand. */
function Group({ lng, part, found, search, children }: GroupProps) {
  const { t } = useTranslation(lng);
  const { title, icon: Icon } = PART_LOOK[part];
  const shown = found[part].items.length;
  const total = found[part].total;
  return (
    <div className="space-y-2">
      <div className="flex items-center gap-2">
        <h3 className="flex items-center gap-2 text-sm font-medium">
          <Icon className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
          {t(title)}
        </h3>
        <Badge variant="default" className="text-xs tabular-nums">
          {formatNumber(total, lng)}
        </Badge>
      </div>
      {children}
      {search.moreFailed(part) && (
        <p role="alert" className="text-xs text-destructive">
          {t('memories.search.more_error')}
        </p>
      )}
      {search.hasMore(part) && (
        <LeavingButton
          type="button"
          variant="outline"
          size="sm"
          isLoading={search.loadingMore(part)}
          onClick={() => void search.loadMore(part)}
        >
          {t('memories.search.more', {
            shown: formatNumber(shown, lng),
            total: formatNumber(total, lng),
          })}
        </LeavingButton>
      )}
    </div>
  );
}

interface PartRowsProps {
  lng: Language;
  part: SearchPart;
  found: Found;
  words: string;
  nowMs: number;
  acts: MemoryRowActs;
}

/** A part's rows: a memory as its part lists it, what was said, or LIA's journal. */
function PartRows({ lng, part, found, words, nowMs, acts }: PartRowsProps) {
  if (part === 'exchanges') {
    return (
      <ExchangeRows
        lng={lng}
        items={found.exchanges.items}
        search={words}
        readWhole={readWholeExchange}
      />
    );
  }
  if (part === 'journal') {
    return (
      <>
        <ul className="space-y-2">
          {found.journal.items.map(entry => (
            <JournalRow key={entry.id} lng={lng} entry={entry} words={words} />
          ))}
        </ul>
        <JournalLink lng={lng} />
      </>
    );
  }
  const memories: Memory[] = found[part].items;
  return (
    <div className="space-y-2">
      {memories.map(memory => (
        <MemoryRow
          key={memory.id}
          lng={lng}
          memory={memory}
          nowMs={nowMs}
          pinBusy={acts.pinBusyId === memory.id}
          editBusy={acts.editBusy}
          deleteBusy={acts.deleteBusy}
          onTogglePin={acts.onTogglePin}
          onEdit={acts.onEdit}
          onDelete={acts.onDelete}
          search={words}
        />
      ))}
    </div>
  );
}

/** One entry of LIA's journal: its title, theme and level, when it was written, its words. */
function JournalRow({
  lng,
  entry,
  words,
}: {
  lng: Language;
  entry: SearchedJournalEntry;
  words: string;
}) {
  const { t } = useTranslation(lng);
  return (
    <li className="rounded-lg border border-border bg-card p-3">
      <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
        <span className="text-sm font-medium text-foreground">
          <MarkedText text={entry.title} query={words} everyWord />
        </span>
        <Badge variant="outline" className="text-xs">
          {t(`journals.themes.${entry.theme}`, entry.theme)}
        </Badge>
        <Badge variant="outline" className="font-mono text-xs">
          {entry.level}
        </Badge>
        {entry.status === 'archived' && (
          <Badge variant="secondary" className="text-xs">
            {t('memories.search.archived')}
          </Badge>
        )}
        <time dateTime={entry.created_at}>{writtenInstant(entry.created_at, lng, DAY)}</time>
      </p>
      <p className="mt-1 line-clamp-3 whitespace-pre-wrap break-words text-sm text-muted-foreground">
        <MarkedText text={entry.content} query={words} everyWord />
      </p>
    </li>
  );
}

/** Where LIA's journal is read and tended: one way there for the whole part. */
function JournalLink({ lng }: { lng: Language }) {
  const { t } = useTranslation(lng);
  return (
    <Link
      href={settingsSectionHref(lng, 'journals')}
      className="inline-block rounded-lg text-xs text-primary underline-offset-2 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      {t('memories.search.open_journal')}
    </Link>
  );
}
