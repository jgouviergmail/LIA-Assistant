'use client';

/**
 * The « Météo » destination: the person's place, read in full.
 *
 * The page title stands above the reading; the reading itself is the opening
 * (place, conditions, temperature), four tiles of measures, the hours across the
 * whole width, then — two columns from `lg` — the days on the left, the official
 * alerts and the ephemerides on the right (owner request 2026-11-21). A refresh
 * keeps what is on screen until its answer lands. A reading that could not be
 * made says why, with its way out.
 */

import { CloudSun, MapPin, RefreshCw, Settings } from '@/lib/icons';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { SectionHeader } from '@/components/ui/section-header';
import { Skeleton } from '@/components/ui/skeleton';
import { meterFigures, UsageLine } from '@/components/ui/usage-line';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useWeatherPage } from '@/hooks/useWeatherPage';
import { languageOf } from '@/i18n/settings';
import { capabilityMounted } from '@/lib/capability-availability';
import type { RunCost } from '@/lib/run-cost';
import { settingsSectionHref } from '@/lib/settings-sections';
import { WeatherPageAlerts } from './WeatherPageAlerts';
import { WeatherPageDays } from './WeatherPageDays';
import { WeatherPageEphemeris } from './WeatherPageEphemeris';
import { WeatherPageHero } from './WeatherPageHero';
import { WeatherPageHourly } from './WeatherPageHourly';
import { WeatherPageMetrics } from './WeatherPageMetrics';
import { ERROR_CODE_LOCATION_NOT_CONFIGURED } from '@/types/briefing';
import type { WeatherPageData, WeatherPageResponse } from '@/types/weather-page';

function WeatherPageSkeleton() {
  return (
    <div className="space-y-4" aria-hidden="true">
      <Skeleton className="h-56 w-full rounded-2xl" />
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {[0, 1, 2, 3].map(index => (
          <Skeleton key={index} className="h-28 rounded-2xl" />
        ))}
      </div>
      <Skeleton className="h-96 w-full rounded-2xl" />
    </div>
  );
}

function WeatherPageBody({
  data,
  cost,
  alertsSettingsHref,
}: {
  data: WeatherPageData;
  /** What the reading cost the platform: shown as under a chat answer (owner, 2026-12-14). */
  cost: RunCost | null;
  alertsSettingsHref?: string;
}) {
  const { i18n } = useTranslation();
  return (
    <div className="space-y-4">
      <WeatherPageHero data={data} />
      <WeatherPageMetrics now={data.now} />
      {/* Below `lg`, one flex column ordered for a phone: the official alerts
          first, then the ephemerides and the last 24 hours, the hours and the
          days (owner request 2026-11-24; the right column dissolves with
          `contents`). From `lg`, a grid: the hours across the whole width, then
          the days on the left and the alerts with the ephemerides on the right —
          the `lg:order-*` restore that sequence, since `order` also places grid
          items. */}
      <div className="flex flex-col gap-4 lg:grid lg:grid-cols-12 lg:items-start">
        <div className="order-3 min-w-0 lg:order-1 lg:col-span-12">
          <WeatherPageHourly hours={data.hours} />
        </div>
        <div className="order-4 min-w-0 lg:order-2 lg:col-span-8">
          <WeatherPageDays days={data.days} todayIso={data.today_iso} />
        </div>
        <div className="contents lg:order-3 lg:col-span-4 lg:block lg:min-w-0 lg:space-y-4">
          <div className="order-1 min-w-0">
            <WeatherPageAlerts
              data={data.official_alerts}
              todayIso={data.today_iso}
              settingsHref={alertsSettingsHref}
            />
          </div>
          <div className="order-2 min-w-0">
            <WeatherPageEphemeris today={data.today} now={data.now} />
          </div>
        </div>
      </div>
      {cost ? (
        <UsageLine
          figures={meterFigures(cost)}
          cost={cost.cost_eur}
          decimals={6}
          locale={languageOf(i18n.language)}
          className="flex flex-wrap items-center justify-end gap-x-1.5 gap-y-1 text-xs tabular-nums text-muted-foreground"
        />
      ) : null}
    </div>
  );
}

function Unread({
  answer,
  lng,
  busy,
  onRetry,
}: {
  answer: WeatherPageResponse | undefined;
  lng: string;
  /** A read of the page is on its way: its Retry says so and refuses another. */
  busy: boolean;
  onRetry: () => void;
}) {
  const { t } = useTranslation();
  if (answer?.status === 'not_configured') {
    const noPlace = answer.error_code === ERROR_CODE_LOCATION_NOT_CONFIGURED;
    return (
      <EmptyState
        variant="page"
        icon={noPlace ? MapPin : CloudSun}
        title={t(noPlace ? 'weather_page.no_place_title' : 'weather_page.not_configured_title')}
        description={t(noPlace ? 'weather_page.no_place' : 'weather_page.not_configured')}
        action={{
          label: t('weather_page.open_settings'),
          icon: Settings,
          href: settingsSectionHref(lng, noPlace ? 'location' : 'connectors'),
        }}
      />
    );
  }
  return (
    <EmptyState
      variant="page"
      icon={CloudSun}
      title={t('weather_page.error_title')}
      description={t('weather_page.error')}
      action={{ label: t('weather_page.retry'), icon: RefreshCw, onClick: onRetry, busy }}
    />
  );
}

export function WeatherPage({ lng }: { lng: string }) {
  const { t } = useTranslation();
  const { data: answer, loading, refreshing, error, refetch } = useWeatherPage();
  const { config } = useAppConfig();
  // The person's own alerts live in the settings, where the deployment mounts them.
  const alertsSettingsHref = capabilityMounted(config, 'weather_alerts')
    ? settingsSectionHref(lng, 'weather-alerts')
    : undefined;
  const firstLoad = answer === undefined && loading;
  const reading = answer?.status === 'ok' ? answer.data : null;
  // Any read in flight: the first one, or a re-read the button asked for.
  const busy = loading || refreshing;
  // A busy control keeps its focus: the guard, not the attribute, refuses a
  // second read while one is under way.
  const refresh = () => {
    if (!busy) void refetch();
  };
  return (
    <div className="space-y-6 pb-10" aria-busy={busy}>
      <SectionHeader
        level={1}
        title={t('weather_page.title')}
        icon={CloudSun}
        description={t('weather_page.description')}
        actions={
          <Button
            variant="outline"
            onClick={refresh}
            isLoading={busy && !firstLoad}
            aria-disabled={busy}
          >
            <RefreshCw className="h-4 w-4" aria-hidden="true" />
            {t('weather_page.refresh')}
          </Button>
        }
      />
      {firstLoad ? (
        <WeatherPageSkeleton />
      ) : reading ? (
        <WeatherPageBody
          data={reading}
          cost={answer?.cost ?? null}
          alertsSettingsHref={alertsSettingsHref}
        />
      ) : (
        <Unread answer={error ? undefined : answer} lng={lng} busy={busy} onRetry={refresh} />
      )}
    </div>
  );
}
