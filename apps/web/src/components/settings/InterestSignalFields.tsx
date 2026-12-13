'use client';

import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';

const HINT_ID = 'edit-signals-hint';

/**
 * One typed count: a whole number at or above its floor, kept under the
 * published evidence cap (when the list answered one).
 */
export function boundedCount(raw: string, floor: number, cap: number | undefined): number {
  const typed = Math.max(floor, parseInt(raw, 10) || floor);
  return cap ? Math.min(typed, cap) : typed;
}

interface InterestSignalFieldsProps {
  lng: Language;
  positive: number;
  negative: number;
  /** The most signals an interest keeps; undefined until the list answered. */
  evidenceCap: number | undefined;
  onChange: (counts: { positive_signals: number; negative_signals: number }) => void;
}

/**
 * The two counts of an interest, typed by hand.
 *
 * They are a bounded memory (ADR-407): the form says the bound where they are
 * typed (ADR-184) and keeps each count under it — the server brings their SUM
 * under it, in proportion, and the list then shows what it stored.
 */
export function InterestSignalFields({
  lng,
  positive,
  negative,
  evidenceCap,
  onChange,
}: InterestSignalFieldsProps) {
  const { t } = useTranslation(lng);
  const hintId = evidenceCap ? HINT_ID : undefined;

  return (
    <>
      <div className="grid grid-cols-2 gap-4">
        <div className="grid gap-3">
          <Label htmlFor="edit-positive">{t('interests.field_positive_signals')}</Label>
          <Input
            id="edit-positive"
            type="number"
            min={1}
            max={evidenceCap}
            aria-describedby={hintId}
            value={positive}
            onChange={e =>
              onChange({
                positive_signals: boundedCount(e.target.value, 1, evidenceCap),
                negative_signals: negative,
              })
            }
          />
        </div>
        <div className="grid gap-3">
          <Label htmlFor="edit-negative">{t('interests.field_negative_signals')}</Label>
          <Input
            id="edit-negative"
            type="number"
            min={0}
            max={evidenceCap}
            aria-describedby={hintId}
            value={negative}
            onChange={e =>
              onChange({
                positive_signals: positive,
                negative_signals: boundedCount(e.target.value, 0, evidenceCap),
              })
            }
          />
        </div>
      </div>
      {hintId && (
        <p id={hintId} className="text-xs text-muted-foreground">
          {t('interests.edit_signals_hint', { cap: evidenceCap })}
        </p>
      )}
    </>
  );
}
