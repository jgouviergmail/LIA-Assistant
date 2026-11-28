'use client';
/**
 * The order between tickets (lot 29).
 *
 * « Vient après » holds a ticket back: LIA takes it only once every ticket
 * before it is closed, and reads what they delivered. The order is written WITH
 * the ticket — at its creation and on its update, never through a door of its
 * own — so a ticket handed to LIA is never claimable before it is told what it
 * waits for. Two components, one list:
 *
 * - `OrderPicker` is the owner's editable list, shared by the creation form
 *   (which keeps it until the ticket is created) and the detail (which writes
 *   it at once);
 * - `TicketOrder` is the detail's panel: the order as the READER sees it, and
 *   the tickets that come after this one.
 *
 * Four rules:
 *
 * - **The order is the OWNER's.** Whoever holds the ticket for them reads it and
 *   is offered no control the service would refuse; a ticket on a board they
 *   cannot see is counted, never named (`*_hidden`, exact).
 * - **The write REPLACES the whole list**, so the detail only rewrites a list it
 *   can see whole: with a hidden entry it shows the order and changes nothing.
 * - **The cap is stated, never walked into** (ADR-184): at the published bound
 *   the search gives way to the sentence that says why.
 * - **A candidate is searched, never listed.** The board on screen is a
 *   filtered page; a picker fed by it would silently miss tickets. The search
 *   asks the board's own endpoint by title and offers only what the server
 *   would accept: a ticket of the reader's own board, other than this one and
 *   the ones it already follows.
 *
 * And one rule of the hand: **a gesture never leaves the keyboard on the page.**
 * Choosing a ticket ends the search it came from — left in place, its words'
 * only match now taken, the list would answer « none of your tickets matches »
 * to a success — and taking one out removes the row whose button was used. The
 * focus goes to what replaces them: the search, or the sentence that says the
 * list is full. An order re-read from elsewhere moves nothing.
 */
