/**
 * Scenes of section 05 — "Day to day": customizable briefing grid, the home
 * page filling in card by card, the feed open at once on its kept copy, starter
 * checklist with its micro-celebration, empty-chat starters, PWA install, the
 * notice that names an SMS's sender while the phone's stays content-free, a
 * ticket history naming both ends of every hand-over, a first look that marks
 * nothing read, the home page's health dials, a Live camera that says it is
 * on and leaves with the standby, a row a finger slides away, and a week that
 * opens on now with its hours pinned.
 * Timer-driven micro-demos; last phase = resting frame.
 */

'use client';

import {
  ArrowRight,
  History,
  Star,
  MessageSquare,
  CalendarClock,
  Bell,
  Check,
  CheckCircle2,
  ChevronDown,
  Circle,
  EyeOff,
  FileText,
  Sparkles,
  LifeBuoy,
  Phone,
  Play,
  Square,
  AudioLines,
  Camera,
  Mic,
  Moon,
  Music,
  RadioSet,
  CalendarDays,
  Loader2,
  Smile,
  Sun,
  Sunrise,
  ToggleLeft,
  ToggleRight,
  Volume2,
  Users,
  Mail,
  Trash2,
  X,
} from '@/lib/icons';

import type { ReactNode } from 'react';

import { HealthDial } from '@/components/dashboard/cards/HealthDial';
import { MonochromeIcons } from '@/lib/icon-style-context';
import { cn } from '@/lib/utils';

import {
  Cursor,
  MiniBubble,
  MiniChip,
  MiniSettingRow,
  PhoneFrame,
  SkeletonLine,
  STAGE,
} from './primitives';
import type { SceneComponent, SceneProps } from './scene-types';
import { useLoopedTimeline, type TimelineStep } from './useLoopedTimeline';

type BriefingPhase = 'grid' | 'swap' | 'hide';
const BRIEFING_STEPS: readonly TimelineStep<BriefingPhase>[] = [
  { at: 0, state: 'grid' },
  { at: 1000, state: 'swap' },
  { at: 2300, state: 'hide' },
];

function BriefingCard({ className, dimmed }: { className?: string; dimmed?: boolean }) {
  return (
    <div
      className={cn(
        'relative flex h-10 flex-col justify-center gap-1 rounded-md border border-border bg-background px-2 transition-all duration-500 ease-out',
        dimmed && 'opacity-30',
        className
      )}
    >
      <SkeletonLine w="w-2/3" className="h-1.5" />
      <SkeletonLine w="w-1/3" className="h-1.5" />
      {dimmed && <EyeOff className="absolute right-1 top-1 h-3 w-3 text-muted-foreground" />}
    </div>
  );
}

function BriefingCustomScene({ active }: SceneProps) {
  const phase = useLoopedTimeline(BRIEFING_STEPS, { active });
  const swapped = phase !== 'grid';
  return (
    <div className={cn(STAGE, 'justify-center')}>
      <div className="grid w-full max-w-[210px] grid-cols-2 gap-1.5">
        <BriefingCard className={cn(swapped && 'translate-x-[calc(100%+0.375rem)]')} />
        <BriefingCard className={cn(swapped && '-translate-x-[calc(100%+0.375rem)]')} />
        <BriefingCard />
        <BriefingCard dimmed={phase === 'hide'} />
      </div>
    </div>
  );
}

type ProgressivePhase = 'first' | 'second' | 'third' | 'text';
const PROGRESSIVE_STEPS: readonly TimelineStep<ProgressivePhase>[] = [
  { at: 0, state: 'first' },
  { at: 900, state: 'second' },
  { at: 1700, state: 'third' },
  { at: 2500, state: 'text' },
];

/** The phases in which each card of the grid is filled: two at once, two later. */
const CARD_FILLED_IN: readonly (readonly ProgressivePhase[])[] = [
  ['first', 'second', 'third', 'text'],
  ['first', 'second', 'third', 'text'],
  ['second', 'third', 'text'],
  ['third', 'text'],
];

/**
 * The home page fills in as it can: what is ready shows at once, a slower card
 * holds its outline until it arrives, and the day's summary comes last.
 */
