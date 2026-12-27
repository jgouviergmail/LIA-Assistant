'use client';

/**
 * « Du matin au soir » (owner's direction of 2026-12-19): three days a visitor recognises —
 * at work, with the family, for oneself — four moments each, replayed the way the application
 * looks: the person on the left, LIA on the right (a rose tint when LIA speaks first), a card,
 * the cost under LIA's answer.
 *
 * Every sentence is in the page whatever the selected day (hidden panels keep their text), so
 * search engines and AI assistants read the whole replay. The moments advance on their own,
 * a pause stops them, a click on a moment takes control; a visitor who asked for less motion
 * gets the four moments laid out at once.
 */

import { type KeyboardEvent, useEffect, useRef, useState } from 'react';

import {
  Cake,
  CalendarDays,
  Clapperboard,
  CloudRain,
  Globe,
  type LucideIcon,
  Mail,
  NotebookPen,
  Pause,
  Phone,
  Play,
  RadioSet,
  Repeat,
  UserRound,
  Users,
} from '@/lib/icons';
import { cn } from '@/lib/utils';

import { useStillMotion } from './use-still-motion';

/** How long a moment stays before the next one, in milliseconds. */
export const DAY_MOMENT_MS = 4_500;

/** The three days, in the order they are offered. */
export type DayId = 'work' | 'family' | 'personal';

/** What a moment shows, which picks its card's icon. */
export type MomentKind =
  | 'brief'
  | 'person'
  | 'approval'
  | 'routine'
  | 'weather'
  | 'peers'
  | 'call'
  | 'birthday'
  | 'radio'
  | 'browser'
  | 'media'
  | 'journal';

/** One moment of a day, its words already in the page's language. */
export interface ReplayMoment {
  time: string;
  kind: MomentKind;
  /** Who speaks first: the person, or LIA on its own initiative. */
  initiative: 'person' | 'lia';
  /** The one line the timeline shows. */
  caption: string;
  /** What the person writes, when they speak first. */
  ask: string | null;
  answer: string;
  cardTitle: string;
  cardLines: readonly string[];
  /** Buttons the card shows, drawn as an illustration. */
  actions: readonly string[];
  /** The cost under LIA's answer, already formatted. */
  cost: string;
}

export interface ReplayDay {
  id: DayId;
  label: string;
  moments: readonly ReplayMoment[];
}

interface DayReplayProps {
  days: readonly ReplayDay[];
  labels: { play: string; pause: string; note: string };
}

const KIND_ICONS: Record<MomentKind, LucideIcon> = {
  brief: CalendarDays,
  person: UserRound,
  approval: Mail,
  routine: Repeat,
  weather: CloudRain,
  peers: Users,
  call: Phone,
  birthday: Cake,
  radio: RadioSet,
  browser: Globe,
  media: Clapperboard,
  journal: NotebookPen,
};

