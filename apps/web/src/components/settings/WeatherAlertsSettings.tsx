'use client';

/**
 * Weather alerts (2026-11-20, after the weather POC's « Alertes »): thresholds on
 * the person's places' weather and the authorities' warnings, notified by a sweep
 * once per fact.
 *
 * The section shows the RECORD whatever the operator's switch says (ADR-280):
 * the rules, the preferences and the history stay readable and a rule stays
 * deletable; switched off, the acts (turning on, keeping or changing a rule, the
 * paid preview) are closed and the section says why. Absent where the deployment
 * mounts no weather alerts at all.
 */

import { useState } from 'react';

import { Clock, CloudLightning, History, Landmark, MapPin } from '@/lib/icons';

import { HourWindow } from '@/components/settings/FrequencyControls';
import { SettingsSection } from '@/components/settings/SettingsSection';
import { Disclosure } from '@/components/ui/disclosure';
import { Label } from '@/components/ui/label';
import { RetryButton } from '@/components/ui/retry-button';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { Skeleton } from '@/components/ui/skeleton';
import { Switch } from '@/components/ui/switch';
import { useApplicationResourceSync } from '@/hooks/useApplicationResourceSync';
import { useApplicationAccountToast } from '@/hooks/useApplicationAccountToast';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useAuth } from '@/hooks/useAuth';
import {
  useWeatherAlertHistory,
  useWeatherAlertPreview,
  useWeatherAlerts,
  type PreviewOutcome,
  type WeatherAlertsState,
} from '@/hooks/useWeatherAlerts';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { capabilityAvailable, capabilityMounted } from '@/lib/capability-availability';
import { settingsSectionHref } from '@/lib/settings-sections';
import type { BaseSettingsProps } from '@/types/settings';
import type { OfficialLevel, WeatherAlertsOverview } from '@/types/weather-alerts';
import {
  WeatherAlertHistory,
  WeatherAlertPreviewPanel,
} from './weather-alerts/WeatherAlertActivity';
import { WeatherAlertRulesSection } from './weather-alerts/WeatherAlertRulesSection';

const LEVELS: readonly OfficialLevel[] = ['off', 'minor', 'moderate', 'severe', 'extreme'];

function Places({ lng, overview }: { lng: Language; overview: WeatherAlertsOverview }) {
  const { t } = useTranslation(lng);
  const missing = overview.home === 'unknown' && overview.position === 'unknown';
  return (
    <div className="space-y-2">
      <p className="flex items-center gap-2 text-sm font-medium">
        <MapPin className="size-4 shrink-0 text-primary" aria-hidden="true" />
        {t('settings.weather_alerts.places_title')}
      </p>
      <ul className="space-y-1 text-xs text-muted-foreground">
        {(['home', 'position'] as const).map(place => (
          <li key={place}>{t(`settings.weather_alerts.places.${place}_${overview[place]}`)}</li>
        ))}
      </ul>
      {missing && (
        <a
          href={settingsSectionHref(lng, 'location')}
          className="text-xs font-medium text-primary hover:underline"
        >
          {t('settings.weather_alerts.places.set')}
        </a>
      )}
    </div>
  );
}

