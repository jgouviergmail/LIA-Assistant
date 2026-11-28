'use client';

/**
 * Create or change one weather alert rule.
 *
 * A preset (the weather POC's « Gel », « Pluie probable »…) fills every field,
 * its name in the reader's language; the person may change any of them. The
 * threshold is bounded by the measure's PUBLISHED bounds (the API's own table),
 * checked here before sending so a refusal never reaches the server for a
 * reason the form could state.
 */

import { useId, useState, type FormEvent } from 'react';

import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { TextTranslator } from '@/i18n/types';
import type {
  AlertMetric,
  AlertOperator,
  AlertPlace,
  AlertPreset,
  AlertSeverity,
  AlertWindow,
  MetricSpec,
  WeatherAlertRuleInput,
} from '@/types/weather-alerts';
import { formatMeasure } from './weather-alert-format';

const OPERATORS: readonly AlertOperator[] = ['gte', 'lte'];
const WINDOWS: readonly AlertWindow[] = ['next_24h', 'now'];
const PLACES: readonly AlertPlace[] = ['all', 'home', 'position'];
const SEVERITIES: readonly AlertSeverity[] = ['info', 'warning', 'critical'];

interface WeatherAlertRuleFormProps {
  lng: Language;
  metrics: readonly MetricSpec[];
  presets: readonly AlertPreset[];
  /** How long a name may be, as the server publishes it. */
  nameMaxLength: number;
  /** The rule being changed; absent for a new one. */
  initial?: WeatherAlertRuleInput;
  busy: boolean;
  disabled: boolean;
  onSubmit: (rule: WeatherAlertRuleInput) => void;
  onCancel: () => void;
}

const BLANK: WeatherAlertRuleInput = {
  name: '',
  metric: 'temperature',
  operator: 'lte',
  threshold: 2,
  window: 'next_24h',
  place: 'all',
  severity: 'warning',
  enabled: true,
};

interface ChoiceProps<T extends string> {
  id: string;
  label: string;
  value: T;
  options: readonly T[];
  optionLabel: (option: T) => string;
  onChange: (value: T) => void;
}

