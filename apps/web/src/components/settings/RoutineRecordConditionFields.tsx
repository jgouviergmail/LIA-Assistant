'use client';

import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import type { ConditionType, HealthDirection } from '@/hooks/useScheduledActions';
import type { TextTranslator } from '@/i18n/types';
import { SOURCE_HINT_CONDITION_TYPES } from '@/lib/scheduled-actions';

/** A health level as the form holds it: the level stays the text the person typed. */
export interface HealthLevel {
  metric: string;
  direction: HealthDirection;
  level: string;
}

/**
 * What a condition read from LIA's own records reads, and what it takes to be read (a
 * consent, a feature the person set up): said before the routine is saved.
 */
export function ConditionSourceHint({ type, t }: { type: ConditionType; t: TextTranslator }) {
  if (!SOURCE_HINT_CONDITION_TYPES.includes(type)) return null;
  return (
    <p className="text-xs text-muted-foreground" data-testid="condition-source-hint">
      {t(`scheduled_actions.studio.source_hint.${type}`)}
    </p>
  );
}

/**
 * The level a health routine waits for: a measure, the way it is watched and the level.
 * Only the measures and the ways the server publishes are offered — a day's total cannot be
 * watched from below, and the form never proposes it.
 */
export function HealthLevelFields({
  value,
  onChange,
  metrics,
  t,
}: {
  value: HealthLevel;
  onChange: (next: HealthLevel) => void;
  /** The measures a routine may watch and how; undefined until the server said. */
  metrics: Record<string, HealthDirection[]> | undefined;
  t: TextTranslator;
}) {
  const offered = metrics ?? {};
  const ways = offered[value.metric] ?? [];
  return (
    <>
      <div className="space-y-3">
        <Label htmlFor="sa-condition-metric">{t('scheduled_actions.studio.health_metric')}</Label>
        <Select
          value={value.metric}
          onValueChange={metric =>
            // A way the new measure does not admit falls back to one it does.
            onChange({
              ...value,
              metric,
              direction: (offered[metric] ?? []).includes(value.direction)
                ? value.direction
                : (offered[metric]?.[0] ?? value.direction),
            })
          }
        >
          <SelectTrigger id="sa-condition-metric">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {Object.keys(offered).map(metric => (
              <SelectItem key={metric} value={metric}>
                {t(`scheduled_actions.studio.health_metric_option.${metric}`)}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      {/* A phone stacks the two: the way is read whole, and the unit stays beside its level. */}
      <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-end">
        <div className="space-y-3">
          <Label htmlFor="sa-condition-direction">
            {t('scheduled_actions.studio.health_direction')}
          </Label>
          <Select
            value={value.direction}
            onValueChange={direction =>
              onChange({ ...value, direction: direction as HealthDirection })
            }
          >
            <SelectTrigger id="sa-condition-direction">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {ways.map(way => (
                <SelectItem key={way} value={way}>
                  {t(`scheduled_actions.studio.health_direction_option.${way}`)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="space-y-3">
          <Label htmlFor="sa-condition-level">{t('scheduled_actions.studio.health_value')}</Label>
          <div className="flex items-center gap-2">
            {/* The field's own frame is full width: its wrapper is what a row measures. */}
            <div className="w-32 shrink-0">
              <Input
                id="sa-condition-level"
                type="number"
                inputMode="decimal"
                min={1}
                value={value.level}
                onChange={event => onChange({ ...value, level: event.target.value })}
                aria-describedby="sa-condition-level-unit"
              />
            </div>
            <span id="sa-condition-level-unit" className="text-sm text-muted-foreground">
              {t(`scheduled_actions.studio.health_unit.${value.metric}`)}
            </span>
          </div>
        </div>
      </div>
    </>
  );
}

/** How many days ahead a birthday routine announces a birthday (0 = on the day). */
export function BirthdayDaysField({
  value,
  onChange,
  max,
  t,
}: {
  value: string;
  onChange: (next: string) => void;
  /** The server's own bound; undefined until it said. */
  max: number | undefined;
  t: TextTranslator;
}) {
  return (
    <div className="w-full space-y-3 sm:w-72">
      <Label htmlFor="sa-condition-days">{t('scheduled_actions.studio.birthday_days')}</Label>
      <Input
        id="sa-condition-days"
        type="number"
        inputMode="numeric"
        min={0}
        max={max}
        value={value}
        onChange={event => onChange(event.target.value)}
      />
    </div>
  );
}
