'use client';

import { ArrowRight, Cpu, RefreshCw } from '@/lib/icons';
import { useMemo, useState, type ReactNode } from 'react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { NativeSelect } from '@/components/ui/native-select';
import type { useJevDebug } from '@/hooks/useJevDebug';
import { useTranslation } from '@/i18n/client';
import { formatEuro } from '@/lib/format';
import type { BadgeTone } from '@/lib/status-tone';
import type { Language } from '@/i18n/settings';
import type { JevCallTrace, JevChoicePreview } from '@/types/jev';
import { JevContext } from './JevContext';
import { JevObservedResult } from './JevObservedResult';
import { cachedClassifications, JevCachedResults } from './JevCachedResults';
import { useObservationDate } from '../../hooks/useObservationDate';
import type { ObservationEvent } from '../../contract';
import { formatCost, formatCount, formatDuration, formatShare } from '../../format';
import { emptyLiveJev, visibleJevCalls, type LiveJevCalls } from '../../jev-live';
import { jevTurns, type JevTurn } from '../../jev-turns';
import { observationRefused } from '../../access';

const prefix = 'chat.debug_panel.jev.';
/** A settled decision, a fallback, a failure and a cancelled call do not read alike. */
const ACTION_TONES: Record<JevCallTrace['action'], BadgeTone> = {
  pending: 'info',
  selected: 'success',
  preview: 'info',
  observed: 'info',
  fallback: 'warning',
  aborted: 'destructive',
  cancelled: 'secondary',
};

function callOutcomeText(call: JevCallTrace): string {
  const reason = call.invalid_response_reason ? ` · ${call.invalid_response_reason}` : '';
  const status = call.status_code ? ` · HTTP ${call.status_code}` : '';
  return call.outcome + reason + status;
}

/** One line of a sheet: the label on the left, the value beside it. */
function Line({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="contents">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="min-w-0 [overflow-wrap:anywhere]">{children}</dd>
    </div>
  );
}

function JevAnswer({ response, lng }: { response: JevChoicePreview; lng: Language }) {
  const { t } = useTranslation(lng);
  const [open, setOpen] = useState(false);
  return (
    <div className="space-y-1.5">
      <p className="flex flex-wrap items-baseline gap-x-2">
        <span className="font-semibold">{response.choice_label}</span>
        <code className="font-mono text-px-11 text-muted-foreground">{response.choice}</code>
      </p>
      <p className="tabular-nums">
        {t(prefix + 'confidence', { value: formatShare(response.confidence, lng) })}
      </p>
      <details onToggle={event => setOpen(event.currentTarget.open)}>
        <summary className="min-h-8 cursor-pointer rounded-lg py-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
          {t(prefix + 'probabilities')}
        </summary>
        <p className="text-muted-foreground">{t(prefix + 'confidenceHelp')}</p>
        {open && (
          <ul className="mt-2 space-y-1">
            {response.probabilities.map(item => (
              <li
                key={item.key}
                className="grid grid-cols-[4.5rem_minmax(0,1fr)] items-baseline gap-x-2"
              >
                <span className="text-right font-medium tabular-nums">
                  {formatShare(item.probability, lng)}
                </span>
                <span className="[overflow-wrap:anywhere]">
                  {item.label}{' '}
                  <code className="font-mono text-px-10 text-muted-foreground">{item.key}</code>
                </span>
              </li>
            ))}
          </ul>
        )}
      </details>
      {response.omitted_candidates > 0 && (
        <p className="text-muted-foreground">
          {t(prefix + 'omittedCandidates', { omitted: response.omitted_candidates })}
        </p>
      )}
    </div>
  );
}

function JevAnswerCounts({ call, lng }: { call: JevCallTrace; lng: Language }) {
  const { t } = useTranslation(lng);
  const answers = call.response
    ? 1
    : Object.keys(call.responses ?? {}).length + (call.omitted_responses ?? 0);
  return (
    <div className="flex flex-wrap gap-x-3 gap-y-1 font-medium text-primary tabular-nums">
      {call.question_count != null && (
        <span>{t(prefix + 'questions', { count: call.question_count })}</span>
      )}
      <span>{t(prefix + 'answers', { count: answers })}</span>
    </div>
  );
}

