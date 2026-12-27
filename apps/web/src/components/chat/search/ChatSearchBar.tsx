'use client';

/**
 * ChatSearchBar — sub-header surface of the chat history search (QW-2).
 *
 * Rendered under the chat header (in the line the totals banner used to
 * occupy). Composed from four focused pieces, each with its own small render
 * path (CC discipline):
 * - `MobileSearchRow`: the input row toggled from the header icon (< 880px —
 *   the desktop input lives in the header itself);
 * - `HistoryBanner`: amber "you are viewing the past" bar with the way back;
 * - `StatusRow`: "N results in loaded messages" + the server-search
 *   affordance;
 * - `ResultsPanel`: dated, keyset-paginated results across every discussion of
 *   the account (lot 12), a result found in another one naming it. What the
 *   exchange history kept of a discussion since reset or deleted is listed
 *   with them as words to read (`KeptRow`, ADR-417): who said it and where,
 *   and no control, since no thread holds it any more.
 *
 * Excerpts are rendered as React segments (text and `<mark>` around every word
 * searched) from what `buildSearchExcerpt` locates — no HTML injection anywhere.
 */

import { useEffect, useRef } from 'react';
import { History, Loader2, Search, X } from '@/lib/icons';
import { useTranslation } from 'react-i18next';

import { MarkedRanges } from '@/components/ui/marked-text';
import type { DiscussionSearchResult } from '@/hooks/useConversation';
import { buildSearchExcerpt, searchPlainText } from '@/lib/search-excerpt';
import { getIntlLocale, type Language } from '@/i18n/settings';

export interface ChatSearchBarProps {
  searchQuery: string;
  setSearchQuery: (value: string) => void;
  loadedMatchCount: number;
  serverSearchAvailable: boolean;
  panelOpen: boolean;
  serverResults: DiscussionSearchResult[];
  serverHasMore: boolean;
  serverLoading: boolean;
  serverError: boolean;
  /** Term the open results were fetched with (drives the excerpt marks). */
  excerptTerm: string;
  historyView: boolean;
  /** Holds jumps within this discussion (a stream is active). */
  jumpDisabled: boolean;
  /** The discussion on screen: a result found in another one names it. */
  currentDiscussionId: string | null;
  /** Whether a result found in another discussion can open it now. */
  canOpenOtherDiscussions: boolean;
  mobileOpen: boolean;
  onCloseMobile: () => void;
  onRunServerSearch: () => void;
  onLoadMoreServerResults: () => void;
  onClosePanel: () => void;
  onJump: (row: DiscussionSearchResult) => void;
  onReturnToPresent: () => void;
}

interface ResultRowProps {
  row: DiscussionSearchResult;
  excerptTerm: string;
  /** Jumps within this discussion are held (a stream is active). */
  held: boolean;
  /** Set when the result lives in another discussion: whether it can open now. */
  elsewhere: { canOpen: boolean } | null;
  locale: string;
  onJump: (row: DiscussionSearchResult) => void;
}

/** When a result was said, written in the app's language. */
function dateLabelOf(row: DiscussionSearchResult, locale: string): string {
  return new Intl.DateTimeFormat(locale, { dateStyle: 'medium', timeStyle: 'short' }).format(
    new Date(row.created_at)
  );
}

/** The discussion a result was said in: Main's name is the reader's translation, never a stored title. */
function useDiscussionName(row: DiscussionSearchResult): string {
  const { t } = useTranslation();
  return row.conversation_kind === 'secondary'
    ? (row.conversation_title ?? t('chat.discussions.new'))
    : t('chat.discussions.main');
}

/** The words of a result around what was searched, the match marked. */
function Excerpt({ row, excerptTerm }: { row: DiscussionSearchResult; excerptTerm: string }) {
  const excerpt = buildSearchExcerpt(row.content, excerptTerm);
  if (!excerpt) return <>{searchPlainText(row.content).slice(0, 120)}</>;
  return (
    <MarkedRanges text={excerpt.text} ranges={excerpt.marks} markClassName="lia-search-mark" />
  );
}

