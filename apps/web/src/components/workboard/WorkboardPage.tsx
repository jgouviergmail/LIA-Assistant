'use client';
/**
 * The workboard screen (ADR-276).
 *
 * The board is a destination of the header, right after the meetings (owner,
 * 2026-11-11 — D16 had refused it one and reached it from a settings section,
 * now gone), and every ticket notification leads to it. Two routes land here:
 * `/dashboard/workboard`, which reads `?ticket=`, and
 * `/dashboard/workboard/<id>`, which the backend builds in every notification.
 * Both mount THIS component, so a ticket link and a board link cannot drift
 * apart.
 *
 * The URL carries the open ticket, so a panel is a link somebody can send.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import { Plus, SquareKanban, Tags } from '@/lib/icons';
import { toast } from 'sonner';
import { useFeedArrivalReturn } from '@/components/feed/FeedVisit';

import { Button } from '@/components/ui/button';
import { SectionHeader } from '@/components/ui/section-header';
import { EmptyState } from '@/components/ui/empty-state';
import { LoadingAnnouncement } from '@/components/ui/loading-announcement';
import { Skeleton } from '@/components/ui/skeleton';
import { useConfirm } from '@/components/ui/use-confirm';
import { Board } from '@/components/workboard/Board';
import { BoardFilters } from '@/components/workboard/BoardFilters';
import { COLUMN_PICKER_FOCUS_KEY } from '@/components/workboard/board-gestures';
import { TicketDetailPanel } from '@/components/workboard/TicketDetailPanel';
import { useBoardCategories } from '@/components/workboard/useBoardCategories';
import { useBoardGlance } from '@/components/workboard/useBoardGlance';
import { useTicketCreation } from '@/components/workboard/useTicketCreation';
import { useAuth } from '@/hooks/useAuth';
import { FOCUS_KEY_ATTRIBUTE, useFocusKeeper } from '@/hooks/useFocusKeeper';
import { useMediaQuery } from '@/hooks/useMediaQuery';
import { usePeerRecipients } from '@/hooks/usePeerRecipients';
import { useWorkboard } from '@/hooks/useWorkboard';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { hasFilters } from '@/lib/workboard/active-filters';
import { toastWorkboardError } from '@/lib/workboard/errors';
import { DEFAULT_FILTERS, filtersFromParams, writeFilters } from '@/lib/workboard/filters-url';
import { handsToAdministration, lanePatch } from '@/lib/workboard/lanes';
import type { BoardFilters as Filters, TicketRow } from '@/types/workboard';

export interface WorkboardPageProps {
  lng: Language;
  /** The ticket the route named, when the URL carried one in its path. */
  initialTicketId?: string;
  /** Keep filters and ticket selection local when hosted inside another interface. */
  embedded?: boolean;
  initialFilters?: Filters;
}

export function WorkboardPage(props: WorkboardPageProps) {
  const { user } = useAuth();
  return <AccountWorkboardPage key={user?.id ?? 'signed-out'} {...props} />;
}

