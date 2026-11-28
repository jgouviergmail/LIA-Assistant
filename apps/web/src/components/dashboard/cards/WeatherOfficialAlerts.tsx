'use client';

/**
 * The official alerts of the weather card: what the authorities issued for the
 * next 24 hours (Météo-France, the NWS…), relayed by the provider.
 *
 * The title is the AUTHORITY's own words, in its language, never translated;
 * the level is stated in words beside its colour (never colour alone), and the
 * instants arrive on the person's clock. Nothing is shown for a place with no
 * alert or no alert service; a reading that failed says so, discreetly — it is
 * never « no alert ».
 */

import { TriangleAlert } from '@/lib/icons';
import { useTranslation } from 'react-i18next';
import { cn } from '@/lib/utils';
import { type Language, languageOf } from '@/i18n/settings';
import { ALERT_SEVERITY_TONE, alertPeriod, isWebAddress } from '@/lib/weather-alerts';
import type { OfficialAlertItem, OfficialAlertsData } from '@/types/briefing';

function AlertRow({
  alert,
  todayIso,
  locale,
}: {
  alert: OfficialAlertItem;
  todayIso: string | null;
  locale: Language;
}) {
  const { t } = useTranslation();
  const period = alertPeriod(alert, todayIso, locale, t);
  const level = t(`dashboard.briefing.cards.weather.official_alert_severity.${alert.severity}`);
  return (
    <li
      className={cn(
        'flex min-w-0 gap-2 rounded-lg border px-2.5 py-2',
        ALERT_SEVERITY_TONE[alert.severity]
      )}
      data-severity={alert.severity}
    >
      <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
      <div className="min-w-0 space-y-0.5 text-xs">
        <p className="font-medium break-words [overflow-wrap:anywhere]">
          <span className="font-semibold">{level}</span>
          <span aria-hidden="true"> · </span>
          <span className="text-foreground">{alert.title}</span>
        </p>
        <p className="text-muted-foreground break-words [overflow-wrap:anywhere]">
          {period}
          {period && alert.source_name ? <span aria-hidden="true"> · </span> : null}
          {alert.source_name &&
            (isWebAddress(alert.source_url) ? (
              <a
                href={alert.source_url}
                target="_blank"
                rel="noopener noreferrer"
                className="underline underline-offset-2 hover:text-foreground"
              >
                {t('dashboard.briefing.cards.weather.official_alert_source', {
                  source: alert.source_name,
                })}
              </a>
            ) : (
              t('dashboard.briefing.cards.weather.official_alert_source', {
                source: alert.source_name,
              })
            ))}
        </p>
      </div>
    </li>
  );
}

export function WeatherOfficialAlerts({
  data,
  todayIso,
}: {
  data: OfficialAlertsData | null | undefined;
  todayIso: string | null;
}) {
  const { t, i18n } = useTranslation();
  if (!data) return null;
  if (data.state === 'unavailable') {
    return (
      <p
        className="text-xs text-muted-foreground"
        data-testid="weather-official-alerts-unavailable"
      >
        {t('dashboard.briefing.cards.weather.official_alerts_unavailable')}
      </p>
    );
  }
  if (data.alerts.length === 0) return null;
  const locale = languageOf(i18n.language);
  return (
    <ul
      className="space-y-1.5"
      aria-label={t('dashboard.briefing.cards.weather.official_alerts')}
      data-testid="weather-official-alerts"
    >
      {data.alerts.map(alert => (
        <AlertRow
          key={`${alert.starts_at}-${alert.title}`}
          alert={alert}
          todayIso={todayIso}
          locale={locale}
        />
      ))}
      {data.truncated && (
        <li className="text-xs text-muted-foreground">
          {t('dashboard.briefing.cards.weather.official_alerts_truncated')}
        </li>
      )}
    </ul>
  );
}