import { useEffect, useId, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { Badge } from '@/components/ui/badge';
import { RowActions } from '@/components/ui/row-actions';
import { SearchInput } from '@/components/ui/search-input';
import { Panel } from '@/components/workboard/TicketDetailSections';
import { useApiQuery } from '@/hooks/useApiQuery';
import { ListOrdered, Plus, X } from '@/lib/icons';
import { lifecycleTone } from '@/lib/status-tone';
import { WORKBOARD_TICKETS_PATH, boardParams } from '@/lib/workboard/api';
import type { BoardPage, LinkedTicket, TicketLinks } from '@/types/workboard';

/** Letters a title search needs before it asks the server anything. */
const SEARCH_MIN_CHARS = 2;
/** Results one search shows: a search narrows, it does not page. */
const SEARCH_LIMIT = 8;

/** One ticket of the order: its column, then its title. */
function LinkedLine({ ticket, children }: { ticket: LinkedTicket; children?: React.ReactNode }) {
  const { t } = useTranslation();
  return (
    <li className="flex items-center gap-2 text-sm">
      <Badge variant={lifecycleTone(ticket.status)}>
        {t(`workboard.columns.${ticket.status}`)}
      </Badge>
      <span className="min-w-0 flex-1 break-words">{ticket.title}</span>
      {children}
    </li>
  );
}

/**
 * A named list of tickets, then two exact counts: how many more are in sight
 * past the list, and how many the reader cannot see.
 */
function LinkedList({
  label,
  tickets,
  more = 0,
  hidden = 0,
  action,
}: {
  label: string;
  tickets: readonly LinkedTicket[];
  more?: number;
  hidden?: number;
  action?: (ticket: LinkedTicket) => React.ReactNode;
}) {
  const { t } = useTranslation();
  const labelId = useId();
  return (
    <div className="space-y-2">
      <p id={labelId} className="text-xs font-semibold text-muted-foreground">
        {label}
      </p>
      {tickets.length > 0 && (
        <ul aria-labelledby={labelId} className="space-y-1.5">
          {tickets.map(ticket => (
            <LinkedLine key={ticket.id} ticket={ticket}>
              {action?.(ticket)}
            </LinkedLine>
          ))}
        </ul>
      )}
      {more > 0 && (
        <p className="text-xs text-muted-foreground">
          {t('workboard.order.more', { count: more })}
        </p>
      )}
      {hidden > 0 && (
        <p className="text-xs text-muted-foreground">
          {t('workboard.order.hidden', { count: hidden })}
        </p>
      )}
    </div>
  );
}

/** The owner's search for a ticket to do first. */
function CandidateSearch({
  ticketId,
  meId,
  taken,
  onAdd,
}: {
  /** The ticket being ordered; null for one not created yet. */
  ticketId: string | null;
  meId: string | undefined;
  /** Tickets it already comes after. */
  taken: ReadonlySet<string>;
  onAdd: (ticket: LinkedTicket) => void;
}) {
  const { t } = useTranslation();
  const [words, setWords] = useState('');
  const asked = words.trim();
  const enabled = asked.length >= SEARCH_MIN_CHARS;
  const { data, loading, error } = useApiQuery<BoardPage>(WORKBOARD_TICKETS_PATH, {
    componentName: 'TicketOrder',
    enabled,
    params: boardParams({ q: asked, limit: SEARCH_LIMIT }),
  });
  // Only what the service would accept: a ticket of the reader's OWN board,
  // other than this one and the ones it already follows.
  const candidates = (data?.tickets ?? []).filter(
    row => row.owner_user_id === meId && row.id !== ticketId && !taken.has(row.id)
  );
  return (
    <div className="space-y-2">
      <SearchInput
        aria-label={t('workboard.order.search')}
        placeholder={t('workboard.order.search_placeholder')}
        loading={loading}
        onSearchChange={setWords}
      />
      {enabled && error && (
        <p role="alert" className="text-xs text-destructive">
          {t('workboard.errors.generic')}
        </p>
      )}
      {enabled && data && candidates.length === 0 && (
        <p className="text-xs text-muted-foreground">{t('workboard.order.no_match')}</p>
      )}
      {enabled && candidates.length > 0 && (
        <ul aria-label={t('workboard.order.results')} aria-busy={loading} className="space-y-1.5">
          {candidates.map(row => (
            <li key={row.id}>
              <button
                type="button"
                aria-label={t('workboard.order.add', { title: row.title })}
                className="flex min-h-10 w-full items-center gap-2 rounded-lg border border-border bg-background px-3 py-1.5 text-left text-sm hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                onClick={() => onAdd({ id: row.id, title: row.title, status: row.status })}
              >
                <Plus className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
                <span className="min-w-0 flex-1 break-words">{row.title}</span>
                <Badge variant={lifecycleTone(row.status)}>
                  {t(`workboard.columns.${row.status}`)}
                </Badge>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export interface OrderPickerProps {
  /** The ticket being ordered; null for one not created yet. */
  ticketId: string | null;
  meId: string | undefined;
  /** The tickets it comes after, as chosen so far. */
  chosen: readonly LinkedTicket[];
  /** How many it may come after, as published; null while nobody said. */
  maxAfter: number | null;
  /** The WHOLE new list: the picker never edits one entry behind the caller's back. */
  onChange: (next: LinkedTicket[]) => void;
}

/**
 * The owner's editable list of tickets one comes after.
 *
 * Shared by the creation form and the detail, so the two cannot disagree on
 * what may be chosen: the same search, the same cap, the same way out.
 */
export function OrderPicker({ ticketId, meId, chosen, maxAfter, onChange }: OrderPickerProps) {
  const { t } = useTranslation();
  const full = maxAfter !== null && chosen.length >= maxAfter;
  // Each ticket chosen ends the search it came from: the next one is a NEW
  // search (`key`), empty in the same render, and it takes the focus.
  const [round, setRound] = useState(0);
  const searchArea = useRef<HTMLDivElement>(null);
  const fullNote = useRef<HTMLParagraphElement>(null);
  const wasFull = useRef(full);
  // The ticket the reader took out, until the list no longer holds it: the
  // detail writes through the server, and the row leaves when its answer does.
  const removing = useRef<string | null>(null);
  useEffect(() => {
    if (round > 0) searchArea.current?.querySelector('input')?.focus();
  }, [round]);
  useEffect(() => {
    // A list an add filled has no search left: the focus goes to the sentence
    // that says why. A list full at first sight takes none.
    if (full && !wasFull.current) fullNote.current?.focus();
    wasFull.current = full;
  }, [full]);
  useEffect(() => {
    const gone = removing.current;
    if (gone === null || chosen.some(ticket => ticket.id === gone)) return;
    removing.current = null;
    (searchArea.current?.querySelector('input') ?? fullNote.current)?.focus();
  }, [chosen]);
  return (
    <div className="space-y-3">
      {chosen.length > 0 && (
        <>
          <LinkedList
            label={t('workboard.order.after')}
            tickets={chosen}
            action={ticket => (
              <RowActions
                menuLabel={t('workboard.order.row_actions', { title: ticket.title })}
                actions={[
                  {
                    key: 'remove',
                    label: t('workboard.order.remove', { title: ticket.title }),
                    icon: X,
                    onSelect: () => {
                      removing.current = ticket.id;
                      onChange(chosen.filter(other => other.id !== ticket.id));
                    },
                  },
                ]}
              />
            )}
          />
          <p className="text-xs text-muted-foreground">{t('workboard.order.after_hint')}</p>
        </>
      )}
      {full ? (
        <p
          ref={fullNote}
          tabIndex={-1}
          className="rounded-lg text-xs text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          {t('workboard.order.full', { max: maxAfter })}
        </p>
      ) : (
        <div ref={searchArea}>
          <CandidateSearch
            key={round}
            ticketId={ticketId}
            meId={meId}
            taken={new Set(chosen.map(ticket => ticket.id))}
            onAdd={ticket => {
              onChange([...chosen, ticket]);
              setRound(done => done + 1);
            }}
          />
        </div>
      )}
    </div>
  );
}

export interface TicketOrderProps {
  ticketId: string;
  /** The order around the ticket; absent from an API that predates it. */
  links: TicketLinks | undefined;
  /** Whether the reader owns the ticket: the order is the owner's. */
  iAmOwner: boolean;
  meId: string | undefined;
  /** Replace the WHOLE list the ticket comes after. */
  onSetAfter: (id: string, after: readonly string[]) => Promise<{ ok: boolean }>;
}

export function TicketOrder({ ticketId, links, iAmOwner, meId, onSetAfter }: TicketOrderProps) {
  const { t } = useTranslation();
  // A guard, never `disabled`: a control that holds focus must keep it.
  const inFlight = useRef(false);
  if (!links) return null;

  const followsAny = links.after.length + links.after_hidden > 0;
  const followed = links.then.length + links.then_more + links.then_hidden > 0;
  if (!iAmOwner && !followsAny && !followed) return null;

  // The write replaces the list: only a list seen whole is rewritten.
  const canEdit = iAmOwner && links.after_hidden === 0;
  const write = async (next: readonly LinkedTicket[]) => {
    if (inFlight.current) return;
    inFlight.current = true;
    try {
      await onSetAfter(
        ticketId,
        next.map(ticket => ticket.id)
      );
    } finally {
      inFlight.current = false;
    }
  };

  return (
    <Panel icon={ListOrdered} title={t('workboard.order.title')}>
      <div className="mt-3 space-y-3">
        {!followsAny && (
          <p className="text-xs text-muted-foreground">{t('workboard.order.none')}</p>
        )}
        {canEdit ? (
          <OrderPicker
            ticketId={ticketId}
            meId={meId}
            chosen={links.after}
            maxAfter={links.max_after}
            onChange={next => void write(next)}
          />
        ) : (
          followsAny && (
            <>
              <LinkedList
                label={t('workboard.order.after')}
                tickets={links.after}
                hidden={links.after_hidden}
              />
              <p className="text-xs text-muted-foreground">{t('workboard.order.after_hint')}</p>
            </>
          )
        )}
        {followed && (
          <LinkedList
            label={t('workboard.order.then')}
            tickets={links.then}
            more={links.then_more}
            hidden={links.then_hidden}
          />
        )}
      </div>
    </Panel>
  );
}
