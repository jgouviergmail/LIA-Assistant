'use client';

import Link from 'next/link';
import { useTranslation } from 'react-i18next';

import { RetryButton } from '@/components/ui/retry-button';
import { Disclosure } from '@/components/ui/disclosure';
import { LoadingSpinner } from '@/components/ui/loading-spinner';
import { OfficialAlertsList } from '@/components/weather/WeatherPageAlerts';
import { useApplicationAccountQuery } from '@/hooks/useApplicationAccountQuery';
import type { Language } from '@/i18n/settings';
import { officialAlertDisplayRows, type AlertDisplayQuery } from '@/lib/alert-query';
import { TriangleAlert } from '@/lib/icons';
import { settingsSectionHref } from '@/lib/settings-sections';
import { ERROR_CODE_LOCATION_NOT_CONFIGURED } from '@/types/briefing';
import type { OfficialAlertsPageResponse } from '@/types/weather-page';

export function useOfficialWeatherWarnings(enabled: boolean) {
  return useApplicationAccountQuery<OfficialAlertsPageResponse>(
    '/briefing/weather/official-alerts',
    'OfficialWeatherHubSection',
    enabled
  );
}

function WarningReading({
  lng,
  reading,
  criteria,
}: {
  lng: Language;
  reading: ReturnType<typeof useOfficialWeatherWarnings>;
  criteria: AlertDisplayQuery;
}) {
  const { t } = useTranslation();
  const { data, loading, refreshing, error, refetchVerified } = reading;
  const busy = loading || refreshing;
  if (!data && !error) return <LoadingSpinner className="h-5 w-5" />;
  if (data?.status === 'not_configured' && !error) {
    const noPlace = data.error_code === ERROR_CODE_LOCATION_NOT_CONFIGURED;
    return (
      <div className="space-y-2 text-sm">
        <p>{t(noPlace ? 'weather_page.no_place' : 'weather_page.not_configured')}</p>
        <Link
          href={settingsSectionHref(lng, noPlace ? 'location' : 'connectors')}
          className="text-primary underline underline-offset-4"
        >
          {t('weather_page.open_settings')}
        </Link>
      </div>
    );
  }
  if (error || data?.status !== 'ok' || !data.data) {
    return (
      <div className="space-y-2 text-sm">
        <p role="alert">{t('weather_page.alerts_state.unavailable')}</p>
        {/* Busy, never disabled, while its retry runs: the focus stays on it, and goes on to the
            warnings once they are read. */}
        <RetryButton size="sm" busy={busy} onRetry={() => void refetchVerified()}>
          {t('common.retry')}
        </RetryButton>
      </div>
    );
  }
  return (
    <div className="space-y-2" aria-busy={busy || undefined}>
      <p className="text-xs text-muted-foreground">
        {t(`weather_page.source.${data.data.source}`)}
      </p>
      <OfficialAlertsList
        data={data.data.official_alerts}
        todayIso={data.data.today_iso}
        visibleAlerts={officialAlertDisplayRows(data.data.official_alerts.alerts, criteria)}
      />
    </div>
  );
}

export function OfficialWeatherHubSection({
  lng,
  reading,
  criteria,
  onOpenChange,
}: {
  lng: Language;
  reading: ReturnType<typeof useOfficialWeatherWarnings>;
  criteria: AlertDisplayQuery;
  onOpenChange: (open: boolean) => void;
}) {
  const { t } = useTranslation();
  return (
    <Disclosure
      icon={TriangleAlert}
      title={t('notifications_hub.sections.official_weather.title')}
      description={t('notifications_hub.sections.official_weather.subtitle')}
      onOpenChange={onOpenChange}
      titleClassName="whitespace-normal break-words"
      className="rounded-none border-x-0 border-t-0 border-b border-border bg-transparent px-0 last:border-b-0 [&>summary]:min-h-16 [&>summary]:py-4"
    >
      <WarningReading lng={lng} reading={reading} criteria={criteria} />
    </Disclosure>
  );
}
