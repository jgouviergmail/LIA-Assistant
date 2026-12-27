'use client';

/**
 * The moments a scene of the user guide is made of: LIA's own interface in
 * miniature, one drawing per kind (`lib/user-guide/visuals.ts`).
 *
 * Purely decorative: the whole stage is hidden from assistive technologies and
 * nothing here can take the focus. Theme tokens only, so a scene follows the
 * reader's theme, accent and font. At rest every drawing shows its last state;
 * the classes of `styles/user-guide.css` add the motion.
 */

import Image from 'next/image';
import type { CSSProperties, ReactNode } from 'react';

import type { TextTranslator } from '@/i18n/types';
import { LIA_MARK_SRC } from '@/lib/brand';
import { ArrowRight, CalendarClock, Check, CheckCircle2, FileText, Handshake } from '@/lib/icons';
import { SETTINGS_SEARCH_META } from '@/lib/settings-search';
import { SETTINGS_SECTION_ICONS } from '@/lib/settings-section-icons';
import type { SceneBeat, SceneBeatKind } from '@/lib/user-guide/visuals';
import { cn } from '@/lib/utils';

/** The rank of a line inside its moment, read by the stylesheet. */
const line = (rank: number) => ({ '--line': rank }) as CSSProperties;

/** Words in pairs: a title and its detail, a time and its event. */
function pairs(words: readonly string[]): readonly (readonly [string, string])[] {
  return words.flatMap((word, index) =>
    index % 2 === 0 ? [[word, words[index + 1] ?? ''] as const] : []
  );
}

/**
 * The person speaks on the left, LIA on the right, as in the chat. The bubble has its shape
 * and its width; the side is its parent's to give (`beatSide`). Exported for the guided tour,
 * whose answers hold more than words (`components/onboarding/steps/ToneStep.tsx`).
 */
export function Bubble({ from, children }: { from: 'person' | 'lia'; children: ReactNode }) {
  if (from === 'person') {
    return (
      // The tint lies on a card: alone, it let the dots of the ground through the words.
      <div className="w-fit max-w-[88%] rounded-lg rounded-tl-none bg-card shadow-sm">
        <div className="rounded-lg rounded-tl-none border border-primary/30 bg-primary/10 px-3.5 py-2.5 text-sm leading-snug">
          {children}
        </div>
      </div>
    );
  }
  return (
    <div className="flex max-w-[92%] items-end gap-2">
      <div className="min-w-0 rounded-lg rounded-br-none border border-border bg-card px-3.5 py-2.5 text-sm leading-snug shadow-sm">
        {children}
      </div>
      <Image src={LIA_MARK_SRC} alt="" width={24} height={24} className="shrink-0" />
    </div>
  );
}

const WAVE_HEIGHTS = ['h-2', 'h-4', 'h-3', 'h-5', 'h-2.5', 'h-4', 'h-3', 'h-5', 'h-2'] as const;

function Wave() {
  return (
    <span className="mb-1.5 flex h-5 items-center gap-0.5">
      {WAVE_HEIGHTS.map((height, rank) => (
        <span
          key={rank}
          style={line(rank)}
          className={cn('guide-wave-bar w-1 rounded-full bg-primary/70', height)}
        />
      ))}
    </span>
  );
}

function Work({ words, icons }: { words: readonly string[]; icons: Work['icons'] }) {
  return (
    <ul className="w-fit space-y-1.5 rounded-lg border border-dashed border-border bg-card px-3 py-2">
      {icons.map((Icon, rank) => (
        <li
          key={rank}
          style={line(rank)}
          className="guide-line flex items-center gap-2 text-xs text-muted-foreground"
        >
          <Icon className="h-3.5 w-3.5 shrink-0 text-primary" />
          <span className="min-w-0">{words[rank]}</span>
          <Check className="ml-auto h-3.5 w-3.5 shrink-0 text-success" />
        </li>
      ))}
    </ul>
  );
}
type Work = Extract<SceneBeat, { kind: 'work' }>;

function ItemCard({ words, icon: Icon }: { words: readonly string[]; icon: Card['icon'] }) {
  const [title, ...lines] = words;
  return (
    <div className="w-full max-w-sm rounded-lg border border-border bg-card p-3.5 shadow-sm">
      <p className="flex items-center gap-2 text-sm font-semibold">
        <Icon className="h-4 w-4 shrink-0 text-primary" />
        <span className="min-w-0">{title}</span>
      </p>
      {lines.map((text, rank) => (
        <p
          key={rank}
          style={line(rank)}
          className="guide-line mt-1.5 text-xs text-muted-foreground"
        >
          {text}
        </p>
      ))}
    </div>
  );
}
type Card = Extract<SceneBeat, { kind: 'card' }>;

