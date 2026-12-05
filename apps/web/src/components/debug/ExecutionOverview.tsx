'use client';

import { useId, useState } from 'react';
import type { TFunction } from 'i18next';
import { useTranslation } from 'react-i18next';
import {
  Activity,
  ChevronDown,
  Coins,
  Hash,
  ListTree,
  Timer,
  TriangleAlert,
  type LucideIcon,
} from '@/lib/icons';
import { LeavingButton } from '@/components/ui/leaving-button';
import { cn } from '@/lib/utils';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import type { ObservationEvent } from './contract';
import {
  MetricBars,
  MeasureComparison,
  ModelLine,
  formatMeasure,
  stepTitle,
  comparisonModes,
  type ComparisonKind,
} from './ExecutionMeasures';
import { captureNotes, type CaptureNotes } from './facts';
import { FactList } from './FactList';
import { observationKey as key } from './FactValues';
import { formatCount, formatDuration } from './format';
import { GROUP_ICONS, KIND_ICONS } from './glyphs';
import { ObservationStatus } from './ObservationFacts';
import { TechnicalEvents } from './ObservationTimeline';
import { buildJourney, type JourneyStep } from './journey';
import type { runTimeline } from './timeline';
import { useObservationDate } from './hooks/useObservationDate';

const PAGE = 60;
export const executionViews = ['steps', ...comparisonModes, 'events'] as const;
export type ExecutionView = (typeof executionViews)[number];

const VIEW_ICONS: Record<ExecutionView, LucideIcon> = {
  steps: ListTree,
  duration: Timer,
  tokens: Hash,
  euros: Coins,
  events: Activity,
};

type Timeline = ReturnType<typeof runTimeline>;

/** The parts of a step's capture notice: what its copy cut, left out, masked or could not read. */
function noticeParts(notes: CaptureNotes, t: TFunction, lng: string): string[] {
  const parts: string[] = [];
  const add = (name: string, value: number) => {
    if (value > 0)
      parts.push(t(key + 'capture.' + name, { count: value, formatted: formatCount(value, lng) }));
  };
  add('cut', notes.cutTexts);
  add('characters', notes.cutCharacters);
  add('omitted', notes.omitted);
  add('redacted', notes.redacted);
  add('opaque', notes.opaque);
  return parts;
}

function CaptureNotice({ events }: { events: readonly ObservationEvent[] }) {
  const { t, i18n } = useTranslation();
  if (events.every(event => event.availability === 'observed')) return null;
  const archived = events.some(event => event.data.archived === true);
  const parts = noticeParts(captureNotes(events.map(event => event.data)), t, i18n.language);
  return (
    <p className="flex items-start gap-2 rounded-lg border border-warning/30 bg-warning/10 px-2.5 py-2 text-xs text-warning">
      <TriangleAlert className="mt-px h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <span>
        {archived
          ? t(key + 'capture.archived')
          : parts.length
            ? t(key + 'capture.partial', { details: parts.join(' · ') })
            : t(key + 'partialEvent')}
      </span>
    </p>
  );
}

function StepDetails({ step }: { step: JourneyStep }) {
  const { t } = useTranslation();
  return (
    <>
      <CaptureNotice events={step.events} />
      {step.sections.map(section => {
        const SectionIcon = GROUP_ICONS[section.kind];
        return (
          <section
            key={section.kind}
            className="min-w-0 space-y-2 border-t pt-3 first:border-t-0 first:pt-0"
          >
            <h4 className="flex items-center gap-1.5 text-xs font-semibold">
              <SectionIcon className="h-3.5 w-3.5 text-primary" aria-hidden="true" />
              {t(key + 'overview.' + section.kind)}
            </h4>
            <FactList facts={section.facts} />
          </section>
        );
      })}
      {step.sections.length === 0 && (
        <p className="text-xs text-muted-foreground">{t(key + 'overview.noDetails')}</p>
      )}
    </>
  );
}

