'use client';

/**
 * The parts every row of the inbox analysis is drawn with, in the table and in the cards: its
 * category (or why it has none yet), who wrote, what to remember, and its gestures.
 *
 * A row says what the API said of it at this reading and nothing more: no figure, relation or
 * appointment the analysis did not state is drawn. An appointment's overlap is the API's own
 * computation, marked apart from the words a model wrote. A mail answered stays until the end
 * of that day, said so, quieter. Its category is the button that classes it yourself; its
 * gestures: open the mail in the reader, remove it from the analysis, ask a failed one again,
 * leave the list an unneeded one comes from — and delete it, always, as the Tools' mailbox does.
 */
import Link from 'next/link';
import { Fragment, type ReactNode } from 'react';

import { Button } from '@/components/ui/button';
import type { RowAction } from '@/components/ui/row-actions';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { TextTranslator } from '@/i18n/types';
import {
  BellOff,
  Check,
  CircleCheck,
  MailOpen,
  Pause,
  RotateCcw,
  ScanSearch,
  Tags,
  Trash2,
  TriangleAlert,
  type LucideIcon,
} from '@/lib/icons';
import { formatDate } from '@/lib/format';
import { cn } from '@/lib/utils';
import { daysBetween } from '@/lib/workbench/mail';
import { beingReanalysed } from '@/lib/workbench/mail-analysis';
import { dayIn } from '@/lib/workbench/tasks';
import type { MailAnalysisRow } from '@/types/mail-analysis';

import type { AnalysisGestures } from './AnalysisProposals';
import { CATEGORY_LOOK, type CategoryLook } from './category-look';

const PREFIX = 'workbench.mail.analysis';

/** What every part of a row reads beside the row itself. */
export interface RowContext {
  lng: Language;
  zone: string | undefined;
  now: Date;
  /** The acts that start work are offered: the operator's switch is on. */
  actsOpen: boolean;
  /** Where « open » leads: the mail in the Tools' reader. */
  openHref: (messageId: string) => string;
  /** This row's act is on its way: it takes no second one. */
  busy: boolean;
  onDismiss: () => void;
  onRetry: () => void;
  /** Opens the dialog where the person classes the mail themselves. */
  onCorrect: () => void;
  /** Opens the way out of the list an unneeded mail comes from; null for any other row. */
  onUnsubscribe: (() => void) | null;
  /**
   * Puts the mail in the trash, as the Tools' mailbox does: always offered. Its promise settles
   * once the mail went, or did not (a card's slide waits for it).
   */
  onDelete: () => void | Promise<unknown>;
  /** Files the mail under the label the analysis proposes; null when none is offered. */
  onFile: (() => Promise<unknown>) | null;
  /** The forms the row's proposals open; null where the panel opens none. */
  gestures: AnalysisGestures | null;
  /** The person stopped the analysis: a mail not analysed yet waits, said so. */
  stopped: boolean;
}

/** The look of a row with no category yet: being analysed, waiting, failed, or answered first. */
const WITHOUT: Readonly<Record<'pending' | 'waiting' | 'failed' | 'unjudged', CategoryLook>> = {
  pending: {
    icon: ScanSearch,
    ink: 'text-muted-foreground',
    tile: 'border-border bg-muted text-muted-foreground',
  },
  waiting: {
    icon: Pause,
    ink: 'text-muted-foreground',
    tile: 'border-border bg-muted text-muted-foreground',
  },
  failed: {
    icon: TriangleAlert,
    ink: 'text-destructive',
    tile: 'border-destructive/25 bg-destructive/15 text-destructive',
  },
  unjudged: {
    icon: CircleCheck,
    ink: 'text-success',
    tile: 'border-success/25 bg-success/15 text-success',
  },
};

/** Why a row has no category, as its look names it. */
function withoutPart(row: MailAnalysisRow, stopped: boolean): keyof typeof WITHOUT {
  if (row.status === 'failed') return 'failed';
  if (row.status === 'ready') return 'unjudged';
  return stopped ? 'waiting' : 'pending';
}

/** The look and the label key of a row's category, or of why it has none. */
export function rowLook(
  row: MailAnalysisRow,
  stopped = false
): { look: CategoryLook; label: string } {
  if (row.category) {
    return { look: CATEGORY_LOOK[row.category], label: `${PREFIX}.categories.${row.category}` };
  }
  const part = withoutPart(row, stopped);
  return { look: WITHOUT[part], label: `${PREFIX}.without.${part}` };
}

