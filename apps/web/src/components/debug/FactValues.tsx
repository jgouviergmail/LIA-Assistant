'use client';

/**
 * The leaves of a fact sheet: a short value on its label's line, a long text with its
 * stated cut, and the note every loss marker reads as. Inert text only: never markup.
 */
import { useEffect, useState } from 'react';
import type { TFunction } from 'i18next';
import { useTranslation } from 'react-i18next';
import { Check, Copy, EyeOff, Scissors, TriangleAlert } from '@/lib/icons';
import { copyText } from '@/lib/workbench/copy';
import { cn } from '@/lib/utils';
import { billedAmount } from './amount';
import {
  isIdentifier,
  isInstant,
  markerOf,
  numberFormatOf,
  type FactValue,
  type Marker,
} from './facts';
import { formatCost, formatCount, formatDecimal, formatDuration, formatUsd } from './format';
import { useObservationDate } from './hooks/useObservationDate';

export const observationKey = 'chat.debug_panel.observation.';
const key = observationKey;
/** A text from this size on, or on this many lines, gets its size, a toggle and a copy. */
const LONG_TEXT = 600;
const LONG_LINES = 12;

type Translate = (key: string, options: { defaultValue: string }) => string;

const INDEX = /^\d+$/;

/** The label written for a field in the reader's language, or null when none was. */
function writtenLabel(t: Translate, name: string): string | null {
  return t(key + 'fields.' + name, { defaultValue: '' }) || null;
}

/**
 * A field's label: its translation, else its own key, never English invented from it
 * (a technical name reads the same in every language); a list index as « #3 ».
 */
export function fieldLabel(t: Translate, name: string): string {
  if (INDEX.test(name)) return `#${name}`;
  return writtenLabel(t, name) ?? name;
}

/** A field's label as shown: a key nobody labelled reads as code. */
export function FieldName({ name }: { name: string }) {
  const { t } = useTranslation();
  if (INDEX.test(name)) return <>#{name}</>;
  return writtenLabel(t, name) ?? <code className="font-mono">{name}</code>;
}

function markerText(marker: Marker, t: TFunction, lng: string): string {
  switch (marker.kind) {
    case 'summary':
      return marker.of === 'object'
        ? t(key + 'markers.object', { type: marker.type ?? '?' })
        : t(key + (marker.of === 'text' ? 'markers.characters' : 'markers.items'), {
            count: marker.count ?? 0,
            formatted: formatCount(marker.count ?? 0, lng),
          });
    case 'omitted':
      return t(key + 'markers.omitted', {
        count: marker.count,
        formatted: formatCount(marker.count, lng),
      });
    case 'redacted':
      return t(key + (marker.reason === 'script' ? 'markers.redacted_script' : 'markers.redacted'));
    case 'opaque':
      return marker.reason === 'depth' || marker.reason === 'cycle'
        ? t(key + 'markers.opaque_' + marker.reason)
        : t(key + 'markers.opaque', { type: marker.reason });
    case 'cut':
      return t(key + 'markers.cut', {
        count: marker.omitted,
        formatted: formatCount(marker.omitted, lng),
      });
  }
}

/** What a marker says, where it stands: a loss in the warning ink, a summary muted. */
export function MarkerNote({ marker }: { marker: Marker }) {
  const { t, i18n } = useTranslation();
  const text = markerText(marker, t, i18n.language);
  if (marker.kind === 'summary') return <span className="text-muted-foreground">{text}</span>;
  const Icon = marker.kind === 'redacted' ? EyeOff : TriangleAlert;
  return (
    <span
      className={cn(
        'inline-flex items-start gap-1',
        marker.kind === 'redacted' ? 'text-muted-foreground' : 'text-warning'
      )}
    >
      <Icon className="mt-px h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      {text}
    </span>
  );
}

function numberText(name: string, value: number, lng: string): string {
  switch (numberFormatOf(name)) {
    case 'duration_ms':
      return formatDuration(value, lng);
    case 'duration_s':
      return formatDuration(value * 1000, lng);
    case 'cost_eur':
      return formatCost(value, lng);
    case 'cost_usd':
      return formatUsd(value, lng);
    default:
      return Number.isInteger(value) ? formatCount(value, lng) : formatDecimal(value, lng);
  }
}

function TextValue({ name, value }: { name: string; value: string }) {
  const { i18n } = useTranslation();
  const date = useObservationDate();
  const amount = numberFormatOf(name) === 'cost_eur' ? billedAmount(value) : null;
  if (amount !== null)
    return <span className="tabular-nums">{formatCost(amount, i18n.language)}</span>;
  if (isInstant(value))
    return (
      <time dateTime={value} title={value} className="tabular-nums">
        {date(value)}
      </time>
    );
  if (isIdentifier(value))
    return <code className="font-mono text-px-11 [overflow-wrap:anywhere]">{value}</code>;
  return <span className="[overflow-wrap:anywhere]">{value}</span>;
}

