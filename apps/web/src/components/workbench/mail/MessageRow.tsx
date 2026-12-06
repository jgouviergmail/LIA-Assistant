'use client';

/**
 * MessageRow — one message of a listing (ADR-369, mock-ups « Main » and
 * « Mobile — mail »).
 *
 * Who, when, what and a line of it; unread in bold with a dot before the sender
 * (the dot is never the only carrier: the link names the state); the person's own
 * Gmail labels as chips; where it stands in its conversation when something happened —
 * answered, an answer drafted, a reply received (ADR-379); a paperclip when it carries
 * files, a star when starred and its acts folded: laid out, the act's own star says it.
 * What the row says of itself stands before the sender, and when it arrived is its time,
 * then its day unless today (owner adjustments 2026-11-27). The row's link opens the
 * message on the address (`?id=`) — a plain click is taken by the screen so the reader
 * opens without a scroll, a click with a modifier opens a tab as any link. The
 * checkbox selects it for an act on several, with Shift every message since the
 * last one ticked; below `lg` it is shown only once the person asked to select.
 * Its own acts never need a pointer to reveal them (`RowActions`). Laid out in full,
 * they start at the left of the line of the checkbox, above the sender, and leave the
 * lines of the message the whole width; a row narrowed by the open reader folds them in a
 * menu at the end of the first line, centred on its time, the delete kept beside it; one
 * line keeps them at its end too. A phone draws a row of its own (`MessagePhoneRow`, owner
 * request 2026-12-05), chosen by the list. From `lg`, with a mouse, the row itself can be
 * dragged to a folder of the pane: only its pointer listeners, never dnd-kit's button role,
 * which would nest the link; the keyboard and the phone have « Move to ».
 */
import { useDraggable } from '@dnd-kit/core';
import Link from 'next/link';
import {
  Archive,
  ArchiveRestore,
  FolderInput,
  Inbox,
  Mail,
  MailOpen,
  MessagesSquare,
  OctagonAlert,
  Paperclip,
  Star,
  Trash2,
} from '@/lib/icons';
import type { CSSProperties, MouseEvent as ReactMouseEvent, ReactNode } from 'react';

import { Checkbox } from '@/components/ui/checkbox';
import { RowActions, type RowAction } from '@/components/ui/row-actions';
import { SwipeRow } from '@/components/ui/swipe-row';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { cn } from '@/lib/utils';
import {
  addressLabel,
  type MailDensity,
  type MailMoves,
  type MailSendAct,
  type MailWhen,
} from '@/lib/workbench/mail';
import type { RecordSourceKind } from '@/lib/workbench/record-sources';
import type { MailReplyMark, MailSummary } from '@/lib/workbench/types';

import { MadeMarkIcon } from './MadeMarkIcon';
import { ReplyMarkIcon } from './ReplyMarkIcon';
import type { TextTranslator } from '@/i18n/types';

export interface MessageRowProps {
  lng: Language;
  message: MailSummary;
  /** How the list tells when it arrived (`receivedWhen`), or null. */
  when: MailWhen | null;
  open: boolean;
  selected: boolean;
  /** The checkbox is drawn (from `lg` always, below once selection is asked). */
  selectable: boolean;
  density: MailDensity;
  /** The row is narrowed by the reader beside it: its acts fold in a menu. */
  narrow: boolean;
  /** A word on the row's kind, beside its labels. */
  note?: string;
  /** A label's name, for the chips; undefined for one the pane does not list. */
  labelName: (labelId: string) => string | undefined;
  href: string;
  onOpen: (message: MailSummary) => void;
  /** @param range - Shift was held: a range, not one message. */
  onToggle: (message: MailSummary, range: boolean) => void;
  onRead: (message: MailSummary, read: boolean) => void;
  /** What the folder offers (`movesFrom`). */
  moves: MailMoves;
  onStar: (message: MailSummary, starred: boolean) => void;
  /** Its promise, when it has one, settles once the act did (a slide waits for it). */
  onSend: (message: MailSummary, act: MailSendAct) => void | Promise<unknown>;
  /** Opens the folder picker. */
  onMove: (message: MailSummary) => void;
  onForever: (message: MailSummary) => void | Promise<unknown>;
  /** From `lg`, with a mouse, the row can be dragged to a folder. */
  draggable?: boolean;
  /** The row stands for several messages of a conversation. */
  conversation?: boolean;
  /** Where it stands in its conversation, when something happened (ADR-379). */
  replyMark?: MailReplyMark;
  /** What was created from it — an event, a task, a reminder — each kind once (2026-12-02). */
  made?: readonly RecordSourceKind[];
  linkRef: (messageId: string, link: HTMLAnchorElement | null) => void;
}

