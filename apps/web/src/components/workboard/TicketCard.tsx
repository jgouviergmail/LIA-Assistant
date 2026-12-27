'use client';
/**
 * One ticket on the board (ADR-276).
 *
 * What it states, and what it deliberately does NOT:
 *
 * - **No status control.** The card sits IN its column, and below `lg` the
 *   column is named right above the list — repeating it on every card cost a
 *   whole row of vertical space for a fact already on screen. The column is
 *   changed by dragging the card, or in the panel that opens on a tap.
 * - **The WHOLE card is the handle.** A dedicated grip is a 16 px target on a
 *   phone; the card is the thing a finger reaches for, and the title keeps
 *   being the door — a press that travels 8 px is a drag, a press that does
 *   not is a tap. A draggable card is therefore named for what picking it up
 *   does, never for its title: the title button inside it already carries that
 *   name, and two controls answering to one name is a screen reader's dead end.
 * - **Who holds it, first.** The holder sits at the TOP of the card, above the
 *   title, with the actions menu at the right (owner arbitration, 2026-09-09):
 *   a board is scanned for « whose is this » before it is read. The bell sits
 *   UNDER the title, before the due date (owner, 2026-09-10): whether the
 *   chat will speak and by when are read as one line.
 * - **A late ticket keeps its date, and its outline breathes.** « En retard »
 *   is a second line under the date, never a replacement: the date says by
 *   when, the line says that it passed — its icon boxed like the bell above
 *   it, so the word starts exactly under the date. And the card wears an
 *   INNER frame, drawn inside its borders so the priority edge stays outside
 *   it, that breathes from the normal border colour to red where motion is
 *   welcome, and stands still, red, where it is not (owner, 2026-09-10).
 * - **Where nothing drags, the whole card is the door — and the column and
 *   the holder are LISTS on it.** Below `lg` the title button stretches over
 *   the card through a pseudo-element, the menu and the two lists raised above
 *   it: a finger landing on the date or the bell opens the ticket, and the
 *   lists — the column, then the holder UNDER it, every item wearing its
 *   glyph before its name — sit between the title and the date and are how a
 *   ticket moves when it cannot be dragged (owner, 2026-09-10). Where it
 *   can, the column is the drag and the card carries no list repeating the
 *   header it sits under. On a board with lanes the CATEGORY is a third list
 *   there, for the same reason and for the owner alone: a lane is one more
 *   place a drag would have changed.
 * - **Its ground is its container's opposite, whole.** A card sits on the
 *   background inside a card-ground panel and on the card ground inside a
 *   background one — never a half tint, which makes a card the colour of what
 *   it sits on (owner directive, 2026-11-08). On the board itself the card
 *   carries NO category badge: it sits in its lane.
 * - **The priority is the edge, never a badge.** The leading edge ranks it
 *   and `urgent` sits on its own ground; a badge saying « Élevée » repeated
 *   what the edge already showed (owner, 2026-09-09). The name stays for a
 *   reader who cannot see the colour, visually hidden.
 * - **A step counter only when the page holds the whole board.** A count shown
 *   to somebody is exact or it does not exist (ADR-185).
 * - **A skipped run says nothing.** Quota refused it or the conversation was
 *   busy: reporting « échoué » would accuse LIA of something it never tried.
 * - **A ticket held back says by how many.** LIA takes a ticket only once the
 *   tickets it comes after are closed (lot 29a): a card in « À faire » nothing
 *   is moving would read as forgotten, so it states the page's exact figure.
 */
import { AlertTriangle, Bell, BellOff, Hourglass, Pencil, Trash2 } from '@/lib/icons';
import { useTranslation } from 'react-i18next';

import { Badge } from '@/components/ui/badge';
import { RowActions, type RowAction } from '@/components/ui/row-actions';
import { CategorySelect } from '@/components/workboard/CategorySelect';
import { HolderSelect } from '@/components/workboard/HolderSelect';
import { StatusSelect } from '@/components/workboard/StatusSelect';
import { focusKey, focusKeyProps } from '@/hooks/useFocusKeeper';
import type { Language } from '@/i18n/settings';
import { getIntlLocale } from '@/i18n/settings';
import { priorityAccent, priorityGround } from '@/lib/status-tone';
import { cn } from '@/lib/utils';
import { waitsOn } from '@/lib/workboard/contract';
import { runFailure } from '@/lib/workboard/errors';
import {
  assignPatch,
  assigneeParty,
  childProgress,
  heldBy,
  isOverdue,
  ownerParty,
  partyLabel,
  runState,
  type AccountNames,
  type PartyLabel,
  type PeerName,
  type RunState,
} from '@/lib/workboard/display';
import { partyIcon } from '@/lib/workboard/icons';
import { laneKey } from '@/lib/workboard/lanes';
import {
  FEEDBACK_LANES,
  type CategoryOption,
  type TicketRow,
  type TicketUpdateBody,
} from '@/types/workboard';