function ProgressiveHomeScene({ active }: SceneProps) {
  const phase = useLoopedTimeline(PROGRESSIVE_STEPS, { active });
  return (
    <div className={cn(STAGE, 'justify-center gap-1.5')}>
      <div
        className={cn(
          'flex w-full max-w-[210px] items-center gap-1.5 rounded-md border border-primary/30 bg-primary/5 px-2 py-1.5 transition-opacity duration-500 ease-out motion-reduce:transition-none',
          phase === 'text' ? 'opacity-100' : 'opacity-0'
        )}
      >
        <Sparkles className="h-3 w-3 shrink-0 text-primary" aria-hidden="true" />
        <SkeletonLine w="w-3/4" className="h-1.5" />
      </div>
      <div className="grid w-full max-w-[210px] grid-cols-2 gap-1.5">
        {CARD_FILLED_IN.map((filledIn, index) => {
          const filled = filledIn.includes(phase);
          return (
            <div
              key={index}
              className={cn(
                'flex h-10 flex-col justify-center gap-1 rounded-md border px-2 transition-colors duration-500 ease-out motion-reduce:transition-none',
                filled
                  ? 'border-border bg-background'
                  : 'border-dashed border-muted-foreground/30 bg-transparent'
              )}
            >
              {filled ? (
                <>
                  <SkeletonLine w="w-2/3" className="h-1.5" />
                  <SkeletonLine w="w-1/3" className="h-1.5" />
                </>
              ) : (
                <SkeletonLine
                  w="w-1/2"
                  className={cn('h-1.5 opacity-60', active && 'motion-safe:animate-pulse')}
                />
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

type FeedKeptPhase = 'kept' | 'fresh' | 'settled';
const FEED_KEPT_STEPS: readonly TimelineStep<FeedKeptPhase>[] = [
  { at: 0, state: 'kept' },
  { at: 1600, state: 'fresh' },
  { at: 3000, state: 'settled' },
];

/** The kinds the scene's feed shows, one icon each. */
const FEED_KEPT_ROWS = [Mail, CalendarClock, Sun] as const;

/**
 * The feed opens on the copy the last visit kept in the browser (ADR-422 amendment
 * 2026-12-19): its cards are there at once, then the page's own read updates them
 * without a sign — no skeleton, no spinner; a new card simply takes the top.
 */
function FeedOpensAtOnceScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(FEED_KEPT_STEPS, { active });
  const fresh = phase !== 'kept';
  return (
    <div className={cn(STAGE, 'justify-center')}>
      <div className="w-full max-w-[210px] space-y-1.5">
        <div
          className={cn(
            'flex items-center gap-1.5 overflow-hidden rounded-md border border-primary/30 bg-primary/5 px-2 transition-all duration-500 ease-out motion-reduce:transition-none',
            fresh ? 'max-h-8 py-1.5 opacity-100' : 'max-h-0 py-0 opacity-0'
          )}
        >
          <Sparkles className="h-3 w-3 shrink-0 text-primary" aria-hidden="true" />
          <SkeletonLine w="w-1/2" className="h-1.5" />
          <MiniChip className="ml-auto px-1.5 py-0.5 text-px-9">{labels.new}</MiniChip>
        </div>
        {FEED_KEPT_ROWS.map((Icon, index) => (
          <div
            key={index}
            className={cn(
              'flex items-center gap-1.5 rounded-md border border-border bg-background px-2 py-1.5 transition-opacity duration-500 ease-out motion-reduce:transition-none',
              fresh && index === FEED_KEPT_ROWS.length - 1 ? 'opacity-0' : 'opacity-100'
            )}
          >
            <Icon className="h-3 w-3 shrink-0 text-muted-foreground" aria-hidden="true" />
            <SkeletonLine w={index === 1 ? 'w-3/5' : 'w-2/3'} className="h-1.5" />
          </div>
        ))}
      </div>
    </div>
  );
}

type ChecklistPhase = 'c0' | 'c1' | 'c2' | 'c3' | 'party' | 'done';
const CHECKLIST_STEPS: readonly TimelineStep<ChecklistPhase>[] = [
  { at: 0, state: 'c0' },
  { at: 700, state: 'c1' },
  { at: 1400, state: 'c2' },
  { at: 2100, state: 'c3' },
  { at: 2500, state: 'party' },
  { at: 3400, state: 'done' },
];

const CHECK_DONE_AT: readonly ChecklistPhase[][] = [
  ['c1', 'c2', 'c3', 'party', 'done'],
  ['c2', 'c3', 'party', 'done'],
  ['c3', 'party', 'done'],
];

/** Confetti burst: six dots flying out on phase 'party', gone at 'done'. */
const CONFETTI = [
  '-translate-x-6 -translate-y-5',
  'translate-x-6 -translate-y-6',
  '-translate-x-8 translate-y-1',
  'translate-x-8 -translate-y-1',
  '-translate-x-3 -translate-y-8',
  'translate-x-3 translate-y-4',
] as const;

function StarterChecklistScene({ active }: SceneProps) {
  const phase = useLoopedTimeline(CHECKLIST_STEPS, { active });
  return (
    <div className={cn(STAGE, 'justify-center gap-1.5')}>
      {CHECK_DONE_AT.map((doneAt, i) => {
        const done = doneAt.includes(phase);
        return (
          <div key={i} className="flex w-full max-w-[190px] items-center gap-2">
            {done ? (
              <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-primary" />
            ) : (
              <Circle className="h-3.5 w-3.5 shrink-0 text-muted-foreground/50" />
            )}
            <SkeletonLine w={i === 1 ? 'w-3/5' : 'w-4/5'} />
          </div>
        );
      })}
      <span className="relative mt-1 flex h-5 items-center justify-center">
        <Sparkles
          className={cn(
            'h-4 w-4 text-primary transition-all duration-300',
            phase === 'party' || phase === 'done' ? 'scale-100 opacity-100' : 'scale-50 opacity-0'
          )}
        />
        {CONFETTI.map((fly, i) => (
          <span
            key={i}
            className={cn(
              'absolute h-1 w-1 rounded-full transition-all duration-700 ease-out',
              i % 2 === 0 ? 'bg-primary' : 'bg-muted-foreground/60',
              phase === 'party' ? cn(fly, 'opacity-100') : 'translate-x-0 translate-y-0 opacity-0'
            )}
          />
        ))}
      </span>
    </div>
  );
}

type StartersPhase = 'empty' | 'chip1' | 'chip2' | 'chip3' | 'hover';
const STARTERS_STEPS: readonly TimelineStep<StartersPhase>[] = [
  { at: 0, state: 'empty' },
  { at: 700, state: 'chip1' },
  { at: 1000, state: 'chip2' },
  { at: 1300, state: 'chip3' },
  { at: 2200, state: 'hover' },
];

const STARTER_VISIBLE_AT: readonly StartersPhase[][] = [
  ['chip1', 'chip2', 'chip3', 'hover'],
  ['chip2', 'chip3', 'hover'],
  ['chip3', 'hover'],
];

function EmptyStartersScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(STARTERS_STEPS, { active });
  const texts = [labels.s1, labels.s2, labels.s3];
  return (
    <div className={cn(STAGE, 'justify-center gap-1.5')}>
      {STARTER_VISIBLE_AT.map((visibleAt, i) => (
        <MiniChip
          key={i}
          pressed={i === 0 && phase === 'hover'}
          className={cn(
            'transition-all duration-300',
            visibleAt.includes(phase) ? 'translate-y-0 opacity-100' : 'translate-y-1 opacity-0',
            i === 0 && phase === 'hover' && 'scale-105'
          )}
        >
          {texts[i]}
        </MiniChip>
      ))}
      <Cursor
        className={cn(
          phase === 'hover' ? 'left-[62%] top-[32%] opacity-100' : 'left-[70%] top-[80%] opacity-0'
        )}
      />
    </div>
  );
}

type PwaPhase = 'grid' | 'installing' | 'installed' | 'check';
const PWA_STEPS: readonly TimelineStep<PwaPhase>[] = [
  { at: 0, state: 'grid' },
  { at: 900, state: 'installing' },
  { at: 1800, state: 'installed' },
  { at: 2400, state: 'check' },
];

type EscapePhase = 'unreachable' | 'press' | 'field' | 'typed';
const ESCAPE_STEPS: readonly TimelineStep<EscapePhase>[] = [
  { at: 0, state: 'unreachable' },
  { at: 1300, state: 'press' },
  { at: 1800, state: 'field' },
  { at: 2900, state: 'typed' },
];

/**
 * The native shells' escape hatch: a server address typed wrong on first
 * launch used to mean reinstalling the app — the offline screen now offers a
 * way OUT. The scene plays the rescue: an unreachable address, the lifebuoy
 * pressed, a fresh field, a new address taking shape.
 */
function ServerEscapeHatchScene({ active }: SceneProps) {
  const phase = useLoopedTimeline(ESCAPE_STEPS, { active });
  const rescued = phase === 'field' || phase === 'typed';
  return (
    <div className={cn(STAGE, 'justify-center')}>
      <PhoneFrame className="h-[7.5rem]">
        <div className="flex flex-col items-center gap-1.5 p-1 pt-2.5">
          <span
            className={cn(
              'flex h-4 w-16 items-center justify-center gap-1 rounded border px-1 transition-all duration-300',
              rescued
                ? 'border-primary/40 bg-primary/10'
                : 'border-destructive/40 bg-destructive/10'
            )}
          >
            {rescued ? (
              <span
                className={cn(
                  'h-1 rounded-full bg-primary/60 transition-all duration-700 ease-out',
                  phase === 'typed' ? 'w-10' : 'w-1'
                )}
              />
            ) : (
              <span className="w-12 truncate text-px-7 leading-none text-destructive line-through">
                https://oops.
              </span>
            )}
          </span>
          <span
            className={cn(
              'flex h-5 w-5 items-center justify-center rounded-full border bg-background shadow-sm transition-all duration-300',
              phase === 'press'
                ? 'scale-110 border-primary text-primary'
                : 'scale-100 border-border text-muted-foreground',
              rescued && 'opacity-40'
            )}
          >
            <LifeBuoy className="h-3 w-3" />
          </span>
        </div>
      </PhoneFrame>
    </div>
  );
}

function PwaScene({ active }: SceneProps) {
  const phase = useLoopedTimeline(PWA_STEPS, { active });
  const appIn = phase === 'installed' || phase === 'check';
  return (
    <div className={cn(STAGE, 'justify-center')}>
      <PhoneFrame className="h-[7.5rem]">
        <div className="grid grid-cols-3 gap-1 p-0.5">
          {Array.from({ length: 5 }, (_, i) => (
            <span key={i} className="h-3.5 w-3.5 rounded-md bg-muted-foreground/15" />
          ))}
          <span
            className={cn(
              'flex h-3.5 w-3.5 items-center justify-center rounded-md bg-primary/20 transition-all duration-500 ease-out',
              appIn ? 'scale-100 opacity-100' : 'scale-0 opacity-0'
            )}
          >
            <Sparkles className="h-2 w-2 text-primary" />
          </span>
        </div>
      </PhoneFrame>
      <span
        className={cn(
          'absolute right-[30%] top-4 flex h-5 w-5 items-center justify-center rounded-full border border-primary/40 bg-background shadow-sm transition-all duration-300',
          phase === 'check' ? 'scale-100 opacity-100' : 'scale-50 opacity-0'
        )}
      >
        <Check className="h-3 w-3 text-primary" />
      </span>
    </div>
  );
}

type CardActPhase = 'card' | 'chips' | 'hover' | 'picked';
const CARDACT_STEPS: readonly TimelineStep<CardActPhase>[] = [
  { at: 0, state: 'card' },
  { at: 800, state: 'chips' },
  { at: 1800, state: 'hover' },
  { at: 2700, state: 'picked' },
];

function CardActionsScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(CARDACT_STEPS, { active });
  const chipsIn = phase !== 'card';
  const picked = phase === 'picked';
  return (
    <div className={cn(STAGE, 'justify-center')}>
      <div className="w-full max-w-[210px] space-y-2 rounded-lg border border-border bg-background p-2.5 shadow-sm">
        <div className="flex items-center gap-2">
          <FileText className="h-3 w-3 shrink-0 text-muted-foreground" />
          <SkeletonLine w="w-2/3" />
        </div>
        <div
          className={cn(
            'flex items-center gap-1.5 transition-all duration-300',
            chipsIn ? 'translate-y-0 opacity-100' : 'translate-y-1 opacity-0'
          )}
        >
          <MiniChip pressed={phase === 'hover' || picked}>
            {picked && <Check className="h-2.5 w-2.5" />}
            {labels.chip1}
          </MiniChip>
          <MiniChip>{labels.chip2}</MiniChip>
        </div>
      </div>
      <Cursor
        className={cn(
          phase === 'hover' ? 'left-[32%] top-[64%] opacity-100' : 'left-[70%] top-[82%] opacity-0',
          picked && 'opacity-0'
        )}
      />
    </div>
  );
}

/**
 * Folded settings — the panel is an index you open, not a wall you scroll.
 *
 * Three shut rows; one opens and reveals its content. The badge on the closed
 * row is the point: folding must not hide a decision, so what was refused
 * stays legible while everything is shut.
 */
type FoldPhase = 'shut' | 'hover' | 'open' | 'rest';
const FOLD_STEPS: readonly TimelineStep<FoldPhase>[] = [
  { at: 0, state: 'shut' },
  { at: 800, state: 'hover' },
  { at: 1300, state: 'open' },
  { at: 2600, state: 'rest' },
];

function FoldedSettingsScene({ active }: SceneProps) {
  const phase = useLoopedTimeline(FOLD_STEPS, { active });
  const opened = phase === 'open' || phase === 'rest';
  return (
    <div className={cn(STAGE, 'justify-center gap-1.5 px-6')}>
      {[0, 1, 2].map(row => (
        <div key={row} className="w-full">
          <div
            className={cn(
              'flex w-full items-center gap-2 rounded-md border border-border bg-background px-2 py-1.5 transition-shadow duration-200 motion-reduce:transition-none',
              row === 1 && phase === 'hover' && 'ring-2 ring-primary/50'
            )}
          >
            <ChevronDown
              className={cn(
                'h-3 w-3 shrink-0 text-muted-foreground transition-transform duration-300 motion-reduce:transition-none',
                row === 1 && opened && 'rotate-180'
              )}
            />
            <SkeletonLine w="w-1/3" />
            {/* Refused-source count: the one thing that must stay readable
                while the block is shut. */}
            {row === 1 && (
              <span className="ml-auto rounded-full bg-muted px-1.5 text-px-9 tabular-nums text-muted-foreground">
                2
              </span>
            )}
          </div>
          {row === 1 && (
            <div
              className={cn(
                'grid overflow-hidden transition-[grid-template-rows] duration-300 motion-reduce:transition-none',
                opened ? 'grid-rows-[1fr]' : 'grid-rows-[0fr]'
              )}
            >
              <div className="min-h-0">
                <div className="mt-1 space-y-1 pl-5">
                  <SkeletonLine w="w-2/3" />
                  <SkeletonLine w="w-1/2" />
                </div>
              </div>
            </div>
          )}
        </div>
      ))}
    </div>
  );
}

type AlertsPhase = 'folded' | 'hover' | 'open';
const ALERTS_STEPS: readonly TimelineStep<AlertsPhase>[] = [
  { at: 0, state: 'folded' },
  { at: 1100, state: 'hover' },
  { at: 1700, state: 'open' },
];

/** Five folded streams; one opens, and only that one loads. */
function AlertsHubScene({ active }: SceneProps) {
  const phase = useLoopedTimeline(ALERTS_STEPS, { active });
  const rows = [MessageSquare, Sparkles, Star, Bell, CalendarClock];

  return (
    <div className={cn(STAGE, 'justify-center')}>
      <div className="w-full max-w-[210px] space-y-1">
        {rows.map((Icon, index) => (
          <div key={index} className="space-y-1">
            <MiniSettingRow icon={Icon} highlighted={index === 1 && phase !== 'folded'} />
            {index === 1 && (
              <div
                className={cn(
                  'ml-3 space-y-1 overflow-hidden transition-all duration-500 ease-out',
                  phase === 'open' ? 'max-h-12 opacity-100' : 'max-h-0 opacity-0'
                )}
              >
                <SkeletonLine w="w-4/5" />
                <SkeletonLine w="w-3/5" />
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

type WeekPhase = 'plan' | 'ran' | 'failed' | 'waiting' | 'monday';
const WEEK_STEPS: readonly TimelineStep<WeekPhase>[] = [
  { at: 0, state: 'plan' },
  { at: 900, state: 'ran' },
  { at: 1800, state: 'failed' },
  { at: 2700, state: 'waiting' },
  { at: 3900, state: 'monday' },
];

/** The chips of the week grid: (column, row, rank) — the rank follows the hour. */
const WEEK_CHIPS = [
  { col: 4, row: 0, rank: 1, id: 'a-fri' },
  { col: 0, row: 1, rank: 2, id: 'b-mon' },
  { col: 2, row: 1, rank: 2, id: 'b-wed' },
  { col: 1, row: 2, rank: 3, id: 'c-tue' },
] as const;

/** What each cell says in each phase: the outcome of the LAST run of its slot. */
const WEEK_TONE: Record<string, Partial<Record<WeekPhase, 'ran' | 'failed' | 'waiting'>>> = {
  'b-mon': { ran: 'ran', failed: 'ran', waiting: 'ran' },
  'c-tue': { failed: 'failed', waiting: 'failed' },
  'b-wed': { waiting: 'waiting' },
};

const WEEK_TONE_CLASS = {
  ran: 'border-success bg-success text-success-foreground',
  failed: 'border-destructive bg-destructive text-destructive-foreground',
  waiting: 'border-warning bg-warning text-warning-foreground',
} as const;

/** Hours down, days across; the cells colour as the week unfolds and blank on Monday. */
function WeekGridScene({ active }: SceneProps) {
  const phase = useLoopedTimeline(WEEK_STEPS, { active });
  return (
    <div className={cn(STAGE, 'justify-center')}>
      <div className="w-full max-w-[220px]">
        <div className="mb-1 grid grid-cols-[1.25rem_repeat(7,1fr)] gap-x-0.5">
          <span />
          {Array.from({ length: 7 }, (_, day) => (
            <SkeletonLine
              key={day}
              w="w-3/4"
              className={cn('mx-auto h-1.5', day === 2 && 'bg-primary/50')}
            />
          ))}
        </div>
        {Array.from({ length: 3 }, (_, row) => (
          <div key={row} className="grid grid-cols-[1.25rem_repeat(7,1fr)] gap-x-0.5">
            <SkeletonLine w="w-3/4" className="my-auto h-1.5" />
            {Array.from({ length: 7 }, (_, col) => {
              const chip = WEEK_CHIPS.find(c => c.col === col && c.row === row);
              const tone = chip ? WEEK_TONE[chip.id]?.[phase] : undefined;
              return (
                <div
                  key={col}
                  className={cn(
                    'flex h-6 items-center justify-center border-l border-t border-border/50',
                    col === 2 && 'bg-primary/5'
                  )}
                >
                  {chip && (
                    <span
                      className={cn(
                        'inline-flex h-4 min-w-4 items-center justify-center rounded-full border px-1 text-px-9 font-semibold tabular-nums transition-colors duration-500',
                        tone ? WEEK_TONE_CLASS[tone] : 'border-border bg-background text-foreground'
                      )}
                    >
                      {chip.rank}
                    </span>
                  )}
                </div>
              );
            })}
          </div>
        ))}
      </div>
    </div>
  );
}

type PhoneChannelPhase = 'ringing' | 'talking' | 'spoken' | 'answered';
const PHONE_CHANNEL_STEPS: readonly TimelineStep<PhoneChannelPhase>[] = [
  { at: 0, state: 'ringing' },
  { at: 900, state: 'talking' },
  { at: 2200, state: 'spoken' },
  { at: 3200, state: 'answered' },
];

/**
 * LIA calls the person: the banner while it rings, then what was said lands
 * in the chat as the person's own bubble with a phone mark, then the answer.
 */
function PhoneChannelScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(PHONE_CHANNEL_STEPS, { active });
  const spoken = phase === 'spoken' || phase === 'answered';
  return (
    <div className={cn(STAGE, 'justify-end gap-1.5')}>
      <div
        className={cn(
          'flex items-center gap-1.5 self-stretch rounded-md border border-primary/30 bg-primary/5 px-2 py-1 text-px-10 transition-all duration-300',
          phase === 'ringing' || phase === 'talking'
            ? 'translate-y-0 opacity-100'
            : '-translate-y-1 opacity-0'
        )}
      >
        <Phone
          className={cn('h-3 w-3 text-primary', phase === 'ringing' && 'motion-safe:animate-pulse')}
        />
        <span className="truncate">{labels.calling}</span>
      </div>
      <MiniBubble
        side="user"
        className={cn(
          'transition-all duration-300',
          spoken ? 'translate-y-0 opacity-100' : 'translate-y-1 opacity-0'
        )}
      >
        <span className="flex items-center gap-1">
          <Phone className="h-2.5 w-2.5 shrink-0 text-primary" />
          {labels.spoken}
        </span>
      </MiniBubble>
      <MiniBubble
        side="assistant"
        className={cn(
          'transition-all duration-300',
          phase === 'answered' ? 'translate-y-0 opacity-100' : 'translate-y-1 opacity-0'
        )}
      >
        {labels.answer}
      </MiniBubble>
    </div>
  );
}

type LiveBandPhase = 'live' | 'you' | 'working' | 'lia' | 'meter';
const LIVE_BAND_STEPS: readonly TimelineStep<LiveBandPhase>[] = [
  { at: 0, state: 'live' },
  { at: 900, state: 'you' },
  { at: 1900, state: 'working' },
  { at: 3100, state: 'lia' },
  { at: 4000, state: 'meter' },
];
const LIVE_BAND_ORDER: readonly LiveBandPhase[] = ['live', 'you', 'working', 'lia', 'meter'];

/**
 * A live session: the band above the thread says you are talking with LIA,
 * the captions run, the status names the delegation while the chat works,
 * and the indicative meter of what the provider bills sits under the last
 * caption — shown, never recorded (ADR-299, ADR-300 wave 3).
 */
function LiveBandScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(LIVE_BAND_STEPS, { active });
  const reached = (step: LiveBandPhase) =>
    LIVE_BAND_ORDER.indexOf(phase) >= LIVE_BAND_ORDER.indexOf(step);
  const working = phase === 'working';
  return (
    <div className={cn(STAGE, 'justify-start gap-1.5')}>
      <div className="flex items-center gap-1.5 self-stretch rounded-md border border-primary/30 bg-primary/5 px-2 py-1 text-px-10">
        <AudioLines
          className={cn('h-3 w-3 shrink-0 text-primary', !working && 'motion-safe:animate-pulse')}
        />
        <span className="truncate font-medium text-primary">
          {working ? labels.working : labels.status}
        </span>
      </div>
      <MiniBubble
        side="user"
        className={cn(
          'transition-all duration-300',
          reached('you') ? 'translate-y-0 opacity-100' : 'translate-y-1 opacity-0'
        )}
      >
        {labels.you}
      </MiniBubble>
      <MiniBubble
        side="assistant"
        className={cn(
          'transition-all duration-300',
          reached('lia') ? 'translate-y-0 opacity-100' : 'translate-y-1 opacity-0'
        )}
      >
        {labels.lia}
      </MiniBubble>
      <div
        className={cn(
          'ml-1 border-l-2 border-primary/30 pl-2 text-px-9 text-muted-foreground transition-opacity duration-300',
          phase === 'meter' ? 'opacity-100' : 'opacity-0'
        )}
      >
        {labels.meter}
      </div>
    </div>
  );
}

type WakePhrasePhase = 'listening' | 'heard' | 'recording' | 'speaking' | 'stop';
const WAKE_PHRASE_STEPS: readonly TimelineStep<WakePhrasePhase>[] = [
  { at: 0, state: 'listening' },
  { at: 1100, state: 'heard' },
  { at: 1900, state: 'recording' },
  { at: 3200, state: 'speaking' },
  { at: 4300, state: 'stop' },
];

/**
 * The wake word (ADR-329): the badge listens for the phrase, the phrase opens
 * the recording, and while LIA reads her answer aloud « LIA, stop » cuts her voice.
 * The badge carries its « beta » mark. Resting frame: the voice cut.
 */
function WakePhraseScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(WAKE_PHRASE_STEPS, { active });
  const recording = phase === 'recording';
  const speaking = phase === 'speaking';
  return (
    <div className={cn(STAGE, 'justify-start gap-2')}>
      <div className="flex items-center gap-1.5 self-center">
        <span
          className={cn(
            'flex h-6 w-6 items-center justify-center rounded-full border transition-colors duration-300',
            recording
              ? 'border-destructive/50 bg-destructive/10'
              : 'border-primary/40 bg-primary/10'
          )}
        >
          {speaking ? (
            <AudioLines className="h-3 w-3 text-primary" />
          ) : (
            <Mic
              className={cn(
                'h-3 w-3',
                recording ? 'text-destructive' : 'text-primary',
                active && recording && 'motion-safe:animate-pulse'
              )}
            />
          )}
        </span>
        <span className="truncate text-px-10 text-muted-foreground">{labels.listening}</span>
        <MiniChip className="px-1.5 py-0">{labels.beta}</MiniChip>
      </div>
      <MiniBubble
        side="user"
        className={cn(
          'transition-all duration-300',
          phase === 'listening' ? 'translate-y-1 opacity-0' : 'translate-y-0 opacity-100'
        )}
      >
        {labels.heard}
      </MiniBubble>
      <MiniBubble
        side="user"
        className={cn(
          'transition-all duration-300',
          phase === 'stop' ? 'translate-y-0 opacity-100' : 'translate-y-1 opacity-0'
        )}
      >
        {labels.stop}
      </MiniBubble>
    </div>
  );
}

type StandbyPhase = 'live' | 'asleep' | 'tap' | 'awake';
const STANDBY_STEPS: readonly TimelineStep<StandbyPhase>[] = [
  { at: 0, state: 'live' },
  { at: 1300, state: 'asleep' },
  { at: 2900, state: 'tap' },
  { at: 3500, state: 'awake' },
];

/**
 * The live standby (ADR-329): a silence puts the session to sleep — the band
 * says nothing is billed — and a tap on « Wake up » opens a new connection.
 * One button changes role, so the cursor never moves. Resting frame: awake.
 */
function LiveStandbyScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(STANDBY_STEPS, { active });
  const asleep = phase === 'asleep' || phase === 'tap';
  return (
    <div className={cn(STAGE, 'gap-2')}>
      <div
        className={cn(
          'flex w-full max-w-[230px] items-center gap-1.5 rounded-md border px-2 py-1.5 text-px-10 transition-colors duration-500',
          asleep ? 'border-border bg-background' : 'border-primary/30 bg-primary/5'
        )}
      >
        {asleep ? (
          <Moon className="h-3 w-3 shrink-0 text-muted-foreground" />
        ) : (
          <AudioLines
            className={cn('h-3 w-3 shrink-0 text-primary', active && 'motion-safe:animate-pulse')}
          />
        )}
        <span
          className={cn(
            'min-w-0 flex-1 truncate',
            asleep ? 'text-muted-foreground' : 'text-primary'
          )}
        >
          {asleep ? labels.asleep : labels.live}
        </span>
        <MiniChip pressed={phase === 'tap'} className="px-1.5 py-0">
          {asleep ? labels.wake : <Moon className="h-2.5 w-2.5" />}
        </MiniChip>
      </div>
      <Cursor
        className={cn(
          'right-[22%] top-[52%]',
          phase === 'tap' ? 'translate-y-0 opacity-100' : 'translate-y-2 opacity-0'
        )}
      />
    </div>
  );
}

type CameraPhase = 'off' | 'tap' | 'on' | 'asleep';
const CAMERA_STEPS: readonly TimelineStep<CameraPhase>[] = [
  { at: 0, state: 'off' },
  { at: 900, state: 'tap' },
  { at: 1400, state: 'on' },
  { at: 3300, state: 'asleep' },
];

/**
 * The Live camera (ADR-299 amendment 2026-12-04): off at every start, it opens
 * at one press, and a preview with a red dot says that LIA sees it; when the
 * session goes on standby the camera goes with it. Resting frame: on standby,
 * the camera off.
 */
function CameraWitnessScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(CAMERA_STEPS, { active });
  const on = phase === 'on';
  const asleep = phase === 'asleep';
  return (
    <div className={cn(STAGE, 'gap-2')}>
      <div
        className={cn(
          'relative flex h-12 w-20 items-center justify-center rounded-md border border-border bg-background shadow-sm transition-opacity duration-500',
          on ? 'opacity-100' : 'opacity-0'
        )}
      >
        <Users className="h-5 w-5 text-muted-foreground" />
        <span
          className={cn(
            'absolute left-1 top-1 h-1.5 w-1.5 rounded-full bg-destructive',
            on && active && 'motion-safe:animate-pulse'
          )}
        />
      </div>
      <div
        className={cn(
          'flex w-full max-w-[230px] items-center gap-1.5 rounded-md border px-2 py-1.5 text-px-10 transition-colors duration-500',
          asleep ? 'border-border bg-background' : 'border-primary/30 bg-primary/5'
        )}
      >
        {asleep ? (
          <Moon className="h-3 w-3 shrink-0 text-muted-foreground" />
        ) : (
          <AudioLines className="h-3 w-3 shrink-0 text-primary" />
        )}
        <span
          className={cn(
            'min-w-0 flex-1 truncate',
            asleep ? 'text-muted-foreground' : 'text-primary'
          )}
        >
          {asleep ? labels.asleep : on ? labels.sees : labels.show}
        </span>
        <MiniChip pressed={phase === 'tap' || on} className="px-1.5 py-0">
          <Camera className="h-2.5 w-2.5" />
        </MiniChip>
      </div>
      <Cursor
        className={cn(
          'right-[22%] top-[64%]',
          phase === 'tap' ? 'translate-y-0 opacity-100' : 'translate-y-2 opacity-0'
        )}
      />
    </div>
  );
}

type RhythmPhase = 'none' | 'first' | 'second' | 'third' | 'fourth';
const RHYTHM_STEPS: readonly TimelineStep<RhythmPhase>[] = [
  { at: 0, state: 'none' },
  { at: 600, state: 'first' },
  { at: 1400, state: 'second' },
  { at: 1900, state: 'third' },
  { at: 2400, state: 'fourth' },
];
const RHYTHM_ORDER: readonly RhythmPhase[] = ['none', 'first', 'second', 'third', 'fourth'];

/** Cost bar of each message: frequent pays the first one, occasional stays level. */
const RHYTHM_BARS = {
  frequent: ['h-12', 'h-3', 'h-3', 'h-3'],
  occasional: ['h-7', 'h-7', 'h-7', 'h-7'],
} as const;

/**
 * The exchange rhythm (ADR-311): the same four messages under both choices.
 * Frequent exchanges pay a heavier first message, then far lighter ones (what
 * was already sent is billed at the provider's reduced rate); occasional
 * exchanges cost about the same each time. The bars rise message by message,
 * side by side, and the resting frame shows both series complete.
 */
function ExchangeRhythmScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(RHYTHM_STEPS, { active });
  const sent = RHYTHM_ORDER.indexOf(phase);
  return (
    <div className={cn(STAGE, 'justify-center gap-2')}>
      <div className="grid w-full max-w-[220px] grid-cols-2 gap-3">
        {(['frequent', 'occasional'] as const).map(rhythm => (
          <div key={rhythm} className="flex flex-col items-center gap-1.5">
            <span className="truncate text-px-10 font-medium text-foreground/80">
              {labels[rhythm]}
            </span>
            <div className="flex h-14 w-full items-end justify-center gap-1.5 border-b border-border">
              {RHYTHM_BARS[rhythm].map((height, index) => (
                <span
                  key={index}
                  className={cn(
                    'w-3 rounded-t-sm bg-primary/70 transition-all duration-500 ease-out motion-reduce:transition-none',
                    index < sent ? cn(height, 'opacity-100') : 'h-0 opacity-0'
                  )}
                />
              ))}
            </div>
          </div>
        ))}
      </div>
      <span className="text-px-9 text-muted-foreground">{labels.cost}</span>
    </div>
  );
}

type RadioPhase = 'news' | 'day' | 'source' | 'timer';
const RADIO_STEPS: readonly TimelineStep<RadioPhase>[] = [
  { at: 0, state: 'news' },
  { at: 1000, state: 'day' },
  { at: 2200, state: 'source' },
  { at: 3400, state: 'timer' },
];

/** A listening session moves from public news to the person's day and signs off. */
function RadioCompanionScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(RADIO_STEPS, { active });
  const order: readonly RadioPhase[] = ['news', 'day', 'source', 'timer'];
  return (
    <div className={cn(STAGE, 'justify-center gap-2')}>
      <div className="flex items-center gap-2 rounded-full border border-primary/30 bg-primary/5 px-3 py-1.5 text-primary">
        <RadioSet className="h-4 w-4 motion-safe:animate-pulse" aria-hidden="true" />
        <span className="text-px-10 font-semibold">{labels[phase]}</span>
      </div>
      <div className="flex items-end gap-1" aria-hidden="true">
        {[2, 4, 3, 5, 2, 4, 3].map((height, index) => (
          <span
            key={index}
            className={cn(
              'w-1 rounded-full bg-primary/60 transition-all duration-500 motion-reduce:transition-none',
              index <= order.indexOf(phase) + 2 ? 'opacity-100' : 'opacity-30'
            )}
            style={{ height: `${height * 3}px` }}
          />
        ))}
      </div>
    </div>
  );
}

type DuckPhase = 'music' | 'voice' | 'back';
const DUCK_STEPS: readonly TimelineStep<DuckPhase>[] = [
  { at: 0, state: 'music' },
  { at: 1100, state: 'voice' },
  { at: 3000, state: 'back' },
];

/** The voice's level bars while it speaks. */
const DUCK_VOICE_BARS = ['h-3', 'h-5', 'h-2', 'h-4', 'h-3.5', 'h-5', 'h-2.5'] as const;
/** The music's bars at full level, in px (the row is 24 px tall). */
const DUCK_MUSIC_BARS = [15, 21, 12, 24, 18, 13, 22, 16] as const;
/** The share of its height a music bar keeps under a voice. */
const DUCKED_SHARE = 0.3;

/**
 * The music makes way: the station's music dips quickly before a voice speaks,
 * so no first word is covered, and comes back up slowly once it has finished.
 */
function MusicMakesWayScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(DUCK_STEPS, { active });
  const speaking = phase === 'voice';
  return (
    <div className={cn(STAGE, 'justify-center gap-2')}>
      <div className="flex w-full max-w-[200px] items-center gap-3">
        <Mic
          className={cn(
            'h-3.5 w-3.5 shrink-0 transition-colors duration-300',
            speaking ? 'text-primary' : 'text-muted-foreground'
          )}
        />
        <span className="flex h-6 flex-1 items-end justify-between" aria-hidden="true">
          {DUCK_VOICE_BARS.map((bar, index) => (
            <span
              key={index}
              className={cn(
                'w-1.5 rounded-full bg-primary/70 transition-all duration-300 motion-reduce:transition-none',
                speaking ? bar : 'h-0.5 opacity-30',
                speaking && active && 'motion-safe:animate-pulse'
              )}
            />
          ))}
        </span>
        <span className="w-14 shrink-0 truncate text-px-9 text-muted-foreground">
          {labels.voice}
        </span>
      </div>
      <div className="flex w-full max-w-[200px] items-center gap-3">
        <Music className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
        <span className="flex h-6 flex-1 items-end justify-between" aria-hidden="true">
          {DUCK_MUSIC_BARS.map((height, index) => (
            <span
              key={index}
              className={cn(
                'w-1.5 rounded-full bg-muted-foreground/50 transition-all ease-out motion-reduce:transition-none',
                // Down fast before the first word, back up slowly after the last.
                speaking ? 'duration-300' : 'duration-1000'
              )}
              style={{ height: `${speaking ? Math.round(height * DUCKED_SHARE) : height}px` }}
            />
          ))}
        </span>
        <span className="w-14 shrink-0 truncate text-px-9 text-muted-foreground">
          {labels.music}
        </span>
      </div>
    </div>
  );
}

type ReactionPhase = 'news' | 'debate' | 'reaction';
const REACTION_STEPS: readonly TimelineStep<ReactionPhase>[] = [
  { at: 0, state: 'news' },
  { at: 1200, state: 'debate' },
  { at: 2000, state: 'reaction' },
];

/**
 * Voices that react: a line of the news is read plainly, while in a debate a
 * commentator may open a reply with a chuckle — never on a line of the news.
 */
function VoicesReactScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(REACTION_STEPS, { active });
  const debating = phase !== 'news';
  const reacting = phase === 'reaction';
  return (
    <div className={cn(STAGE, 'items-stretch justify-center gap-2')}>
      <div className="flex items-center gap-2">
        <RadioSet className="h-3 w-3 shrink-0 text-muted-foreground" />
        <span className="w-16 shrink-0 truncate text-px-9 text-muted-foreground">
          {labels.news}
        </span>
        <SkeletonLine w="w-3/5" />
      </div>
      <div
        className={cn(
          'flex items-center gap-2 transition-opacity duration-300 motion-reduce:transition-none',
          debating ? 'opacity-100' : 'opacity-30'
        )}
      >
        <Mic
          className={cn(
            'h-3 w-3 shrink-0 transition-colors duration-300',
            debating ? 'text-primary' : 'text-muted-foreground'
          )}
        />
        <span className="w-16 shrink-0 truncate text-px-9 text-muted-foreground">
          {labels.debate}
        </span>
        <span
          className={cn(
            'flex shrink-0 items-center gap-1 rounded-full border border-primary/40 bg-primary/5 px-1.5 py-0.5 text-px-9 text-primary transition-all duration-300 motion-reduce:transition-none',
            reacting ? 'scale-100 opacity-100' : 'scale-75 opacity-0'
          )}
        >
          <Smile className="h-2.5 w-2.5" aria-hidden="true" />
          {labels.chuckle}
        </span>
        <SkeletonLine w="w-1/4" />
      </div>
    </div>
  );
}

type DayPhase = 'day' | 'morning' | 'afternoon' | 'live';
const DAY_STEPS: readonly TimelineStep<DayPhase>[] = [
  { at: 0, state: 'day' },
  { at: 800, state: 'morning' },
  { at: 1700, state: 'afternoon' },
  { at: 2600, state: 'live' },
];

/**
 * Your day on a timeline: meetings and calls grouped by local day and by part
 * of day, each with a start and an end — and a live badge while one runs.
 */
function DayTimelineScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(DAY_STEPS, { active });
  const morning = phase !== 'day';
  const afternoon = phase === 'afternoon' || phase === 'live';
  return (
    <div className={cn(STAGE, 'justify-center')}>
      <div className="flex w-full max-w-[220px] gap-2">
        <div className="flex h-10 w-9 shrink-0 flex-col items-center justify-center rounded-md border border-primary/40 bg-primary/10">
          <CalendarDays className="h-3 w-3 text-primary" />
          <SkeletonLine w="w-5" className="mt-1" />
        </div>
        <div className="min-w-0 flex-1 space-y-1.5 border-l border-border pl-2">
          <div
            className={cn(
              'space-y-1 transition-opacity duration-500',
              morning ? 'opacity-100' : 'opacity-0'
            )}
          >
            <span className="flex items-center gap-1 text-px-9 font-medium text-muted-foreground">
              <Sunrise className="h-2.5 w-2.5" />
              {labels.morning}
            </span>
            <SkeletonLine w="w-4/5" />
          </div>
          <div
            className={cn(
              'space-y-1 transition-opacity duration-500',
              afternoon ? 'opacity-100' : 'opacity-0'
            )}
          >
            <span className="flex items-center gap-1 text-px-9 font-medium text-muted-foreground">
              <Sun className="h-2.5 w-2.5" />
              {labels.afternoon}
            </span>
            <div className="flex items-center gap-1.5">
              <SkeletonLine w="w-3/5" />
              <span
                className={cn(
                  'inline-flex items-center gap-1 rounded-full border border-primary/40 px-1.5 text-px-8 text-primary transition-opacity duration-300',
                  phase === 'live' ? 'opacity-100' : 'opacity-0'
                )}
              >
                <Loader2 className={cn('h-2 w-2', phase === 'live' && active && 'animate-spin')} />
                {labels.live}
              </span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

type VoicesPhase = 'all' | 'toggle' | 'narrowed' | 'kept';
const VOICES_STEPS: readonly TimelineStep<VoicesPhase>[] = [
  { at: 0, state: 'all' },
  { at: 1000, state: 'toggle' },
  { at: 1600, state: 'narrowed' },
  { at: 2800, state: 'kept' },
];

/** Voice rows of the picker: the two of the person's language stay. */
const VOICE_ROWS = [
  { key: 'female', stays: true },
  { key: 'foreign-a', stays: false },
  { key: 'male', stays: true },
  { key: 'foreign-b', stays: false },
] as const;

/**
 * The voices of your language: one switch narrows every voice list to your
 * language and the multilingual voices, and never hides the voice you chose.
 */
function VoicesInLanguageScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(VOICES_STEPS, { active });
  const narrowed = phase === 'narrowed' || phase === 'kept';
  return (
    <div className={cn(STAGE, 'justify-center')}>
      <div className="w-full max-w-[210px] space-y-1">
        <MiniSettingRow
          icon={phase === 'all' ? ToggleLeft : ToggleRight}
          label={labels.only_mine}
          highlighted={phase === 'toggle'}
          iconClassName={phase === 'all' ? 'text-muted-foreground' : 'text-primary'}
        />
        {VOICE_ROWS.map(row => (
          <div
            key={row.key}
            className={cn(
              'flex items-center gap-1.5 overflow-hidden rounded-md border border-border bg-background px-2 transition-all duration-500',
              narrowed && !row.stays
                ? 'max-h-0 border-transparent py-0 opacity-0'
                : 'max-h-7 py-1 opacity-100',
              phase === 'kept' && row.key === 'female' && 'ring-2 ring-primary/50'
            )}
          >
            <Volume2 className="h-2.5 w-2.5 shrink-0 text-muted-foreground" />
            {row.stays ? (
              <span className="truncate text-px-9 text-foreground/80">{labels[row.key]}</span>
            ) : (
              <SkeletonLine w="w-1/2" />
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

type SamplePhase = 'list' | 'pick' | 'playing' | 'rest';
const SAMPLE_STEPS: readonly TimelineStep<SamplePhase>[] = [
  { at: 0, state: 'list' },
  { at: 900, state: 'pick' },
  { at: 1400, state: 'playing' },
  { at: 3600, state: 'rest' },
];

/** The voices of the picker; the middle one is chosen, then heard. */
const SAMPLE_VOICES = ['warm', 'bright', 'calm'] as const;
const SAMPLE_CHOSEN = 'bright';
/** Bar heights of the sample being played, a still waveform once it ends. */
const SAMPLE_BARS = [
  'h-1.5 [animation-delay:0ms]',
  'h-3 [animation-delay:90ms]',
  'h-2 [animation-delay:180ms]',
  'h-3.5 [animation-delay:270ms]',
  'h-2.5 [animation-delay:360ms]',
  'h-1.5 [animation-delay:450ms]',
  'h-3 [animation-delay:540ms]',
] as const;

/**
 * Hear it before you keep it: choosing a voice plays a short sample of it at
 * once, with one control to stop it or play it again.
 */
function VoiceSampleScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(SAMPLE_STEPS, { active });
  const chosen = phase !== 'list';
  const playing = phase === 'playing';
  return (
    <div className={cn(STAGE, 'justify-center')}>
      <div className="w-full max-w-[210px] space-y-1">
        {SAMPLE_VOICES.map(voice => (
          <div
            key={voice}
            className={cn(
              'flex items-center gap-1.5 rounded-md border border-border bg-background px-2 py-1 transition-all duration-300',
              chosen && voice === SAMPLE_CHOSEN && 'ring-2 ring-primary/50'
            )}
          >
            <Volume2
              className={cn(
                'h-2.5 w-2.5 shrink-0',
                chosen && voice === SAMPLE_CHOSEN ? 'text-primary' : 'text-muted-foreground'
              )}
            />
            <span className="truncate text-px-9 text-foreground/80">{labels[voice]}</span>
          </div>
        ))}
        <div
          className={cn(
            'flex items-center gap-1.5 overflow-hidden rounded-md bg-primary/10 px-2 transition-all duration-500',
            chosen ? 'max-h-7 py-1 opacity-100' : 'max-h-0 py-0 opacity-0'
          )}
        >
          {playing ? (
            <Square className="h-2.5 w-2.5 shrink-0 fill-primary text-primary" />
          ) : (
            <Play className="h-2.5 w-2.5 shrink-0 text-primary" />
          )}
          <span className="flex h-3.5 items-end gap-px" aria-hidden="true">
            {SAMPLE_BARS.map((bar, index) => (
              <span
                key={index}
                className={cn(
                  'w-0.5 rounded-full bg-primary/70 transition-all duration-300',
                  playing ? bar : 'h-1',
                  playing && active && 'motion-safe:animate-pulse'
                )}
              />
            ))}
          </span>
          <span className="truncate text-px-8 text-muted-foreground">
            {labels[playing ? 'playing' : 'replay']}
          </span>
        </div>
      </div>
    </div>
  );
}

type DocPhase = 'icons' | 'near' | 'pages' | 'rest';
const DOC_STEPS: readonly TimelineStep<DocPhase>[] = [
  { at: 0, state: 'icons' },
  { at: 900, state: 'near' },
  { at: 1700, state: 'pages' },
  { at: 3000, state: 'rest' },
];

/** The two gallery cards: a PDF draws a page, a text file an excerpt. */
const DOC_CARDS = [
  { key: 'pdf', excerpt: false },
  { key: 'excerpt', excerpt: true },
] as const;

/**
 * Documents show their first page: in the gallery a PDF draws its real first
 * page and a text or Office file an excerpt labelled as such, loaded only when
 * the card nears the screen.
 */
function DocumentFirstPageScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(DOC_STEPS, { active });
  const shown = phase === 'pages' || phase === 'rest';
  return (
    <div className={cn(STAGE, 'flex-row items-center justify-center gap-3')}>
      {DOC_CARDS.map(doc => (
        <div
          key={doc.key}
          className="flex h-24 w-20 flex-col overflow-hidden rounded-lg border border-border bg-background shadow-sm"
        >
          <div className="relative flex flex-1 items-center justify-center bg-muted/30 p-1.5">
            <FileText
              className={cn(
                'absolute h-5 w-5 text-muted-foreground transition-opacity duration-500',
                shown ? 'opacity-0' : 'opacity-100',
                phase === 'near' && active && 'animate-pulse'
              )}
            />
            <div
              className={cn(
                'h-full w-full space-y-1 rounded-sm bg-background p-1 transition-opacity duration-500',
                shown ? 'opacity-100' : 'opacity-0'
              )}
            >
              {!doc.excerpt && <div className="h-2 w-3/4 rounded-sm bg-primary/30" />}
              <SkeletonLine w="w-full" className="h-1" />
              <SkeletonLine w="w-4/5" className="h-1" />
              <SkeletonLine w="w-full" className="h-1" />
              <SkeletonLine w="w-2/3" className="h-1" />
            </div>
          </div>
          <span className="truncate border-t border-border px-1.5 py-0.5 text-px-8 text-muted-foreground">
            {labels[doc.key]}
          </span>
        </div>
      ))}
    </div>
  );
}

type NoticePhase = 'quiet' | 'arrived';
const NOTICE_STEPS: readonly TimelineStep<NoticePhase>[] = [
  { at: 0, state: 'quiet' },
  { at: 900, state: 'arrived' },
];

/**
 * A new SMS (ADR-357, amendment 2026-10-21): inside LIA the notice names the
 * sender in bold and shows the text under it; the phone's own notification
 * stays content-free.
 */
function SenderNoticeScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(NOTICE_STEPS, { active });
  const arrived = phase === 'arrived';
  return (
    <div className={cn(STAGE, 'flex-row items-center justify-center gap-3')}>
      <div className="relative h-24 w-36 overflow-hidden rounded-lg border border-border bg-background p-1.5">
        <SkeletonLine w="w-2/3" />
        <SkeletonLine w="mt-1.5 w-1/2" />
        <div
          className={cn(
            'absolute inset-x-1.5 top-1.5 rounded-md border border-border bg-background px-2 py-1 shadow-sm transition-all duration-500 ease-out',
            arrived ? 'translate-y-0 opacity-100' : '-translate-y-3 opacity-0'
          )}
        >
          <span className="flex items-center gap-1 text-px-10 font-semibold text-foreground">
            <MessageSquare className="h-3 w-3 shrink-0 text-primary" />
            {labels.sender}
          </span>
          <span className="block truncate text-px-9 text-muted-foreground">{labels.message}</span>
        </div>
      </div>
      <PhoneFrame>
        <div
          className={cn(
            'rounded-md border border-border bg-muted/60 px-1 py-0.5 text-px-8 leading-tight text-muted-foreground transition-opacity duration-500',
            arrived ? 'opacity-100' : 'opacity-0'
          )}
        >
          {labels.new_sms}
        </div>
      </PhoneFrame>
    </div>
  );
}

type HandoverPhase = 'created' | 'to_lia' | 'back';
const HANDOVER_STEPS: readonly TimelineStep<HandoverPhase>[] = [
  { at: 0, state: 'created' },
  { at: 900, state: 'to_lia' },
  { at: 2100, state: 'back' },
];

/** A ticket's history names both ends of each hand-over: me to LIA, then LIA back to me. */
function HandoverTrailScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(HANDOVER_STEPS, { active });
  const rows = [
    { shown: phase !== 'created', from: labels.me, to: labels.lia },
    { shown: phase === 'back', from: labels.lia, to: labels.me },
  ];
  return (
    <div className={cn(STAGE, 'justify-center gap-1.5')}>
      <div className="flex w-full max-w-[210px] items-center rounded-md border border-border bg-background px-2 py-1.5">
        <SkeletonLine w="w-2/3" />
      </div>
      {rows.map((row, i) => (
        <div
          key={i}
          className={cn(
            'flex w-full max-w-[210px] items-center gap-1.5 rounded-md border border-border bg-background px-2 py-1 text-px-10 transition-all duration-500 ease-out motion-reduce:transition-none',
            row.shown ? 'translate-y-0 opacity-100' : 'translate-y-1 opacity-0'
          )}
        >
          <History className="h-3 w-3 shrink-0 text-muted-foreground" />
          <span className="truncate text-muted-foreground">{labels.held_by}</span>
          <span className="font-medium text-foreground">{row.from}</span>
          <ArrowRight className="h-3 w-3 shrink-0 text-primary" />
          <span className="font-medium text-foreground">{row.to}</span>
        </div>
      ))}
    </div>
  );
}

type DragWithGuestsPhase = 'slot' | 'dragged' | 'editor';
const DRAG_WITH_GUESTS_STEPS: readonly TimelineStep<DragWithGuestsPhase>[] = [
  { at: 0, state: 'slot' },
  { at: 900, state: 'dragged' },
  { at: 1700, state: 'editor' },
];

/**
 * An event with guests dragged to a new time opens its editor there: nobody is
 * told by a slip of the mouse, and nothing leaves before « Save ».
 */
function DragWithGuestsScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(DRAG_WITH_GUESTS_STEPS, { active });
  return (
    <div className={cn(STAGE, 'flex-row items-stretch justify-center gap-2 py-3')}>
      <div className="relative w-24 rounded-md border border-border bg-background">
        <span
          className={cn(
            'absolute inset-x-1 flex h-6 items-center gap-1 rounded-sm bg-primary/15 px-1 transition-[top] duration-500 motion-reduce:transition-none',
            phase === 'slot' ? 'top-[12%]' : 'top-[60%]'
          )}
        >
          <Users className="h-3 w-3 shrink-0 text-primary" aria-hidden="true" />
          <SkeletonLine w="w-1/2" className="h-1" />
        </span>
      </div>
      <div
        className={cn(
          'flex w-32 flex-col justify-center gap-1.5 rounded-md border border-border bg-background p-1.5 shadow-sm transition-opacity duration-300 motion-reduce:transition-none',
          phase === 'editor' ? 'opacity-100' : 'opacity-0'
        )}
      >
        <span className="flex items-start gap-1 text-px-9 font-medium leading-tight text-foreground/80">
          <Check className="h-3 w-3 shrink-0 text-primary" aria-hidden="true" />
          {labels.notify}
        </span>
        <span className="self-end rounded-md bg-primary px-1.5 py-0.5 text-px-9 font-medium text-primary-foreground">
          {labels.save}
        </span>
      </div>
    </div>
  );
}

type FirstLookPhase = 'list' | 'opened' | 'still_unread';
const FIRST_LOOK_STEPS: readonly TimelineStep<FirstLookPhase>[] = [
  { at: 0, state: 'list' },
  { at: 1000, state: 'opened' },
  { at: 2100, state: 'still_unread' },
];

/**
 * A large screen opens the mailbox on the newest message and leaves its dot: the resting frame
 * says it is still unread, whatever the reader shows.
 */
function QuietFirstLookScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(FIRST_LOOK_STEPS, { active });
  const opened = phase !== 'list';
  return (
    <div className={cn(STAGE, 'flex-row gap-2')}>
      <div className="w-24 shrink-0 space-y-1">
        {[0, 1, 2].map(row => (
          <div
            key={row}
            className={cn(
              'flex items-center gap-1.5 rounded-md border border-border bg-background px-1.5 py-1.5 transition-shadow duration-300 motion-reduce:transition-none',
              row === 0 && opened && 'ring-2 ring-primary/60'
            )}
          >
            <span className={cn('h-1.5 w-1.5 shrink-0 rounded-full', row === 0 && 'bg-primary')} />
            <SkeletonLine w={row === 0 ? 'w-full' : 'w-2/3'} />
          </div>
        ))}
      </div>
      <div
        className={cn(
          'flex h-24 min-w-0 flex-1 flex-col gap-1.5 rounded-md border border-border bg-background p-2 shadow-sm transition-opacity duration-500 motion-reduce:transition-none',
          opened ? 'opacity-100' : 'opacity-0'
        )}
      >
        <SkeletonLine w="w-2/3" />
        <SkeletonLine w="w-full" />
        <SkeletonLine w="w-5/6" />
        <span
          className={cn(
            'mt-auto self-start rounded-full border border-primary/40 bg-primary/10 px-1.5 py-0.5 text-px-8 font-medium text-primary transition-opacity duration-300 motion-reduce:transition-none',
            phase === 'still_unread' ? 'opacity-100' : 'opacity-0'
          )}
        >
          {labels.unread}
        </span>
      </div>
    </div>
  );
}

type HealthDialsPhase = 'empty' | 'today' | 'average';
const HEALTH_DIALS_STEPS: readonly TimelineStep<HealthDialsPhase>[] = [
  { at: 0, state: 'empty' },
  { at: 900, state: 'today' },
  { at: 2000, state: 'average' },
];

/**
 * The home page's own dials, not a drawing of them: a day nothing was read lights nothing, then
 * today's band and mark come up, then the notch of the average. The resting frame holds all three.
 */
function HealthDialsScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(HEALTH_DIALS_STEPS, { active });
  const read = phase !== 'empty';
  const averaged = phase === 'average';
  return (
    <div className={cn(STAGE, 'flex-row gap-5')}>
      <div className="w-20">
        <HealthDial kind="steps" today={read ? 7400 : null} average={averaged ? 6200 : null}>
          <span className="text-px-10 font-semibold text-foreground/80">
            {read ? labels.steps : '—'}
          </span>
        </HealthDial>
      </div>
      <div className="w-20">
        <HealthDial kind="heart_rate" today={read ? 64 : null} average={averaged ? 72 : null}>
          <span className="text-px-10 font-semibold text-foreground/80">
            {read ? labels.pulse : '—'}
          </span>
        </HealthDial>
      </div>
    </div>
  );
}

type TicketLanesPhase = 'unfiled' | 'moving' | 'filed';
const TICKET_LANES_STEPS: readonly TimelineStep<TicketLanesPhase>[] = [
  { at: 0, state: 'unfiled' },
  { at: 1300, state: 'moving' },
  { at: 2100, state: 'filed' },
];

/** One lane of the board: its category, then the tickets it holds. */
function BoardLane({
  name,
  highlighted,
  children,
}: {
  name: string;
  highlighted?: boolean;
  children: ReactNode;
}) {
  return (
    <div
      className={cn(
        'flex flex-col gap-1 rounded-md border bg-background px-2 py-1 transition-colors duration-300 motion-reduce:transition-none',
        highlighted ? 'border-primary/50' : 'border-border'
      )}
    >
      <span className="truncate text-px-9 font-semibold text-muted-foreground">{name}</span>
      <div className="flex h-5 items-center gap-1">{children}</div>
    </div>
  );
}

/** The ticket the scene files: the only named one of the board. */
function LaneTicket({ label, lifted }: { label: string; lifted?: boolean }) {
  return (
    <span
      className={cn(
        'inline-flex max-w-full items-center rounded border border-primary/30 bg-primary/10 px-1.5 py-0.5 text-px-9 text-foreground transition-transform duration-500 motion-reduce:transition-none',
        // A lift, never a fade: the page is scanned for contrast while its
        // scenes move, and a held half-opacity is a frame that fails.
        lifted && '-translate-y-3 shadow-sm'
      )}
    >
      <span className="truncate">{label}</span>
    </span>
  );
}

/**
 * A ticket leaves « To categorize » for the lane of its category. The resting
 * frame is the ticket filed, the lane it left still there for the rest.
 */
function TicketLanesScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(TICKET_LANES_STEPS, { active });
  const filed = phase === 'filed';
  return (
    <div className={STAGE}>
      <div className="flex w-full max-w-[220px] flex-col gap-1.5">
        <BoardLane name={labels.lane} highlighted={phase !== 'unfiled'}>
          <SkeletonLine w="w-10" />
          {filed && <LaneTicket label={labels.ticket} />}
        </BoardLane>
        <BoardLane name={labels.unfiled}>
          {filed ? (
            <SkeletonLine w="w-8" />
          ) : (
            <LaneTicket label={labels.ticket} lifted={phase === 'moving'} />
          )}
        </BoardLane>
      </div>
    </div>
  );
}

type TickPhase = 'list' | 'press' | 'ticked' | 'settled';
const TICK_STEPS: readonly TimelineStep<TickPhase>[] = [
  { at: 0, state: 'list' },
  { at: 800, state: 'press' },
  { at: 1300, state: 'ticked' },
  { at: 2700, state: 'settled' },
];

/** A task row of the scene, its words a skeleton line. */
function TickSkeletonRow() {
  return (
    <div className="flex items-center gap-1.5 rounded-md border border-border bg-background px-2 py-1">
      <Circle className="h-3 w-3 shrink-0 text-muted-foreground" aria-hidden="true" />
      <SkeletonLine w="w-20" />
    </div>
  );
}

/** A ticked task is marked where it stands, the keyboard on it; the re-read moves it. */
function TickInPlaceScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(TICK_STEPS, { active });
  const ticked = phase === 'ticked' || phase === 'settled';
  const settled = phase === 'settled';
  const row = (
    <div
      className={cn(
        'flex items-center gap-1.5 rounded-md border bg-background px-2 py-1 transition-all duration-300 motion-reduce:transition-none',
        ticked && !settled ? 'border-primary ring-2 ring-primary/40' : 'border-border'
      )}
    >
      {ticked ? (
        <CheckCircle2 className="h-3 w-3 shrink-0 text-primary" aria-hidden="true" />
      ) : (
        <Circle className="h-3 w-3 shrink-0 text-muted-foreground" aria-hidden="true" />
      )}
      <span
        className={cn(
          'truncate text-px-10',
          ticked ? 'text-muted-foreground line-through' : 'text-foreground/80'
        )}
      >
        {labels.task}
      </span>
    </div>
  );
  return (
    <div className={cn(STAGE, 'justify-center')}>
      <div className="flex w-full max-w-[14rem] flex-col gap-1">
        <TickSkeletonRow />
        {!settled && row}
        <TickSkeletonRow />
        {settled && (
          <>
            <span className="mt-1 text-px-9 font-semibold text-muted-foreground">
              {labels.done}
            </span>
            {row}
          </>
        )}
      </div>
      <Cursor
        className={cn(
          phase === 'press' ? 'left-[30%] top-[44%] opacity-100' : 'left-[46%] top-[78%] opacity-0'
        )}
      />
    </div>
  );
}

type SlidePhase = 'rest' | 'touch' | 'slide' | 'armed' | 'gone';
const SLIDE_STEPS: readonly TimelineStep<SlidePhase>[] = [
  { at: 0, state: 'rest' },
  { at: 700, state: 'touch' },
  { at: 1100, state: 'slide' },
  { at: 1700, state: 'armed' },
  { at: 2300, state: 'gone' },
];

/** Where the slid row stands in each phase: armed past a third of its width, then away. */
const SLIDE_OFFSET: Record<SlidePhase, string> = {
  rest: '0%',
  touch: '0%',
  slide: '-24%',
  armed: '-44%',
  gone: '-110%',
};

function SlideRow({ text }: { text: string }) {
  return (
    <div className="flex items-center gap-1.5 rounded-md border border-border bg-background px-2 py-1">
      <Mail className="h-3 w-3 shrink-0 text-muted-foreground" aria-hidden="true" />
      <span className="truncate text-px-10 text-foreground/80">{text}</span>
    </div>
  );
}

/**
 * Slide to delete (ADR-369 amendment 2026-12-05 (b)): a finger slides the middle row aside over
 * the bin, which grows once the slide is past a third of the row; released there, the row leaves
 * the way it went and the list closes up, saying where it went. Resting frame: the list after.
 */
function SlideToDeleteScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(SLIDE_STEPS, { active });
  const gone = phase === 'gone';
  const touching = phase === 'touch' || phase === 'slide' || phase === 'armed';
  return (
    <div className={cn(STAGE, 'justify-center')}>
      <div className="flex w-full max-w-[14rem] flex-col gap-1">
        <SlideRow text={labels.quote} />
        <div
          className={cn(
            'relative overflow-hidden rounded-md transition-all duration-300 motion-reduce:transition-none',
            gone ? 'max-h-0 opacity-0' : 'max-h-8 opacity-100'
          )}
        >
          <div className="absolute inset-0 flex items-center justify-end rounded-md bg-destructive px-2 text-destructive-foreground">
            <MonochromeIcons>
              <Trash2
                className={cn(
                  'h-3 w-3 transition-transform duration-200',
                  phase === 'armed' && 'scale-150'
                )}
                aria-hidden="true"
              />
            </MonochromeIcons>
          </div>
          <div
            className="relative transition-transform duration-500 ease-out motion-reduce:transition-none"
            style={{ transform: `translateX(${SLIDE_OFFSET[phase]})` }}
          >
            <SlideRow text={labels.newsletter} />
            <span
              className={cn(
                'absolute right-4 top-1/2 h-4 w-4 -translate-y-1/2 rounded-full bg-foreground/25 ring-2 ring-background transition-opacity duration-300',
                touching ? 'opacity-100' : 'opacity-0'
              )}
            />
          </div>
        </div>
        <SlideRow text={labels.lunch} />
        <span
          className={cn(
            'mt-1 self-center text-px-9 font-medium text-muted-foreground transition-opacity duration-300',
            gone ? 'opacity-100' : 'opacity-0'
          )}
        >
          {labels.trashed}
        </span>
      </div>
    </div>
  );
}