/** A short value on its label's line; a real null reads « — », never « not captured ». */
export function InlineValue({ name, value }: { name: string; value: FactValue }) {
  const { t, i18n } = useTranslation();
  if (value === null)
    return (
      <span className="text-muted-foreground">
        <span aria-hidden="true">—</span>
        <span className="sr-only">{t(key + 'noValue')}</span>
      </span>
    );
  if (typeof value === 'boolean') return <span>{t(value ? 'common.yes' : 'common.no')}</span>;
  if (typeof value === 'number')
    return <span className="tabular-nums">{numberText(name, value, i18n.language)}</span>;
  if (typeof value === 'string')
    return value ? (
      <TextValue name={name} value={value} />
    ) : (
      <span className="text-muted-foreground">{t(key + 'emptyText')}</span>
    );
  const marker = markerOf(value);
  if (marker) return <MarkerNote marker={marker} />;
  if (Array.isArray(value) && value.length)
    return (
      <span className="flex flex-wrap gap-1">
        {value.map((item, index) => (
          <span key={index} className="rounded-md border bg-muted/40 px-1.5 py-px">
            <InlineValue name={name} value={item} />
          </span>
        ))}
      </span>
    );
  return <span className="text-muted-foreground">{t(key + 'overview.noItems')}</span>;
}

/** How long the button says « Copied » before offering to copy again. */
const COPIED_MS = 2000;

function CopyText({ text, label }: { text: string; label?: string }) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);
  // The confirmation is a moment, then the button is a button again (timer cleared on leave).
  useEffect(() => {
    if (!copied) return;
    const timer = window.setTimeout(() => setCopied(false), COPIED_MS);
    return () => window.clearTimeout(timer);
  }, [copied]);
  const name = t(copied ? key + 'copied' : 'common.copy');
  return (
    <>
      <button
        type="button"
        aria-label={label ? `${name} · ${label}` : undefined}
        onClick={() =>
          void copyText(text).then(
            () => setCopied(true),
            () => setCopied(false)
          )
        }
        className="inline-flex h-7 items-center gap-1 rounded-lg px-2 hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        {copied ? (
          <Check className="h-3.5 w-3.5" aria-hidden="true" />
        ) : (
          <Copy className="h-3.5 w-3.5" aria-hidden="true" />
        )}
        {name}
      </button>
      {/* A changed button name is not announced: the copy is said once, politely. */}
      <span role="status" className="sr-only">
        {copied ? t(key + 'copied') : ''}
      </span>
    </>
  );
}

type CutMarker = Extract<Marker, { kind: 'cut' }>;

/** What a text block holds: the text (or a cut's two ends), its full size, and whether it is long. */
interface TextShape {
  cut: CutMarker | null;
  /** What « Copy » takes: the whole text, or a cut's two ends around an ellipsis. */
  copy: string;
  length: number;
  long: boolean;
}

function textShape(value: FactValue): TextShape {
  const marker = markerOf(value);
  if (marker?.kind === 'cut')
    return {
      cut: marker,
      copy: `${marker.head}\n…\n${marker.tail}`,
      length: marker.head.length + marker.omitted + marker.tail.length,
      long: true,
    };
  const text = typeof value === 'string' ? value : JSON.stringify(value, null, 2);
  // Tools only where they serve: a sentence reads alone, a long text gets them.
  const long = text.length > LONG_TEXT || text.split('\n').length > LONG_LINES;
  return { cut: null, copy: text, length: text.length, long };
}

/** A long text's tools: its size (unless a heading states it), expand and copy. */
function TextTools({
  shape,
  label,
  showLength,
  expanded,
  onToggle,
}: {
  shape: TextShape;
  label?: string;
  showLength: boolean;
  expanded: boolean;
  onToggle: () => void;
}) {
  const { t, i18n } = useTranslation();
  const toggle = t(key + (expanded ? 'collapse' : 'expand'));
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-2 border-b px-2 py-0.5 text-px-11 text-muted-foreground">
      <span className="tabular-nums">
        {showLength &&
          t(key + 'markers.characters', {
            count: shape.length,
            formatted: formatCount(shape.length, i18n.language),
          })}
      </span>
      <span className="flex items-center">
        <button
          type="button"
          aria-expanded={expanded}
          aria-label={label ? `${toggle} · ${label}` : undefined}
          onClick={onToggle}
          className="inline-flex h-7 items-center rounded-lg px-2 hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          {toggle}
        </button>
        <CopyText text={shape.copy} label={label} />
      </span>
    </div>
  );
}

/** A cut text: its two kept ends around one stated gap. */
function CutText({ cut }: { cut: CutMarker }) {
  const { t, i18n } = useTranslation();
  return (
    <>
      {cut.head}
      <span className="my-2 flex items-center gap-2 rounded-lg border border-dashed border-warning/40 bg-warning/10 px-2 py-1 text-px-11 text-warning">
        <Scissors className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        {markerText(cut, t, i18n.language)}
      </span>
      {cut.tail}
    </>
  );
}

/** A long text, whole or cut: its two kept ends around one stated gap. */
export function TextBlock({
  value,
  label,
  showLength = true,
}: {
  value: FactValue;
  label?: string;
  /** False where a heading already states the size (a message's own line). */
  showLength?: boolean;
}) {
  const [expanded, setExpanded] = useState(false);
  const shape = textShape(value);
  return (
    <div className="min-w-0 rounded-lg border bg-background">
      {shape.long && (
        <TextTools
          shape={shape}
          label={label}
          showLength={showLength}
          expanded={expanded}
          onToggle={() => setExpanded(current => !current)}
        />
      )}
      <div
        tabIndex={shape.long ? 0 : undefined}
        role={label ? 'region' : undefined}
        aria-label={label}
        className={cn(
          'whitespace-pre-wrap px-3 py-2 text-xs leading-relaxed [overflow-wrap:anywhere] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring',
          shape.long && !expanded && 'max-h-72 overflow-y-auto'
        )}
      >
        {shape.cut ? <CutText cut={shape.cut} /> : shape.copy}
      </div>
    </div>
  );
}