export interface TicketCardProps {
  ticket: TicketRow;
  /** Every row the board holds — the step counter needs the whole set. */
  loaded: readonly TicketRow[];
  /** The EXACT number of rows the filter matches. */
  total: number;
  /**
   * How many OPEN tickets each card of the page comes after, by ticket id —
   * the server's exact aggregate; absent on a surface that does not read it.
   */
  waitingOn?: Readonly<Record<string, number>>;
  meId: string | undefined;
  peers: readonly PeerName[];
  /**
   * Names the page carries for an ADMINISTRATOR: whose ticket each one the
   * administration holds is. Absent or empty for every other reader.
   */
  authors?: AccountNames;
  lng: Language;
  onOpen: (id: string) => void;
  onFollowChange: (id: string, follow: boolean) => void;
  onDelete: (ticket: TicketRow) => void;
  /**
   * Where nothing drags, the column and the holder are lists on the card;
   * a surface that cannot act (a read-only list) passes neither, and the
   * card draws none.
   */
  onStatusChange?: (id: string, status: string) => void;
  onAssigneeChange?: (id: string, patch: TicketUpdateBody) => void;
  /**
   * The reader's own categories and the write that files the ticket: the
   * third list of a card that cannot be dragged into another lane. Drawn for
   * the OWNER only — where a ticket is filed is theirs — and only once they
   * have a category: the list then offers the two built-in lanes as well.
   */
  categories?: readonly CategoryOption[];
  /** File the ticket in a lane, by the lane's key (`lib/workboard/lanes`). */
  onFile?: (ticket: TicketRow, lane: string) => void;
  /**
   * The ground the card is drawn on: the OPPOSITE of its container's, never a
   * half tint. A column and a lane on the card ground hold cards on the
   * background (the default); a lane on the background holds them on the
   * card ground.
   */
  ground?: 'card' | 'background';
  /**
   * Sortable attributes and listeners, when the board is draggable. Spread on
   * the whole card rather than on a grip: a 16 px target is not a touch
   * target, and the card is what a finger reaches for.
   */
  dragHandle?: React.HTMLAttributes<HTMLElement>;
  className?: string;
}

/** The party glyph at the badge's size — the registry's, so the holder list
    below wears the same mark (lot 20). */
const BADGE_GLYPH = 'h-3 w-3';

/** The late frame (see the card's class list): inside the borders, breathing. */
const OVERDUE_FRAME =
  "before:pointer-events-none before:absolute before:inset-0 before:rounded-md before:border-2 before:border-destructive before:content-[''] motion-safe:before:animate-overdue-pulse";

/** Run states the column header already states, so the card never repeats them. */
const COLUMN_SAYS_IT = new Set(['running', 'waiting']);

const RUN_TONE = {
  failed: 'destructive',
  waiting: 'warning',
  running: 'info',
  succeeded: 'success',
} as const;

/**
 * Whether THIS account hears about the ticket in the chat — each side reads
 * its own flag. A state, not the toggle: the toggle lives in the row menu, and
 * a glyph that acted on click would be a control with no name. It carries its
 * name for readers who cannot see the shape.
 */
function FollowMark({ following }: { following: boolean }) {
  const { t } = useTranslation();
  const label = t(following ? 'workboard.card.followed' : 'workboard.card.not_followed');
  return (
    <span
      role="img"
      aria-label={label}
      title={label}
      className={cn(
        'inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full border',
        following
          ? 'border-primary/30 bg-primary/10 text-primary'
          : 'border-border text-muted-foreground'
      )}
    >
      {following ? (
        <Bell className="h-3 w-3" aria-hidden="true" />
      ) : (
        <BellOff className="h-3 w-3" aria-hidden="true" />
      )}
    </span>
  );
}