type NowPhase = 'away' | 'open' | 'scrolled' | 'back';
const NOW_STEPS: readonly TimelineStep<NowPhase>[] = [
  { at: 0, state: 'away' },
  { at: 900, state: 'open' },
  { at: 2200, state: 'scrolled' },
  { at: 3400, state: 'back' },
];

/** The days of the strip, today among them; how many columns the strip has slid by. */
const NOW_DAYS = 9;
const NOW_TODAY = 5;
const NOW_SHIFT: Record<NowPhase, number> = { away: 0, open: 5, scrolled: 6.5, back: 5 };

/**
 * The week opens on now (ADR-369 amendment 2026-12-05 (d)): the grid lands on today's column and
 * the line of « now »; the days then slide sideways while the hours stay pinned at the edge, and
 * the grid comes back to today. Resting frame: today and now in view.
 */
function WeekOpensNowScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(NOW_STEPS, { active });
  const onNow = phase !== 'away';
  return (
    <div className={cn(STAGE, 'justify-center')}>
      <div className="relative w-full max-w-[220px] overflow-hidden rounded-md border border-border bg-background">
        <div className="relative ml-7 overflow-hidden">
          <div
            className="flex transition-transform duration-700 ease-out motion-reduce:transition-none"
            style={{ transform: `translateX(-${NOW_SHIFT[phase] * 2.5}rem)` }}
          >
            {Array.from({ length: NOW_DAYS }, (_, day) => (
              <div
                key={day}
                className={cn(
                  'w-10 shrink-0 border-l border-border/60',
                  day === NOW_TODAY && 'bg-primary/5'
                )}
              >
                <div className="flex h-4 items-center justify-center border-b border-border/60 px-0.5">
                  {day === NOW_TODAY ? (
                    <span className="truncate text-px-9 font-semibold text-primary">
                      {labels.today}
                    </span>
                  ) : (
                    <SkeletonLine w="w-5" className="h-1" />
                  )}
                </div>
                {Array.from({ length: 3 }, (_, row) => (
                  <div key={row} className="h-6 border-b border-border/40" />
                ))}
              </div>
            ))}
          </div>
          <div
            className={cn(
              'pointer-events-none absolute inset-x-0 top-[2.9rem] h-px bg-destructive transition-opacity duration-500',
              onNow ? 'opacity-100' : 'opacity-0'
            )}
          />
          <span
            className={cn(
              'absolute left-1 top-[2.4rem] max-w-[5rem] truncate rounded bg-destructive px-1 text-px-9 font-semibold leading-tight text-destructive-foreground transition-opacity duration-500',
              onNow ? 'opacity-100' : 'opacity-0'
            )}
          >
            {labels.now}
          </span>
        </div>
        {/* The hours, pinned at the grid's left edge whatever the days do. */}
        <div className="absolute inset-y-0 left-0 w-7 border-r border-border bg-muted">
          <div className="h-4 border-b border-border/60" />
          {Array.from({ length: 3 }, (_, row) => (
            <div key={row} className="flex h-6 items-start justify-center pt-1">
              <SkeletonLine w="w-4" className="h-1" />
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

type BannerPhase = 'three' | 'two' | 'one' | 'none';
const BANNER_STEPS: readonly TimelineStep<BannerPhase>[] = [
  { at: 0, state: 'three' },
  { at: 1500, state: 'two' },
  { at: 3000, state: 'one' },
  { at: 4500, state: 'none' },
];
const BANNER_COUNT: Record<BannerPhase, number> = { three: 3, two: 2, one: 1, none: 0 };
const BANNER_LABEL: Record<Exclude<BannerPhase, 'none'>, 'sms' | 'reminder' | 'interest'> = {
  three: 'sms',
  two: 'reminder',
  one: 'interest',
};

/**
 * The banner of what is unread (ADR-406): under the header, the mustard banner shows one notice
 * and the exact total; each one dismissed hands over to the next, and the last one leaves with
 * the banner. Resting frame: nothing left unread.
 */
function UnreadBannerScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(BANNER_STEPS, { active });
  const count = BANNER_COUNT[phase];
  return (
    <div className={cn(STAGE, 'justify-start gap-1.5 pt-4')}>
      <div className="flex w-full max-w-[15rem] items-center gap-1.5 rounded-md border border-border bg-background px-2 py-1">
        <span className="h-2 w-6 rounded-full bg-primary/40" />
        <span className="ml-auto h-2 w-10 rounded-full bg-muted-foreground/15" />
      </div>
      <div
        className={cn(
          'flex w-full max-w-[15rem] items-center gap-1.5 rounded-md border border-notice-edge bg-notice px-2 py-1 text-notice-foreground transition-all duration-300 motion-reduce:transition-none',
          phase === 'none' ? 'max-h-0 border-transparent py-0 opacity-0' : 'max-h-8 opacity-100'
        )}
      >
        <MonochromeIcons>
          <Bell className="h-3 w-3 shrink-0" aria-hidden="true" />
          <span className="min-w-0 flex-1 truncate text-px-10 font-semibold">
            {phase === 'none' ? '' : labels[BANNER_LABEL[phase]]}
          </span>
          <span className="rounded-full bg-notice-foreground px-1.5 text-px-9 font-semibold tabular-nums text-notice">
            {count}
          </span>
          <X className="h-3 w-3 shrink-0" aria-hidden="true" />
        </MonochromeIcons>
      </div>
      <span
        className={cn(
          'mt-2 text-px-10 font-medium text-muted-foreground transition-opacity duration-300',
          phase === 'none' ? 'opacity-100' : 'opacity-0'
        )}
      >
        {labels.all_read}
      </span>
    </div>
  );
}

type MicPhase = 'idle' | 'tap' | 'listening' | 'sent' | 'hold' | 'wake';
const MIC_STEPS: readonly TimelineStep<MicPhase>[] = [
  { at: 0, state: 'idle' },
  { at: 700, state: 'tap' },
  { at: 1100, state: 'listening' },
  { at: 2600, state: 'sent' },
  { at: 3600, state: 'hold' },
  { at: 4600, state: 'wake' },
];

/**
 * The header's microphone (ADR-329 amendment 2026-12-06): a tap speaks and the recording
 * leaves at the first silence; a long press turns the wake word on, where the language has one.
 * Resting frame: the wake word on, after a message sent by voice.
 */
function MicTapHoldScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(MIC_STEPS, { active });
  const listening = phase === 'listening';
  const pressed = phase === 'tap' || phase === 'hold';
  const wake = phase === 'wake';
  return (
    <div className={cn(STAGE, 'gap-2')}>
      <div className="flex items-center gap-2">
        <span
          className={cn(
            'flex h-9 w-9 items-center justify-center rounded-lg border transition-all duration-300',
            listening || wake
              ? 'border-primary/50 bg-primary/10 text-primary'
              : 'border-border bg-background text-muted-foreground',
            pressed && 'scale-90',
            phase === 'hold' && 'ring-4 ring-primary/30'
          )}
        >
          <Mic className="h-4 w-4" aria-hidden="true" />
        </span>
        <span
          className={cn(
            'text-px-10 font-medium transition-opacity duration-300',
            listening ? 'opacity-100 text-primary' : 'opacity-0'
          )}
        >
          {labels.listening}
        </span>
      </div>
      <div className="flex h-5 items-center gap-1">
        <span
          className={cn(
            'rounded-full border border-primary/40 bg-primary/10 px-2 py-0.5 text-px-9 font-semibold text-primary transition-opacity duration-300',
            phase === 'sent' ? 'opacity-100' : 'opacity-0'
          )}
        >
          {labels.sent}
        </span>
        <span
          className={cn(
            'rounded-full border border-primary/40 bg-primary/10 px-2 py-0.5 text-px-9 font-semibold text-primary transition-opacity duration-300',
            wake ? 'opacity-100' : 'opacity-0'
          )}
        >
          {labels.wake_on}
        </span>
      </div>
    </div>
  );
}

export const DAILY_SCENES: Readonly<Record<string, SceneComponent>> = {
  tick_in_place: TickInPlaceScene,
  ticket_lanes: TicketLanesScene,
  sender_notice: SenderNoticeScene,
  alerts_hub: AlertsHubScene,
  unread_banner: UnreadBannerScene,
  briefing_custom: BriefingCustomScene,
  progressive_home: ProgressiveHomeScene,
  feed_opens_at_once: FeedOpensAtOnceScene,
  drag_with_guests: DragWithGuestsScene,
  card_actions: CardActionsScene,
  folded_settings: FoldedSettingsScene,
  exchange_rhythm: ExchangeRhythmScene,
  week_grid: WeekGridScene,
  starter_checklist: StarterChecklistScene,
  empty_starters: EmptyStartersScene,
  pwa: PwaScene,
  phone_channel: PhoneChannelScene,
  wake_phrase: WakePhraseScene,
  mic_tap_hold: MicTapHoldScene,
  live_band: LiveBandScene,
  live_standby: LiveStandbyScene,
  camera_witness: CameraWitnessScene,
  slide_to_delete: SlideToDeleteScene,
  week_opens_now: WeekOpensNowScene,
  radio_companion: RadioCompanionScene,
  music_makes_way: MusicMakesWayScene,
  voices_react: VoicesReactScene,
  server_escape_hatch: ServerEscapeHatchScene,
  day_timeline: DayTimelineScene,
  handover_trail: HandoverTrailScene,
  voices_in_language: VoicesInLanguageScene,
  voice_sample: VoiceSampleScene,
  document_first_page: DocumentFirstPageScene,
  quiet_first_look: QuietFirstLookScene,
  health_dials: HealthDialsScene,
};