function JourneyCard({
  step,
  index,
  maxima,
}: {
  step: JourneyStep;
  index: number;
  maxima: Record<string, number>;
}) {
  const { t } = useTranslation();
  const date = useObservationDate();
  const [open, setOpen] = useState(false);
  const id = useId();
  const event = step.events[0];
  const Icon = KIND_ICONS[event.kind];
  const title = stepTitle(step, t);
  // A model call names its own model; a node lists the models reached under it in Details.
  const model = event.kind === 'llm' ? step.models[0] : undefined;
  return (
    <li className="min-w-0 rounded-surface border bg-card">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        onClick={() => setOpen(value => !value)}
        className="flex w-full items-start gap-2.5 rounded-surface px-3 pb-1.5 pt-2.5 text-left hover:bg-muted/30 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <span className="mt-0.5 flex h-6 min-w-6 shrink-0 items-center justify-center rounded-lg bg-primary/10 px-1 text-px-11 font-semibold text-primary tabular-nums">
          {index}
        </span>
        <span className="min-w-0 flex-1">
          {/* A narrow card puts the status under its title rather than breaking the title. */}
          <span className="flex flex-wrap items-start justify-between gap-x-2 gap-y-1">
            <span className="flex min-w-0 items-start gap-1.5 text-sm font-semibold [overflow-wrap:anywhere]">
              <Icon className="mt-0.5 h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
              {title}
            </span>
            <ObservationStatus status={step.status} />
          </span>
          <span className="mt-0.5 flex flex-wrap items-center gap-x-1.5 text-px-11 text-muted-foreground">
            <code className="font-mono [overflow-wrap:anywhere]">{event.phase}</code>
            <span aria-hidden="true">·</span>
            <span>{t(key + 'kinds.' + event.kind)}</span>
            <span aria-hidden="true">·</span>
            <time className="tabular-nums" dateTime={event.observed_at}>
              {date(event.observed_at, true)}
            </time>
          </span>
        </span>
        <ChevronDown
          className={cn(
            'mt-1 h-4 w-4 shrink-0 text-primary transition-transform',
            !open && '-rotate-90'
          )}
          aria-hidden="true"
        />
      </button>
      <div className="space-y-1.5 px-3 pb-2.5 ps-[2.875rem]">
        {model && <ModelLine model={model} />}
        <MetricBars values={step.metrics} maxima={maxima} compare={event.kind !== 'invocation'} />
        {step.includesChildren && (
          <p className="text-px-11 text-muted-foreground">{t(key + 'measures.includesChildren')}</p>
        )}
      </div>
      {open && (
        <div id={id} className="space-y-3 border-t px-3 py-3">
          <StepDetails step={step} />
        </div>
      )}
    </li>
  );
}

function SummaryFigure({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex min-w-0 items-baseline justify-between gap-3">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="whitespace-nowrap font-semibold tabular-nums">{value}</dd>
    </div>
  );
}

function ExecutionSummary({
  timeline,
  journey,
}: {
  timeline: Timeline;
  journey: ReturnType<typeof buildJourney>;
}) {
  const { t, i18n } = useTranslation();
  const lng = i18n.language;
  const { billing } = journey;
  const count = (value: number | null) => (value === null ? '—' : formatCount(value, lng));
  return (
    <section
      aria-label={t(key + 'overview.summary')}
      className="space-y-2 rounded-surface border bg-card px-3 py-2.5"
    >
      {/* One column in the default panel: each figure reads against its own label. */}
      <dl className="grid grid-cols-1 gap-x-6 gap-y-1 text-xs @min-[34rem]:grid-cols-2">
        <SummaryFigure
          label={t(key + 'modelWork')}
          value={timeline.modelWorkMs === null ? '—' : formatDuration(timeline.modelWorkMs, lng)}
        />
        <SummaryFigure
          label={t(key + 'overview.cost')}
          value={formatMeasure('costEur', billing.costEur, lng)}
        />
        <SummaryFigure
          label={t(key + 'measures.short.inputTokens')}
          value={count(billing.inputTokens)}
        />
        <SummaryFigure
          label={t(key + 'measures.short.outputTokens')}
          value={count(billing.outputTokens)}
        />
        <SummaryFigure
          label={t(key + 'measures.short.cacheReadTokens')}
          value={count(billing.cacheReadTokens)}
        />
        <SummaryFigure
          label={t(key + 'measures.short.cacheWriteTokens')}
          value={count(billing.cacheWriteTokens)}
        />
        <SummaryFigure label={t(key + 'overview.steps')} value={count(journey.steps.length)} />
        <SummaryFigure label={t(key + 'captured')} value={count(timeline.events.length)} />
      </dl>
      {(billing.unbilled > 0 || timeline.unmeasuredCalls > 0) && (
        <ul className="space-y-0.5 text-px-11 text-warning">
          {billing.unbilled > 0 && (
            <li>{t(key + 'measures.unbilled', { count: billing.unbilled })}</li>
          )}
          {timeline.unmeasuredCalls > 0 && (
            <li>{t(key + 'measures.unmeasured', { count: timeline.unmeasuredCalls })}</li>
          )}
        </ul>
      )}
      <div className="flex flex-wrap gap-1.5 border-t pt-2">
        {timeline.segments.map((segment, index) => (
          <span
            key={segment.streamId}
            className="inline-flex flex-wrap items-center gap-1.5 rounded-lg border bg-background px-2 py-1 text-px-11"
          >
            <span className="font-medium">{t(key + 'invocation', { index: index + 1 })}</span>
            <ObservationStatus status={segment.status} />
            <span className="tabular-nums text-muted-foreground">
              {segment.elapsedMs === null
                ? t(key + 'durationUnknown')
                : formatDuration(segment.elapsedMs, lng)}
            </span>
          </span>
        ))}
      </div>
      <details className="text-px-11 leading-relaxed text-muted-foreground">
        <summary className="min-h-8 cursor-pointer rounded-lg py-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
          {t(key + 'overview.notes')}
        </summary>
        <p className="mt-1">
          {t(key + 'overview.help', { priced: billing.priced, calls: billing.calls })}
        </p>
      </details>
    </section>
  );
}

