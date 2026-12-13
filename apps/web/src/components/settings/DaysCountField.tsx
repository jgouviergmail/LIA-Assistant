'use client';

/**
 * A count of days the person sets themselves, with its Save.
 *
 * The count and its bounds are the API's (published because enforced, ADR-184); the
 * words are the caller's, which knows what the count governs. The typed text is kept
 * apart from the count it names, so emptying the field to type another number never
 * snaps back.
 */
import { useId, useState } from 'react';

import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { Save } from '@/lib/icons';
import { readDaysCount, type DaysBounds } from '@/lib/memories/days-count';

export interface DaysCountFieldProps {
  lng: Language;
  /** The count the API holds. */
  days: number;
  bounds: DaysBounds;
  /** The count is being written. */
  saving: boolean;
  /** The field's name. */
  label: string;
  /** What the count does and the bounds it is held to, said under the field. */
  help: string;
  /** What a text that is no count within the bounds is told. */
  invalid: string;
  /** What a count shorter than the one held does, said while one is typed. */
  shorterNote: string;
  onSave: (days: number) => void;
}

export function DaysCountField({
  lng,
  days,
  bounds,
  saving,
  label,
  help,
  invalid,
  shorterNote,
  onSave,
}: DaysCountFieldProps) {
  const { t } = useTranslation(lng);
  const id = useId();
  const [edit, setEdit] = useState<{ text: string; from: number } | null>(null);
  const text = edit !== null && edit.from === days ? edit.text : String(days);
  const typed = readDaysCount(text, bounds);
  const refused = typed === null;
  const changed = typed !== null && typed !== days;

  return (
    <form
      className="space-y-3"
      noValidate
      onSubmit={event => {
        event.preventDefault();
        // Busy or nothing to write: refused here, the button stays reachable.
        if (saving || typed === null || !changed) return;
        onSave(typed);
      }}
    >
      {/* The label sits above the row and the help under it, both full width: the
          field's own frame would squeeze them into the narrow column of the number. */}
      <Label htmlFor={id}>{label}</Label>
      <div className="flex items-start gap-2">
        {/* The wrapper is what the row measures (a field frames itself full width). */}
        <div className="w-28 shrink-0">
          <Input
            id={id}
            type="number"
            inputMode="numeric"
            min={bounds.min}
            max={bounds.max}
            step={1}
            className="w-full"
            value={text}
            aria-invalid={refused || undefined}
            aria-describedby={refused ? `${id}-help ${id}-error` : `${id}-help`}
            onChange={event => setEdit({ text: event.target.value, from: days })}
          />
        </div>
        <Button type="submit" isLoading={saving} aria-disabled={!changed || undefined}>
          <Save className="mr-1 h-4 w-4" aria-hidden="true" />
          {t('common.save')}
        </Button>
      </div>
      <p id={`${id}-help`} className="text-xs text-muted-foreground">
        {help}
      </p>
      {refused && (
        <p id={`${id}-error`} role="alert" className="text-xs text-destructive">
          {invalid}
        </p>
      )}
      {typed !== null && typed < days && <p className="text-xs text-warning">{shorterNote}</p>}
    </form>
  );
}
