/**
 * Scenes of section 06 — "Unseen but felt": background response continuity,
 * widgets that travel across devices, per-response cost transparency, the
 * pricing grid reviewed field by field before it is written, the acts LIA
 * files under her own initiative, a habit paused once and paused everywhere, and
 * the accessibility care (focus ring travelling on Tab), the reflow that keeps
 * a narrow screen readable, a list read again without vanishing or losing the
 * keyboard, the words that fill a chat bubble, the one neutral line every panel
 * shares, and the value LIA proposes for a contact, checked against the message
 * that says it.
 * Timer-driven micro-demos; last phase = resting frame.
 */

'use client';

import {
  BellRing,
  Blocks,
  Brain,
  CalendarDays,
  Check,
  ChevronDown,
  CircleCheck,
  CircleOff,
  Clock,
  Coins,
  Eclipse,
  EyeOff,
  FileSpreadsheet,
  Hourglass,
  Info,
  ListChecks,
  Mail,
  Map as MapIcon,
  Mic,
  Pause,
  Phone,
  RefreshCw,
  Repeat,
  Send,
  Server,
  Star,
  Sun,
  Sunrise,
  User,
  Vibrate,
  Wind,
  type LucideIcon,
  Loader2,
} from '@/lib/icons';

import { ICON_STYLES, type IconStyle } from '@/lib/icon-style';
import { IconStyleContext } from '@/lib/icon-style-context';
import { cn } from '@/lib/utils';

import {
  Cursor,
  KeyCap,
  MiniBubble,
  MiniChip,
  MiniToast,
  PhoneFrame,
  SkeletonLine,
  STAGE,
} from './primitives';
import type { SceneComponent, SceneProps } from './scene-types';
import { useLoopedTimeline, type TimelineStep } from './useLoopedTimeline';

type DemoOfferPhase = 'empty' | 'one' | 'two' | 'three' | 'four' | 'source';
const DEMO_OFFER_STEPS: readonly TimelineStep<DemoOfferPhase>[] = [
  { at: 0, state: 'empty' },
  { at: 500, state: 'one' },
  { at: 900, state: 'two' },
  { at: 1300, state: 'three' },
  { at: 1700, state: 'four' },
  { at: 2400, state: 'source' },
];
const DEMO_OFFER_RANK: Record<DemoOfferPhase, number> = {
  empty: 0,
  one: 1,
  two: 2,
  three: 3,
  four: 4,
  source: 4,
};

/**
 * The invitation to the live demonstrator draws two columns — switched on,
 * switched off — one line at a time, then says where the list comes from:
 * the demonstrator's own configuration, never a hand-kept copy.
 */
function DemoOfferScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(DEMO_OFFER_STEPS, { active });
  const shown = DEMO_OFFER_RANK[phase];
  const column = (title: string, tone: 'on' | 'off', ranks: readonly number[]) => (
    <div className="flex-1 space-y-1">
      <div className="flex items-center gap-1 text-px-10 font-semibold">
        {tone === 'on' ? (
          <CircleCheck className="h-3 w-3 text-primary" />
        ) : (
          <CircleOff className="h-3 w-3 text-muted-foreground" />
        )}
        {title}
      </div>
      {ranks.map(rank => (
        <div
          key={rank}
          className={cn(
            'flex items-center gap-1.5 transition-all duration-300 motion-reduce:transition-none',
            shown >= rank ? 'translate-x-0 opacity-100' : '-translate-x-1 opacity-0'
          )}
        >
          {tone === 'on' ? (
            <CircleCheck className="h-2.5 w-2.5 shrink-0 text-primary" />
          ) : (
            <CircleOff className="h-2.5 w-2.5 shrink-0 text-muted-foreground" />
          )}
          <SkeletonLine w={rank % 2 ? 'w-4/5' : 'w-3/5'} />
        </div>
      ))}
    </div>
  );
  return (
    <div className={cn(STAGE, 'items-stretch justify-center gap-2')}>
      <div className="flex items-center gap-1.5 text-px-10 font-medium">
        <ListChecks className="h-3.5 w-3.5 text-primary" />
        <SkeletonLine w="w-2/3" />
      </div>
      <div className="flex gap-3 rounded-lg border border-border bg-background/60 px-2.5 py-2">
        {column(labels.on, 'on', [1, 3])}
        {column(labels.off, 'off', [2, 4])}
      </div>
      <MiniToast
        icon={Info}
        tone="info"
        className={cn(
          'transition-all duration-300 motion-reduce:transition-none',
          phase === 'source' ? 'translate-y-0 opacity-100' : 'translate-y-1 opacity-0'
        )}
      >
        {labels.source}
      </MiniToast>
    </div>
  );
}

type FinishedPhase = 'announce' | 'working' | 'answer';
const FINISHED_STEPS: readonly TimelineStep<FinishedPhase>[] = [
  { at: 0, state: 'announce' },
  { at: 1200, state: 'working' },
  { at: 2400, state: 'answer' },
];

/**
 * The turn that no longer stops after "give me a minute" (ADR-248).
 *
 * The announcement stays on screen and the answer lands under it — the point
 * is not that the sentence disappears, it is that something follows it.
 */
function FinishedAnswerScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(FINISHED_STEPS, { active });
  const answered = phase === 'answer';

  return (
    <div className={cn(STAGE, 'items-stretch justify-center gap-2')}>
      <MiniBubble side="assistant" className="w-4/5">
        <span className="text-px-10 text-muted-foreground">{labels.announce}</span>
      </MiniBubble>
      <MiniBubble
        side="assistant"
        className={cn(
          'w-4/5 space-y-1.5 transition-all duration-500 motion-reduce:transition-none',
          answered ? 'translate-y-0 opacity-100' : 'translate-y-1 opacity-0'
        )}
      >
        <SkeletonLine w="w-full" />
        <SkeletonLine w="w-3/5" />
      </MiniBubble>
      <MiniToast
        icon={Check}
        tone="success"
        className={cn(
          'transition-opacity duration-300 motion-reduce:transition-none',
          answered ? 'opacity-100' : 'opacity-0'
        )}
      >
        {labels.done}
      </MiniToast>
    </div>
  );
}

type BackgroundPhase = 'streaming' | 'away' | 'done' | 'back';
const BACKGROUND_STEPS: readonly TimelineStep<BackgroundPhase>[] = [
  { at: 0, state: 'streaming' },
  { at: 1100, state: 'away' },
  { at: 2300, state: 'done' },
  { at: 3000, state: 'back' },
];

function BackgroundResponseScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(BACKGROUND_STEPS, { active });
  const away = phase === 'away' || phase === 'done';
  const complete = phase === 'done' || phase === 'back';
  return (
    <div className={cn(STAGE, 'items-stretch justify-center gap-2')}>
      <div className={cn('transition-opacity duration-500', away && 'opacity-30')}>
        <MiniBubble side="assistant" className="w-3/4 space-y-1.5">
          <SkeletonLine w="w-full" />
          <SkeletonLine w={complete ? 'w-4/5' : 'w-1/3'} className="transition-all duration-500" />
          {!complete && (
            <span className="flex gap-1">
              {[0, 1, 2].map(i => (
                <span
                  key={i}
                  className={cn(
                    'h-1 w-1 rounded-full bg-muted-foreground/50',
                    active && phase === 'streaming' && 'animate-pulse'
                  )}
                />
              ))}
            </span>
          )}
        </MiniBubble>
      </div>
      <EyeOff
        className={cn(
          'absolute right-5 top-4 h-4 w-4 text-muted-foreground transition-opacity duration-300',
          away ? 'opacity-100' : 'opacity-0'
        )}
      />
      <MiniToast
        icon={Check}
        tone="success"
        className={cn(
          'absolute bottom-3 right-4 transition-all duration-300',
          complete ? 'translate-y-0 opacity-100' : 'translate-y-1 opacity-0'
        )}
      >
        {labels.ready}
      </MiniToast>
    </div>
  );
}

type WidgetsPhase = 'desktop' | 'phone' | 'synced';
const WIDGETS_STEPS: readonly TimelineStep<WidgetsPhase>[] = [
  { at: 0, state: 'desktop' },
  { at: 1100, state: 'phone' },
  { at: 2200, state: 'synced' },
];

function MiniWidget({ className }: { className?: string }) {
  return (
    <div
      className={cn(
        'flex flex-col gap-1 rounded-md border border-border bg-background p-1.5',
        className
      )}
    >
      <MapIcon className="h-3.5 w-3.5 text-primary" />
      <SkeletonLine w="w-full" className="h-1" />
      <SkeletonLine w="w-2/3" className="h-1" />
    </div>
  );
}

function WidgetsTravelScene({ active }: SceneProps) {
  const phase = useLoopedTimeline(WIDGETS_STEPS, { active });
  const phoneIn = phase !== 'desktop';
  return (
    <div className={cn(STAGE, 'flex-row items-center justify-center gap-4')}>
      <MiniWidget className="w-20" />
      <div
        className={cn(
          'transition-all duration-500 ease-out',
          phoneIn ? 'translate-x-0 opacity-100' : 'translate-x-6 opacity-0'
        )}
      >
        <PhoneFrame className="h-24 w-14">
          <MiniWidget className="p-1" />
        </PhoneFrame>
      </div>
      <Check
        className={cn(
          'absolute right-[26%] top-4 h-4 w-4 text-primary transition-all duration-300',
          phase === 'synced' ? 'scale-100 opacity-100' : 'scale-50 opacity-0'
        )}
      />
    </div>
  );
}

