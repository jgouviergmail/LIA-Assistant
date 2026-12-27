'use client';

/**
 * The official alerts panel: every warning the authorities issued for the
 * place over the coming week, in their own words, its level in words beside
 * its colour; and what kind of nothing an empty panel is — none issued, no
 * alert service there, or the alerts could not be read. Where the deployment
 * mounts weather alerts, the panel ends on the way to the person's own.
 */

import Link from 'next/link';

import { BellRing, ExternalLink, TriangleAlert } from '@/lib/icons';
import { useTranslation } from 'react-i18next';
import { languageOf, type Language } from '@/i18n/settings';
import { ALERT_SEVERITY_INK, alertPeriod, isWebAddress } from '@/lib/weather-alerts';
import { cn } from '@/lib/utils';
import { WEATHER_ALERTS_ANCHOR } from './WeatherPageHero';
import type { OfficialAlertItem, OfficialAlertsData } from '@/types/briefing';

function AlertItem({
  alert,
  todayIso,
  locale,
}: {
  alert: OfficialAlertItem;
  todayIso: string;
  locale: Language;
}) {
  const { t } = useTranslation();
  const period = alertPeriod(alert, todayIso, locale, t);
  return (
    <li className="space-y-1 py-3 first:pt-0 last:pb-0" data-severity={alert.severity}>
      <p className="flex items-center justify-between gap-2 text-xs">
        <span className={cn('font-semibold', ALERT_SEVERITY_INK[alert.severity])}>
          {t(`dashboard.briefing.cards.weather.official_alert_severity.${alert.severity}`)}
        </span>
        {period && <span className="tabular-nums text-muted-foreground">{period}</span>}
      </p>
      <p className="break-words text-sm font-semibold text-foreground [overflow-wrap:anywhere]">
        {alert.title}
      </p>
      {alert.source_name && (
        <p className="text-xs text-muted-foreground">
          {isWebAddress(alert.source_url) ? (
            <a
              href={alert.source_url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 font-medium text-primary underline underline-offset-2"
            >
              {t('dashboard.briefing.cards.weather.official_alert_source', {
                source: alert.source_name,
              })}
              <ExternalLink className="size-3" aria-hidden="true" />
            </a>
          ) : (
            t('dashboard.briefing.cards.weather.official_alert_source', {
              source: alert.source_name,
            })
          )}
        </p>
      )}
    </li>
  );
}

export function OfficialAlertsList({
  data,
  todayIso,
  visibleAlerts = data.alerts,
}: {
  data: OfficialAlertsData;
  todayIso: string;
  visibleAlerts?: readonly OfficialAlertItem[];
}) {
  const { t, i18n } = useTranslation();
  const locale = languageOf(i18n.language);
  return (
    <>
      {visibleAlerts.length > 0 ? (
        <ul className="divide-y divide-border" data-testid="weather-page-alerts">
          {visibleAlerts.map(alert => (
            <AlertItem
              key={`${alert.starts_at}-${alert.title}`}
              alert={alert}
              todayIso={todayIso}
              locale={locale}
            />
          ))}
        </ul>
      ) : data.alerts.length > 0 ? (
        <p className="text-sm italic text-muted-foreground">
          {t('notifications_hub.filter.no_results')}
        </p>
      ) : (
        !(data.truncated && data.state === 'empty') && (
          <p
            className={cn(
              'text-sm',
              data.state === 'empty' ? 'text-success' : 'text-muted-foreground'
            )}
            data-state={data.state}
          >
            {t(`weather_page.alerts_state.${data.state}`)}
          </p>
        )
      )}
      {data.truncated && (
        <p className="mt-3 text-xs text-muted-foreground">
          {t('dashboard.briefing.cards.weather.official_alerts_truncated')}
        </p>
      )}
    </>
  );
}

export function WeatherPageAlerts({
  data,
  todayIso,
  settingsHref,
}: {
  data: OfficialAlertsData;
  todayIso: string;
  settingsHref?: string;
}) {
  const { t } = useTranslation();
  return (
    <section
      id={WEATHER_ALERTS_ANCHOR}
      aria-labelledby="weather-alerts-title"
      className="min-w-0 scroll-mt-[calc(6rem+var(--dashboard-bars-h,0px))] rounded-surface border border-border bg-card p-4 sm:p-5"
    >
      <h2
        id="weather-alerts-title"
        className="mb-3 flex items-center gap-2 text-base font-semibold"
      >
        <TriangleAlert className="size-5 shrink-0 text-primary" aria-hidden="true" />
        {t('weather_page.alerts_title')}
      </h2>
      <OfficialAlertsList data={data} todayIso={todayIso} />
      {settingsHref && (
        <Link
          href={settingsHref}
          className="mt-4 inline-flex items-center gap-2 rounded-md text-sm font-medium text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
        >
          <BellRing className="size-4 shrink-0" aria-hidden="true" />
          {t('weather_page.alerts_configure')}
        </Link>
      )}
    </section>
  );
}
