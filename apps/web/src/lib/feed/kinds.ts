/**
 * How each kind of the feed looks (ADR-422): its glyph and its domain's colour, decided once.
 *
 * The colours are the domains' own (`lib/domain-tone.ts`): agenda violet, mail emerald, tasks
 * teal… so a reader who learnt them on the dashboard reads them again here. The table is
 * exhaustive: a kind the server gains is a kind the type check refuses until it has a look.
 */
import type { DomainTone } from '@/lib/domain-tone';
import {
  BellRing,
  Cake,
  CalendarClock,
  CalendarDays,
  CloudSun,
  Film,
  HeartPulse,
  Lightbulb,
  ListTodo,
  Mail,
  MessageSquareText,
  MessagesSquare,
  Monitor,
  Newspaper,
  NotebookPen,
  PlayCircle,
  Send,
  Share2,
  Sparkles,
  SquareKanban,
  type LucideIcon,
} from '@/lib/icons';

import type { FeedKind } from './schemas';

export interface FeedKindLook {
  icon: LucideIcon;
  tone: DomainTone;
}

export const FEED_KIND_LOOK: Readonly<Record<FeedKind, FeedKindLook>> = {
  email: { icon: Mail, tone: 'emerald' },
  event: { icon: CalendarDays, tone: 'violet' },
  task: { icon: ListTodo, tone: 'teal' },
  sms: { icon: MessageSquareText, tone: 'sky' },
  reminder: { icon: BellRing, tone: 'amber' },
  birthday: { icon: Cake, tone: 'rose' },
  weather: { icon: CloudSun, tone: 'sky' },
  tv: { icon: Monitor, tone: 'indigo' },
  cinema: { icon: Film, tone: 'indigo' },
  stream: { icon: PlayCircle, tone: 'indigo' },
  news: { icon: Newspaper, tone: 'indigo' },
  meeting: { icon: NotebookPen, tone: 'indigo' },
  workboard: { icon: SquareKanban, tone: 'orange' },
  health: { icon: HeartPulse, tone: 'red' },
  initiative: { icon: Lightbulb, tone: 'fuchsia' },
  discussion: { icon: MessagesSquare, tone: 'fuchsia' },
  interest: { icon: Sparkles, tone: 'fuchsia' },
  routine: { icon: CalendarClock, tone: 'fuchsia' },
  peer_message: { icon: Send, tone: 'rose' },
  peer_share: { icon: Share2, tone: 'rose' },
};

/** What LIA said on its own opens nothing: the card IS the message (owner, 2026-12-14). */
export const FEED_KINDS_OPENING_NOTHING: ReadonlySet<FeedKind> = new Set<FeedKind>([
  'initiative',
  'discussion',
  'interest',
]);

/**
 * Kinds whose card is all there is to read, kept whole (owner, 2026-12-14): what LIA said on its
 * own (the card opens nothing), and a film's or a work's synopsis, with room beside its poster.
 */
export const FEED_KINDS_READ_WHOLE: ReadonlySet<FeedKind> = new Set<FeedKind>([
  'initiative',
  'discussion',
  'interest',
  'cinema',
  'stream',
]);
