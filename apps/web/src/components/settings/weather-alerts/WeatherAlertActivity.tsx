'use client';

/**
 * What the weather alerts DID and WOULD do: the history of what was notified,
 * and a preview of what the places' weather meets right now (a paid read the
 * person asks for; nothing is sent).
 */

import { BellRing, CloudSun } from '@/lib/icons';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { TextTranslator } from '@/i18n/types';
import { formatDate } from '@/lib/format';
import type { MetricSpec, WeatherAlertFiring, WeatherAlertPreview } from '@/types/weather-alerts';
import { comparisonOf, formatMeasure, unitOf } from './weather-alert-format';

type Fact = Pick<
  WeatherAlertFiring,
  | 'kind'
  | 'title'
  | 'place'
  | 'metric'
  | 'operator'
  | 'threshold'
  | 'observed'
  | 'event_at'
  | 'unit'
>;

function FactLine({
  fact,
  metrics,
  lng,
  timeZone,
}: {
  fact: Fact;
  metrics: readonly MetricSpec[];
  lng: Language;
  timeZone?: string;
}) {
  const { t } = useTranslation(lng);
  const when = formatDate(fact.event_at, lng, {
    weekday: 'short',
    hour: '2-digit',
    minute: '2-digit',
    timeZone,
  });
  const place = t(`settings.weather_alerts.place.${fact.place}`);
  if (fact.kind === 'official' || fact.metric === null || fact.observed === null) {
    return (
      <p className="break-words text-xs text-muted-foreground">
        {t('settings.weather_alerts.fact_official', { place, when })}
      </p>
    );
  }
  const unit = fact.unit ?? unitOf(metrics, fact.metric);
  return (
    <p className="break-words text-xs text-muted-foreground">
      {t('settings.weather_alerts.fact_rule', {
        metric: t(`settings.weather_alerts.metric.${fact.metric}`),
        observed: formatMeasure(fact.observed, unit, lng),
        comparison: fact.operator ? comparisonOf(fact.operator) : '',
        threshold: fact.threshold === null ? '' : formatMeasure(fact.threshold, unit, lng),
        place,
        when,
      })}
    </p>
  );
}

export function WeatherAlertHistory({
  lng,
  items,
  total,
  metrics,
}: {
  lng: Language;
  items: readonly WeatherAlertFiring[];
  total: number;
  metrics: readonly MetricSpec[];
}) {
  const { t } = useTranslation(lng);
  if (items.length === 0)
    return (
      <p className="text-sm italic text-muted-foreground">
        {t('settings.weather_alerts.history.empty')}
      </p>
    );
  return (
    <div className="space-y-2">
      <p className="text-xs text-muted-foreground">
        {t('settings.weather_alerts.history.count', { shown: items.length, count: total })}
      </p>
      <WeatherAlertFiringList lng={lng} items={items} metrics={metrics} />
    </div>
  );
}

export function WeatherAlertFiringList({
  lng,
  items,
  metrics = [],
  timeZone,
}: {
  lng: Language;
  items: readonly WeatherAlertFiring[];
  metrics?: readonly MetricSpec[];
  timeZone?: string;
}) {
  const { t } = useTranslation(lng);
  return (
    <ul className="space-y-2">
      {items.map(item => (
        <li key={item.id} className="rounded-lg border border-border p-3">
          <p className="flex flex-wrap items-center gap-2 text-sm font-medium text-foreground">
            <span className="min-w-0 break-words">{item.title}</span>
            <Badge variant={item.status === 'delivered' ? 'success' : 'warning'}>
              {t(`settings.weather_alerts.history.status.${item.status}`)}
            </Badge>
          </p>
          <FactLine fact={item} metrics={metrics} lng={lng} timeZone={timeZone} />
          <p className="text-xs text-muted-foreground">
            {t('notifications_hub.sections.weather_alerts.recorded', {
              date: formatDate(item.claimed_at, lng, {
                dateStyle: 'medium',
                timeStyle: 'short',
                timeZone,
              }),
            })}
          </p>
        </li>
      ))}
    </ul>
  );
}

const PLACE_STATES: readonly ('home' | 'position')[] = ['home', 'position'];

function placeStateLine(preview: WeatherAlertPreview, t: TextTranslator): string[] {
  return PLACE_STATES.filter(place => preview[place] !== 'no_place').map(place =>
    t(`settings.weather_alerts.preview.place_state.${preview[place]}`, {
      place: t(`settings.weather_alerts.place.${place}`),
    })
  );
}

export function WeatherAlertPreviewPanel({
  lng,
  metrics,
  preview,
  refusal,
  loading,
  actsOpen,
  onRun,
}: {
  lng: Language;
  metrics: readonly MetricSpec[];
  preview: WeatherAlertPreview | null;
  /** Why nothing could be read (the API's reason), when it said so. */
  refusal: string | null;
  loading: boolean;
  actsOpen: boolean;
  onRun: () => void;
}) {
  const { t } = useTranslation(lng);
  const partial =
    preview &&
    PLACE_STATES.some(place =>
      ['unavailable', 'not_covered', 'incomplete'].includes(preview[place])
    );
  return (
    <div className="space-y-3">
      {/* Stacked on a phone: beside the button, the sentence was squeezed into
          a column a few words wide (seen at 390 px, 2026-11-21). */}
      <div className="flex flex-col items-start gap-3 sm:flex-row sm:items-center sm:justify-between">
        <p className="text-xs text-muted-foreground sm:min-w-0 sm:flex-1">
          {t('settings.weather_alerts.preview.description')}
        </p>
        <Button
          type="button"
          className="shrink-0"
          onClick={onRun}
          isLoading={loading}
          disabled={!actsOpen}
        >
          <CloudSun className="size-4" aria-hidden="true" />
          {t('settings.weather_alerts.preview.run')}
        </Button>
      </div>
      <div aria-live="polite" className="space-y-2">
        {refusal && (
          <p className="text-sm text-muted-foreground">
            {t(`settings.weather_alerts.preview.refusal.${refusal}`)}
          </p>
        )}
        {preview && (
          <>
            {placeStateLine(preview, t).map(line => (
              <p key={line} className="text-xs text-muted-foreground">
                {line}
              </p>
            ))}
            {preview.triggers.length === 0 ? (
              <p className="text-sm text-foreground">
                {t(
                  partial
                    ? 'settings.weather_alerts.preview.incomplete'
                    : 'settings.weather_alerts.preview.none'
                )}
              </p>
            ) : (
              <ul className="space-y-2">
                {preview.triggers.map(trigger => (
                  <li
                    key={`${trigger.kind}:${trigger.rule_id ?? trigger.title}:${trigger.place}`}
                    className="rounded-lg border border-border p-3"
                  >
                    <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
                      <BellRing className="size-4 shrink-0 text-primary" aria-hidden="true" />
                      <span className="min-w-0 break-words">{trigger.title}</span>
                      {trigger.quiet_hours_pass && (
                        <Badge variant="destructive">
                          {t('settings.weather_alerts.preview.any_hour')}
                        </Badge>
                      )}
                    </p>
                    <FactLine fact={trigger} metrics={metrics} lng={lng} />
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
      </div>
    </div>
  );
}
