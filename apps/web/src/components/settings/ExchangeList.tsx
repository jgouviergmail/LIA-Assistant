'use client';

/**
 * What the person's exchange history holds, on the memory screen (ADR-416).
 *
 * A dated list, the newest first: who said it — the person or LIA — when, and the
 * words. Nothing else is said of an exchange: it is what was said, never a fact LIA
 * holds. The words searched narrow the list and are marked in it. A long text is
 * listed by a piece of itself, the cut being the API's to say, and is read whole on
 * demand. Nothing is counted here: a page says whether older exchanges follow.
 */
import { useState } from 'react';
import { toast } from 'sonner';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { LeavingButton } from '@/components/ui/leaving-button';
import { MarkedText } from '@/components/ui/marked-text';
import { RetryButton } from '@/components/ui/retry-button';
import { SearchInput } from '@/components/ui/search-input';
import { ListSkeleton } from '@/components/ui/skeleton';
import { useExchangeList } from '@/hooks/useExchangeList';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { History } from '@/lib/icons';
import { isCut, type ExchangeItem } from '@/lib/memories/exchange-history';
import { writtenInstant } from '@/lib/memories/lifetimes';
import { plainTextLines, plainTextPiece } from '@/lib/search-excerpt';

export interface ExchangeListProps {
  lng: Language;
  /** What changes when the history itself did: the list is then read again in place. */
  revision: string | number;
  /** The length the API holds a search to; fewer characters list everything. */
  searchBounds: { min: number; max: number };
}

const STAMP: Intl.DateTimeFormatOptions = { dateStyle: 'medium', timeStyle: 'short' };
const ELLIPSIS = '…';

interface ExchangeRowProps {
  lng: Language;
  exchange: ExchangeItem;
  /** The words searched, marked where they stand. */
  search: string;
  /** All the words of this exchange once read whole; undefined while its piece shows. */
  whole: string | undefined;
  /** Its whole text is on its way. */
  reading: boolean;
  onToggle: (exchange: ExchangeItem) => void;
}

/** One exchange: who said it and when, then the words. */
function ExchangeRow({ lng, exchange, search, whole, reading, onToggle }: ExchangeRowProps) {
  const { t } = useTranslation(lng);
  const byPerson = exchange.author === 'person';
  return (
    <li className="rounded-lg border border-border bg-card p-3">
      <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
        {/* The two authors' names are the chat's own, where the same words are found. */}
        <span className={byPerson ? 'font-medium text-foreground' : 'font-medium text-primary'}>
          {t(byPerson ? 'chat.search.said_by_person' : 'chat.search.said_by_lia')}
        </span>
        <time dateTime={exchange.written_at}>
          {writtenInstant(exchange.written_at, lng, STAMP)}
        </time>
        {exchange.automated && (
          <Badge
            variant="default"
            className="text-xs"
            title={t('memories.exchanges.list.routine_hint')}
          >
            {t('memories.exchanges.list.routine')}
          </Badge>
        )}
      </p>
      {/* A piece reads a paragraph or a list item a line, the cut said on each side;
          the whole keeps its own lines. */}
      <p className="mt-1 whitespace-pre-line break-words text-sm">
        {whole === undefined ? (
          <>
            {exchange.cut_before && `${ELLIPSIS} `}
            <MarkedText
              text={plainTextPiece(exchange.words, {
                before: exchange.cut_before,
                after: exchange.cut_after,
              })}
              query={search}
              everyWord
            />
            {exchange.cut_after && ` ${ELLIPSIS}`}
          </>
        ) : (
          <MarkedText text={plainTextLines(whole)} query={search} everyWord />
        )}
      </p>
      {isCut(exchange) && (
        <Button
          type="button"
          variant="ghost"
          size="sm"
          className="-ml-2 mt-1 text-primary"
          aria-expanded={whole !== undefined}
          isLoading={reading}
          onClick={() => onToggle(exchange)}
        >
          {t(
            whole === undefined
              ? 'memories.exchanges.list.read_whole'
              : 'memories.exchanges.list.read_less'
          )}
        </Button>
      )}
    </li>
  );
}