/**
 * A category's icon on its tile: a line's height, or `tall`, the height of the two lines beside
 * it on a card (a sender's name over its address).
 */
export function CategoryTile({
  icon: Icon,
  tile,
  tall = false,
}: {
  icon: LucideIcon;
  tile: string;
  tall?: boolean;
}) {
  return (
    <span
      className={cn(
        'flex shrink-0 items-center justify-center rounded-lg border',
        tall ? 'size-9' : 'size-7',
        tile
      )}
    >
      <Icon className={tall ? 'size-5' : 'size-4'} aria-hidden="true" />
    </span>
  );
}

/** The day a mail asks something by, in words: today, tomorrow, by a date, or passed. */
function deadlineWords(
  row: MailAnalysisRow,
  context: RowContext,
  t: TextTranslator
): string | null {
  if (!row.deadline_on) return null;
  const gap = daysBetween(dayIn(context.zone, context.now), row.deadline_on);
  if (gap === 0) return t(`${PREFIX}.deadline_today`);
  if (gap === 1) return t(`${PREFIX}.deadline_tomorrow`);
  const date = formatDate(`${row.deadline_on}T12:00:00Z`, context.lng, {
    day: 'numeric',
    month: 'short',
    timeZone: 'UTC',
  });
  return t(gap > 0 ? `${PREFIX}.deadline_by` : `${PREFIX}.deadline_passed`, { date });
}

/**
 * A row's category, or why it has none, with the day it asks something by — and the button
 * that classes the mail: the category is what the person changes. Its name holds every word it
 * shows, then what it does.
 */
export function CategoryMark({
  row,
  context,
  labelled = true,
  tall = false,
}: {
  row: MailAnalysisRow;
  context: RowContext;
  /** Off where the words stand elsewhere: a section naming the category, a card. */
  labelled?: boolean;
  /** The tile stands beside two lines: a card's sender, its name over its address. */
  tall?: boolean;
}) {
  const { t } = useTranslation(context.lng);
  const { look, label } = rowLook(row, context.stopped);
  const deadline = deadlineWords(row, context, t);
  const shown = deadline ? `${t(label)}, ${deadline}` : t(label);
  const sender = row.sender_name || row.sender_address;
  return (
    <button
      type="button"
      onClick={context.onCorrect}
      aria-label={t(`${PREFIX}.correct_mark`, { shown, sender })}
      title={t(`${PREFIX}.correct.title`)}
      className={cn(
        '-m-1 flex min-w-0 items-center gap-2 rounded-lg p-1 text-left transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
        tall && 'shrink-0'
      )}
    >
      <CategoryTile icon={look.icon} tile={look.tile} tall={tall} />
      <span
        className={cn(
          'min-w-0 text-xs font-semibold leading-tight',
          look.ink,
          !labelled && 'sr-only'
        )}
      >
        {t(label)}
        {deadline && (
          <span className="mt-0.5 block whitespace-nowrap text-[11px] font-medium">{deadline}</span>
        )}
      </span>
    </button>
  );
}

/** An address that wraps where it reads: after its `@` and its dots, never on its last letter. */
function withBreaks(text: string): ReactNode {
  return text.split(/(?<=[@.])/).map((part, index) => (
    <Fragment key={index}>
      {index > 0 && <wbr />}
      {part}
    </Fragment>
  ));
}

/**
 * Who the sender is to the reader: a contact, a known name from an address their card does not
 * hold, the reader themselves — or, for anyone else, the address behind the name.
 */
function senderContext(row: MailAnalysisRow, t: TextTranslator): string {
  const shown = row.sender_name || row.sender_address;
  const known = row.sender_contact_name;
  return {
    contact:
      known && known !== shown
        ? t(`${PREFIX}.sender_contact_named`, { name: known })
        : t(`${PREFIX}.sender_contact`),
    name_only: t(`${PREFIX}.sender_name_only`, { name: known }),
    reader: t(`${PREFIX}.sender_reader`),
    unknown: row.sender_name ? row.sender_address : '',
  }[row.sender_kind];
}

function ContextLine({ row, text }: { row: MailAnalysisRow; text: string }) {
  return (
    <p
      className={cn(
        'break-words text-xs leading-snug [overflow-wrap:anywhere]',
        row.sender_kind === 'name_only' ? 'font-medium text-warning' : 'text-muted-foreground'
      )}
    >
      {withBreaks(text)}
    </p>
  );
}