/**
 * Folded in a menu, the row's acts sit at the end of its first line, centred on it (the row's
 * `py-3` and half the sender's 24 px line): the other lines run on under.
 */
const OVER_THE_FIRST_LINE = 'absolute right-4 top-6 -translate-y-1/2';
/** The room that line leaves them: a compact square (28 px) each, and a gap. */
const CLEAR_OF_THE_ACTS = 'pr-[calc(var(--row-acts)*2rem)]';
/**
 * The sender and the time, together. Marks that leave them less than their width stand on a line
 * of their own, before them, never squeeze the name out (`marksBefore`, 2026-12-03).
 */
const SENDER_AND_WHEN = 'flex flex-1 items-baseline gap-2';
/**
 * The width they keep, or the line's whole width when narrower. Beside two marks at most: the
 * 40 px of a name a phone's row was measured to keep (2026-11-27), the gap and a time with its day
 * stacked under it. Beside more: eight characters of a name, as a row holding what was made from
 * its mail, its files and its star left « Ca… » at 390 px.
 */
const KEPT_BESIDE_FEW_MARKS = 'min-w-[min(100%,6.25rem)]';
const KEPT_BESIDE_MANY_MARKS = 'min-w-[min(100%,8rem)]';
/**
 * Beside the open message an earlier day's label stands in two lines of 12 px: together exactly
 * the sender's 24-px line, so the row keeps its height and its acts stay centred on it.
 */
const WHEN_STACKED = 'flex flex-col items-end self-center leading-3';

/** Whether Shift was held: a checkbox's change comes from its click. */
function shifted(event: Event): boolean {
  return event instanceof MouseEvent && event.shiftKey;
}

/** A plain primary click — the one the screen takes; any modifier is the browser's. */
export function isPlainClick(event: ReactMouseEvent): boolean {
  return event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey;
}

export function MessageRow({
  lng,
  message,
  note,
  when,
  open,
  selected,
  selectable,
  density,
  narrow,
  labelName,
  href,
  onOpen,
  onToggle,
  onRead,
  moves,
  onStar,
  onSend,
  onMove,
  onForever,
  draggable = false,
  conversation = false,
  replyMark,
  made,
  linkRef,
}: MessageRowProps) {
  const { t } = useTranslation(lng);
  const sender = message.sender ? addressLabel(message.sender) : t('workbench.mail.unknown_sender');
  const subject = message.subject || t('workbench.mail.no_subject');
  // Beside the open message the list is a column (about 320 px at `xl`): one line cannot hold a
  // 160-px sender column, a subject, a time and the acts (measured 2026-11-29), so every row is
  // drawn in full there; the density is the list's when it stands alone.
  const compact = density === 'compact' && !narrow;
  const roomy = !narrow;
  const stacked = roomy && !compact;
  const {
    setNodeRef: setRow,
    listeners: carry,
    isDragging: carried,
  } = useDraggable({ id: message.id, disabled: !draggable });
  const shown: RowShown = { message, sender, subject, when, unread: !message.is_read };
  const actions = rowActions(message, subject, moves, t, {
    onRead,
    onStar,
    onSend,
    onMove,
    onForever,
  });
  const marks = (
    <RowMarks
      lng={lng}
      message={message}
      compact={compact}
      roomy={roomy}
      conversation={conversation}
      replyMark={replyMark}
      made={made}
    />
  );
  return (
    <li
      ref={setRow}
      {...carry}
      className={cn(rowClass(open, selected, compact, roomy, stacked), carried && 'opacity-50')}
    >
      {selectable && (
        <Checkbox
          checked={selected}
          onChange={event => onToggle(message, shifted(event.nativeEvent))}
          aria-label={t('workbench.mail.select_message', { sender, subject })}
          className={tickPlace(compact, roomy)}
        />
      )}
      <Link
        ref={link => linkRef(message.id, link)}
        href={href}
        scroll={false}
        data-mail-row=""
        draggable={draggable ? false : undefined}
        aria-current={open ? 'true' : undefined}
        onClick={event => {
          if (!isPlainClick(event)) return;
          event.preventDefault();
          onOpen(message);
        }}
        className={linkPlace(compact, stacked)}
      >
        {shown.unread && <span className="sr-only">{t('workbench.mail.unread')}</span>}
        {compact ? (
          <CompactLine shown={shown} />
        ) : (
          <ComfortableLines
            shown={shown}
            chips={chipsOf(message, labelName, note)}
            narrow={narrow}
            marks={marks}
            crowded={marksBefore(message, replyMark, conversation, made) > 2}
            acts={foldedSquares(actions)}
          />
        )}
      </Link>
      <div className={actsPlace(compact, narrow, roomy, stacked)}>
        {/* One line keeps what it says of itself at its end; more lines put it before the sender. */}
        {compact && marks}
        <RowActions
          actions={actions}
          menuLabel={t('workbench.mail.row_actions', { subject })}
          compact={narrow}
        />
      </div>
    </li>
  );
}