type CostPhase = 'bubble' | 'hover' | 'pill';
const COST_STEPS: readonly TimelineStep<CostPhase>[] = [
  { at: 0, state: 'bubble' },
  { at: 1100, state: 'hover' },
  { at: 1800, state: 'pill' },
];

function CostTransparencyScene({ active }: SceneProps) {
  const phase = useLoopedTimeline(COST_STEPS, { active });
  return (
    <div className={cn(STAGE, 'items-stretch justify-center gap-1.5')}>
      <MiniBubble side="assistant" className="w-3/4 space-y-1.5">
        <SkeletonLine w="w-full" />
        <SkeletonLine w="w-3/5" />
      </MiniBubble>
      <span
        className={cn(
          'flex items-center gap-1.5 self-start rounded-full border border-border bg-background px-2 py-1 transition-all duration-300',
          phase === 'pill' ? 'translate-y-0 opacity-100' : 'translate-y-1 opacity-0'
        )}
      >
        <Coins className="h-3 w-3 text-primary" />
        <SkeletonLine w="w-4" className="h-1.5" />
        <SkeletonLine w="w-6" className="h-1.5" />
      </span>
      <Cursor
        className={cn(
          phase === 'bubble'
            ? 'left-[75%] top-[75%] opacity-0'
            : 'left-[45%] top-[45%] opacity-100',
          phase === 'pill' && 'left-[30%] top-[70%]'
        )}
      />
    </div>
  );
}

type A11yPhase = 'f1' | 'f2' | 'f3';
const A11Y_STEPS: readonly TimelineStep<A11yPhase>[] = [
  { at: 0, state: 'f1' },
  { at: 1000, state: 'f2' },
  { at: 2000, state: 'f3' },
];

const FOCUS_ORDER: readonly A11yPhase[] = ['f1', 'f2', 'f3'];

function A11yCareScene({ active }: SceneProps) {
  const phase = useLoopedTimeline(A11Y_STEPS, { active });
  return (
    <div className={cn(STAGE, 'justify-center gap-3')}>
      <div className="flex items-center gap-2">
        {FOCUS_ORDER.map(slot => (
          <span
            key={slot}
            className={cn(
              'flex h-7 w-14 items-center justify-center rounded-md border border-border bg-background transition-shadow duration-300',
              phase === slot && 'ring-2 ring-primary ring-offset-2 ring-offset-background'
            )}
          >
            <SkeletonLine w="w-8" />
          </span>
        ))}
      </div>
      <KeyCap>Tab ⇥</KeyCap>
    </div>
  );
}

type GlassPhase = 'top' | 'scrolled' | 'deep';
const GLASS_STEPS: readonly TimelineStep<GlassPhase>[] = [
  { at: 0, state: 'top' },
  { at: 1200, state: 'scrolled' },
  { at: 2400, state: 'deep' },
];

const GLASS_SCROLL: Readonly<Record<GlassPhase, string>> = {
  top: 'translate-y-0',
  scrolled: '-translate-y-4',
  deep: '-translate-y-9',
};

/**
 * The frosted-glass signature: skeleton content scrolls and genuinely slides
 * BENEATH a translucent blurred header band — the blur is real, not painted.
 */
function FrostedGlassScene({ active }: SceneProps) {
  const phase = useLoopedTimeline(GLASS_STEPS, { active });
  return (
    <div className={cn(STAGE, 'justify-start overflow-hidden p-0')}>
      <div
        className={cn(
          'flex flex-col gap-2 px-5 pt-10 transition-transform duration-700 ease-out',
          GLASS_SCROLL[phase]
        )}
      >
        <MiniBubble side="assistant" className="w-3/4 space-y-1.5">
          <SkeletonLine w="w-full" />
          <SkeletonLine w="w-1/2" />
        </MiniBubble>
        <MiniBubble side="user" className="w-1/2 space-y-1.5 self-end">
          <SkeletonLine w="w-full" />
        </MiniBubble>
        <MiniBubble side="assistant" className="w-2/3 space-y-1.5">
          <SkeletonLine w="w-full" />
          <SkeletonLine w="w-2/3" />
        </MiniBubble>
      </div>
      <div className="absolute inset-x-0 top-0 flex h-8 items-center gap-2 border-b border-border/40 bg-card/60 px-4 backdrop-blur-md">
        <SkeletonLine w="w-12" className="h-1.5" />
        <span className="ml-auto flex gap-1.5">
          <SkeletonLine w="w-5" className="h-1.5" />
          <SkeletonLine w="w-5" className="h-1.5" />
        </span>
      </div>
    </div>
  );
}

type NarrowPhase = 'wide' | 'shrinking' | 'narrow';
const NARROW_STEPS: readonly TimelineStep<NarrowPhase>[] = [
  { at: 0, state: 'wide' },
  { at: 1400, state: 'shrinking' },
  { at: 2200, state: 'narrow' },
];

const NARROW_WIDTH: Readonly<Record<NarrowPhase, string>> = {
  wide: 'w-full',
  shrinking: 'w-2/3',
  narrow: 'w-1/2',
};

/**
 * The narrow-screen promise: as the frame shrinks, a settings row REFLOWS —
 * the label wraps and the action drops beneath it — instead of running past
 * the edge. Resting frame = the narrow layout, which is the point.
 */
function NarrowScreensScene({ active }: SceneProps) {
  const phase = useLoopedTimeline(NARROW_STEPS, { active });
  const narrow = phase === 'narrow';
  return (
    <div className={cn(STAGE, 'justify-center')}>
      <div
        className={cn(
          'rounded-lg border border-border/60 bg-card/70 p-2 transition-all duration-700 ease-out',
          NARROW_WIDTH[phase]
        )}
      >
        <div className={cn('flex gap-2', narrow ? 'flex-col items-start' : 'items-center')}>
          <div className="min-w-0 flex-1 space-y-1">
            <SkeletonLine w="w-full" className="h-1.5" />
            <SkeletonLine w={narrow ? 'w-4/5' : 'w-1/2'} className="h-1.5" />
          </div>
          <span
            className={cn(
              'shrink-0 rounded-full bg-primary/15 px-2 py-0.5 text-px-9 font-medium text-primary transition-all duration-500',
              narrow && 'self-start'
            )}
          >
            <SkeletonLine w="w-6" className="h-1 bg-primary/40" />
          </span>
        </div>
      </div>
      <span className="mt-2 flex items-center gap-1 text-px-9 text-muted-foreground">
        <Check className="h-2.5 w-2.5 text-emerald-500" aria-hidden="true" />
        <SkeletonLine w="w-10" className="h-1" />
      </span>
    </div>
  );
}

/**
 * Haptics — a brief tap, on request.
 *
 * The ring expands once and fades: a buzz longer than a few tens of
 * milliseconds reads as an alarm, not as an acknowledgement, and the scene
 * says so by never lingering. `motion-reduce` neutralises the pulse — the
 * page must not animate at someone who asked it not to.
 */
type HapticPhase = 'idle' | 'tap' | 'echo' | 'rest';
const HAPTIC_STEPS: readonly TimelineStep<HapticPhase>[] = [
  { at: 0, state: 'idle' },
  { at: 900, state: 'tap' },
  { at: 1150, state: 'echo' },
  { at: 2200, state: 'rest' },
];

function HapticsScene({ active }: SceneProps) {
  const phase = useLoopedTimeline(HAPTIC_STEPS, { active });
  const firing = phase === 'tap' || phase === 'echo';
  return (
    <div className={cn(STAGE, 'items-center justify-center')}>
      <PhoneFrame className="relative flex items-center justify-center">
        <span
          aria-hidden="true"
          className={cn(
            'absolute h-10 w-10 rounded-full border-2 border-primary/60 transition-all duration-300 motion-reduce:transition-none',
            phase === 'tap' && 'scale-100 opacity-90',
            phase === 'echo' && 'scale-150 opacity-0',
            (phase === 'idle' || phase === 'rest') && 'scale-75 opacity-0'
          )}
        />
        <span
          className={cn(
            'relative flex h-8 w-8 items-center justify-center rounded-full border border-border bg-background transition-transform duration-150 motion-reduce:transition-none',
            firing && 'scale-105'
          )}
        >
          <Vibrate className={cn('h-4 w-4', firing ? 'text-primary' : 'text-muted-foreground')} />
        </span>
      </PhoneFrame>
    </div>
  );
}

type SkyPhase = 'dark' | 'lighting' | 'traced';
const SKY_STEPS: readonly TimelineStep<SkyPhase>[] = [
  { at: 0, state: 'dark' },
  { at: 700, state: 'lighting' },
  { at: 1900, state: 'traced' },
];

/**
 * Where the stars sit, and which of them are lit — fixed, like the real map.
 *
 * TWO rings, as the chart itself draws: the real map went from thirteen
 * capabilities to nineteen (2026-08-18), and a five-star postcard had stopped
 * looking like the thing it illustrates. The figure still joins only the lit
 * ones, which is the whole idea — the outline IS this account's configuration.
 */
