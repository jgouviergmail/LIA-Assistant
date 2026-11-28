'use client';

/**
 * When LIA tells the person of a programme (Media, lots I and M): the alert when a film of
 * their list airs — on or off, how far ahead, during which of their hours — and how long before
 * a broadcast « Remind me » rings.
 *
 * Every value is the person's own once they choose it, the instance's until then; the server
 * publishes what applies and the bounds a choice is held to, and this field offers exactly
 * those (ADR-184): the shortest lead is the sweep's step. The two hours are a window and are
 * sent together. Saved at once like every choice of the section
 * (`useMediaPreferencesWriter`): while a save is on its way the switch keeps the keyboard and
 * refuses a toggle (`busy`); everything closes with the section when the operator switched
 * it off.
 */

import { useId } from 'react';
import { FormSection } from '@/components/ui/form-section';
import { Label } from '@/components/ui/label';
import { NativeSelect } from '@/components/ui/native-select';
import { Switch } from '@/components/ui/switch';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { AlarmClock, BellRing } from '@/lib/icons';
import { formatDate } from '@/lib/format';
import type { MediaPreferences, MediaPreferencesChange } from '@/types/media';
import { durationText } from '../media-chrome';

interface MediaAiringAlertFieldProps {
  lng: Language;
  shown: MediaPreferences;
  /** Whether a change can be made (the operator's switch). */
  open: boolean;
  /** Whether a change of the section is on its way. */
  saving: boolean;
  onChange: (change: MediaPreferencesChange) => void;
}

/** The leads offered, in hours: what a person plans an evening with. */
const LEAD_HOURS = [1, 2, 3, 6, 12, 24, 48];
/** The reminder's leads offered, in minutes; 0 rings as the broadcast starts. */
const REMINDER_MINUTES = [0, 5, 10, 15, 30, 60, 120];
const HOURS = Array.from({ length: 24 }, (_, hour) => hour);

/** An hour of the day, as the reader's language writes a clock. */
function hourLabel(hour: number, lng: Language): string {
  return formatDate(new Date(Date.UTC(2000, 0, 1, hour)), lng, {
    hour: 'numeric',
    minute: '2-digit',
    timeZone: 'UTC',
  });
}

/** The choices offered within the server's bounds, the value that applies always among them. */
function offered(choices: readonly number[], current: number, min: number, max: number): number[] {
  const inside = choices.filter(choice => choice >= min && choice <= max);
  return inside.includes(current) ? inside : [...inside, current].sort((a, b) => a - b);
}

export function MediaAiringAlertField({
  lng,
  shown,
  open,
  saving,
  onChange,
}: MediaAiringAlertFieldProps) {
  const { t } = useTranslation(lng);
  const id = useId();
  const leads = offered(
    LEAD_HOURS,
    shown.airing_alert_lead_hours,
    shown.airing_alert_lead_hours_min,
    shown.airing_alert_lead_hours_max
  );
  const reminders = offered(
    REMINDER_MINUTES,
    shown.reminder_lead_minutes,
    0,
    shown.reminder_lead_minutes_max
  );
  // A window is its two hours: both leave together, the other one as it is shown.
  const window = (start: number, end: number) =>
    onChange({ airing_alert_start_hour: start, airing_alert_end_hour: end });
  return (
    <>
      <FormSection icon={BellRing} title={t('media.settings.alerts_title')} surface="nested">
        <div className="space-y-4">
          <div className="flex items-start gap-3">
            <Switch
              id={id}
              aria-labelledby={`${id}-label`}
              aria-describedby={`${id}-hint`}
              checked={shown.airing_alerts}
              busy={saving}
              disabled={!open}
              onCheckedChange={checked => onChange({ airing_alerts: checked })}
              className="mt-0.5"
            />
            <div className="min-w-0 space-y-1">
              <Label id={`${id}-label`} htmlFor={id} className="leading-snug">
                {t('media.settings.airing_alerts')}
              </Label>
              <p id={`${id}-hint`} className="text-sm text-muted-foreground">
                {t('media.settings.airing_alerts_hint', {
                  count: shown.airing_alert_lead_hours,
                  start: hourLabel(shown.airing_alert_start_hour, lng),
                  end: hourLabel(shown.airing_alert_end_hour, lng),
                })}
              </p>
            </div>
          </div>
          {/* On a phone the lead takes a row, the two hours of the window share the next
              (a field's frame is what a grid measures: the frame is what spans). */}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            <div className="col-span-2 sm:col-span-1">
              <NativeSelect
                label={t('media.settings.alert_lead')}
                value={shown.airing_alert_lead_hours}
                disabled={!open}
                onChange={event =>
                  onChange({ airing_alert_lead_hours: Number(event.target.value) })
                }
              >
                {leads.map(hours => (
                  <option key={hours} value={hours}>
                    {t('media.settings.alert_lead_option', { count: hours })}
                  </option>
                ))}
              </NativeSelect>
            </div>
            <NativeSelect
              label={t('media.settings.alert_from')}
              value={shown.airing_alert_start_hour}
              disabled={!open}
              aria-describedby={`${id}-hours`}
              onChange={event => window(Number(event.target.value), shown.airing_alert_end_hour)}
            >
              {HOURS.map(hour => (
                // The two hours never meet: a window with no hour tells nothing.
                <option key={hour} value={hour} disabled={hour === shown.airing_alert_end_hour}>
                  {hourLabel(hour, lng)}
                </option>
              ))}
            </NativeSelect>
            <NativeSelect
              label={t('media.settings.alert_until')}
              value={shown.airing_alert_end_hour}
              disabled={!open}
              aria-describedby={`${id}-hours`}
              onChange={event => window(shown.airing_alert_start_hour, Number(event.target.value))}
            >
              {HOURS.map(hour => (
                <option key={hour} value={hour} disabled={hour === shown.airing_alert_start_hour}>
                  {hourLabel(hour, lng)}
                </option>
              ))}
            </NativeSelect>
          </div>
          <p id={`${id}-hours`} className="text-xs text-muted-foreground">
            {t('media.settings.alert_hours_hint')}
          </p>
        </div>
      </FormSection>
      <FormSection icon={AlarmClock} title={t('media.settings.reminder_title')} surface="nested">
        <div className="sm:max-w-xs">
          <NativeSelect
            label={t('media.settings.reminder_lead')}
            value={shown.reminder_lead_minutes}
            disabled={!open}
            onChange={event => onChange({ reminder_lead_minutes: Number(event.target.value) })}
          >
            {reminders.map(minutes => (
              <option key={minutes} value={minutes}>
                {minutes === 0
                  ? t('media.settings.reminder_at_start')
                  : t('media.settings.reminder_before', { duration: durationText(t, minutes) })}
              </option>
            ))}
          </NativeSelect>
        </div>
      </FormSection>
    </>
  );
}