/**
 * A message on a phone (owner request 2026-12-05), drawn as the inbox analysis draws a mail
 * (`AnalysisCards`) without the category's picture before it: who wrote over their address, when
 * beside them — its time over its day — then the « ⋮ » at the head's end, centred on it, holding
 * every act, the delete included (owner, 2026-12-05 evening): the quick cleanup is a slide of the
 * row, either way (`ui/swipe-row`), which runs the delete its « ⋮ » holds. Only the head shares its
 * width with the « ⋮ »: what the row says of itself opens the subject's line, and the subject and
 * two lines of the mail read to the row's edge, under it (audit 2026-11-06). Unread, a dot stands
 * in the row's margin so the name keeps its address's edge. The selection's checkbox opens the
 * row, as everywhere.
 */
export function MessagePhoneRow({
  lng,
  message,
  note,
  when,
  open,
  selected,
  selectable,
  labelName,
  href,
  onOpen,
  onToggle,
  onRead,
  moves,
  onStar,
  onSend,
  onMove,
  onForever,
  conversation = false,
  replyMark,
  made,
  linkRef,
}: MessageRowProps) {
  const { t } = useTranslation(lng);
  const name = message.sender ? addressLabel(message.sender) : t('workbench.mail.unknown_sender');
  // The address under the name, as the analysis shows it; a sender with no name is its address.
  const address = message.sender?.name ? message.sender.address : null;
  const subject = message.subject || t('workbench.mail.no_subject');
  const unread = !message.is_read;
  const actions = rowActions(message, subject, moves, t, {
    onRead,
    onStar,
    onSend,
    onMove,
    onForever,
  });
  const chips = chipsOf(message, labelName, note);
  return (
    <SwipeRow onSwipe={swipeDeletion(message, moves, onSend, onForever)} surfaceClassName="bg-card">
      {/* A margin of its own for the unread dot, 10 px clear of the name (owner, 2026-12-05: the
          dot stood too close to the sender), so every row's name keeps its address's edge. */}
      <div className={cn(rowClass(open, selected, false, false, false), 'gap-2.5 pl-7')}>
        {selectable && (
          <Checkbox
            checked={selected}
            onChange={event => onToggle(message, shifted(event.nativeEvent))}
            aria-label={t('workbench.mail.select_message', { sender: name, subject })}
            className="mt-2.5"
          />
        )}
        <Link
          ref={link => linkRef(message.id, link)}
          href={href}
          scroll={false}
          data-mail-row=""
          aria-current={open ? 'true' : undefined}
          onClick={event => {
            if (!isPlainClick(event)) return;
            event.preventDefault();
            onOpen(message);
          }}
          className="flex min-w-0 flex-1 flex-col gap-1 rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <PhoneHead lng={lng} message={message} when={when} name={name} address={address} />
          <span className="flex min-w-0 flex-col gap-0.5">
            <span className="flex min-w-0 items-center gap-1.5">
              <RowMarks
                lng={lng}
                message={message}
                compact={false}
                roomy={false}
                conversation={conversation}
                replyMark={replyMark}
                made={made}
              />
              <span className={cn('min-w-0 flex-1 truncate text-sm', unread && 'font-semibold')}>
                {subject}
              </span>
            </span>
            {message.snippet && (
              <span className="line-clamp-2 text-sm text-muted-foreground">{message.snippet}</span>
            )}
            <RowChips chips={chips} />
          </span>
        </Link>
        {/* Centred on the head (its 36 px from the row's 12 px top, under a 40 px square), at the
          row's edge: the « ⋮ », every act folded in it. */}
        <div className="absolute right-2 top-2.5 flex items-center">
          <RowActions
            actions={actions.map(action => ({ ...action, pinned: false }))}
            menuLabel={t('workbench.mail.row_actions', { subject })}
          />
        </div>
      </div>
    </SwipeRow>
  );
}