const SKY_STARS = [
  // Inner ring — what the assistant leans on.
  { x: 50, y: 26, lit: true },
  { x: 71, y: 50, lit: true },
  { x: 50, y: 74, lit: false },
  { x: 29, y: 50, lit: true },
  // Outer ring — what extends it.
  { x: 50, y: 8, lit: false },
  { x: 80, y: 20, lit: true },
  { x: 92, y: 50, lit: false },
  { x: 80, y: 80, lit: true },
  { x: 50, y: 92, lit: false },
  { x: 20, y: 80, lit: true },
  { x: 8, y: 50, lit: false },
  { x: 20, y: 20, lit: true },
] as const;
// ANGULAR order, like `figureOutline` on the real chart: joined in array order
// the path would jump between the two rings and knot itself, which reads as a
// scribble rather than as a constellation.
const LIT_FIGURE = SKY_STARS.filter(star => star.lit)
  .slice()
  .sort((a, b) => Math.atan2(a.y - 50, a.x - 50) - Math.atan2(b.y - 50, b.x - 50))
  .map(star => `${star.x},${star.y}`)
  .join(' ');

/**
 * The capability constellation: stars resolve in order, then the figure draws
 * itself between the lit ones. Same idea as the real chart, at postcard size.
 */
function CapabilityMapScene({ active }: SceneProps) {
  const phase = useLoopedTimeline(SKY_STEPS, { active });

  return (
    <div className={cn(STAGE, 'justify-center')}>
      <div className="relative aspect-square w-full max-w-[150px] overflow-hidden rounded-xl border border-border bg-[radial-gradient(circle_at_50%_45%,var(--capability-glow-blue),transparent_65%)]">
        <svg viewBox="0 0 100 100" className="absolute inset-0 h-full w-full" aria-hidden="true">
          {/* The two rings the chart places its capabilities on. */}
          {[24, 42].map(radius => (
            <circle
              key={radius}
              cx="50"
              cy="50"
              r={radius}
              fill="none"
              stroke="var(--capability-star)"
              strokeOpacity="0.15"
              strokeWidth="0.4"
              strokeDasharray="1.5 2.5"
            />
          ))}
          <polygon
            points={LIT_FIGURE}
            fill="var(--capability-star)"
            fillOpacity={phase === 'traced' ? 0.08 : 0}
            stroke="var(--capability-accent)"
            strokeWidth="1"
            strokeLinejoin="round"
            pathLength={100}
            strokeDasharray="100"
            strokeDashoffset={phase === 'traced' ? 0 : 100}
            className="transition-all duration-[1200ms] ease-out"
          />
          {SKY_STARS.map((star, index) => (
            <circle
              key={index}
              cx={star.x}
              cy={star.y}
              r={star.lit ? 3 : 2}
              fill={star.lit ? 'var(--capability-star)' : 'none'}
              stroke={star.lit ? 'none' : 'var(--capability-ink-dim)'}
              strokeWidth="0.8"
              className="transition-opacity duration-500"
              style={{
                opacity: phase === 'dark' ? 0.15 : 1,
                transitionDelay: `${index * 120}ms`,
              }}
            />
          ))}
          <circle cx="50" cy="50" r="2" fill="var(--capability-star)" fillOpacity="0.9" />
        </svg>
      </div>
    </div>
  );
}

type GlancePhase = 'flat' | 'ranked';
const GLANCE_STEPS: readonly TimelineStep<GlancePhase>[] = [
  { at: 0, state: 'flat' },
  { at: 1400, state: 'ranked' },
];

/**
 * Three status pills that start as one pale wash and separate by DENSITY —
 * the same move the app makes: a filled ground for the urgent one, a tint for
 * the middle, neutral for the rest.
 */
function ReadableAtAGlanceScene({ active }: SceneProps) {
  const phase = useLoopedTimeline(GLANCE_STEPS, { active });
  const ranked = phase === 'ranked';

  return (
    <div className={cn(STAGE, 'justify-center')}>
      <div className="w-full max-w-[190px] space-y-2">
        {[
          {
            key: 'high',
            width: 'w-4/5',
            flat: 'bg-destructive/10 text-destructive border-destructive/20',
            lit: 'bg-destructive text-destructive-foreground border-destructive',
          },
          {
            key: 'medium',
            width: 'w-3/5',
            flat: 'bg-destructive/10 text-destructive border-destructive/20',
            lit: 'bg-warning/10 text-warning border-warning/20',
          },
          {
            key: 'low',
            width: 'w-2/5',
            flat: 'bg-destructive/10 text-destructive border-destructive/20',
            lit: 'bg-secondary text-secondary-foreground border-border',
          },
        ].map(row => (
          <div key={row.key} className="flex items-center gap-2">
            <span
              className={cn(
                'h-3 w-8 shrink-0 rounded-full border transition-colors duration-700',
                ranked ? row.lit : row.flat
              )}
            />
            <SkeletonLine w={row.width} />
          </div>
        ))}
      </div>
    </div>
  );
}

type SwitchPhase = 'on' | 'flipping' | 'off';
const SWITCH_STEPS: readonly TimelineStep<SwitchPhase>[] = [
  { at: 0, state: 'on' },
  { at: 1300, state: 'flipping' },
  { at: 1900, state: 'off' },
];

/**
 * An operator switches a capability off, and the app says so by name.
 *
 * The resting frame is the honest one: the row is dimmed AND labelled, never
 * dimmed alone — a feature that merely stops working looks like a bug.
 */
function CapabilityHonestyScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(SWITCH_STEPS, { active });
  const off = phase === 'off';

  return (
    <div className={cn(STAGE, 'items-stretch justify-center gap-2')}>
      <div className="flex items-center gap-2 rounded-lg border border-border bg-background/60 px-2.5 py-2">
        <Mic
          className={cn(
            'h-4 w-4 transition-colors duration-300',
            off ? 'text-muted-foreground' : 'text-primary'
          )}
        />
        <span
          className={cn(
            'flex-1 text-px-10 font-medium transition-colors duration-300',
            off ? 'text-muted-foreground' : 'text-foreground'
          )}
        >
          {labels.capability}
        </span>
        <span
          aria-hidden="true"
          className={cn(
            'relative h-3.5 w-6 rounded-full transition-colors duration-300 motion-reduce:transition-none',
            phase === 'on' ? 'bg-primary' : 'bg-muted-foreground/40'
          )}
        >
          <span
            className={cn(
              'absolute top-0.5 h-2.5 w-2.5 rounded-full bg-background transition-all duration-300 motion-reduce:transition-none',
              phase === 'on' ? 'left-3' : 'left-0.5'
            )}
          />
        </span>
      </div>
      <MiniToast
        icon={Info}
        tone="info"
        className={cn(
          'transition-all duration-300 motion-reduce:transition-none',
          off ? 'translate-y-0 opacity-100' : 'translate-y-1 opacity-0'
        )}
      >
        {labels.reason}
      </MiniToast>
    </div>
  );
}

type HabitStatusPhase = 'active' | 'pausing' | 'paused';
const HABIT_STATUS_STEPS: readonly TimelineStep<HabitStatusPhase>[] = [
  { at: 0, state: 'active' },
  { at: 1300, state: 'pausing' },
  { at: 1900, state: 'paused' },
];

/**
 * One status, read everywhere (ADR-214 amendment c).
 *
 * The person pauses a learned habit once; the three consumers under it — the
 * notifications, their timing and the assistant's context — dim TOGETHER,
 * because they now read the same rows the panel edits. The resting frame is
 * the paused one: the row says so and nothing under it still glows.
 */
function HabitStatusHoldsScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(HABIT_STATUS_STEPS, { active });
  const paused = phase === 'paused';
  const consumers: readonly LucideIcon[] = [BellRing, Clock, Brain];

  return (
    <div className={cn(STAGE, 'items-stretch justify-center gap-2')}>
      <div className="flex items-center gap-2 rounded-lg border border-border bg-background/60 px-2.5 py-2">
        <Repeat
          className={cn(
            'h-4 w-4 transition-colors duration-300',
            paused ? 'text-muted-foreground' : 'text-primary'
          )}
        />
        <span
          className={cn(
            'flex-1 truncate text-px-10 font-medium transition-colors duration-300',
            paused ? 'text-muted-foreground' : 'text-foreground'
          )}
        >
          {labels.habit}
        </span>
        <span
          aria-hidden="true"
          className={cn(
            'inline-flex h-5 w-5 items-center justify-center rounded-full border transition-colors duration-300 motion-reduce:transition-none',
            phase === 'active'
              ? 'border-border text-muted-foreground'
              : 'border-primary/50 bg-primary/10 text-primary'
          )}
        >
          <Pause className="h-2.5 w-2.5" />
        </span>
      </div>
      <div className="flex items-center justify-center gap-2">
        {consumers.map((Icon, index) => (
          <span
            key={index}
            aria-hidden="true"
            className={cn(
              'inline-flex h-6 w-6 items-center justify-center rounded-full border transition-all duration-500 motion-reduce:transition-none',
              paused
                ? 'border-border text-muted-foreground opacity-40'
                : 'border-primary/50 bg-primary/10 text-primary'
            )}
          >
            <Icon className="h-3 w-3" />
          </span>
        ))}
        <span
          className={cn(
            'text-px-10 text-muted-foreground transition-opacity duration-300',
            paused ? 'opacity-100' : 'opacity-0'
          )}
        >
          {labels.paused}
        </span>
      </div>
    </div>
  );
}