/** The approval card's buttons, under the labels they really wear. */
function Approve({ t }: { t: TextTranslator }) {
  const shape = 'rounded-lg px-3 py-1.5 text-xs font-medium';
  return (
    <div className="flex flex-wrap justify-end gap-2">
      <span className={cn(shape, 'guide-press bg-primary text-primary-foreground shadow-sm')}>
        {t('chat.hitl.actions.confirm')}
      </span>
      <span className={cn(shape, 'border border-border bg-card')}>
        {t('chat.hitl.actions.edit')}
      </span>
      <span className={cn(shape, 'border border-border bg-card text-muted-foreground')}>
        {t('chat.hitl.actions.cancel')}
      </span>
    </div>
  );
}

function Notice({ words, icon: Icon }: { words: readonly string[]; icon: Card['icon'] }) {
  return (
    <div className="flex w-full max-w-sm items-start gap-3 rounded-lg border border-border bg-card p-3 shadow-md">
      <span className="flex shrink-0 rounded-lg bg-primary/10 p-2">
        <Icon className="h-4 w-4 text-primary" />
      </span>
      <span className="min-w-0">
        <span className="block text-sm font-semibold">{words[0]}</span>
        <span className="mt-0.5 block text-xs text-muted-foreground">{words[1]}</span>
      </span>
    </div>
  );
}

function Tiles({ words, icons }: { words: readonly string[]; icons: Work['icons'] }) {
  const details = pairs(words);
  return (
    <ul className="grid w-full grid-cols-2 gap-2.5">
      {icons.map((Icon, rank) => (
        <li
          key={rank}
          style={line(rank)}
          className="guide-line min-w-0 rounded-lg border border-border bg-card p-3 shadow-sm"
        >
          <span className="flex items-center gap-2 text-xs font-semibold">
            <Icon className="h-4 w-4 shrink-0 text-primary" />
            <span className="min-w-0">{details[rank]?.[0]}</span>
          </span>
          <span className="mt-1 block text-xs text-muted-foreground">{details[rank]?.[1]}</span>
        </li>
      ))}
    </ul>
  );
}

function Agenda({ words }: { words: readonly string[] }) {
  const rows = pairs(words);
  return (
    <ul className="w-full max-w-sm divide-y divide-border rounded-lg border border-border bg-card shadow-sm">
      {rows.map(([time, title], rank) => {
        const added = rank === rows.length - 1;
        return (
          <li
            key={rank}
            style={line(rank)}
            className={cn(
              'guide-line flex items-center gap-3 px-3.5 py-2 text-xs',
              added && 'rounded-b-lg bg-primary/10 font-semibold text-primary'
            )}
          >
            <span className="w-14 shrink-0 tabular-nums">{time}</span>
            <span className="min-w-0">{title}</span>
            {added && <Check className="ml-auto h-3.5 w-3.5 shrink-0" />}
          </li>
        );
      })}
    </ul>
  );
}

function Files({ words }: { words: readonly string[] }) {
  return (
    <ul className="flex w-full flex-wrap justify-center gap-2">
      {words.map((name, rank) => (
        <li
          key={rank}
          style={line(rank)}
          className="guide-line inline-flex items-center gap-1.5 rounded-lg border border-border bg-card px-3 py-2 text-xs shadow-sm"
        >
          <FileText className="h-3.5 w-3.5 shrink-0 text-primary" />
          {name}
        </li>
      ))}
    </ul>
  );
}

function Page({ words }: { words: readonly string[] }) {
  const [title, ...lines] = words;
  return (
    <div className="w-full max-w-xs rounded-lg border border-border bg-card p-4 shadow-md">
      <p className="border-b border-border pb-2 text-sm font-semibold">{title}</p>
      {lines.map((text, rank) => (
        <p
          key={rank}
          style={line(rank)}
          className="guide-line mt-2 flex gap-2 text-xs text-muted-foreground"
        >
          <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-primary/60" />
          <span className="min-w-0">{text}</span>
        </p>
      ))}
    </div>
  );
}

const COLUMN_STARTS = ['col-start-1', 'col-start-2', 'col-start-3'] as const;

/** Three columns; the ticket stands in the last, where its journey ends. */
function Board({ words }: { words: readonly string[] }) {
  return (
    <div
      // One step of the journey, beyond the ticket's own width: its margins and the gap.
      style={{ '--guide-step': '1.25rem' } as CSSProperties}
      className="grid w-full grid-cols-3 gap-2"
    >
      {COLUMN_STARTS.map((column, rank) => (
        <div
          key={column}
          className={cn('row-start-1 min-h-28 rounded-lg border border-border bg-card', column)}
        >
          <p className="border-b border-border px-1 py-1.5 text-center text-xs font-medium text-muted-foreground">
            {words[rank]}
          </p>
        </div>
      ))}
      <p className="guide-cross z-10 col-start-3 row-start-1 mx-1.5 mb-3 self-end rounded-lg border border-primary/40 bg-card px-1.5 py-2 text-center text-xs font-semibold text-primary shadow-md">
        {words[3]}
      </p>
    </div>
  );
}