/**
 * What a slide of a phone's row runs: the delete its « ⋮ » holds — the trash, or where the folder
 * restores (the trash itself) the delete for good, which asks first. None where neither is offered.
 */
function swipeDeletion(
  message: MailSummary,
  moves: MailMoves,
  onSend: MessageRowProps['onSend'],
  onForever: MessageRowProps['onForever']
): (() => unknown) | null {
  if (!moves.restore) return () => onSend(message, 'trash');
  return moves.forever ? () => onForever(message) : null;
}

/**
 * Who wrote and when, a phone's row's head: the unread dot in the row's margin centred on the
 * NAME (owner, 2026-11-05: the name's line is the head's top one under an address, its middle
 * without one), the name over its address, the time over its day, and at its end the room the
 * « ⋮ » takes.
 */
function PhoneHead({
  lng,
  message,
  when,
  name,
  address,
}: {
  lng: Language;
  message: MailSummary;
  when: MailWhen | null;
  name: string;
  address: string | null;
}) {
  const { t } = useTranslation(lng);
  const unread = !message.is_read;
  return (
    <>
      {unread && <span className="sr-only">{t('workbench.mail.unread')}</span>}
      {unread && (
        <span
          aria-hidden="true"
          className={cn(
            'absolute left-2.5 size-2 -translate-y-1/2 rounded-full bg-primary',
            address ? 'top-[1.375rem]' : 'top-[1.875rem]'
          )}
        />
      )}
      <span className="flex min-h-9 min-w-0 items-center gap-2.5 pr-[2.625rem]">
        <span className="min-w-0 flex-1">
          <span className={cn('block truncate text-sm leading-5', unread && 'font-semibold')}>
            {name}
          </span>
          {address && (
            <span className="block truncate text-xs leading-4 text-muted-foreground">
              {address}
            </span>
          )}
        </span>
        <PhoneWhen message={message} when={when} unread={unread} />
      </span>
    </>
  );
}

/** When a phone's row arrived: its time over its day, as the analysis' cards say it. */
function PhoneWhen({
  message,
  when,
  unread,
}: {
  message: MailSummary;
  when: MailWhen | null;
  unread: boolean;
}) {
  if (!when) return null;
  return (
    <time dateTime={message.received_at ?? undefined} className="shrink-0 text-right">
      <span
        className={cn(
          'block text-sm leading-5 tabular-nums',
          unread ? 'font-semibold text-primary' : 'text-muted-foreground'
        )}
      >
        {when.time}
      </span>
      {/* A space a reader hears between the two lines. */}
      {when.day && (
        <>
          {' '}
          <span className="block whitespace-nowrap text-xs leading-4 text-muted-foreground">
            {when.day}
          </span>
        </>
      )}
    </time>
  );
}

/** How many squares the folded acts take on the first line: the « ⋮ », and the delete kept beside it. */
function foldedSquares(actions: readonly RowAction[]): number {
  return actions.filter(action => action.pinned).length + 1;
}

/** How many marks stand before the sender: what was made from it, then what the row says of itself. */
function marksBefore(
  message: MailSummary,
  replyMark: MailReplyMark | undefined,
  conversation: boolean,
  made: readonly RecordSourceKind[] | undefined
): number {
  const said = [Boolean(replyMark), conversation, message.has_attachments, message.is_starred];
  return (made?.length ?? 0) + said.filter(Boolean).length;
}