type PluginPhase = 'skill1' | 'skill2' | 'server' | 'hold';

const PLUGIN_STEPS: readonly TimelineStep<PluginPhase>[] = [
  { at: 0, state: 'skill1' },
  { at: 700, state: 'skill2' },
  { at: 1400, state: 'server' },
  { at: 2600, state: 'hold' },
];

const PLUGIN_ORDER: readonly PluginPhase[] = ['skill1', 'skill2', 'server', 'hold'];

function PluginReportScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(PLUGIN_STEPS, { active });
  const reached = (step: PluginPhase) => PLUGIN_ORDER.indexOf(phase) >= PLUGIN_ORDER.indexOf(step);

  const row = (visible: boolean, icon: React.ReactNode, name: string, badge: React.ReactNode) => (
    <div
      className={cn(
        'flex items-center gap-2 rounded-lg border border-border bg-background/60 px-2.5 py-1.5',
        'transition-all duration-300 motion-reduce:transition-none',
        visible ? 'translate-y-0 opacity-100' : 'translate-y-1 opacity-0'
      )}
    >
      {icon}
      <span className="flex-1 truncate text-px-10 font-medium">{name}</span>
      {badge}
    </div>
  );

  const installedBadge = (
    <span className="flex items-center gap-1 rounded-full bg-primary/15 px-1.5 py-0.5 text-px-9 font-medium text-primary">
      <Check className="h-2.5 w-2.5" aria-hidden="true" />
      {labels.installed}
    </span>
  );

  return (
    <div className={cn(STAGE, 'items-stretch justify-center gap-1.5')}>
      {row(
        reached('skill1'),
        <Blocks className="h-3.5 w-3.5 text-primary" aria-hidden="true" />,
        labels.skill,
        installedBadge
      )}
      {row(
        reached('skill2'),
        <Blocks className="h-3.5 w-3.5 text-primary" aria-hidden="true" />,
        labels.skill,
        installedBadge
      )}
      {row(
        reached('server'),
        <Server className="h-3.5 w-3.5 text-muted-foreground" aria-hidden="true" />,
        labels.server,
        <span className="rounded-full border border-border px-1.5 py-0.5 text-px-9 font-medium text-muted-foreground">
          {labels.skipped}
        </span>
      )}
      <MiniToast
        icon={Info}
        tone="info"
        className={cn(
          'transition-all duration-300 motion-reduce:transition-none',
          reached('hold') ? 'translate-y-0 opacity-100' : 'translate-y-1 opacity-0'
        )}
      >
        {labels.reason}
      </MiniToast>
    </div>
  );
}

type WorkbookPhase = 'rows' | 'diff' | 'confirm';
const WORKBOOK_STEPS: readonly TimelineStep<WorkbookPhase>[] = [
  { at: 0, state: 'rows' },
  { at: 1200, state: 'diff' },
  { at: 2200, state: 'confirm' },
];

/** Rows whose price cell moves — the diff the preview shows before writing. */
const WORKBOOK_MOVED: readonly number[] = [1, 2];

function PricingWorkbookScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(WORKBOOK_STEPS, { active });
  const diff = phase === 'diff' || phase === 'confirm';
  return (
    <div className={cn(STAGE, 'items-stretch justify-center gap-1.5')}>
      <span className="flex items-center gap-1.5 self-start">
        <FileSpreadsheet className="h-3 w-3 text-primary" />
        <SkeletonLine w="w-10" className="h-1.5" />
      </span>
      <div className="space-y-1 rounded-md border border-border bg-background p-1.5">
        {[0, 1, 2, 3].map(row => (
          <div key={row} className="flex items-center gap-1.5">
            <SkeletonLine w="w-1/3" className="h-1.5" />
            <SkeletonLine
              w="w-1/4"
              className={cn(
                'h-1.5 transition-colors duration-300 motion-reduce:transition-none',
                diff && WORKBOOK_MOVED.includes(row) && 'bg-primary/60'
              )}
            />
            <SkeletonLine w="w-1/5" className="h-1.5" />
          </div>
        ))}
      </div>
      <MiniToast
        icon={Check}
        tone="success"
        className={cn(
          'self-start transition-all duration-300 motion-reduce:transition-none',
          phase === 'confirm' ? 'translate-y-0 opacity-100' : 'translate-y-1 opacity-0'
        )}
      >
        {labels.preview}
      </MiniToast>
    </div>
  );
}

type ActivityPhase = 'first' | 'second' | 'third' | 'hold';
const ACTIVITY_STEPS: readonly TimelineStep<ActivityPhase>[] = [
  { at: 0, state: 'first' },
  { at: 900, state: 'second' },
  { at: 1800, state: 'third' },
  { at: 2700, state: 'hold' },
];
const ACTIVITY_ORDER: readonly ActivityPhase[] = ['first', 'second', 'third', 'hold'];

/** Background-work feed: entries surface one by one along a timeline rail. */
function ActivityTimelineScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(ACTIVITY_STEPS, { active });
  const reached = (p: ActivityPhase) => ACTIVITY_ORDER.indexOf(phase) >= ACTIVITY_ORDER.indexOf(p);
  const entry = (visible: boolean, icon: React.ReactNode, label: string) => (
    <div
      className={cn(
        'flex items-center gap-1.5 transition-all duration-300 motion-reduce:transition-none',
        visible ? 'translate-y-0 opacity-100' : 'translate-y-1 opacity-0'
      )}
    >
      <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-primary" aria-hidden="true" />
      {icon}
      <span className="text-px-10 text-muted-foreground">{label}</span>
    </div>
  );
  return (
    <div className={cn(STAGE, 'items-stretch justify-center')}>
      <div className="space-y-1.5 border-l border-border pl-2">
        {entry(
          reached('first'),
          <Brain className="h-3 w-3 text-primary" aria-hidden="true" />,
          labels.entry1
        )}
        {entry(
          reached('second'),
          <Check className="h-3 w-3 text-primary" aria-hidden="true" />,
          labels.entry2
        )}
        {entry(
          reached('third'),
          <Sun className="h-3 w-3 text-primary" aria-hidden="true" />,
          labels.entry3
        )}
      </div>
    </div>
  );
}

type AirPhase = 'numbered' | 'switching' | 'categoryOnly';
const AIR_STEPS: readonly TimelineStep<AirPhase>[] = [
  { at: 0, state: 'numbered' },
  { at: 1600, state: 'switching' },
  { at: 2200, state: 'categoryOnly' },
];

/**
 * Air quality, told the way the provider tells it.
 *
 * Some indexes publish a figure and a category; a national one may publish the
 * category alone. The scene switches from the first to the second: the number
 * leaves, the wording stays, and nothing converts one scale into another. The
 * resting frame is the category standing on its own — an absent signal beats an
 * invented one.
 */
function AirQualityHonestyScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(AIR_STEPS, { active });
  const numbered = phase === 'numbered';

  return (
    <div className={cn(STAGE, 'items-stretch justify-center gap-2')}>
      <div className="flex items-center gap-2 rounded-lg border border-border bg-background/60 px-2.5 py-2">
        <Wind className="h-4 w-4 text-primary" aria-hidden="true" />
        <span className="flex-1 text-px-10 font-medium">{labels.index}</span>
        <span
          aria-hidden="true"
          className={cn(
            'rounded-full bg-primary/15 px-1.5 py-0.5 text-px-10 font-semibold tabular-nums text-primary transition-all duration-500 motion-reduce:transition-none',
            numbered ? 'opacity-100' : 'w-0 scale-75 overflow-hidden px-0 opacity-0'
          )}
        >
          72
        </span>
        <span
          className={cn(
            'rounded-full px-1.5 py-0.5 text-px-10 transition-colors duration-500 motion-reduce:transition-none',
            numbered
              ? 'bg-muted font-medium text-muted-foreground'
              : 'bg-primary/15 font-semibold text-primary'
          )}
        >
          {labels.category}
        </span>
      </div>
    </div>
  );
}

type OledPhase = 'light' | 'dark' | 'oled';
const OLED_STEPS: readonly TimelineStep<OledPhase>[] = [
  { at: 0, state: 'light' },
  { at: 1300, state: 'dark' },
  { at: 2600, state: 'oled' },
];

/** One frame of the little screen, painted in the tones of a given stop. */
function OledFrame({ ground, surface, dark }: { ground: string; surface: string; dark: boolean }) {
  return (
    <div className={cn('space-y-2 p-3', ground)}>
      <div className="flex items-center justify-between">
        {/* The accent bar is the same token in all three frames: only the
            neutral surfaces move, which is the whole point of the card. */}
        <span className="h-1.5 w-10 rounded-full bg-primary" />
        <span
          className={cn(
            'flex h-5 w-5 items-center justify-center rounded-full border',
            dark ? 'border-white/20 bg-white/10' : 'border-border bg-card'
          )}
        >
          {dark ? (
            <Eclipse className="h-3 w-3 text-primary" aria-hidden="true" />
          ) : (
            <Sun className="h-3 w-3 text-primary" aria-hidden="true" />
          )}
        </span>
      </div>
      <div className={cn('space-y-1.5 rounded-lg p-2', surface)}>
        <SkeletonLine w="w-4/5" />
        <SkeletonLine w="w-3/5" />
      </div>
      <div className={cn('rounded-lg p-2', surface)}>
        <SkeletonLine w="w-2/3" />
      </div>
    </div>
  );
}