function JevCall({ call, lng }: { call: JevCallTrace; lng: Language }) {
  const { t } = useTranslation(lng);
  const date = useObservationDate();
  const responses = Object.entries(call.responses ?? {});
  return (
    <article className="min-w-0 space-y-3 rounded-surface border bg-card px-3 py-2.5 text-xs [overflow-wrap:anywhere]">
      <header className="space-y-1.5">
        <div className="flex items-start justify-between gap-2">
          <h3 className="flex min-w-0 items-start gap-1.5 text-sm font-semibold">
            <Cpu className="mt-0.5 h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
            {t(`settings.admin.jev.usages.${call.usage}`, { defaultValue: call.caller })}
          </h3>
          <Badge variant={ACTION_TONES[call.action]} size="sm" className="shrink-0">
            {t(prefix + 'actions.' + call.action)}
          </Badge>
        </div>
        <p className="text-px-11 text-muted-foreground">
          <time dateTime={call.started_at}>{date(call.started_at)}</time>
        </p>
        <JevAnswerCounts call={call} lng={lng} />
      </header>
      <dl className="grid grid-cols-[minmax(6rem,40%)_minmax(0,1fr)] gap-x-3 gap-y-1.5 rounded-lg border bg-background px-2.5 py-2 tabular-nums">
        <Line label={t(prefix + 'nativeDuration')}>{formatDuration(call.duration_ms, lng)}</Line>
        <Line label={t(prefix + 'tokens')}>
          {call.input_tokens === null ? '—' : formatCount(call.input_tokens, lng)} /{' '}
          {call.output_tokens === null ? '—' : formatCount(call.output_tokens, lng)}
        </Line>
        <Line label={t(prefix + 'cost')}>
          {call.cost_eur === null ? t(prefix + 'unknownCost') : formatEuro(call.cost_eur, 8, lng)}
        </Line>
        <Line label={t(prefix + 'model')}>
          <span className="inline-flex flex-wrap items-center gap-1">
            <code className="font-mono">{call.requested_model}</code>
            {call.reported_model && call.reported_model !== call.requested_model && (
              <>
                <ArrowRight className="h-3 w-3 text-muted-foreground" aria-hidden="true" />
                <code className="font-mono text-muted-foreground">{call.reported_model}</code>
              </>
            )}
          </span>
        </Line>
        <Line label={t(prefix + 'outcome')}>
          <code className="font-mono">{callOutcomeText(call)}</code>
        </Line>
      </dl>
      <details>
        <summary className="min-h-8 cursor-pointer rounded-lg py-1 font-semibold focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
          {t(prefix + 'technical')}
        </summary>
        <p className="mt-1 text-muted-foreground">{t(prefix + 'actionHelp.' + call.action)}</p>
        <p className="mt-1 text-muted-foreground">{t(prefix + 'nativeDurationHelp')}</p>
        <dl className="mt-2 grid grid-cols-[minmax(6rem,40%)_minmax(0,1fr)] gap-x-3 gap-y-1.5">
          <Line label={t(prefix + 'caller')}>
            <code className="font-mono">{call.caller}</code>
          </Line>
          <Line label={t(prefix + 'run')}>
            <code className="font-mono">{call.run_id}</code>
          </Line>
          <Line label={t(prefix + 'action')}>
            {call.action_target ? (
              <code className="font-mono">{call.action_target}</code>
            ) : (
              <span className="text-muted-foreground">
                <span aria-hidden="true">—</span>
                <span className="sr-only">{t('chat.debug_panel.observation.noValue')}</span>
              </span>
            )}
          </Line>
        </dl>
      </details>
      <JevContext context={call.context} lng={lng} />
      <section className="space-y-2">
        <h4 className="flex items-center gap-1.5 font-semibold">
          <Cpu className="h-3.5 w-3.5 text-primary" aria-hidden="true" />
          {t(prefix + 'response')}
        </h4>
        {call.response ? (
          <JevAnswer response={call.response} lng={lng} />
        ) : responses.length ? (
          responses.map(([name, response]) => (
            <div key={name} className="space-y-1.5 border-t pt-2">
              <p className="font-semibold">{call.decision_labels?.[name] ?? name}</p>
              <JevAnswer response={response} lng={lng} />
            </div>
          ))
        ) : (
          <p className="text-muted-foreground">{t(prefix + 'noResponse')}</p>
        )}
      </section>
      <JevObservedResult call={call} lng={lng} />
      {!!call.omitted_responses && (
        <p className="text-xs text-warning">
          {t('chat.debug_panel.observation.cut', {
            shown: formatCount(responses.length, lng),
            total: formatCount(responses.length + call.omitted_responses, lng),
          })}
        </p>
      )}
    </article>
  );
}