/** The checkbox on the sender's line: one line's, or the first of three; centred laid out. */
function tickPlace(compact: boolean, roomy: boolean): string {
  return cn(compact ? 'mt-1' : 'mt-1.5', roomy && 'sm:mt-0');
}

function linkPlace(compact: boolean, stacked: boolean): string {
  return cn(
    'min-w-0 flex-1 rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
    compact ? 'flex items-center gap-3' : 'flex flex-col gap-0.5',
    stacked && 'sm:order-3 sm:basis-full'
  );
}

function actsPlace(compact: boolean, narrow: boolean, roomy: boolean, stacked: boolean): string {
  return cn(
    'flex shrink-0 gap-3',
    compact ? 'items-start' : 'items-center',
    roomy && 'sm:items-center',
    stacked && 'sm:order-2',
    !compact && narrow && OVER_THE_FIRST_LINE
  );
}

/** A mark of one line sits on its text; elsewhere its line centres it. */
function markPlace(compact: boolean, roomy: boolean): string {
  return cn(compact && 'mt-0.5', compact && roomy && 'sm:mt-0');
}

/** Laid out, the act's own star says it: its mark leaves. */
function starPlace(roomy: boolean): string | undefined {
  return roomy ? 'sm:hidden' : undefined;
}

/**
 * Where the marks stand: at the end of one line, or before the sender, centred on its line. Its
 * star alone, laid out, leaves nothing to hold a place.
 */
function marksPlace(compact: boolean, roomy: boolean, others: boolean): string {
  return cn(
    'flex shrink-0',
    // On a line of its own the marks keep the sender's 24 px: the acts stay centred on it.
    compact ? 'items-start gap-3' : 'min-h-6 items-center gap-1.5 self-center',
    compact && roomy && 'sm:items-center',
    roomy && !others && 'sm:hidden'
  );
}

/**
 * What the row says of itself: where it stands, its conversation, its files, its star. On one
 * line, at its end; on more, before the sender, centred on its line.
 */
function RowMarks({
  lng,
  message,
  compact,
  roomy,
  conversation,
  replyMark,
  made,
}: {
  lng: Language;
  message: MailSummary;
  replyMark: MailReplyMark | undefined;
  made: readonly RecordSourceKind[] | undefined;
  compact: boolean;
  /** Laid out at its width: its acts are drawn, the star among them. */
  roomy: boolean;
  conversation: boolean;
}) {
  const { t } = useTranslation(lng);
  const place = markPlace(compact, roomy);
  const others =
    Boolean(replyMark) || conversation || message.has_attachments || (made?.length ?? 0) > 0;
  if (!others && !message.is_starred) return null;
  return (
    <span className={marksPlace(compact, roomy, others)}>
      {made?.map(kind => (
        <MadeMarkIcon key={kind} lng={lng} kind={kind} className={place} />
      ))}
      {replyMark && <ReplyMarkIcon lng={lng} mark={replyMark} className={place} />}
      {conversation && (
        <MessagesSquare
          className={cn('h-4 w-4 shrink-0 text-muted-foreground', place)}
          role="img"
          aria-label={t('workbench.mail.in_conversation')}
        />
      )}
      {message.has_attachments && (
        <Paperclip
          className={cn('h-4 w-4 shrink-0 text-muted-foreground', place)}
          role="img"
          aria-label={t('workbench.mail.has_attachments')}
        />
      )}
      {message.is_starred && (
        <Star
          className={cn('h-4 w-4 shrink-0 fill-current text-primary', place, starPlace(roomy))}
          role="img"
          aria-label={t('workbench.mail.starred')}
        />
      )}
    </span>
  );
}

type RowActs = Pick<MessageRowProps, 'onRead' | 'onStar' | 'onSend' | 'onMove' | 'onForever'>;

