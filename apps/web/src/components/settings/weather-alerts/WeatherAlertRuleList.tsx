'use client';

/**
 * The person's weather alert rules: one line each — its name, what it watches in
 * words, its severity — and its actions through `RowActions` (change, pause or
 * resume, delete). A paused rule says so with the grey badge reserved for the
 * inactive.
 */

import { Pause, Pencil, Play, Trash2 } from '@/lib/icons';

import { Badge } from '@/components/ui/badge';
import { RowActions, type RowAction } from '@/components/ui/row-actions';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { AlertSeverity, MetricSpec, WeatherAlertRule } from '@/types/weather-alerts';
import { ruleSummary } from './weather-alert-format';

const SEVERITY_TONE: Readonly<Record<AlertSeverity, 'default' | 'warning' | 'destructive'>> = {
  info: 'default',
  warning: 'warning',
  critical: 'destructive',
};

interface WeatherAlertRuleListProps {
  lng: Language;
  rules: readonly WeatherAlertRule[];
  metrics: readonly MetricSpec[];
  /** Whether the acts are open (the operator's switch); deleting always is. */
  actsOpen: boolean;
  busy: boolean;
  onEdit: (rule: WeatherAlertRule) => void;
  onToggle: (rule: WeatherAlertRule) => void;
  onDelete: (rule: WeatherAlertRule) => void;
}

export function WeatherAlertRuleList({
  lng,
  rules,
  metrics,
  actsOpen,
  busy,
  onEdit,
  onToggle,
  onDelete,
}: WeatherAlertRuleListProps) {
  const { t } = useTranslation(lng);
  return (
    <ul className="divide-y divide-border overflow-hidden rounded-lg border border-border">
      {rules.map(rule => {
        const actions: RowAction[] = [
          {
            key: 'edit',
            label: t('settings.weather_alerts.actions.edit', { name: rule.name }),
            menuText: t('settings.weather_alerts.actions.edit_short'),
            icon: Pencil,
            onSelect: () => onEdit(rule),
            disabled: !actsOpen || busy,
          },
          {
            key: 'toggle',
            label: t(
              rule.enabled
                ? 'settings.weather_alerts.actions.pause'
                : 'settings.weather_alerts.actions.resume',
              { name: rule.name }
            ),
            menuText: t(
              rule.enabled
                ? 'settings.weather_alerts.actions.pause_short'
                : 'settings.weather_alerts.actions.resume_short'
            ),
            icon: rule.enabled ? Pause : Play,
            onSelect: () => onToggle(rule),
            disabled: !actsOpen || busy,
          },
          {
            key: 'delete',
            label: t('settings.weather_alerts.actions.delete', { name: rule.name }),
            menuText: t('settings.weather_alerts.actions.delete_short'),
            icon: Trash2,
            tone: 'destructive',
            onSelect: () => onDelete(rule),
            disabled: busy,
          },
        ];
        return (
          <li key={rule.id} className="flex items-start gap-3 p-3">
            <div className="min-w-0 flex-1 space-y-1">
              <p className="flex flex-wrap items-center gap-2 text-sm font-medium text-foreground">
                <span className="min-w-0 break-words">{rule.name}</span>
                <Badge variant={SEVERITY_TONE[rule.severity]}>
                  {t(`settings.weather_alerts.severity.${rule.severity}`)}
                </Badge>
                {!rule.enabled && (
                  <Badge variant="secondary">{t('settings.weather_alerts.paused')}</Badge>
                )}
              </p>
              <p className="break-words text-xs text-muted-foreground">
                {ruleSummary(rule, metrics, lng, t)}
              </p>
            </div>
            <RowActions
              actions={actions}
              menuLabel={t('settings.weather_alerts.actions.menu', { name: rule.name })}
            />
          </li>
        );
      })}
    </ul>
  );
}