function Choice<T extends string>({
  id,
  label,
  value,
  options,
  optionLabel,
  onChange,
}: ChoiceProps<T>) {
  return (
    <div className="space-y-3">
      <Label htmlFor={id}>{label}</Label>
      <Select
        value={value}
        onValueChange={next => {
          const chosen = options.find(option => option === next);
          if (chosen !== undefined) onChange(chosen);
        }}
      >
        <SelectTrigger id={id} className="w-full">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {options.map(option => (
            <SelectItem key={option} value={option}>
              {optionLabel(option)}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );
}

function boundsError(
  rule: WeatherAlertRuleInput,
  spec: MetricSpec | undefined,
  lng: Language,
  t: TextTranslator
): string | undefined {
  if (!spec || Number.isNaN(rule.threshold))
    return t('settings.weather_alerts.form.threshold_required');
  if (rule.threshold < spec.minimum || rule.threshold > spec.maximum)
    return t('settings.weather_alerts.form.threshold_bounds', {
      min: formatMeasure(spec.minimum, spec.unit, lng),
      max: formatMeasure(spec.maximum, spec.unit, lng),
    });
  return undefined;
}

export function WeatherAlertRuleForm({
  lng,
  metrics,
  presets,
  nameMaxLength,
  initial,
  busy,
  disabled,
  onSubmit,
  onCancel,
}: WeatherAlertRuleFormProps) {
  const { t } = useTranslation(lng);
  const id = useId();
  const [rule, setRule] = useState<WeatherAlertRuleInput>(initial ?? BLANK);
  const [touched, setTouched] = useState(false);
  const spec = metrics.find(item => item.metric === rule.metric);
  const thresholdError = touched ? boundsError(rule, spec, lng, t) : undefined;
  const nameError =
    touched && !rule.name.trim() ? t('settings.weather_alerts.form.name_required') : undefined;

  const change = <K extends keyof WeatherAlertRuleInput>(key: K, value: WeatherAlertRuleInput[K]) =>
    setRule(current => ({ ...current, [key]: value }));

  const applyPreset = (preset: AlertPreset) =>
    setRule(current => ({
      ...current,
      name: t(`settings.weather_alerts.preset.${preset.key}`),
      metric: preset.metric,
      operator: preset.operator,
      threshold: preset.threshold,
      window: preset.window,
      severity: preset.severity,
    }));

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setTouched(true);
    if (disabled || busy || !rule.name.trim() || boundsError(rule, spec, lng, t)) return;
    onSubmit({ ...rule, name: rule.name.trim() });
  };

  return (
    <form
      onSubmit={submit}
      noValidate
      aria-label={t(
        initial
          ? 'settings.weather_alerts.form.edit_title'
          : 'settings.weather_alerts.form.new_title'
      )}
      className="space-y-4 rounded-lg border border-border bg-card p-4"
    >
      {!initial && presets.length > 0 && (
        <fieldset className="space-y-2">
          <legend className="text-xs font-medium text-muted-foreground">
            {t('settings.weather_alerts.presets_title')}
          </legend>
          <div className="flex flex-wrap gap-2">
            {presets.map(preset => (
              <Button
                key={preset.key}
                type="button"
                size="sm"
                variant="outline"
                onClick={() => applyPreset(preset)}
              >
                {t(`settings.weather_alerts.preset.${preset.key}`)}
              </Button>
            ))}
          </div>
        </fieldset>
      )}
      <Input
        id={`${id}-name`}
        label={t('settings.weather_alerts.form.name')}
        value={rule.name}
        maxLength={nameMaxLength}
        error={nameError}
        onChange={event => change('name', event.target.value)}
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <Choice
          id={`${id}-metric`}
          label={t('settings.weather_alerts.form.metric')}
          value={rule.metric}
          options={metrics.map(item => item.metric)}
          optionLabel={(metric: AlertMetric) => t(`settings.weather_alerts.metric.${metric}`)}
          onChange={metric => change('metric', metric)}
        />
        {/* The comparison reads as words (« at least »), the threshold as a few
            digits: the words get the wider column. */}
        <div className="grid grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)] gap-3">
          <Choice
            id={`${id}-operator`}
            label={t('settings.weather_alerts.form.operator')}
            value={rule.operator}
            options={OPERATORS}
            optionLabel={operator => t(`settings.weather_alerts.operator.${operator}`)}
            onChange={operator => change('operator', operator)}
          />
          <div className="min-w-0">
            <Input
              id={`${id}-threshold`}
              type="number"
              inputMode="decimal"
              label={
                spec?.unit
                  ? t('settings.weather_alerts.form.threshold_with_unit', { unit: spec.unit })
                  : t('settings.weather_alerts.form.threshold')
              }
              min={spec?.minimum}
              max={spec?.maximum}
              step={spec?.step}
              value={Number.isNaN(rule.threshold) ? '' : String(rule.threshold)}
              error={thresholdError}
              onChange={event => change('threshold', event.target.valueAsNumber)}
            />
          </div>
        </div>
        <Choice
          id={`${id}-window`}
          label={t('settings.weather_alerts.form.window')}
          value={rule.window}
          options={WINDOWS}
          optionLabel={window => t(`settings.weather_alerts.window.${window}`)}
          onChange={window => change('window', window)}
        />
        <Choice
          id={`${id}-place`}
          label={t('settings.weather_alerts.form.place')}
          value={rule.place}
          options={PLACES}
          optionLabel={place => t(`settings.weather_alerts.place.${place}`)}
          onChange={place => change('place', place)}
        />
        <div className="sm:col-span-2">
          <Choice
            id={`${id}-severity`}
            label={t('settings.weather_alerts.form.severity')}
            value={rule.severity}
            options={SEVERITIES}
            optionLabel={severity => t(`settings.weather_alerts.severity.${severity}`)}
            onChange={severity => change('severity', severity)}
          />
          <p className="mt-2 text-xs text-muted-foreground">
            {t('settings.weather_alerts.form.severity_help')}
          </p>
        </div>
      </div>
      <div className="flex flex-wrap justify-end gap-2">
        <Button type="button" variant="outline" onClick={onCancel}>
          {t('settings.weather_alerts.form.cancel')}
        </Button>
        <Button type="submit" isLoading={busy} disabled={disabled}>
          {t('settings.weather_alerts.form.save')}
        </Button>
      </div>
    </form>
  );
}