/** Who wrote, read whole (a name or an address wraps, it is never cut), and who they are. */
export function SenderLines({ row, lng }: { row: MailAnalysisRow; lng: Language }) {
  const { t } = useTranslation(lng);
  const shown = row.sender_name || row.sender_address;
  const context = senderContext(row, t);
  return (
    <div className="min-w-0">
      <p className="break-words text-sm font-semibold leading-snug [overflow-wrap:anywhere]">
        {withBreaks(shown)}
      </p>
      {context && (
        <div className="mt-0.5">
          <ContextLine row={row} text={context} />
        </div>
      )}
    </div>
  );
}

/**
 * A card's sender beside its category: the name over the address, two lines the tile is as
 * tall as — or the address alone, centred on the tile. Read whole, never cut.
 */
export function SenderIdentity({ row, className }: { row: MailAnalysisRow; className?: string }) {
  return (
    <div className={cn('min-w-0 flex-1', className)}>
      <p className="break-words text-sm font-semibold leading-5 [overflow-wrap:anywhere]">
        {withBreaks(row.sender_name || row.sender_address)}
      </p>
      {row.sender_name && (
        <p className="break-words text-xs leading-4 text-muted-foreground [overflow-wrap:anywhere]">
          {withBreaks(row.sender_address)}
        </p>
      )}
    </div>
  );
}

/**
 * Who the sender is to the reader, under a card's head: the address already stands there, so
 * anyone else says nothing more.
 */
export function SenderContext({ row, lng }: { row: MailAnalysisRow; lng: Language }) {
  const { t } = useTranslation(lng);
  if (row.sender_kind === 'unknown') return null;
  const context = senderContext(row, t);
  return context ? <ContextLine row={row} text={context} /> : null;
}

/** The time a mail was answered, in the person's zone. */
function answeredTime(row: MailAnalysisRow, context: RowContext): string | null {
  if (!row.answered_at) return null;
  return formatDate(row.answered_at, context.lng, {
    hour: '2-digit',
    minute: '2-digit',
    timeZone: context.zone,
  });
}

/**
 * What the row's words say: the summary, or why there is none yet — a mail the stopped analysis
 * has not reached waits, never « being analysed ».
 */
function summaryWords(row: MailAnalysisRow, stopped: boolean, t: TextTranslator): string {
  if (row.summary) return row.summary;
  if (row.status === 'failed') return t(`${PREFIX}.status_failed`);
  if (row.status === 'ready') return t(`${PREFIX}.unjudged`);
  return t(`${PREFIX}.${stopped ? 'status_waiting' : 'status_pending'}`);
}

/** What to remember of the mail: the summary, an answer given, an appointment's overlaps. */
export function RowSummary({
  row,
  context,
  lines = 4,
  deadline = false,
}: {
  row: MailAnalysisRow;
  context: RowContext;
  /** The lines the words may take before they are cut. */
  lines?: 1 | 4 | 6;
  /** The day it asks something by opens the words: a card's category says no words of its own. */
  deadline?: boolean;
}) {
  const { t } = useTranslation(context.lng);
  const answered = answeredTime(row, context);
  const quiet = !row.summary || answered !== null;
  const by = deadline ? deadlineWords(row, context, t) : null;
  return (
    <div className="min-w-0">
      <p
        className={cn(
          'text-sm leading-snug',
          lines === 1 ? 'truncate' : lines === 4 ? 'line-clamp-4' : 'line-clamp-6',
          quiet && 'text-muted-foreground'
        )}
      >
        {by && (
          // The category's ink on the card's own ground: a tinted ground took red under 4.5:1 in
          // dark (measured by axe on the amount's badge, which wore the same tint).
          <span
            className={cn(
              'mr-1.5 inline-flex items-center rounded-lg border bg-card px-1.5 align-[1px] text-xs font-semibold',
              rowLook(row, context.stopped).look.ink
            )}
          >
            {by}
          </span>
        )}
        {beingReanalysed(row) && (
          <span className="mr-1.5 inline-flex items-center gap-1 rounded-lg border px-1.5 align-[1px] text-xs font-semibold text-muted-foreground">
            {/* Stopped, the analysis takes it no further: it waits, said so. */}
            {context.stopped ? (
              <Pause className="size-3" aria-hidden="true" />
            ) : (
              <RotateCcw className="size-3" aria-hidden="true" />
            )}
            {t(`${PREFIX}.${context.stopped ? 'reanalysis_waiting' : 'reanalysing'}`)}
          </span>
        )}
        {answered && (
          <span className="mr-1.5 inline-flex items-center gap-1 rounded-lg border border-success/25 bg-success/15 px-1.5 align-[1px] text-xs font-semibold text-success">
            <CircleCheck className="size-3" aria-hidden="true" />
            {t(`${PREFIX}.answered`, { time: answered })}
          </span>
        )}
        {summaryWords(row, context.stopped, t)}
      </p>
      {row.in_the_way.map(event => (
        <p
          key={`${event.container}:${event.target}`}
          className="mt-1.5 inline-flex max-w-full items-center gap-1 rounded-lg border border-warning/25 bg-warning/15 px-2 py-0.5 text-xs font-semibold text-warning"
        >
          <TriangleAlert className="size-3 shrink-0" aria-hidden="true" />
          <span className="min-w-0 break-words">
            {t(`${PREFIX}.clash`, { title: event.title, when: event.when })}
          </span>
        </p>
      ))}
    </div>
  );
}