/**
 * A result the chat no longer shows (ADR-417): its discussion was reset or deleted
 * since, and the exchange history kept its words. There is no thread to open, so it
 * is text to read — who said it, when, where — never a control.
 */
function KeptRow({
  row,
  excerptTerm,
  locale,
}: Pick<ResultRowProps, 'row' | 'excerptTerm' | 'locale'>) {
  const { t } = useTranslation();
  const name = useDiscussionName(row);
  // A deleted discussion took its title with it; a reset one is still there.
  const where =
    row.conversation_kind === null
      ? t('chat.search.kept_deleted')
      : t('chat.search.kept_in', { name });
  return (
    <li className="px-3 py-2">
      <span className="block text-px-11 font-semibold text-muted-foreground">
        {dateLabelOf(row, locale)} ·{' '}
        {t(row.role === 'user' ? 'chat.search.said_by_person' : 'chat.search.said_by_lia')} ·{' '}
        {where}
      </span>
      <span className="block text-xs text-foreground/90 line-clamp-3">
        <Excerpt row={row} excerptTerm={excerptTerm} />
      </span>
    </li>
  );
}

function ResultRow({ row, excerptTerm, held, elsewhere, locale, onJump }: ResultRowProps) {
  const { t } = useTranslation();
  const dateLabel = dateLabelOf(row, locale);
  const name = useDiscussionName(row);
  // A stream holds a jump within this discussion; another one opens whenever
  // it may be left. `aria-disabled` + the guard, never `disabled`: a stream
  // starting under a focused result must not blur it.
  const blocked = elsewhere ? !elsewhere.canOpen : held;

  return (
    <li>
      <button
        type="button"
        aria-disabled={blocked || undefined}
        onClick={() => {
          if (!blocked) onJump(row);
        }}
        aria-label={
          elsewhere
            ? t('chat.search.jump_other_aria', { name, date: dateLabel })
            : t('chat.search.jump_aria', { date: dateLabel })
        }
        className="w-full text-left px-3 py-2 rounded-lg hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring aria-disabled:opacity-50 aria-disabled:cursor-not-allowed"
      >
        <span className="block text-px-11 font-semibold text-muted-foreground">
          {dateLabel}
          {elsewhere && <> · {t('chat.search.in_discussion', { name })}</>}
        </span>
        <span className="block text-xs text-foreground/90 truncate">
          <Excerpt row={row} excerptTerm={excerptTerm} />
        </span>
      </button>
    </li>
  );
}

function MobileSearchRow(props: ChatSearchBarProps) {
  const { t } = useTranslation();
  const inputRef = useRef<HTMLInputElement>(null);

  // Focus the input when the overlay opens (the header toggle regains focus
  // naturally when the row unmounts).
  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  return (
    <div className="flex mobile:hidden items-center gap-2 px-3 py-2">
      <Search className="h-3.5 w-3.5 text-muted-foreground shrink-0" aria-hidden />
      <input
        ref={inputRef}
        type="search"
        data-chat-search
        value={props.searchQuery}
        onChange={e => props.setSearchQuery(e.target.value)}
        onKeyDown={e => {
          if (e.key === 'Escape') props.onCloseMobile();
        }}
        placeholder={t('conversations.search_placeholder')}
        aria-label={t('conversations.search_placeholder')}
        className="flex-1 h-8 px-2 text-xs rounded-lg bg-background border border-border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      />
      <button
        type="button"
        onClick={props.onCloseMobile}
        aria-label={t('chat.search.close_mobile')}
        className="p-1.5 rounded-lg hover:bg-muted"
      >
        <X className="h-3.5 w-3.5 text-muted-foreground" />
      </button>
    </div>
  );
}

function HistoryBanner({ onReturnToPresent }: { onReturnToPresent: () => void }) {
  const { t } = useTranslation();
  return (
    <div className="flex items-center justify-center gap-3 px-3 py-2 bg-amber-100 dark:bg-amber-900/60 text-amber-800 dark:text-amber-200">
      <History className="h-3.5 w-3.5 shrink-0" aria-hidden />
      <span>{t('chat.search.history_view')}</span>
      <button
        type="button"
        onClick={onReturnToPresent}
        className="font-semibold underline decoration-amber-500 hover:decoration-amber-700 rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        {t('chat.search.back_to_present')}
      </button>
    </div>
  );
}