export interface ExchangeRowsProps {
  lng: Language;
  items: readonly ExchangeItem[];
  /** The words searched, marked where they stand. */
  search: string;
  /** One exchange with all its words, for a text the list cut. */
  readWhole: (id: string) => Promise<ExchangeItem>;
}

/**
 * Exchanges listed, each read whole on demand: the history's list, and what the search over
 * every memory found of it.
 */
export function ExchangeRows({ lng, items, search, readWhole }: ExchangeRowsProps) {
  const { t } = useTranslation(lng);
  // The exchanges read whole, by their identifier; those whose text is on its way.
  const [whole, setWhole] = useState<Record<string, string>>({});
  const [reading, setReading] = useState<readonly string[]>([]);

  const toggle = async ({ id }: ExchangeItem) => {
    if (whole[id] !== undefined) {
      setWhole(open => Object.fromEntries(Object.entries(open).filter(([kept]) => kept !== id)));
      return;
    }
    setReading(ids => [...ids, id]);
    try {
      const read = await readWhole(id);
      setWhole(open => ({ ...open, [id]: read.words }));
    } catch {
      toast.error(t('memories.exchanges.list.read_error'));
    } finally {
      setReading(ids => ids.filter(other => other !== id));
    }
  };

  return (
    <ul className="space-y-2">
      {items.map(exchange => (
        <ExchangeRow
          key={exchange.id}
          lng={lng}
          exchange={exchange}
          search={search}
          whole={whole[exchange.id]}
          reading={reading.includes(exchange.id)}
          onToggle={target => void toggle(target)}
        />
      ))}
    </ul>
  );
}

export function ExchangeList({ lng, revision, searchBounds }: ExchangeListProps) {
  const { t } = useTranslation(lng);
  const [typed, setTyped] = useState('');
  // Fewer characters than the API searches by list everything, as an empty field does.
  const words = typed.trim();
  const search = words.length >= searchBounds.min ? words : '';
  const list = useExchangeList(search, revision);

  return (
    <div className="space-y-3" aria-busy={list.refreshing || undefined}>
      <div className="flex items-center gap-2">
        <History className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
        <p className="text-sm font-medium">{t('memories.exchanges.list.title')}</p>
      </div>
      <SearchInput
        aria-label={t('memories.exchanges.list.search_label')}
        placeholder={t('memories.exchanges.list.search_placeholder')}
        clearLabel={t('memories.exchanges.list.search_clear')}
        maxLength={searchBounds.max}
        loading={search !== '' && list.loading}
        onSearchChange={setTyped}
      />
      {list.failed ? (
        <div className="flex items-center justify-between gap-3 rounded-lg border border-border bg-card p-3">
          <p role="alert" className="text-sm text-destructive">
            {t('memories.exchanges.list.load_error')}
          </p>
          <RetryButton size="sm" busy={list.refreshing} onRetry={list.retry}>
            {t('common.retry')}
          </RetryButton>
        </div>
      ) : list.loading ? (
        <ListSkeleton rows={3} label={t('common.loading')} />
      ) : list.items.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          {t(search ? 'memories.exchanges.list.no_match' : 'memories.exchanges.empty')}
        </p>
      ) : (
        <ExchangeRows lng={lng} items={list.items} search={search} readWhole={list.readWhole} />
      )}
      {list.moreFailed && (
        <p role="alert" className="text-xs text-destructive">
          {t('memories.exchanges.list.more_error')}
        </p>
      )}
      {list.hasMore && (
        <LeavingButton
          type="button"
          variant="outline"
          size="sm"
          isLoading={list.loadingMore}
          onClick={() => void list.loadMore()}
        >
          {t('memories.exchanges.list.older')}
        </LeavingButton>
      )}
    </div>
  );
}