export function JevFeed({
  lng,
  query,
  events = [],
  live = emptyLiveJev,
  retryAccess,
}: {
  lng: Language;
  query: ReturnType<typeof useJevDebug>;
  events?: readonly ObservationEvent[];
  live?: LiveJevCalls;
  retryAccess?: () => void;
}) {
  const { t } = useTranslation(lng);
  const { data, loading, refreshing, error, refetch } = query;
  const refused = Boolean(retryAccess) || observationRefused(error);
  // Any read in flight, the 5 s poll's re-reads included.
  const reading = loading || refreshing;
  return (
    <div className="space-y-3" aria-busy={reading}>
      <div className="flex flex-wrap items-center gap-2">
        <Button
          type="button"
          size="sm"
          variant="outline"
          aria-disabled={reading}
          onClick={() => {
            if (!reading) void (retryAccess ?? refetch)();
          }}
        >
          <RefreshCw aria-hidden="true" />
          {t(retryAccess ? 'common.retry' : prefix + 'refresh')}
        </Button>
        {loading && (
          <span role="status" className="text-xs text-muted-foreground">
            {t('common.loading')}
          </span>
        )}
      </div>
      <details className="text-xs text-muted-foreground">
        <summary className="min-h-8 cursor-pointer rounded-lg py-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
          {t(prefix + 'howToRead')}
        </summary>
        <div className="mt-1 space-y-2">
          <p>{t(prefix + 'scope')}</p>
          <p>{t(prefix + 'batchHelp')}</p>
          {data && (
            <p>
              {t(prefix + 'retention', { limit: data.limit, minutes: data.retention_seconds / 60 })}
            </p>
          )}
        </div>
      </details>
      {(error || refused) && (
        <p role="alert" className="text-xs text-destructive">
          {t(prefix + (refused ? 'error' : 'historyUnavailable'))}
        </p>
      )}
      {!refused && <JevResults lng={lng} query={query} events={events} live={live} />}
    </div>
  );
}

function JevResults({
  lng,
  query,
  live,
  events,
}: {
  lng: Language;
  query: ReturnType<typeof useJevDebug>;
  live: LiveJevCalls;
  events: readonly ObservationEvent[];
}) {
  const { t } = useTranslation(lng);
  const date = useObservationDate();
  const [selected, setSelected] = useState<string | null>(null);
  const { data, error } = query;
  const calls = useMemo(() => visibleJevCalls(data?.calls ?? [], live), [data, live]);
  const cached = useMemo(() => cachedClassifications(events), [events]);
  const turns = useMemo(() => jevTurns(calls, cached, events), [calls, cached, events]);
  // The newest turn until one is chosen, as in the execution view.
  const turn = turns.find(entry => entry.runId === selected) ?? turns[0];
  // Most telling first: a narrow list cuts the end of its line.
  const turnLabel = (entry: JevTurn) =>
    [
      date(entry.startedAt, true),
      t(prefix + 'turnCalls', {
        count: entry.calls.length,
        formatted: formatCount(entry.calls.length, lng),
      }),
      entry.costEur === null ? null : formatCost(entry.costEur, lng),
    ]
      .filter(part => part !== null)
      .join(' · ');
  return (
    <>
      {live.dropped > 0 && (
        <p role="status" className="text-xs text-warning">
          {t('chat.debug_panel.observation.losses', {
            count: live.dropped,
            formatted: formatCount(live.dropped, lng),
          })}
        </p>
      )}
      {live.evicted > 0 && (
        <p className="text-xs text-muted-foreground">
          {t('chat.debug_panel.observation.evicted', {
            count: live.evicted,
            formatted: formatCount(live.evicted, lng),
          })}
        </p>
      )}
      {!error && data && !turn && (
        <p className="text-xs text-muted-foreground">{t(prefix + 'empty')}</p>
      )}
      {turn && (
        <>
          <NativeSelect
            aria-label={t(prefix + 'turn')}
            value={turn.runId}
            onChange={event => setSelected(event.target.value)}
            className="min-w-0"
          >
            {turns.map(entry => (
              <option key={entry.runId} value={entry.runId}>
                {turnLabel(entry)}
              </option>
            ))}
          </NativeSelect>
          <div className="grid grid-cols-1 gap-1 rounded-lg border bg-primary/5 px-3 py-2 text-xs font-medium tabular-nums">
            <p>{t(prefix + 'nativeCalls', { count: turn.calls.length })}</p>
            <p>{t(prefix + 'cachedSummary', { count: turn.cached.length })}</p>
          </div>
          {turn.calls.map(call => (
            <JevCall key={call.id} call={call} lng={lng} />
          ))}
          <JevCachedResults cached={turn.cached} lng={lng} />
        </>
      )}
    </>
  );
}