function OfficialLevelChoice({
  lng,
  value,
  busy,
  disabled,
  onChange,
}: {
  lng: Language;
  value: OfficialLevel;
  busy: boolean;
  disabled: boolean;
  onChange: (level: OfficialLevel) => void;
}) {
  const { t } = useTranslation(lng);
  return (
    <div className="space-y-3">
      <Label htmlFor="weather-alerts-official" className="flex items-center gap-2 text-sm">
        <Landmark className="size-4 text-primary" aria-hidden="true" />
        {t('settings.weather_alerts.official_title')}
      </Label>
      <Select
        value={value}
        busy={busy}
        disabled={disabled}
        onValueChange={next => {
          const level = LEVELS.find(item => item === next);
          if (level) onChange(level);
        }}
      >
        <SelectTrigger id="weather-alerts-official" className="w-full sm:w-72">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {LEVELS.map(level => (
            <SelectItem key={level} value={level}>
              {t(`settings.weather_alerts.official_level.${level}`)}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <p className="text-xs text-muted-foreground">{t('settings.weather_alerts.official_help')}</p>
    </div>
  );
}

function WeatherAlertsBody({
  lng,
  overview,
  alerts,
  actsOpen,
}: {
  lng: Language;
  overview: WeatherAlertsOverview;
  alerts: WeatherAlertsState;
  actsOpen: boolean;
}) {
  const { t } = useTranslation(lng);
  const [historyOpen, setHistoryOpen] = useState(false);
  const toast = useApplicationAccountToast(alerts.ownerId);
  const history = useWeatherAlertHistory(historyOpen);
  const preview = useWeatherAlertPreview();
  const [outcome, setOutcome] = useState<PreviewOutcome | null>(null);
  const { preferences, metrics } = overview;

  const report = (ok: unknown) =>
    ok
      ? toast.success(t('settings.weather_alerts.saved'))
      : toast.error(t('settings.weather_alerts.save_error'));

  const runPreview = async () => setOutcome(await preview.run());

  return (
    <div className="space-y-6">
      {!actsOpen && (
        <p role="status" className="rounded-lg border border-border bg-muted/40 p-3 text-sm">
          {t('settings.weather_alerts.switched_off')}
        </p>
      )}
      <div className="flex items-center justify-between gap-4">
        <div className="min-w-0 space-y-0.5">
          <Label htmlFor="weather-alerts-enabled" className="text-sm font-medium">
            {t('settings.weather_alerts.enable')}
          </Label>
          <p className="text-xs text-muted-foreground">
            {t('settings.weather_alerts.enable_description')}
          </p>
        </div>
        <Switch
          id="weather-alerts-enabled"
          checked={preferences.enabled}
          disabled={!actsOpen}
          busy={alerts.saving}
          onCheckedChange={async enabled => report(await alerts.savePreferences({ enabled }))}
        />
      </div>
      <Places lng={lng} overview={overview} />
      <OfficialLevelChoice
        lng={lng}
        value={preferences.official_level}
        busy={alerts.saving}
        disabled={!actsOpen}
        onChange={async official_level => report(await alerts.savePreferences({ official_level }))}
      />
      <div className="space-y-2">
        <HourWindow
          label={
            <>
              <Clock className="size-4 text-primary" aria-hidden="true" />
              {t('settings.weather_alerts.hours')}
            </>
          }
          startAriaLabel={t('common.start_hour_label')}
          endAriaLabel={t('common.end_hour_label')}
          startHour={preferences.notify_start_hour}
          endHour={preferences.notify_end_hour}
          busy={alerts.saving}
          disabled={!actsOpen}
          onChange={async (edge, hour) =>
            report(
              await alerts.savePreferences(
                edge === 'start' ? { notify_start_hour: hour } : { notify_end_hour: hour }
              )
            )
          }
        />
        <p className="text-xs text-muted-foreground">{t('settings.weather_alerts.hours_help')}</p>
      </div>
      <WeatherAlertRulesSection
        lng={lng}
        overview={overview}
        alerts={alerts}
        actsOpen={actsOpen}
        report={report}
      />
      <Disclosure
        surface="nested"
        icon={CloudLightning}
        title={t('settings.weather_alerts.preview.title')}
      >
        <WeatherAlertPreviewPanel
          lng={lng}
          metrics={metrics}
          preview={outcome?.kind === 'read' ? outcome.preview : null}
          refusal={outcome?.kind === 'refused' ? outcome.reason : null}
          loading={preview.loading}
          actsOpen={actsOpen}
          onRun={runPreview}
        />
      </Disclosure>
      <Disclosure
        surface="nested"
        icon={History}
        title={t('settings.weather_alerts.history.title')}
        onOpenChange={setHistoryOpen}
      >
        {history.data ? (
          <WeatherAlertHistory
            lng={lng}
            items={history.data.items}
            total={history.data.total}
            metrics={metrics}
          />
        ) : history.error ? (
          <div className="flex items-center gap-3">
            <p role="alert" className="text-sm text-muted-foreground">
              {t('common.error')}
            </p>
            <RetryButton
              type="button"
              size="sm"
              busy={history.loading || history.refreshing}
              onRetry={() => void history.refetchVerified()}
            >
              {t('common.retry')}
            </RetryButton>
          </div>
        ) : (
          <Skeleton className="h-16 w-full" />
        )}
      </Disclosure>
    </div>
  );
}

function AccountWeatherAlertsSettings({ lng }: BaseSettingsProps) {
  const { t } = useTranslation(lng);
  const { config } = useAppConfig();
  const mounted = capabilityMounted(config, 'weather_alerts');
  const actsOpen = capabilityAvailable(config, 'weather_alerts');
  const overview = useWeatherAlerts(mounted);
  const { user } = useAuth();
  // What the assistant changed in a conversation shows here without a reload.
  useApplicationResourceSync(user?.id, 'weather_alerts', overview.refetch);
  if (!mounted) return null;
  return (
    <SettingsSection
      value="weather-alerts"
      title={t('settings.weather_alerts.title')}
      description={t('settings.weather_alerts.description')}
      icon={CloudLightning}
    >
      {overview.data ? (
        <WeatherAlertsBody
          lng={lng}
          overview={overview.data}
          alerts={overview}
          actsOpen={actsOpen}
        />
      ) : overview.error ? (
        <div className="flex items-center gap-3">
          <p className="text-sm text-muted-foreground">{t('common.error')}</p>
          <RetryButton
            type="button"
            size="sm"
            busy={overview.loading || overview.refreshing}
            onRetry={() => void overview.refetchVerified()}
          >
            {t('common.retry')}
          </RetryButton>
        </div>
      ) : (
        <Skeleton className="h-40 w-full" label={t('settings.weather_alerts.loading')} />
      )}
    </SettingsSection>
  );
}

export function WeatherAlertsSettings({ lng }: BaseSettingsProps) {
  const { user } = useAuth();
  return user ? <AccountWeatherAlertsSettings key={user.id} lng={lng} /> : null;
}