/**
 * The three stops of the theme cycle, on one small screen.
 *
 * The last step is staged the way the real transition works rather than
 * described: the black frame is a SECOND copy of the screen, stacked on the
 * dark one and clipped by a circle that grows from the control in the corner.
 * `motion-reduce` drops the growth, so the frame simply appears — exactly what
 * the product does when the system asks for less motion.
 */
function OledBlackScene({ active }: SceneProps) {
  const phase = useLoopedTimeline(OLED_STEPS, { active });
  const light = phase === 'light';

  return (
    <div className={cn(STAGE, 'justify-center')}>
      <div className="relative w-full max-w-[190px] overflow-hidden rounded-xl border border-border">
        <div className="transition-colors duration-700">
          <OledFrame
            ground={light ? 'bg-background' : 'bg-slate-900'}
            surface={light ? 'bg-card' : 'bg-slate-800'}
            dark={!light}
          />
        </div>
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 transition-[clip-path] duration-700 ease-out motion-reduce:transition-none"
          style={{
            clipPath: phase === 'oled' ? 'circle(140% at 86% 16%)' : 'circle(0% at 86% 16%)',
          }}
        >
          <OledFrame ground="bg-black" surface="bg-neutral-950" dark />
        </div>
      </div>
    </div>
  );
}

type AutoAppearancePhase = 'day' | 'evening' | 'night';
const AUTO_APPEARANCE_STEPS: readonly TimelineStep<AutoAppearancePhase>[] = [
  { at: 0, state: 'day' },
  { at: 1400, state: 'evening' },
  { at: 2200, state: 'night' },
];

/**
 * The schedule, not the button: the account's clock reads the morning hour
 * over a light screen, turns to the evening hour, and the same growing circle
 * as the manual cycle paints the screen absolute black. Nobody presses
 * anything, which is the whole point of the card.
 */
function AutoAppearanceScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(AUTO_APPEARANCE_STEPS, { active });
  return (
    <div className={cn(STAGE, 'flex-row gap-3')}>
      <span className="flex shrink-0 items-center gap-1.5 rounded-full border border-border bg-background px-2.5 py-0.5 text-px-10 tabular-nums text-foreground/80">
        <Clock className="h-3 w-3 text-primary" aria-hidden="true" />
        {phase === 'day' ? labels.morning : labels.evening}
      </span>
      <div className="relative w-full max-w-[160px] overflow-hidden rounded-xl border border-border">
        <OledFrame ground="bg-background" surface="bg-card" dark={false} />
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 transition-[clip-path] duration-700 ease-out motion-reduce:transition-none"
          style={{
            clipPath: phase === 'night' ? 'circle(140% at 86% 16%)' : 'circle(0% at 86% 16%)',
          }}
        >
          <OledFrame ground="bg-black" surface="bg-neutral-950" dark />
        </div>
      </div>
    </div>
  );
}

const ICON_STYLE_STEPS: readonly TimelineStep<IconStyle>[] = [
  { at: 0, state: 'lucide' },
  { at: 1300, state: 'fluent' },
  { at: 2600, state: 'flex' },
];

/**
 * The same three symbols drawn by each style in turn, through the very
 * context the account preference feeds: a calendar, a mail and a filled star
 * keep their meaning while only the drawing changes.
 */
function IconStylesScene({ active, labels }: SceneProps) {
  const style = useLoopedTimeline(ICON_STYLE_STEPS, { active });
  return (
    <div className={cn(STAGE, 'gap-3')}>
      <IconStyleContext.Provider value={style}>
        <span className="flex items-center gap-4 text-primary" aria-hidden="true">
          <CalendarDays className="h-7 w-7" />
          <Mail className="h-7 w-7" />
          <Star className="h-7 w-7 fill-current" />
        </span>
      </IconStyleContext.Provider>
      <span className="flex flex-wrap justify-center gap-1.5">
        {ICON_STYLES.map(option => (
          <MiniChip key={option} pressed={style === option}>
            {labels[option]}
          </MiniChip>
        ))}
      </span>
    </div>
  );
}

/**
 * The text grows, the room does not. The frame, its rail and the slider track
 * keep their exact size through the whole loop; only the two lines of text
 * change, because that is the decision the setting encodes: the text scale
 * multiplies font sizes and nothing else. The sizes are `text-px-N` classes,
 * so the scene itself follows the reader's own text scale, like the product.
 */
type TextSizePhase = 'small' | 'large' | 'default';
const TEXT_SIZE_STEPS: readonly TimelineStep<TextSizePhase>[] = [
  { at: 0, state: 'small' },
  { at: 1300, state: 'large' },
  { at: 2600, state: 'default' },
];
const TEXT_SIZE_TITLE: Readonly<Record<TextSizePhase, string>> = {
  small: 'text-px-11',
  default: 'text-px-13',
  large: 'text-px-16',
};
const TEXT_SIZE_BODY: Readonly<Record<TextSizePhase, string>> = {
  small: 'text-px-8',
  default: 'text-px-9',
  large: 'text-px-11',
};
/** Thumb position on a 14-20 px track: 14 at the start, 16 a third in, 20 at the end. */
const TEXT_SIZE_THUMB: Readonly<Record<TextSizePhase, string>> = {
  small: 'left-0',
  default: 'left-1/3',
  large: 'left-full',
};

function TextSizeScene({ active }: SceneProps) {
  const phase = useLoopedTimeline(TEXT_SIZE_STEPS, { active });
  const grow = 'transition-all duration-500 ease-out motion-reduce:transition-none';

  return (
    <div className={cn(STAGE, 'gap-3')}>
      <div className="flex h-[72px] w-full max-w-[190px] overflow-hidden rounded-xl border border-border bg-background">
        <div className="w-7 shrink-0 space-y-1.5 border-r border-border bg-card p-1.5">
          {[0, 1, 2].map(index => (
            <span key={index} className="block h-3 w-3 rounded bg-muted-foreground/20" />
          ))}
        </div>
        <div className="min-w-0 flex-1 space-y-1 overflow-hidden p-2">
          <p
            className={cn(
              'font-semibold leading-tight text-foreground',
              grow,
              TEXT_SIZE_TITLE[phase]
            )}
          >
            Aa
          </p>
          <p
            className={cn(
              'truncate leading-tight text-muted-foreground',
              grow,
              TEXT_SIZE_BODY[phase]
            )}
          >
            Aa Aa Aa Aa Aa Aa
          </p>
        </div>
      </div>
      <div className="flex w-full max-w-[170px] items-center gap-2">
        <span className="text-px-9 font-semibold text-muted-foreground">A</span>
        <div className="relative h-1 flex-1 rounded-full bg-muted-foreground/20">
          <span
            className={cn(
              'absolute top-1/2 h-3 w-3 -translate-x-1/2 -translate-y-1/2 rounded-full bg-primary shadow-sm',
              grow,
              TEXT_SIZE_THUMB[phase]
            )}
          />
        </div>
        <span className="text-px-13 font-semibold text-muted-foreground">A</span>
      </div>
    </div>
  );
}

/**
 * The register line is written BEFORE the action, and closed only from an
 * explicit result. The whole craft is in the order — so the scene animates the
 * order rather than the outcome: the row appears grey while nothing has
 * happened yet, the action leaves, and only then does the row settle.
 *
 * A missing error is never read as a success, which is why the pending row
 * carries a spinner rather than a hopeful tick.
 */
type ClaimPhase = 'idle' | 'claimed' | 'acting' | 'settled';
const CLAIM_ORDER: readonly ClaimPhase[] = ['idle', 'claimed', 'acting', 'settled'];
const CLAIM_STEPS: readonly TimelineStep<ClaimPhase>[] = [
  { at: 0, state: 'idle' },
  { at: 500, state: 'claimed' },
  { at: 1500, state: 'acting' },
  { at: 2600, state: 'settled' },
];

function ClaimBeforeEffectScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(CLAIM_STEPS, { active });
  const reached = (p: ClaimPhase) => CLAIM_ORDER.indexOf(phase) >= CLAIM_ORDER.indexOf(p);
  const settled = phase === 'settled';

  return (
    <div className={cn(STAGE, 'flex-col items-stretch justify-center gap-2')}>
      {/* The row: present from the claim on, and only then coloured. */}
      <div
        className={cn(
          'flex items-center gap-1.5 rounded-md border px-2 py-1.5 transition-all duration-500 motion-reduce:transition-none',
          reached('claimed') ? 'translate-y-0 opacity-100' : 'translate-y-1 opacity-0',
          settled ? 'border-success/40 bg-success/10' : 'border-dashed border-border bg-muted/40'
        )}
      >
        {settled ? (
          <Check className="h-3 w-3 shrink-0 text-success" aria-hidden="true" />
        ) : (
          <Hourglass
            className="h-3 w-3 shrink-0 animate-pulse text-muted-foreground motion-reduce:animate-none"
            aria-hidden="true"
          />
        )}
        <span className="truncate text-px-10 text-muted-foreground">
          {settled ? labels.settled : labels.claimed}
        </span>
      </div>

      {/* The act itself, between the two states — never before the row. */}
      <div
        className={cn(
          'flex items-center gap-1.5 self-end transition-opacity duration-300 motion-reduce:transition-none',
          reached('acting') && !settled ? 'opacity-100' : 'opacity-0'
        )}
      >
        <span className="text-px-10 text-muted-foreground">{labels.acting}</span>
        <Send className="h-3 w-3 text-primary" aria-hidden="true" />
      </div>
    </div>
  );
}