function Rule({ words }: { words: readonly string[] }) {
  return (
    <div className="flex w-full max-w-sm flex-wrap items-center justify-center gap-2 rounded-lg border border-border bg-card p-3 shadow-sm">
      <span className="inline-flex items-center gap-1.5 rounded-lg bg-primary/10 px-2.5 py-1.5 text-xs font-semibold text-primary">
        <CalendarClock className="h-3.5 w-3.5 shrink-0" />
        {words[0]}
      </span>
      <ArrowRight className="h-4 w-4 shrink-0 text-muted-foreground" />
      <span className="text-xs font-medium">{words[1]}</span>
    </div>
  );
}

function People({ words }: { words: readonly string[] }) {
  const person = (name: string) => (
    <span className="flex min-w-0 flex-col items-center gap-1.5">
      <span className="flex h-11 w-11 items-center justify-center rounded-full border border-primary/30 bg-primary/10 text-sm font-semibold text-primary">
        {Array.from(name)[0]}
      </span>
      <span className="text-xs font-medium">{name}</span>
    </span>
  );
  return (
    <div className="flex w-full max-w-md items-center justify-between gap-3">
      {person(words[0])}
      <span className="flex min-w-0 flex-1 items-center gap-2 rounded-lg border border-border bg-card px-3 py-2 text-xs shadow-sm">
        <Handshake className="h-4 w-4 shrink-0 text-primary" />
        <span className="min-w-0">{words[2]}</span>
      </span>
      {person(words[1])}
    </div>
  );
}

function Switches({
  settings,
  t,
}: {
  settings: Extract<SceneBeat, { kind: 'switches' }>['settings'];
  t: TextTranslator;
}) {
  return (
    <ul className="w-full max-w-sm divide-y divide-border rounded-lg border border-border bg-card shadow-sm">
      {settings.map((token, rank) => {
        const Icon = SETTINGS_SECTION_ICONS[token];
        return (
          <li
            key={token}
            style={line(rank)}
            className="flex items-center gap-2.5 px-3.5 py-2.5 text-xs font-medium"
          >
            <Icon className="h-4 w-4 shrink-0 text-primary" />
            <span className="min-w-0 flex-1">{t(SETTINGS_SEARCH_META[token].titleKey)}</span>
            <span className="relative h-5 w-9 shrink-0 overflow-hidden rounded-full bg-muted">
              <span className="guide-track absolute inset-0 rounded-full bg-primary" />
              <span className="guide-knob absolute right-0.5 top-0.5 h-4 w-4 rounded-full bg-background shadow-sm" />
            </span>
          </li>
        );
      })}
    </ul>
  );
}

/** Where a moment stands: the person's side, LIA's side, or the middle. */
export function beatSide(beat: SceneBeat): string {
  switch (beat.kind) {
    case 'ask':
      return 'justify-start';
    case 'answer':
    case 'work':
    case 'card':
    case 'approve':
    case 'done':
      return 'justify-end';
    case 'voice':
      return beat.from === 'person' ? 'justify-start' : 'justify-end';
    default:
      return 'justify-center';
  }
}

function Done({ words }: { words: readonly string[] }) {
  return (
    <p className="flex w-fit items-center gap-2 rounded-lg border border-success/30 bg-card px-3 py-2 text-sm font-medium text-success shadow-sm">
      <CheckCircle2 className="h-4 w-4 shrink-0" />
      {words[0]}
    </p>
  );
}

/** The moments drawn from their words alone. */
const FROM_WORDS = {
  ask: words => <Bubble from="person">{words[0]}</Bubble>,
  answer: words => <Bubble from="lia">{words[0]}</Bubble>,
  done: words => <Done words={words} />,
  agenda: words => <Agenda words={words} />,
  files: words => <Files words={words} />,
  page: words => <Page words={words} />,
  board: words => <Board words={words} />,
  rule: words => <Rule words={words} />,
  people: words => <People words={words} />,
} as const satisfies Readonly<
  Partial<Record<SceneBeatKind, (words: readonly string[]) => ReactNode>>
>;

type WordsBeat = Extract<SceneBeat, { kind: keyof typeof FROM_WORDS }>;

function isWordsBeat(beat: SceneBeat): beat is WordsBeat {
  return Object.hasOwn(FROM_WORDS, beat.kind);
}

export interface SceneBeatViewProps {
  beat: SceneBeat;
  words: readonly string[];
  t: TextTranslator;
}

/** Draw one moment. */
export function SceneBeatView({ beat, words, t }: SceneBeatViewProps) {
  if (isWordsBeat(beat)) return FROM_WORDS[beat.kind](words);
  switch (beat.kind) {
    case 'voice':
      return (
        <Bubble from={beat.from}>
          <Wave />
          {words[0]}
        </Bubble>
      );
    case 'work':
      return <Work words={words} icons={beat.icons} />;
    case 'card':
      return <ItemCard words={words} icon={beat.icon} />;
    case 'notice':
      return <Notice words={words} icon={beat.icon} />;
    case 'tiles':
      return <Tiles words={words} icons={beat.icons} />;
    case 'approve':
      return <Approve t={t} />;
    case 'switches':
      return <Switches settings={beat.settings} t={t} />;
  }
}