/** The card's first line: the holder, the owner when it is not me, the menu. */
function CardHead({
  holder,
  owner,
  iAmOwner,
  actions,
  menuLabel,
}: {
  holder: PartyLabel;
  owner: PartyLabel;
  iAmOwner: boolean;
  actions: RowAction[];
  menuLabel: string;
}) {
  const { t } = useTranslation();
  return (
    <div className="flex items-center gap-2 text-px-11">
      {/* The holder, then whose ticket it is. A card is ~208 px wide: beside
          a long holder — « the administration » — the owner's name was
          squeezed to nothing. The two wrap instead: the name takes the next
          line, and a name longer than the card wraps in its turn — whose
          ticket it is is never cut. */}
      <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-2 gap-y-1">
        <Badge variant="outline" icon={partyIcon(holder.kind, BADGE_GLYPH)}>
          {partyLabel(holder, t)}
        </Badge>
        {!iAmOwner && (
          <span className="inline-flex min-w-0 max-w-full items-center gap-1 text-muted-foreground">
            {partyIcon(owner.kind, cn(BADGE_GLYPH, 'shrink-0'))}
            <span className="min-w-0 break-words">
              {t('workboard.party.owned_by', { name: partyLabel(owner, t) })}
            </span>
          </span>
        )}
      </div>
      {/* ONE « ⋮ » whatever the viewport: a column is ~208 px wide on every
          screen, and three inline icon buttons left the title 64 px. Raised
          above the stretched door a phone draws over the card (see the title
          button), so the menu stays the menu. */}
      <RowActions
        compact
        className="relative z-10 ms-auto shrink-0"
        actions={actions}
        menuLabel={menuLabel}
      />
    </div>
  );
}

/**
 * Everything the card states under its title: whether the chat will speak,
 * the deadline, what a run did, the steps — and, on its own line, that the
 * deadline has passed.
 */
function CardMeta({
  ticket,
  following,
  steps,
  waits,
  run,
  late,
  locale,
}: {
  ticket: TicketRow;
  following: boolean;
  steps: { done: number; total: number } | null;
  /** Open tickets it comes after; 0 when it waits on nothing. */
  waits: number;
  run: ReturnType<typeof runState>;
  late: boolean;
  locale: string;
}) {
  const { t } = useTranslation();
  const dated = ticket.due_at;
  return (
    <div className="mt-2 space-y-1 text-px-11">
      <div className="flex min-w-0 flex-wrap items-center gap-1.5">
        {/* The bell leads the line and the date follows it (owner, 2026-09-10):
            « will the chat tell me, and by when » is one question. */}
        <FollowMark following={following} />
        {dated && (
          <span className="text-muted-foreground">
            {t('workboard.card.due', {
              date: new Intl.DateTimeFormat(locale, { dateStyle: 'short' }).format(new Date(dated)),
            })}
          </span>
        )}
        {/* Only what the COLUMN cannot say. `running` and `waiting` are read
            straight off the status, so their badge repeated the header the card
            sits under. A failure and a delivered result are not columns. */}
        {run && !COLUMN_SAYS_IT.has(run) && (
          <Badge variant={RUN_TONE[run]}>{t(`workboard.card.run_${run}`)}</Badge>
        )}
        {steps && <span className="text-muted-foreground">{t('workboard.card.steps', steps)}</span>}
        {waits > 0 && (
          <span className="inline-flex items-center gap-1 text-muted-foreground">
            <Hourglass className="h-3 w-3 shrink-0" aria-hidden="true" />
            {t('workboard.card.waits_on', { count: waits })}
          </span>
        )}
      </div>
      {late && (
        // The date stays where it is; lateness is a SECOND line under it, never
        // a replacement — the date says by when, this says that it passed.
        <p className="flex items-center gap-1.5 font-medium text-destructive">
          {/* Boxed like the bell above it — the same 20 px column, the same
              gap — so the word starts exactly under the date (owner,
              2026-09-10). The icon is decorative: the sentence beside it
              already says « en retard », so a reader who cannot see colour or
              shape loses nothing. */}
          <span className="inline-flex h-5 w-5 shrink-0 items-center justify-center">
            <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
          </span>
          <span>{t('workboard.card.overdue')}</span>
        </p>
      )}
    </div>
  );
}

/**
 * Why the last run failed — the SENTENCE, never the code.
 *
 * `last_run_error` stores `workboard_run_failed: TimeoutError…`; printing it
 * whole put a machine identifier in front of a person in six languages, while
 * the backend's own contract says the board resolves the code from the
 * locales. The technical half stays as the tooltip: evidence for whoever
 * wants it, never the heading.
 *
 * Its own block, like `CardHead` and `CardMeta`: the card composes, it does
 * not carry each block's conditions.
 */