type FitPhase = 'all' | 'picking' | 'narrowed';
const FIT_STEPS: readonly TimelineStep<FitPhase>[] = [
  { at: 0, state: 'all' },
  { at: 1400, state: 'picking' },
  { at: 2100, state: 'narrowed' },
];

/**
 * A local model is chosen, and the panel keeps only what that model accepts:
 * the thinking ladder shrinks to the depths its server declares, and the
 * sliders it would ignore leave rather than sit there doing nothing.
 *
 * The resting frame is the narrowed one — the honest state is the offer that
 * matches the model, not the full palette.
 */
function LocalModelFitScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(FIT_STEPS, { active });
  const narrowed = phase === 'narrowed';

  return (
    <div className={cn(STAGE, 'justify-center')}>
      <div className="w-full max-w-[210px] space-y-2 rounded-lg border border-border bg-background p-2.5 shadow-sm">
        <div className="flex items-center gap-1.5">
          <Server
            className={cn(
              'h-3.5 w-3.5 shrink-0 transition-colors duration-300',
              phase === 'all' ? 'text-muted-foreground' : 'text-primary'
            )}
          />
          <SkeletonLine w="w-1/2" />
        </div>

        <div className="space-y-1.5 border-t border-border pt-2">
          <div className="flex items-center gap-1.5">
            <span className="text-px-9 font-medium text-muted-foreground">{labels.thinking}</span>
            {['a', 'b', 'c'].map((chip, index) => (
              <span
                key={chip}
                aria-hidden="true"
                className={cn(
                  'h-2 rounded-full transition-all duration-300 motion-reduce:transition-none',
                  index === 0 ? 'w-4 bg-primary/70' : 'w-3 bg-muted-foreground/30',
                  narrowed && index > 0 ? 'w-0 opacity-0' : 'opacity-100'
                )}
              />
            ))}
          </div>

          {['x', 'y'].map(row => (
            <div
              key={row}
              className={cn(
                'flex items-center gap-1.5 transition-all duration-300 motion-reduce:transition-none',
                narrowed ? '-translate-y-0.5 opacity-0' : 'translate-y-0 opacity-100'
              )}
            >
              <SkeletonLine w="w-1/3" className="h-1.5" />
              <span aria-hidden="true" className="h-1 flex-1 rounded-full bg-muted-foreground/20" />
            </div>
          ))}

          <div
            className={cn(
              'flex items-center gap-1 transition-opacity duration-300 motion-reduce:transition-none',
              narrowed ? 'opacity-100' : 'opacity-0'
            )}
          >
            <EyeOff className="h-3 w-3 shrink-0 text-muted-foreground" />
            <span className="text-px-9 text-muted-foreground">{labels.dropped}</span>
          </div>
        </div>
      </div>
    </div>
  );
}

type InitiativePhase = 'asked' | 'sweeping' | 'alone';
const INITIATIVE_STEPS: readonly TimelineStep<InitiativePhase>[] = [
  { at: 0, state: 'asked' },
  { at: 1100, state: 'sweeping' },
  { at: 2200, state: 'alone' },
];

/**
 * What LIA did when nobody asked, on its own list (ADR-270).
 *
 * The scene shows the SEPARATION rather than the act: the rows a person
 * triggered stay where they were, and the new row lands in a second list
 * headed differently. Filing them together would be the very thing the third
 * tab exists to stop — so the two headings are always both on screen, and
 * only the second one gains a line.
 */
function OwnInitiativeScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(INITIATIVE_STEPS, { active });
  const alone = phase === 'alone';

  return (
    <div className={cn(STAGE, 'flex-col items-stretch justify-center gap-2')}>
      <div className="space-y-1 rounded-md border border-border bg-background px-2 py-1.5">
        <span className="text-px-9 text-muted-foreground">{labels.asked}</span>
        <SkeletonLine w="w-3/5" />
        <SkeletonLine w="w-2/5" />
      </div>

      <div
        className={cn(
          'space-y-1 rounded-md border px-2 py-1.5 transition-colors duration-500 motion-reduce:transition-none',
          alone ? 'border-primary/40 bg-primary/5' : 'border-dashed border-border bg-muted/40'
        )}
      >
        <div className="flex items-center gap-1.5">
          <Sunrise
            className={cn(
              'h-3 w-3 shrink-0',
              alone ? 'text-primary' : 'text-muted-foreground',
              phase === 'sweeping' && 'animate-pulse motion-reduce:animate-none'
            )}
            aria-hidden="true"
          />
          <span className={cn('text-px-9', alone ? 'text-primary' : 'text-muted-foreground')}>
            {labels.alone}
          </span>
        </div>
        <div
          className={cn(
            'grid overflow-hidden transition-[grid-template-rows] duration-500 motion-reduce:transition-none',
            alone ? 'grid-rows-[1fr]' : 'grid-rows-[0fr]'
          )}
        >
          <div className="min-h-0">
            <SkeletonLine w="w-1/2" />
          </div>
        </div>
      </div>
    </div>
  );
}

type SlideFitPhase = 'crowded' | 'shrunk' | 'split';
const SLIDE_FIT_STEPS: readonly TimelineStep<SlideFitPhase>[] = [
  { at: 0, state: 'crowded' },
  { at: 1600, state: 'shrunk' },
  { at: 2800, state: 'split' },
];

/**
 * Nothing runs off the slide.
 *
 * The bars overflow their frame, shrink, then move to a second slide rather
 * than being clipped — the three states the renderer actually goes through.
 */
function SlideNeverOverflowsScene({ active }: SceneProps) {
  const phase = useLoopedTimeline(SLIDE_FIT_STEPS, { active });
  const split = phase === 'split';
  const crowded = phase === 'crowded';
  return (
    <div className={cn(STAGE, 'flex-row items-center justify-center gap-2')}>
      <div
        className={cn(
          'relative overflow-hidden rounded-md border bg-card/70 p-1.5 transition-all duration-700 ease-out',
          'h-12 w-20',
          crowded ? 'border-amber-500/60' : 'border-border/60'
        )}
      >
        <div
          className={cn(
            'space-y-1 transition-all duration-700 ease-out',
            crowded ? 'scale-100' : 'scale-90 origin-top'
          )}
        >
          {[0, 1, 2, 3, 4].map(index => (
            <SkeletonLine
              key={index}
              w={index % 2 === 0 ? 'w-full' : 'w-4/5'}
              className={cn(
                'h-1 transition-opacity duration-500',
                split && index > 2 ? 'opacity-0' : 'opacity-100'
              )}
            />
          ))}
        </div>
      </div>
      <div
        className={cn(
          'overflow-hidden rounded-md border border-border/60 bg-card/70 p-1.5 transition-all duration-700 ease-out',
          'h-12',
          split ? 'w-20 opacity-100' : 'w-0 border-transparent p-0 opacity-0'
        )}
      >
        <div className="space-y-1">
          <SkeletonLine w="w-4/5" className="h-1" />
          <SkeletonLine w="w-full" className="h-1" />
        </div>
      </div>
    </div>
  );
}

type ButtonPhase = 'idle' | 'pressed' | 'again' | 'done';
const BUTTON_STEPS: readonly TimelineStep<ButtonPhase>[] = [
  { at: 0, state: 'idle' },
  { at: 800, state: 'pressed' },
  { at: 1700, state: 'again' },
  { at: 2700, state: 'done' },
];

/**
 * A button that stays itself: while it waits it keeps its label, its size and
 * its focus, shows a small spinner in its corner and ignores a second press.
 */
function ButtonStaysItselfScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(BUTTON_STEPS, { active });
  const busy = phase === 'pressed' || phase === 'again';
  return (
    <div className={cn(STAGE, 'justify-center gap-2')}>
      <span
        className={cn(
          'relative inline-flex items-center gap-1.5 rounded-md border border-primary/50 bg-primary/10 px-4 py-1.5 text-px-10 font-medium text-primary transition-shadow duration-300',
          busy && 'ring-2 ring-primary/40'
        )}
      >
        {phase === 'done' && <Check className="h-3 w-3" />}
        {labels.save}
        <Loader2
          className={cn(
            'absolute -right-1.5 -top-1.5 h-3 w-3 rounded-full bg-background text-primary transition-opacity',
            busy ? 'opacity-100' : 'opacity-0',
            busy && active && 'animate-spin'
          )}
        />
      </span>
      <MiniToast
        icon={Check}
        tone="success"
        className={cn(
          'transition-all duration-500',
          phase === 'done' ? 'translate-y-0 opacity-100' : 'translate-y-1 opacity-0'
        )}
      >
        {labels.saved}
      </MiniToast>
      <Cursor
        className={cn(
          busy ? 'left-[56%] top-[44%] opacity-100' : 'left-[70%] top-[70%] opacity-0',
          phase === 'again' && 'scale-90'
        )}
      />
    </div>
  );
}