export function DayReplay({ days, labels }: DayReplayProps) {
  const still = useStillMotion();
  const [dayIndex, setDayIndex] = useState(0);
  const [momentIndex, setMomentIndex] = useState(0);
  const [playing, setPlaying] = useState(true);
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);

  const moments = days[dayIndex]?.moments ?? [];

  useEffect(() => {
    if (still || !playing || moments.length < 2) return;
    const timer = window.setInterval(
      () => setMomentIndex(current => (current + 1) % moments.length),
      DAY_MOMENT_MS
    );
    return () => window.clearInterval(timer);
  }, [still, playing, moments.length, dayIndex]);

  const selectDay = (index: number, focus = false) => {
    const next = (index + days.length) % days.length;
    setDayIndex(next);
    setMomentIndex(0);
    if (focus) tabRefs.current[next]?.focus();
  };

  const onTabKey = (event: KeyboardEvent<HTMLButtonElement>, index: number) => {
    const moves: Record<string, number> = {
      ArrowRight: index + 1,
      ArrowLeft: index - 1,
      Home: 0,
      End: days.length - 1,
    };
    if (!(event.key in moves)) return;
    event.preventDefault();
    selectDay(moves[event.key], true);
  };

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-center gap-3">
        <div role="tablist" className="flex flex-wrap justify-center gap-2">
          {days.map((day, index) => {
            const selected = index === dayIndex;
            return (
              <button
                key={day.id}
                ref={element => {
                  tabRefs.current[index] = element;
                }}
                type="button"
                role="tab"
                id={`day-tab-${day.id}`}
                aria-selected={selected}
                aria-controls={`day-panel-${day.id}`}
                tabIndex={selected ? 0 : -1}
                onClick={() => selectDay(index)}
                onKeyDown={event => onTabKey(event, index)}
                className={cn(
                  'rounded-lg border px-4 py-2 text-sm font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
                  selected
                    ? 'border-primary bg-primary text-primary-foreground'
                    : 'border-border bg-card/60 text-foreground hover:bg-muted'
                )}
              >
                {day.label}
              </button>
            );
          })}
        </div>
        {!still && (
          <button
            type="button"
            onClick={() => setPlaying(current => !current)}
            className="inline-flex size-10 items-center justify-center rounded-lg border border-border bg-card/60 text-foreground hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            aria-label={playing ? labels.pause : labels.play}
          >
            {playing ? (
              <Pause className="size-4" aria-hidden="true" />
            ) : (
              <Play className="size-4" aria-hidden="true" />
            )}
          </button>
        )}
      </div>

      {days.map((day, index) => {
        const selected = index === dayIndex;
        return (
          <div
            key={day.id}
            role="tabpanel"
            id={`day-panel-${day.id}`}
            aria-labelledby={`day-tab-${day.id}`}
            hidden={!selected}
            className="grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)] lg:items-start"
          >
            <ol className="flex flex-col gap-2">
              {day.moments.map((step, stepIndex) => {
                const active = selected && stepIndex === momentIndex;
                return (
                  <li key={`${day.id}-${step.time}`}>
                    <button
                      type="button"
                      aria-current={active ? 'step' : undefined}
                      onClick={() => {
                        setMomentIndex(stepIndex);
                        setPlaying(false);
                      }}
                      className={cn(
                        'flex w-full items-baseline gap-3 rounded-lg border px-4 py-3 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
                        active
                          ? 'border-primary/40 bg-primary/10'
                          : 'border-border bg-card/40 hover:bg-muted'
                      )}
                    >
                      <span className="w-14 shrink-0 text-sm font-semibold tabular-nums text-primary">
                        {step.time}
                      </span>
                      <span className="text-sm leading-6 text-foreground">{step.caption}</span>
                    </button>
                  </li>
                );
              })}
            </ol>

            <div className="flex flex-col gap-4">
              {(still ? day.moments : day.moments.slice(momentIndex, momentIndex + 1)).map(step => (
                <ReplayScene key={`${day.id}-scene-${step.time}`} moment={step} />
              ))}
            </div>
          </div>
        );
      })}

      <p className="text-center text-xs text-muted-foreground">{labels.note}</p>
    </div>
  );
}

/** One moment, as the application would show it. */
function ReplayScene({ moment }: { moment: ReplayMoment }) {
  const Icon = KIND_ICONS[moment.kind];
  return (
    <div
      data-testid="replay-scene"
      className="lia-replay-scene rounded-surface border border-border bg-card/80 p-4 shadow-sm sm:p-5"
    >
      <p className="mb-3 text-xs font-semibold tabular-nums text-muted-foreground">{moment.time}</p>
      <div className="flex flex-col gap-3">
        {moment.ask && (
          <div className="max-w-[85%] self-start rounded-xl rounded-tl-none bg-muted px-4 py-2.5 text-sm leading-6 text-foreground">
            {moment.ask}
          </div>
        )}
        <div className="flex max-w-[92%] flex-col items-end gap-1 self-end">
          <div
            className={cn(
              'rounded-xl rounded-tr-none px-4 py-2.5 text-sm leading-6 text-foreground',
              moment.initiative === 'lia'
                ? 'border border-rose-400/30 bg-rose-500/10'
                : 'border border-primary/20 bg-primary/10'
            )}
          >
            {moment.answer}
          </div>
          <span className="text-xs tabular-nums text-muted-foreground">{moment.cost}</span>
        </div>
        <div className="rounded-lg border border-border bg-background/70 p-3">
          <p className="flex items-center gap-2 text-sm font-semibold text-foreground">
            <Icon className="size-4 text-primary" aria-hidden="true" />
            {moment.cardTitle}
          </p>
          <ul className="mt-1.5 flex flex-col gap-0.5 text-sm leading-6 text-muted-foreground">
            {moment.cardLines.map(line => (
              <li key={line}>{line}</li>
            ))}
          </ul>
          {moment.actions.length > 0 && (
            <div className="mt-3 flex flex-wrap gap-2" aria-hidden="true">
              {moment.actions.map((action, index) => (
                <span
                  key={action}
                  className={cn(
                    'rounded-lg px-3 py-1.5 text-xs font-semibold',
                    index === 0
                      ? 'bg-primary text-primary-foreground'
                      : 'border border-border text-foreground'
                  )}
                >
                  {action}
                </span>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