function StatusRow(props: ChatSearchBarProps) {
  const { t } = useTranslation();
  return (
    <div className="flex items-center justify-center gap-4 px-3 py-1.5">
      <span role="status" className="text-muted-foreground">
        {t('chat.search.loaded_count', { count: props.loadedMatchCount })}
      </span>
      {props.serverSearchAvailable && (
        <button
          type="button"
          onClick={props.panelOpen ? props.onClosePanel : props.onRunServerSearch}
          aria-expanded={props.panelOpen}
          className="font-semibold text-primary hover:text-primary/80 underline decoration-primary/40 rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          {t('chat.search.search_all')}
        </button>
      )}
    </div>
  );
}

/**
 * Status line of the panel header — exactly one of five states.
 *
 * The search ships no total (ADR-185): while more results follow, the count is
 * that of the most recent ones shown, never « N results ».
 */
function panelStatusKey(props: ChatSearchBarProps): string {
  if (props.serverLoading && props.serverResults.length === 0) return 'chat.search.searching';
  if (props.serverError) return 'chat.search.remote_error';
  if (props.serverResults.length === 0) return 'chat.search.remote_none';
  if (props.serverHasMore) return 'chat.search.remote_count_partial';
  return 'chat.search.remote_count';
}

function ResultsPanel(props: ChatSearchBarProps) {
  const { t, i18n } = useTranslation();
  const locale = getIntlLocale(i18n.language as Language);

  return (
    <div className="absolute left-1/2 -translate-x-1/2 top-full mt-1 z-40 w-[min(38rem,92vw)] rounded-lg border border-border bg-popover text-popover-foreground shadow-lg">
      <div className="flex items-center justify-between px-3 py-2 border-b border-border/60">
        <span role="status" className="text-muted-foreground">
          {t(panelStatusKey(props), { count: props.serverResults.length })}
        </span>
        <button
          type="button"
          onClick={props.onClosePanel}
          aria-label={t('chat.search.close_panel')}
          className="p-1 rounded-lg hover:bg-muted"
        >
          <X className="h-3.5 w-3.5 text-muted-foreground" />
        </button>
      </div>
      <ul className="max-h-72 overflow-y-auto p-1 space-y-0.5" role="list">
        {props.serverResults.map(row =>
          row.in_discussion ? (
            <ResultRow
              key={row.message_id}
              row={row}
              excerptTerm={props.excerptTerm}
              held={props.jumpDisabled}
              elsewhere={
                row.conversation_id === props.currentDiscussionId
                  ? null
                  : { canOpen: props.canOpenOtherDiscussions }
              }
              locale={locale}
              onJump={props.onJump}
            />
          ) : (
            <KeptRow
              key={row.message_id}
              row={row}
              excerptTerm={props.excerptTerm}
              locale={locale}
            />
          )
        )}
      </ul>
      {(props.serverHasMore || props.serverLoading) && (
        <div className="px-3 py-2 border-t border-border/60 text-center">
          {props.serverLoading ? (
            <Loader2 className="h-4 w-4 animate-spin inline text-muted-foreground" aria-hidden />
          ) : (
            <button
              type="button"
              onClick={props.onLoadMoreServerResults}
              className="font-semibold text-primary hover:text-primary/80 rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              {t('chat.search.load_more')}
            </button>
          )}
        </div>
      )}
    </div>
  );
}

export function ChatSearchBar(props: ChatSearchBarProps) {
  const showStatusRow = !props.historyView && props.searchQuery.trim().length > 0;

  if (!props.mobileOpen && !showStatusRow && !props.historyView) return null;

  return (
    <div className="relative border-b border-border/40 bg-card/80 text-xs">
      {props.mobileOpen && <MobileSearchRow {...props} />}
      {props.historyView && <HistoryBanner onReturnToPresent={props.onReturnToPresent} />}
      {showStatusRow && <StatusRow {...props} />}
      {props.panelOpen && <ResultsPanel {...props} />}
    </div>
  );
}