type RefreshPhase = 'focused' | 'reading' | 'moved';
const REFRESH_STEPS: readonly TimelineStep<RefreshPhase>[] = [
  { at: 0, state: 'focused' },
  { at: 900, state: 'reading' },
  { at: 2100, state: 'moved' },
];
const REFRESH_ORDER: Record<RefreshPhase, readonly ('above' | 'kept' | 'below')[]> = {
  focused: ['above', 'kept', 'below'],
  reading: ['above', 'kept', 'below'],
  moved: ['kept', 'above', 'below'],
};

/**
 * A list read again after a change: what is shown stays while the read runs, and the focus
 * ring follows the row it was on when the answer moves it (ADR-206 amendment 2026-11-26).
 */
function RefreshInPlaceScene({ active }: SceneProps) {
  const phase = useLoopedTimeline(REFRESH_STEPS, { active });
  const reading = phase === 'reading';
  return (
    <div className={STAGE}>
      <div className="relative flex w-full max-w-[220px] flex-col gap-1 rounded-lg border border-border bg-background p-2 shadow-sm">
        <RefreshCw
          className={cn(
            'absolute -right-1.5 -top-1.5 h-3 w-3 rounded-full bg-background text-primary transition-opacity',
            reading ? 'opacity-100' : 'opacity-0',
            reading && active && 'animate-spin'
          )}
          aria-hidden="true"
        />
        {REFRESH_ORDER[phase].map(row => (
          <span
            key={row}
            className={cn(
              'flex items-center gap-1.5 rounded-md px-1.5 py-1',
              row === 'kept' && 'ring-2 ring-primary/50'
            )}
          >
            <span className="h-2 w-2 shrink-0 rounded-full bg-primary/30" />
            <SkeletonLine w={row === 'kept' ? 'w-28' : 'w-20'} />
          </span>
        ))}
      </div>
    </div>
  );
}

type LinePhase = 'mixed' | 'one';
const LINE_STEPS: readonly TimelineStep<LinePhase>[] = [
  { at: 0, state: 'mixed' },
  { at: 1300, state: 'one' },
];

/**
 * One neutral line (owner rule 2026-10-21): first, panels edged at assorted
 * strengths and a rule drawn between two panels; then every edge takes the one
 * `border` token, and the only rule left separates two sections INSIDE a panel.
 */
function OneLineScene({ active }: SceneProps) {
  const phase = useLoopedTimeline(LINE_STEPS, { active });
  const one = phase === 'one';
  return (
    <div className={cn(STAGE, 'justify-center gap-1.5')}>
      <div
        className={cn(
          'w-3/4 rounded-lg border bg-background px-2 py-1.5 transition-colors duration-700',
          one ? 'border-border' : 'border-foreground/40'
        )}
      >
        <SkeletonLine w="w-1/2" />
        <div
          className={cn(
            'my-1.5 h-px transition-colors duration-700',
            one ? 'bg-border' : 'bg-transparent'
          )}
        />
        <SkeletonLine w="w-2/3" />
      </div>
      <div
        className={cn(
          'h-px w-3/4 bg-foreground/30 transition-opacity duration-700',
          one ? 'opacity-0' : 'opacity-100'
        )}
      />
      <div
        className={cn(
          'w-3/4 rounded-lg border bg-background px-2 py-1.5 transition-colors duration-700',
          one ? 'border-border' : 'border-foreground/10'
        )}
      >
        <SkeletonLine w="w-3/5" />
      </div>
    </div>
  );
}

type SharedPhase = 'closed' | 'open';
const SHARED_STEPS: readonly TimelineStep<SharedPhase>[] = [
  { at: 0, state: 'closed' },
  { at: 1100, state: 'open' },
];

/**
 * Under a capability's line, whom it was shared with — one row per recipient,
 * folded until asked for.
 */
function SharedWithScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(SHARED_STEPS, { active });
  const open = phase === 'open';
  return (
    <div className={cn(STAGE, 'justify-center')}>
      <div className="w-3/4 self-center rounded-lg border border-border bg-background px-2.5 py-2">
        <div className="flex items-center gap-1.5">
          <Blocks className="h-3 w-3 shrink-0 text-primary" aria-hidden="true" />
          <SkeletonLine w="w-1/2" />
        </div>
        <SkeletonLine w="w-5/6" className="mt-1.5 h-1" />
        <div className="mt-2 border-t border-border pt-1.5 text-px-9 text-muted-foreground">
          <span className="flex items-center gap-1">
            <ChevronDown
              className={cn(
                'h-3 w-3 shrink-0 transition-transform duration-300 motion-reduce:transition-none',
                !open && '-rotate-90'
              )}
              aria-hidden="true"
            />
            {labels.shared}
          </span>
          <span
            className={cn(
              'mt-1 block space-y-1 overflow-hidden pl-4 transition-all duration-300 ease-out motion-reduce:transition-none',
              open ? 'max-h-10 opacity-100' : 'max-h-0 opacity-0'
            )}
          >
            {[0, 1].map(row => (
              <span key={row} className="flex items-center gap-1.5">
                <User className="h-3 w-3 shrink-0" aria-hidden="true" />
                <SkeletonLine w={row === 0 ? 'w-14' : 'w-10'} className="h-1.5" />
                <SkeletonLine w="w-6" className="h-1" />
              </span>
            ))}
          </span>
        </div>
      </div>
    </div>
  );
}

type ReadingWidthPhase = 'narrow' | 'wide';
const READING_WIDTH_STEPS: readonly TimelineStep<ReadingWidthPhase>[] = [
  { at: 0, state: 'narrow' },
  { at: 1200, state: 'wide' },
];

/**
 * The window widens and the bubble follows it: the words fill the bubble as the table does,
 * at the same height of line (ADR-177 amendment: no reading width inside a chat answer).
 */
function ReadingWidthScene({ active }: SceneProps) {
  const phase = useLoopedTimeline(READING_WIDTH_STEPS, { active });
  return (
    <div className={STAGE}>
      <div
        className={cn(
          'flex flex-col gap-1.5 rounded-lg border border-border bg-background p-2 shadow-sm transition-[width] duration-700 motion-reduce:transition-none',
          phase === 'wide' ? 'w-full' : 'w-3/5'
        )}
      >
        <SkeletonLine w="w-full" />
        <SkeletonLine w="w-11/12" />
        <SkeletonLine w="w-full" />
        <div className="grid h-6 grid-cols-4 gap-1">
          {[0, 1, 2, 3].map(cell => (
            <span key={cell} className="rounded-sm bg-primary/15" />
          ))}
        </div>
      </div>
    </div>
  );
}

type SourcedValuePhase = 'proposed' | 'quoted' | 'checked';
const SOURCED_VALUE_STEPS: readonly TimelineStep<SourcedValuePhase>[] = [
  { at: 0, state: 'proposed' },
  { at: 1100, state: 'quoted' },
  { at: 2100, state: 'checked' },
];

/**
 * A value proposed for a contact names the message that says it, and the check is the code's:
 * the resting frame is the value ticked under its source.
 */
function ValueWithSourceScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(SOURCED_VALUE_STEPS, { active });
  return (
    <div className={cn(STAGE, 'gap-2')}>
      <div className="flex w-full max-w-[220px] items-center gap-2 rounded-md border border-border bg-background px-2.5 py-1.5 text-px-10 shadow-sm">
        <Phone className="h-3 w-3 shrink-0 text-muted-foreground" aria-hidden="true" />
        <span className="min-w-0 flex-1 truncate text-foreground/80">{labels.value}</span>
        <CircleCheck
          className={cn(
            'h-3.5 w-3.5 shrink-0 text-primary transition-all duration-300 motion-reduce:transition-none',
            phase === 'checked' ? 'scale-100 opacity-100' : 'scale-50 opacity-0'
          )}
          aria-hidden="true"
        />
      </div>
      <div
        className={cn(
          'w-full max-w-[220px] rounded-md border border-l-2 border-border border-l-primary/50 bg-background px-2.5 py-1.5 shadow-sm transition-all duration-300 motion-reduce:transition-none',
          phase === 'proposed' ? 'translate-y-1 opacity-0' : 'translate-y-0 opacity-100'
        )}
      >
        <span className="flex items-center gap-1 text-px-8 text-muted-foreground">
          <Mail className="h-2.5 w-2.5 shrink-0" aria-hidden="true" />
          {labels.source}
        </span>
        <span className="mt-1 block truncate text-px-10 text-foreground/80">{labels.quote}</span>
      </div>
    </div>
  );
}

type SkillsUsagePhase = 'rows' | 'asked' | 'kept';
const SKILLS_USAGE_STEPS: readonly TimelineStep<SkillsUsagePhase>[] = [
  { at: 0, state: 'rows' },
  { at: 1200, state: 'asked' },
  { at: 2600, state: 'kept' },
];