function RunFailureLine({ ticket, run }: { ticket: TicketRow; run: RunState }) {
  const { t } = useTranslation();
  const failure = runFailure(t, ticket.last_run_error);
  if (!failure || run !== 'failed') return null;
  return (
    <p
      className="mt-2 truncate text-px-11 text-destructive"
      title={failure.detail ?? failure.label}
    >
      {failure.label}
    </p>
  );
}

/**
 * The lists a card carries where nothing drags: everything a drag does on a
 * wide screen — the column, the holder, the lane.
 *
 * Raised above the stretched door, so the lists stay lists — one UNDER the
 * other, never beside (owner, 2026-09-10): half-width lists on a phone
 * truncate their own options. Each is named with the ticket: a column of
 * cards each saying « Colonne » tells a screen reader nothing about which one.
 *
 * The holder and the lane are the OWNER's: a ticket held for somebody else is
 * handed back, never re-assigned, and where it is filed is its owner's word
 * about it. A ticket filed in a built-in lane offers no holder: the lane
 * decides it (the badge above says « the administration »).
 *
 * The lane list comes with the reader's first category, and then offers the
 * two built-in lanes too. With no category it is not drawn: a third list on
 * every card of a phone, for two lanes a ticket is rarely moved to, would
 * cost each card a row — the ticket's panel carries the lane for everybody.
 */
function CardLists({
  ticket,
  iAmOwner,
  peers,
  categories = [],
  onStatusChange,
  onAssigneeChange,
  onFile,
}: Pick<TicketCardProps, 'ticket' | 'peers' | 'categories' | 'onFile'> & {
  iAmOwner: boolean;
  onStatusChange: NonNullable<TicketCardProps['onStatusChange']>;
  onAssigneeChange: NonNullable<TicketCardProps['onAssigneeChange']>;
}) {
  const { t } = useTranslation();
  return (
    <div className="relative z-10 mt-2 space-y-2">
      <StatusSelect
        id={`wb-card-status-${ticket.id}`}
        // A change of column takes the card out of the column a phone shows:
        // the board's keeper hands the focus to the card now at its place.
        focusKey={focusKey('status', ticket.id)}
        label={t('workboard.card.column_of', { title: ticket.title })}
        value={ticket.status}
        onChange={status => onStatusChange(ticket.id, status)}
      />
      {iAmOwner && ticket.assignee_kind !== 'admin' && (
        <HolderSelect
          id={`wb-card-holder-${ticket.id}`}
          focusKey={focusKey('holder', ticket.id)}
          label={t('workboard.card.holder_of', { title: ticket.title })}
          value={heldBy(ticket)}
          peers={peers}
          onChange={choice => onAssigneeChange(ticket.id, assignPatch(choice))}
        />
      )}
      {iAmOwner && onFile && categories.length > 0 && (
        // The same write the drop makes on a wide screen.
        <CategorySelect
          id={`wb-card-category-${ticket.id}`}
          focusKey={focusKey('category', ticket.id)}
          label={t('workboard.card.lane_of', { title: ticket.title })}
          value={laneKey(ticket)}
          categories={categories}
          feedbackLanes={FEEDBACK_LANES}
          onChange={lane => onFile(ticket, lane)}
        />
      )}
    </div>
  );
}