function AccountWorkboardPage({
  lng,
  initialTicketId,
  embedded = false,
  initialFilters,
}: WorkboardPageProps) {
  const { t } = useTranslation(lng);
  const router = useRouter();
  const params = useSearchParams();
  const { user } = useAuth();
  const peers = usePeerRecipients(true);
  const { confirm, confirmDialog } = useConfirm();
  // Below `lg` the board shows ONE column at a time and the controls would
  // otherwise take the whole first screen: the filter block folds there.
  const wide = useMediaQuery('(min-width: 1024px)');

  // The filters START from the URL — a link may open a narrowed board — and
  // the URL then FOLLOWS them (below), never the reverse while a
  // person types: a search box whose value came back through the router
  // dropped every second keystroke.
  const [filters, setFilters] = useState<Filters>(() =>
    filtersFromParams(
      embedded
        ? writeFilters(new URLSearchParams(), initialFilters ?? DEFAULT_FILTERS)
        : new URLSearchParams(Array.from(params.entries()))
    )
  );
  const [embeddedTicket, setEmbeddedTicket] = useState<string | null>(initialTicketId ?? null);
  // Bumped after every write so the open panel re-reads the ticket it shows.
  const [revision, setRevision] = useState(0);
  // A drag is the one moment a refreshed payload would be felt, so the page
  // holds the poll for its duration rather than the hook guessing at it.
  const [dragging, setDragging] = useState(false);
  const board = useWorkboard(filters, { paused: dragging });
  // What the lanes say of the categories, and the dialog that administers them.
  const categories = useBoardCategories({ lng, board, peers });
  // The whole board's figures, above the filters they can set.
  const glance = useBoardGlance({ lng, board, revision, wide, embedded, onFilters: setFilters });

  // A card a write or a re-read moves — another column, another lane, out of
  // the column a phone shows, off the board — keeps the keyboard on it, or on
  // the card now at its place: never on the page (owner rule 2026-11-26).
  const pageRef = useRef<HTMLDivElement>(null);
  const createRef = useRef<HTMLButtonElement>(null);
  useFocusKeeper(pageRef, {
    fallbacks: () => [
      pageRef.current?.querySelector<HTMLElement>(
        `[${FOCUS_KEY_ATTRIBUTE}="${COLUMN_PICKER_FOCUS_KEY}"]`
      ),
      createRef.current,
    ],
  });

  useEffect(() => {
    if (embedded) return;
    const current = window.location.search.replace(/^\?/, '');
    const next = writeFilters(new URLSearchParams(current), filters).toString();
    if (next === current) return;
    router.replace(`/${lng}/dashboard/workboard${next ? `?${next}` : ''}`, { scroll: false });
  }, [filters, lng, router, embedded]);

  // The open ticket is DERIVED from the URL, never mirrored into state: a panel
  // is then a link somebody can send, the browser's back button closes it, and
  // there is no second authority to keep in step. `initialTicketId` is the path
  // form (`/dashboard/workboard/<id>`), which the backend puts in every ticket
  // notification; `?ticket=` is what the board itself writes.
  const open = embedded ? embeddedTicket : (initialTicketId ?? params.get('ticket'));
  const feedReturn = useFeedArrivalReturn();
  const creation = useTicketCreation({
    lng,
    peers,
    board,
    embedded,
    blocked: !!open,
    categories: categories.own,
    contractLimits: board.contractLimits,
    maxAfter: board.maxAfter,
  });

  const openTicket = useCallback(
    (id: string | null) => {
      if (embedded) {
        setEmbeddedTicket(id);
        return;
      }
      const next = new URLSearchParams(Array.from(params.entries()));
      if (id) next.set('ticket', id);
      else next.delete('ticket');
      const query = next.toString();
      const href = `/${lng}/dashboard/workboard${query ? `?${query}` : ''}`;
      // OPENING pushes and CLOSING replaces, and the asymmetry is the whole
      // point: without a history entry the back button does not close the
      // panel, it leaves the board — and back IS the dismiss gesture on
      // Android. Closing must not stack a second entry for the same place.
      if (id) router.push(href, { scroll: false });
      else router.replace(href, { scroll: false });
    },
    [lng, params, router, embedded]
  );

  /** Run one write, say what was refused, and let the panel re-read. */
  const settle = useCallback(
    async (call: Promise<{ ok: boolean; errorCode: string | null }>) => {
      const result = await call;
      if (!result.ok) toastWorkboardError(t, result.errorCode);
      else setRevision(value => value + 1);
      return result;
    },
    [t]
  );

  /**
   * File a ticket in a lane — the ONE door of a drop, of the list on a card and
   * of the panel's. A built-in lane hands the ticket to other people: every
   * administrator of the instance reads it from then on, and is told. So the
   * gesture asks first, as the creation form and the chat's card say it before
   * THEY write; a refusal writes nothing.
   */
  const fileIn = useCallback(
    async (
      ticket: TicketRow,
      lane: string | undefined,
      write: () => Parameters<typeof settle>[0]
    ) => {
      if (lane !== undefined && handsToAdministration(ticket, lane)) {
        const accepted = await confirm({
          title: t('workboard.hand_to_admins.title'),
          description: t('workboard.hand_to_admins.body', {
            title: ticket.title,
            lane: t(`workboard.lanes.${lane}`),
          }),
          confirmLabel: t('workboard.hand_to_admins.action'),
          // Filing it elsewhere takes the ticket back: a question, not a deletion.
          destructive: false,
        });
        if (!accepted) return;
      }
      await settle(write());
    },
    [confirm, settle, t]
  );

  const onFile = useCallback(
    (ticket: TicketRow, lane: string) =>
      void fileIn(ticket, lane, () => board.patch(ticket.id, lanePatch(lane))),
    [board, fileIn]
  );

  const onDelete = useCallback(
    async (id: string, title: string) => {
      const accepted = await confirm({
        title: t('workboard.delete_confirm.title'),
        description: t('workboard.delete_confirm.body', { title }),
        confirmLabel: t('workboard.card.delete'),
      });
      if (!accepted) return;
      const result = await board.remove(id);
      if (result.ok) {
        toast.success(t('workboard.deleted'));
        // Only when the panel showing it is open: deleting from a CARD must not
        // push a URL for a panel nobody opened.
        if (open === id) openTicket(null);
      } else {
        toastWorkboardError(t, result.errorCode);
      }
    },
    [board, confirm, open, openTicket, t]
  );

  if (board.isUnavailable) {
    return (
      <EmptyState
        icon={SquareKanban}
        title={t('workboard.title')}
        description={t('workboard.unavailable')}
      />
    );
  }

  return (
    <div ref={pageRef} className="space-y-6">
      <SectionHeader
        level={1}
        icon={SquareKanban}
        title={t('workboard.title')}
        description={t('workboard.subtitle')}
        actions={
          <>
            <Button ref={createRef} onClick={creation.start}>
              <Plus className="size-4" aria-hidden="true" />
              {t('workboard.actions.create')}
            </Button>
            <Button variant="outline" className="bg-card" onClick={categories.manage}>
              <Tags className="size-4" aria-hidden="true" />
              {t('workboard.categories.manage')}
            </Button>
          </>
        }
      />

      {glance}

      <BoardFilters
        lng={lng}
        filters={filters}
        onChange={setFilters}
        lanes={categories.lanes}
        feedbackLanes={categories.feedbackLanes}
        categorized={categories.own.length > 0}
        collapsible={!wide}
      />

      {board.firstLoad ? (
        <>
          <LoadingAnnouncement />
          <div className="flex gap-3 overflow-hidden">
            {[0, 1, 2, 3].map(index => (
              <Skeleton key={index} className="h-64 w-72 shrink-0" />
            ))}
          </div>
        </>
      ) : board.error ? (
        <EmptyState icon={SquareKanban} description={t('workboard.load_error')} />
      ) : board.total === 0 ? (
        <EmptyState
          icon={SquareKanban}
          variant="page"
          reason={hasFilters(filters) ? 'no-match' : 'no-data'}
          title={
            hasFilters(filters) ? t('workboard.empty.filtered_title') : t('workboard.empty.title')
          }
          description={
            hasFilters(filters)
              ? t('workboard.empty.filtered_description')
              : t('workboard.empty.description')
          }
          action={{ label: t('workboard.actions.create'), onClick: creation.start }}
        />
      ) : (
        <div aria-busy={board.loading}>
          {board.tickets.length < board.total && (
            <p className="mb-2 text-xs text-muted-foreground">
              {t('workboard.board.partial', {
                shown: board.tickets.length,
                total: board.total,
              })}
            </p>
          )}
          <Board
            onDragActive={setDragging}
            column={board.column}
            countsByStatus={board.countsByStatus}
            loaded={board.tickets}
            total={board.total}
            // What each card waits on is the board's own exact aggregate.
            waitingOn={board.waitingOn}
            meId={user?.id}
            peers={peers}
            // Whose ticket each one the administration holds is — an
            // administrator's page alone carries any.
            authors={board.authors}
            lng={lng}
            lanes={board.lanes}
            // A lane a filter emptied is not drawn: under a narrowing it
            // would be a row saying « no match » once per column.
            narrowed={hasFilters(filters)}
            onAdd={creation.startIn}
            categories={categories.own}
            onFile={onFile}
            onOpen={openTicket}
            onMove={(id, status, position, lane) => {
              // A card that left the page since it was picked up moves nowhere.
              const moved = board.tickets.find(row => row.id === id);
              if (moved) void fileIn(moved, lane, () => board.move(id, status, position, lane));
            }}
            onFollowChange={(id, follow) => void settle(board.patch(id, { follow }))}
            // The card's own lists where nothing drags (a phone): the same
            // writes the panel makes, so the two cannot disagree.
            onStatusChange={(id, status) => void settle(board.patch(id, { status }))}
            onAssigneeChange={(id, patch) => void settle(board.patch(id, patch))}
            onDelete={(ticket: TicketRow) => void onDelete(ticket.id, ticket.title)}
          />
        </div>
      )}

      {creation.form}

      <TicketDetailPanel
        ticketId={open}
        meId={user?.id}
        peers={peers}
        lng={lng}
        revision={revision}
        categories={categories.own}
        categoryName={categories.nameOf}
        contractLimits={board.contractLimits}
        // Closing the panel re-reads the board: whatever the person did in it
        // — answered a confirmation, changed a column — the board behind must
        // already show it when the dialog goes (owner feedback, 2026-09-09).
        // A ticket a card of the feed opened goes back to the feed, at the card
        // (ADR-422 amendment 2026-12-17).
        onClose={() => {
          if (feedReturn) router.push(feedReturn.href, { scroll: false });
          else openTicket(null);
          void board.refetch();
        }}
        onPatch={(id, body) => settle(board.patch(id, body))}
        onFile={onFile}
        onComment={(id, body) => settle(board.comment(id, body))}
        // The order is the ticket's own write: the same door as its words.
        onSetAfter={(id, after) => settle(board.patch(id, { after: [...after] }))}
        onRunNow={async id => {
          const result = await settle(board.runNow(id));
          if (result.ok) toast.success(t('workboard.run_requested'));
          return result;
        }}
        onDelete={onDelete}
      />

      {categories.dialog}

      {confirmDialog}
    </div>
  );
}