/** What the row can do: its read state, its star, then what the folder offers. */
function rowActions(
  message: MailSummary,
  subject: string,
  moves: MailMoves,
  t: TextTranslator,
  { onRead, onStar, onSend, onMove, onForever }: RowActs
): RowAction[] {
  const said = (key: string) => t(key, { subject });
  const all: (RowAction & { on: boolean })[] = [
    {
      // One key whichever way it reads: the button keeps its node, and the focus it holds.
      key: 'read',
      label: said(
        message.is_read ? 'workbench.mail.row_mark_unread' : 'workbench.mail.row_mark_read'
      ),
      menuText: t(message.is_read ? 'workbench.mail.mark_unread' : 'workbench.mail.mark_read'),
      icon: message.is_read ? Mail : MailOpen,
      onSelect: () => onRead(message, !message.is_read),
      on: true,
    },
    {
      key: 'star',
      label: said(message.is_starred ? 'workbench.mail.row_unstar' : 'workbench.mail.row_star'),
      menuText: t(message.is_starred ? 'workbench.mail.unstar' : 'workbench.mail.star'),
      icon: Star,
      onSelect: () => onStar(message, !message.is_starred),
      iconClassName: message.is_starred ? '[&>svg]:fill-current text-primary' : undefined,
      on: true,
    },
    {
      key: 'archive',
      label: said('workbench.mail.row_archive'),
      menuText: t('workbench.mail.archive'),
      icon: Archive,
      onSelect: () => void onSend(message, 'archive'),
      on: moves.archive,
    },
    {
      key: 'restore',
      label: said('workbench.mail.row_restore'),
      menuText: t('workbench.mail.restore'),
      icon: ArchiveRestore,
      onSelect: () => void onSend(message, 'restore'),
      on: moves.restore,
    },
    {
      key: 'not_spam',
      label: said('workbench.mail.row_not_spam'),
      menuText: t('workbench.mail.not_spam'),
      icon: Inbox,
      onSelect: () => void onSend(message, 'not_spam'),
      on: moves.notSpam,
    },
    {
      key: 'move',
      label: said('workbench.mail.row_move'),
      menuText: t('workbench.mail.move_to'),
      icon: FolderInput,
      onSelect: () => onMove(message),
      on: moves.move,
    },
    {
      key: 'spam',
      label: said('workbench.mail.row_report_spam'),
      menuText: t('workbench.mail.report_spam'),
      icon: OctagonAlert,
      onSelect: () => void onSend(message, 'spam'),
      on: moves.spam,
    },
    {
      key: 'forever',
      label: said('workbench.mail.row_delete_forever'),
      menuText: t('workbench.mail.delete_forever'),
      icon: Trash2,
      tone: 'destructive',
      onSelect: () => void onForever(message),
      on: moves.forever,
      // The delete a folded row keeps beside its « ⋮ » where nothing goes to the trash.
      pinned: moves.restore,
    },
    {
      key: 'trash',
      label: said('workbench.mail.row_trash'),
      menuText: t('workbench.mail.trash'),
      icon: Trash2,
      tone: 'destructive',
      onSelect: () => void onSend(message, 'trash'),
      on: !moves.restore,
      // Always in reach, folded or not (owner request 2026-11-27).
      pinned: true,
    },
  ];
  return all.filter(action => action.on);
}

/** What a row says, resolved once for both densities. */
interface RowShown {
  message: MailSummary;
  sender: string;
  subject: string;
  when: MailWhen | null;
  unread: boolean;
}

function rowClass(
  open: boolean,
  selected: boolean,
  compact: boolean,
  roomy: boolean,
  stacked: boolean
): string {
  let tone = 'hover:bg-muted/40';
  if (open) tone = 'bg-primary/5';
  else if (selected) tone = 'bg-muted/60';
  return cn(
    'relative flex items-start gap-3 border-b px-4 transition-colors',
    compact ? 'py-2' : 'py-3',
    roomy && 'sm:items-center',
    stacked && 'sm:flex-wrap sm:gap-y-1',
    tone
  );
}

/** LIA's word on the row's kind, then the person's labels the pane names, as chips. */
function chipsOf(
  message: MailSummary,
  labelName: (labelId: string) => string | undefined,
  note: string | undefined
): { id: string; name: string }[] {
  const labels = message.label_ids.flatMap(id => {
    const name = labelName(id);
    return name ? [{ id, name }] : [];
  });
  return note ? [{ id: 'lia-note', name: note }, ...labels] : labels;
}