export function TicketCard({
  ticket,
  loaded,
  total,
  meId,
  peers,
  authors,
  lng,
  onOpen,
  onFollowChange,
  onDelete,
  onStatusChange,
  onAssigneeChange,
  categories,
  onFile,
  waitingOn,
  ground = 'background',
  dragHandle,
  className,
}: TicketCardProps) {
  const { t } = useTranslation();
  const locale = getIntlLocale(lng);

  const holder = assigneeParty(ticket, meId, peers);
  // An administrator reads tickets of accounts they are not connected to:
  // the page names their authors.
  const owner = ownerParty(ticket, meId, peers, authors);
  const iAmOwner = owner.kind === 'me';
  const late = isOverdue(ticket);
  const steps = childProgress(ticket, loaded, total);
  const run = runState(ticket);
  // Each side follows its OWN flag: the owner's bell is not the holder's.
  const following = iAmOwner ? ticket.follow_owner : ticket.follow_assignee;

  const actions: RowAction[] = [
    {
      key: 'open',
      label: t('workboard.card.open'),
      icon: Pencil,
      onSelect: () => onOpen(ticket.id),
    },
    {
      key: 'follow',
      label: following ? t('workboard.card.follow_off') : t('workboard.card.follow_on'),
      icon: following ? Bell : BellOff,
      onSelect: () => onFollowChange(ticket.id, !following),
    },
  ];
  // Only the owner may delete: offering the action to a holder would be a
  // question with one answer (`workboard_peer_cannot_delete`).
  if (iAmOwner) {
    actions.push({
      key: 'delete',
      label: t('workboard.card.delete'),
      icon: Trash2,
      tone: 'destructive',
      onSelect: () => onDelete(ticket),
    });
  }

  return (
    <article
      data-testid="ticket-card"
      data-ticket-id={ticket.id}
      // The keyboard's mark on the card: a re-read that moves it into another
      // column or lane remounts it, and the board's keeper follows it there.
      {...focusKeyProps('card', ticket.id)}
      className={cn(
        'relative rounded-lg border border-l-4 border-border p-3 shadow-sm',
        // One of the two grounds, whole — never `bg-card/80`, the half tint
        // that left a card the colour of the column it sat on.
        ground === 'card' ? 'bg-card' : 'bg-background',
        'focus-within:ring-2 focus-within:ring-ring',
        // The edge RANKS the priority — the only place it is said in colour.
        priorityAccent(ticket.priority),
        // `urgent` and `high` share an edge tone family; the ground is what
        // separates them across a whole board without shouting on one card.
        priorityGround(ticket.priority),
        // Late is stated three ways: the edge stays the priority's, so lateness
        // gets its own frame, its own icon and its own sentence. The frame is a
        // pseudo-element on the PADDING box — `inset-0` is measured from the
        // inner edge of the borders, by definition — so on the left it starts
        // AFTER the priority edge, which stays outside it in its own tone, and
        // elsewhere it sits just inside the 1 px border. It breathes from the
        // card's normal border colour to red only where motion is welcome:
        // under `prefers-reduced-motion` it stands still, red — the animation's
        // end state rather than its absence (owner, 2026-09-10). Under the
        // content and the stretched door, and no target for a finger.
        late && OVERDUE_FRAME,
        dragHandle && 'cursor-grab touch-none active:cursor-grabbing',
        className
      )}
      // Two controls must never share one name. Once the listeners are on
      // the card, the card IS a drag control (a focusable group dnd-kit
      // describes as `aria-roledescription="sortable"` — a group, never a
      // button, which would hide the controls it holds), and the title
      // button inside it is the door — so the card is named for what
      // PICKING IT UP does, and the title keeps naming what OPENING it does.
      aria-label={
        dragHandle ? t('workboard.card.drag_card', { title: ticket.title }) : ticket.title
      }
      {...dragHandle}
    >
      <CardHead
        holder={holder}
        owner={owner}
        iAmOwner={iAmOwner}
        actions={actions}
        menuLabel={t('workboard.card.actions')}
      />

      <button
        type="button"
        {...focusKeyProps('door', ticket.id)}
        // The title stays the door. It stops the pointer and the keys from
        // reaching the card's drag listeners, so opening a ticket can never
        // be read as the start of a drag. Where nothing drags (below `lg`)
        // the door STRETCHES over the whole card through a pseudo-element,
        // so a finger landing on the date or the bell opens the ticket too —
        // the menu sits above it (owner, 2026-09-10).
        className={cn(
          'mt-2 block w-full min-w-0 text-left text-sm font-medium hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
          !dragHandle && "after:absolute after:inset-0 after:content-['']"
        )}
        onPointerDown={event => event.stopPropagation()}
        onKeyDown={event => event.stopPropagation()}
        onClick={() => onOpen(ticket.id)}
      >
        {ticket.title}
      </button>
      {/* The edge ranks the priority for a reader who sees colour; the word
          is here for one who does not — visually hidden, never a badge, and
          outside the meta row so a card with nothing else to say keeps no
          empty row under its title. */}
      <span className="sr-only">{t(`workboard.priority.${ticket.priority}`)}</span>

      {!dragHandle && onStatusChange && onAssigneeChange && (
        <CardLists
          ticket={ticket}
          iAmOwner={iAmOwner}
          peers={peers}
          categories={categories}
          onStatusChange={onStatusChange}
          onAssigneeChange={onAssigneeChange}
          onFile={onFile}
        />
      )}

      <CardMeta
        ticket={ticket}
        following={following}
        steps={steps}
        waits={waitsOn(ticket, waitingOn)}
        run={run}
        late={late}
        locale={locale}
      />

      <RunFailureLine ticket={ticket} run={run} />
    </article>
  );
}
