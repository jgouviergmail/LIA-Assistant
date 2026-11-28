'use client';

/**
 * The person's weather alert rules: their count against the published ceiling,
 * the form (a new rule or one being changed), the list with its row actions, and
 * the confirmation a deletion asks first, as a reminder's does.
 *
 * Under the operator's switch a rule stays readable and deletable; adding,
 * changing and pausing are closed (ADR-280).
 */

import { useState } from 'react';

import { ListChecks, Plus } from '@/lib/icons';

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog';
import { Button } from '@/components/ui/button';
import type { WeatherAlertsState } from '@/hooks/useWeatherAlerts';
import { useApplicationAccountToast } from '@/hooks/useApplicationAccountToast';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type {
  WeatherAlertRule,
  WeatherAlertRuleInput,
  WeatherAlertsOverview,
} from '@/types/weather-alerts';
import { WeatherAlertRuleForm } from './WeatherAlertRuleForm';
import { WeatherAlertRuleList } from './WeatherAlertRuleList';

/** Which form is open: none, a new rule, or one rule being changed. */
type Editing = { kind: 'none' } | { kind: 'new' } | { kind: 'edit'; rule: WeatherAlertRule };

interface WeatherAlertRulesSectionProps {
  lng: Language;
  overview: WeatherAlertsOverview;
  alerts: WeatherAlertsState;
  actsOpen: boolean;
  /** Says whether an act was saved (a toast), from the act's answer. */
  report: (saved: unknown) => void;
}

function RuleDeletionDialog({
  lng,
  rule,
  onCancel,
  onConfirm,
}: {
  lng: Language;
  rule: WeatherAlertRule | null;
  onCancel: () => void;
  onConfirm: (rule: WeatherAlertRule) => void;
}) {
  const { t } = useTranslation(lng);
  return (
    <AlertDialog open={rule !== null} onOpenChange={open => !open && onCancel()}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{t('settings.weather_alerts.delete_title')}</AlertDialogTitle>
          <AlertDialogDescription>
            {t('settings.weather_alerts.delete_confirm', { name: rule?.name ?? '' })}
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>{t('common.cancel')}</AlertDialogCancel>
          <AlertDialogAction onClick={() => rule && onConfirm(rule)}>
            {t('common.delete')}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}

export function WeatherAlertRulesSection({
  lng,
  overview,
  alerts,
  actsOpen,
  report,
}: WeatherAlertRulesSectionProps) {
  const { t } = useTranslation(lng);
  const [editing, setEditing] = useState<Editing>({ kind: 'none' });
  const toast = useApplicationAccountToast(alerts.ownerId);
  const [doomed, setDoomed] = useState<WeatherAlertRule | null>(null);
  const { rules, metrics, presets, max_rules: maxRules } = overview;
  const full = rules.length >= maxRules;

  const saveRule = async (rule: WeatherAlertRuleInput) => {
    if (!actsOpen) return;
    const saved =
      editing.kind === 'edit'
        ? await alerts.changeRule(editing.rule.id, rule)
        : await alerts.addRule(rule);
    report(saved);
    if (saved) setEditing({ kind: 'none' });
  };

  const removeRule = async (rule: WeatherAlertRule) => {
    setDoomed(null);
    if (await alerts.removeRule(rule.id)) toast.success(t('settings.weather_alerts.deleted'));
    else toast.error(t('settings.weather_alerts.save_error'));
  };

  return (
    <section aria-labelledby="weather-alerts-rules" className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h4 id="weather-alerts-rules" className="flex items-center gap-2 text-sm font-semibold">
          <ListChecks className="size-4 text-primary" aria-hidden="true" />
          {t('settings.weather_alerts.rules_title')}
          <span className="font-normal tabular-nums text-muted-foreground">
            {t('settings.weather_alerts.rules_count', { count: rules.length, max: maxRules })}
          </span>
        </h4>
        {editing.kind === 'none' && (
          <Button
            type="button"
            size="sm"
            disabled={!actsOpen || full || alerts.saving}
            onClick={() => setEditing({ kind: 'new' })}
          >
            <Plus className="size-4" aria-hidden="true" />
            {t('settings.weather_alerts.add_rule')}
          </Button>
        )}
      </div>
      {full && (
        <p className="text-xs text-muted-foreground">
          {t('settings.weather_alerts.limit_reached', { max: maxRules })}
        </p>
      )}
      {editing.kind !== 'none' && (
        <WeatherAlertRuleForm
          key={editing.kind === 'edit' ? editing.rule.id : 'new'}
          lng={lng}
          metrics={metrics}
          presets={presets}
          nameMaxLength={overview.name_max_length}
          initial={editing.kind === 'edit' ? editing.rule : undefined}
          busy={alerts.saving}
          disabled={!actsOpen}
          onSubmit={saveRule}
          onCancel={() => setEditing({ kind: 'none' })}
        />
      )}
      {rules.length === 0 ? (
        <p className="text-sm italic text-muted-foreground">
          {t('settings.weather_alerts.rules_empty')}
        </p>
      ) : (
        <WeatherAlertRuleList
          lng={lng}
          rules={rules}
          metrics={metrics}
          actsOpen={actsOpen}
          busy={alerts.saving}
          onEdit={rule => setEditing({ kind: 'edit', rule })}
          onToggle={async rule =>
            report(await alerts.changeRule(rule.id, { enabled: !rule.enabled }))
          }
          onDelete={setDoomed}
        />
      )}
      <RuleDeletionDialog
        lng={lng}
        rule={doomed}
        onCancel={() => setDoomed(null)}
        onConfirm={rule => void removeRule(rule)}
      />
    </section>
  );
}