/**
 * Two skills: one says it was used, the other that it was not, and is offered to
 * be switched off or kept. Keeping it is the resting frame: nothing was removed.
 */
function SkillsUsageScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(SKILLS_USAGE_STEPS, { active });
  return (
    <div className={cn(STAGE, 'gap-1.5')}>
      <div className="flex w-full max-w-[230px] flex-col gap-1">
        <div className="flex items-center gap-2 rounded-md border border-border bg-background px-2 py-1">
          <Blocks className="h-3 w-3 shrink-0 text-primary" aria-hidden="true" />
          <SkeletonLine w="w-10" />
          <span className="ml-auto shrink-0 truncate text-px-9 font-medium text-primary">
            {labels.used}
          </span>
        </div>
        <div className="flex items-center gap-2 rounded-md border border-border bg-background px-2 py-1">
          <Blocks className="h-3 w-3 shrink-0 text-muted-foreground" aria-hidden="true" />
          <SkeletonLine w="w-8" />
          <span
            className={cn(
              'ml-auto shrink-0 truncate text-px-9 font-medium transition-colors duration-300 motion-reduce:transition-none',
              phase === 'kept' ? 'text-muted-foreground' : 'text-warning'
            )}
          >
            {labels.unused}
          </span>
        </div>
      </div>
      <div
        className={cn(
          'flex gap-1.5 transition-opacity duration-300 motion-reduce:transition-none',
          phase === 'rows' ? 'opacity-0' : 'opacity-100'
        )}
      >
        <MiniChip>{labels.off}</MiniChip>
        <MiniChip pressed={phase === 'kept'}>{labels.keep}</MiniChip>
      </div>
    </div>
  );
}

type FreshPhase = 'open' | 'notice' | 'pointed';
const FRESH_STEPS: readonly TimelineStep<FreshPhase>[] = [
  { at: 0, state: 'open' },
  { at: 1400, state: 'notice' },
  { at: 2800, state: 'pointed' },
];

/**
 * A page opened before an update says so (ADR-411): when the tab comes back, a notice offers
 * the reload; nothing reloads by itself. Resting frame: the notice, its button pointed.
 */
function PageFreshnessScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(FRESH_STEPS, { active });
  const notice = phase !== 'open';
  return (
    <div className={STAGE}>
      <div className="relative flex h-24 w-full max-w-[15rem] flex-col gap-1.5 rounded-md border border-border bg-background p-2">
        <span className="h-2 w-2/3 rounded-full bg-muted-foreground/15" />
        <span className="h-2 w-1/2 rounded-full bg-muted-foreground/15" />
        <span className="h-2 w-3/4 rounded-full bg-muted-foreground/15" />
        <div
          className={cn(
            'absolute inset-x-2 bottom-2 flex items-center gap-1.5 rounded-md border border-border bg-background px-2 py-1 shadow-sm transition-all duration-500 motion-reduce:transition-none',
            notice ? 'translate-y-0 opacity-100' : 'translate-y-3 opacity-0'
          )}
        >
          <RefreshCw className="h-3 w-3 shrink-0 text-primary" aria-hidden="true" />
          <span className="min-w-0 flex-1 truncate text-px-9">{labels.title}</span>
          <span
            className={cn(
              'rounded-md bg-primary px-1.5 py-0.5 text-px-9 font-semibold text-primary-foreground transition-shadow duration-300',
              phase === 'pointed' && 'ring-2 ring-ring'
            )}
          >
            {labels.reload}
          </span>
        </div>
      </div>
      <Cursor
        className={cn(
          phase === 'pointed' ? 'left-[71%] top-[66%]' : 'left-[86%] top-[96%] opacity-0'
        )}
      />
    </div>
  );
}

type DoubtPhase = 'text' | 'mark' | 'settled';
const DOUBT_STEPS: readonly TimelineStep<DoubtPhase>[] = [
  { at: 0, state: 'text' },
  { at: 1200, state: 'mark' },
  { at: 2400, state: 'settled' },
];

/**
 * A figure a News translation could not check stays readable (ADR-402 amendment (t)):
 * the article opens, a note under its passage gives the original, and the mention
 * goes with the title — nothing is refused for a doubt.
 */
function DoubtBesidePassageScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(DOUBT_STEPS, { active });
  const marked = phase !== 'text';
  return (
    <div className={cn(STAGE, 'justify-center')}>
      <div className="w-full max-w-[210px] space-y-1.5 rounded-md border border-border bg-background p-2">
        <div className="flex items-center gap-1.5">
          <SkeletonLine w="w-1/2" className="h-2" />
          <MiniChip
            className={cn(
              'ml-auto px-1.5 py-0.5 text-px-9 transition-opacity duration-500 motion-reduce:transition-none',
              marked ? 'opacity-100' : 'opacity-0'
            )}
          >
            {labels.mark}
          </MiniChip>
        </div>
        <SkeletonLine w="w-full" className="h-1.5" />
        <SkeletonLine w="w-4/5" className="h-1.5" />
        <div
          className={cn(
            'flex items-start gap-1 overflow-hidden rounded border border-border bg-muted/40 px-1.5 transition-all duration-500 ease-out motion-reduce:transition-none',
            phase === 'settled' ? 'max-h-10 py-1 opacity-100' : 'max-h-0 py-0 opacity-0'
          )}
        >
          <Info className="mt-px h-3 w-3 shrink-0 text-primary" aria-hidden="true" />
          <span className="truncate text-px-9 text-muted-foreground">{labels.original}</span>
        </div>
        <SkeletonLine w="w-3/5" className="h-1.5" />
      </div>
    </div>
  );
}

type PageTryPhase = 'writing' | 'running' | 'ready';
const PAGE_TRY_STEPS: readonly TimelineStep<PageTryPhase>[] = [
  { at: 0, state: 'writing' },
  { at: 1100, state: 'running' },
  { at: 2500, state: 'ready' },
];

/**
 * A page the model writes in the chat is run before it is announced (ADR-370 amendment
 * 2026-12-24): first the trial, then « ready » — a page that broke is said, never
 * presented as finished.
 */
function PageRunsFirstScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(PAGE_TRY_STEPS, { active });
  return (
    <div className={cn(STAGE, 'justify-center')}>
      <div className="w-full max-w-[200px] space-y-1.5 rounded-md border border-border bg-background p-2">
        {phase === 'ready' ? (
          <div className="grid grid-cols-4 gap-1" aria-hidden="true">
            {Array.from({ length: 8 }, (_, index) => (
              <span
                key={index}
                className={cn('h-3 rounded-sm', index === 7 ? 'bg-primary/70' : 'bg-muted')}
              />
            ))}
          </div>
        ) : (
          <div className="space-y-1">
            <SkeletonLine w="w-full" className="h-1.5" />
            <SkeletonLine w="w-2/3" className="h-1.5" />
          </div>
        )}
        <div className="flex items-center gap-1 text-px-9">
          {phase === 'ready' ? (
            <Check className="h-3 w-3 shrink-0 text-success" aria-hidden="true" />
          ) : (
            <Loader2
              className={cn(
                'h-3 w-3 shrink-0 text-muted-foreground',
                phase === 'running' && 'animate-spin motion-reduce:animate-none'
              )}
              aria-hidden="true"
            />
          )}
          <span className={phase === 'ready' ? 'text-foreground/80' : 'text-muted-foreground'}>
            {phase === 'ready' ? labels.ready : labels.running}
          </span>
        </div>
      </div>
    </div>
  );
}

export const UNSEEN_SCENES: Readonly<Record<string, SceneComponent>> = {
  doubt_beside_passage: DoubtBesidePassageScene,
  page_runs_first: PageRunsFirstScene,
  skills_usage: SkillsUsageScene,
  one_line: OneLineScene,
  activity_timeline: ActivityTimelineScene,
  own_initiative: OwnInitiativeScene,
  claim_before_effect: ClaimBeforeEffectScene,
  readable_at_a_glance: ReadableAtAGlanceScene,
  oled_black: OledBlackScene,
  auto_appearance: AutoAppearanceScene,
  icon_styles: IconStylesScene,
  text_size: TextSizeScene,
  capability_map: CapabilityMapScene,
  capability_honesty: CapabilityHonestyScene,
  demo_offer: DemoOfferScene,
  habit_status_holds: HabitStatusHoldsScene,
  finished_answer: FinishedAnswerScene,
  air_quality_honesty: AirQualityHonestyScene,
  plugin_report: PluginReportScene,
  background_response: BackgroundResponseScene,
  widgets_travel: WidgetsTravelScene,
  cost_transparency: CostTransparencyScene,
  pricing_workbook: PricingWorkbookScene,
  haptics: HapticsScene,
  a11y_care: A11yCareScene,
  frosted_glass: FrostedGlassScene,
  narrow_screens: NarrowScreensScene,
  local_model_fit: LocalModelFitScene,
  slide_never_overflows: SlideNeverOverflowsScene,
  button_stays_itself: ButtonStaysItselfScene,
  refresh_in_place: RefreshInPlaceScene,
  shared_with: SharedWithScene,
  reading_width: ReadingWidthScene,
  value_with_source: ValueWithSourceScene,
  page_freshness: PageFreshnessScene,
};