function StepList({ journey }: { journey: ReturnType<typeof buildJourney> }) {
  const { t, i18n } = useTranslation();
  const [limit, setLimit] = useState(PAGE);
  return (
    <>
      <ol className="space-y-2">
        {journey.steps.slice(0, limit).map((step, index) => (
          <JourneyCard
            key={step.events[0].event_id}
            step={step}
            index={index + 1}
            maxima={journey.maxima}
          />
        ))}
      </ol>
      {journey.steps.length > limit && (
        <LeavingButton
          variant="outline"
          className="mt-2 w-full"
          onClick={() => setLimit(value => value + PAGE)}
        >
          {t(key + 'moreSteps', {
            count: journey.steps.length - limit,
            formatted: formatCount(journey.steps.length - limit, i18n.language),
          })}
        </LeavingButton>
      )}
    </>
  );
}

export function ExecutionOverview({
  timeline,
  view = 'steps',
  onViewChange,
}: {
  timeline: Timeline;
  view?: ExecutionView;
  onViewChange?: (view: ExecutionView) => void;
}) {
  const { t } = useTranslation();
  const [localView, setLocalView] = useState<ExecutionView>(view);
  const selected = onViewChange ? view : localView;
  const [kindFilters, setKindFilters] = useState<
    Record<(typeof comparisonModes)[number], ComparisonKind>
  >({ duration: 'all', tokens: 'all', euros: 'all' });
  const journey = buildJourney(timeline);
  const choose = (value: string) => {
    const next = executionViews.find(item => item === value);
    if (!next) return;
    setLocalView(next);
    onViewChange?.(next);
  };
  return (
    <section className="min-w-0 space-y-2" aria-label={t(key + 'overview.title')}>
      <ExecutionSummary timeline={timeline} journey={journey} />
      <Tabs value={selected} onValueChange={choose} className="min-w-0">
        {/* Five in a row where they fit whole; a phone's dialog takes two rows, never a word cut. */}
        <TabsList
          className="grid h-auto w-full grid-cols-3 gap-0.5 @min-[21rem]:grid-cols-5"
          aria-label={t(key + 'views.label')}
        >
          {executionViews.map(item => {
            const ViewIcon = VIEW_ICONS[item];
            return (
              <TabsTrigger
                key={item}
                value={item}
                className="min-h-11 min-w-0 flex-col gap-0.5 whitespace-nowrap px-0.5 py-1 text-px-10 leading-tight tracking-tight"
              >
                <ViewIcon className="h-4 w-4" aria-hidden="true" />
                <span>{t(key + 'views.' + item)}</span>
              </TabsTrigger>
            );
          })}
        </TabsList>
        <TabsContent value="steps">
          <StepList journey={journey} />
        </TabsContent>
        {comparisonModes.map(mode => (
          <TabsContent key={mode} value={mode}>
            <MeasureComparison
              steps={journey.steps}
              mode={mode}
              kindFilter={kindFilters[mode]}
              onKindChange={kind => setKindFilters(current => ({ ...current, [mode]: kind }))}
            />
          </TabsContent>
        ))}
        <TabsContent value="events">
          <TechnicalEvents timeline={timeline} />
        </TabsContent>
      </Tabs>
    </section>
  );
}