/** Who sent it, the dot before the name; a column keeps the dot's place for every row. */
function Sender({ shown, column = false }: { shown: RowShown; column?: boolean }) {
  return (
    <span
      className={cn(
        'truncate',
        column ? 'w-40 shrink-0' : 'min-w-0 flex-1',
        shown.unread && 'font-semibold'
      )}
    >
      {(shown.unread || column) && (
        <span
          aria-hidden="true"
          className={cn(
            // 10 px clear of the name (owner, 2026-12-05: 8 px read as touching it).
            'mr-2.5 inline-block h-2 w-2 rounded-full align-middle',
            shown.unread && 'bg-primary'
          )}
        />
      )}
      <span>{shown.sender}</span>
    </span>
  );
}

/**
 * When it arrived: its time, then its day unless today. Beside the open message the day stands
 * under the time, the two centred on the first line: beside it, an earlier day's label (« 11:07 PM
 * yesterday ») took that whole line and left the sender no room in the list folded beside the
 * reader at 1280 px (measured 2026-11-29; a phone's row has its own, `PhoneWhen`).
 */
function When({
  shown,
  strong,
  narrow = false,
}: {
  shown: RowShown;
  strong: boolean;
  /** Folded beside the open message: the label stands in two lines at every width. */
  narrow?: boolean;
}) {
  if (!shown.when) return null;
  const { time, day } = shown.when;
  return (
    <time
      dateTime={shown.message.received_at ?? undefined}
      className={cn(
        'shrink-0 whitespace-nowrap text-xs tabular-nums',
        day && narrow && WHEN_STACKED,
        strong ? 'font-semibold text-primary' : 'text-muted-foreground'
      )}
    >
      {time}
      {/* A space a reader hears, and a little more room to see it. */}
      {day && (
        <>
          {' '}
          <span className={narrow ? undefined : 'ml-0.5'}>{day}</span>
        </>
      )}
    </time>
  );
}

/** Three lines and the chips: what it says of itself and who, when; what; a line of it. */
function ComfortableLines({
  shown,
  chips,
  narrow,
  marks,
  crowded,
  acts,
}: {
  shown: RowShown;
  chips: { id: string; name: string }[];
  narrow: boolean;
  /** What the row says of itself, before the sender. */
  marks: ReactNode;
  /** More than two marks stand before the sender. */
  crowded: boolean;
  /** How many squares its folded acts take at the end of the line. */
  acts: number;
}) {
  const { message, subject, unread } = shown;
  return (
    <>
      <span
        style={{ '--row-acts': acts } as CSSProperties}
        className={cn('flex min-w-0 flex-wrap items-baseline gap-x-2', narrow && CLEAR_OF_THE_ACTS)}
      >
        {marks}
        <span
          className={cn(SENDER_AND_WHEN, crowded ? KEPT_BESIDE_MANY_MARKS : KEPT_BESIDE_FEW_MARKS)}
        >
          <Sender shown={shown} />
          <When shown={shown} strong={unread} narrow={narrow} />
        </span>
      </span>
      <span className={cn('min-w-0 truncate', unread && 'font-semibold')}>{subject}</span>
      {message.snippet && (
        <span className="truncate text-sm text-muted-foreground">{message.snippet}</span>
      )}
      <RowChips chips={chips} />
    </>
  );
}

/** LIA's word on the row's kind and the person's labels, as chips; nothing when there is none. */
function RowChips({ chips }: { chips: { id: string; name: string }[] }) {
  if (chips.length === 0) return null;
  return (
    <span className="mt-1 flex flex-wrap gap-1">
      {chips.map(chip => (
        <span
          key={chip.id}
          className="inline-flex h-5 items-center rounded-full bg-primary/10 px-2 text-[11px] font-semibold text-primary"
        >
          {chip.name}
        </span>
      ))}
    </span>
  );
}

/** One line: who, what — a line of it, when. */
function CompactLine({ shown }: { shown: RowShown }) {
  const { message, subject, unread } = shown;
  return (
    <>
      <Sender shown={shown} column />
      <span className="min-w-0 flex-1 truncate">
        <span className={cn(unread && 'font-semibold')}>{subject}</span>
        {message.snippet && <span className="text-muted-foreground"> — {message.snippet}</span>}
      </span>
      <When shown={shown} strong={false} />
    </>
  );
}