/** A gesture whose page is its link: nothing runs on its press. */
function followsItsLink(): void {}

/**
 * The analysis' own gestures on a row, in their order: ask a failed one again, open the mail,
 * class it or its sender, leave the list an unneeded one comes from, remove it, delete it. Each
 * is named with its sender, said in its own word in a menu, and drawn by the table (icons) and
 * the phone's cards (`RowActions`) alike. Classing is also what the category does when clicked:
 * the action says it among the others, where the person looks for it (owner, 2026-11-25).
 */
export function rowGestures(
  row: MailAnalysisRow,
  context: RowContext,
  t: TextTranslator
): RowAction[] {
  const sender = row.sender_name || row.sender_address;
  const named = (key: string) => t(`${PREFIX}.${key}_name`, { sender });
  const all: (RowAction & { on: boolean })[] = [
    {
      key: 'retry',
      label: named('retry'),
      menuText: t(`${PREFIX}.retry`),
      icon: RotateCcw,
      loading: context.busy,
      onSelect: context.onRetry,
      on: row.status === 'failed' && context.actsOpen,
    },
    {
      key: 'open',
      label: named('open'),
      menuText: t(`${PREFIX}.open`),
      icon: MailOpen,
      to: context.openHref(row.message_id),
      onSelect: followsItsLink,
      on: true,
    },
    {
      key: 'classify',
      label: named('classify'),
      menuText: t(`${PREFIX}.classify`),
      icon: Tags,
      onSelect: context.onCorrect,
      on: true,
    },
    {
      key: 'unsubscribe',
      label: named('unsubscribe'),
      menuText: t('workbench.mail.unsubscribe'),
      icon: BellOff,
      onSelect: context.onUnsubscribe ?? followsItsLink,
      on: context.onUnsubscribe !== null,
    },
    {
      key: 'dismiss',
      label: named('dismiss'),
      menuText: t(`${PREFIX}.dismiss`),
      icon: Check,
      loading: context.busy,
      onSelect: context.onDismiss,
      on: true,
    },
    {
      key: 'delete',
      label: named('delete'),
      menuText: t('workbench.mail.trash'),
      icon: Trash2,
      tone: 'destructive',
      loading: context.busy,
      onSelect: () => void context.onDelete(),
      on: true,
    },
  ];
  return all.filter(gesture => gesture.on);
}

/** The table's gestures on a row: an icon each, its word in its tooltip. */
export function RowGestures({ row, context }: { row: MailAnalysisRow; context: RowContext }) {
  const { t } = useTranslation(context.lng);
  return (
    <div className="flex shrink-0 items-center gap-0.5">
      {rowGestures(row, context, t).map(gesture => {
        const Icon = gesture.icon;
        const tone = gesture.tone === 'destructive' ? 'text-destructive' : undefined;
        if (gesture.to) {
          return (
            <Button key={gesture.key} variant="ghost" size="icon" className={tone} asChild>
              <Link
                href={gesture.to}
                scroll={false}
                aria-label={gesture.label}
                title={gesture.menuText}
              >
                <Icon aria-hidden="true" />
              </Link>
            </Button>
          );
        }
        return (
          <Button
            key={gesture.key}
            variant="ghost"
            size="icon"
            className={tone}
            aria-label={gesture.label}
            title={gesture.menuText}
            isLoading={gesture.loading}
            onClick={gesture.onSelect}
          >
            <Icon aria-hidden="true" />
          </Button>
        );
      })}
    </div>
  );
}
