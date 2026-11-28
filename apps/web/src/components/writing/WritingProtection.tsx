'use client';

import { useId } from 'react';
import { Button } from '@/components/ui/button';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';

export function WritingProtection({
  lng,
  phrase,
  phrases,
  onChange,
  disabled,
  limit,
  maxChars,
}: {
  lng: Language;
  phrase: string;
  phrases: string[];
  onChange: (next: string[]) => void;
  disabled: boolean;
  limit?: number;
  maxChars?: number;
}) {
  const { t } = useTranslation(lng);
  const hintId = useId();
  const full = limit !== undefined && phrases.length >= limit;
  const phraseTooLong = maxChars !== undefined && Array.from(phrase).length > maxChars;
  const canAdd = phrase.trim() && !phrases.includes(phrase) && !full && !phraseTooLong;
  if (phrases.length === 0 && disabled) return null;
  return (
    <div className="space-y-2">
      {!disabled && (
        // Never `disabled`: protecting the selection would take the focus away from the button.
        <Button
          size="sm"
          variant="outline"
          aria-disabled={!canAdd || undefined}
          className="aria-disabled:opacity-60"
          aria-describedby={maxChars === undefined ? undefined : hintId}
          onClick={() => {
            if (canAdd) onChange([...phrases, phrase]);
          }}
        >
          {t('writing.protectSelection')}
        </Button>
      )}
      {!disabled && maxChars !== undefined && (
        <p id={hintId} className="text-sm text-muted-foreground">
          {t('writing.protectionTooLong', { max: maxChars })}
        </p>
      )}
      {full && (
        <p className="text-sm text-muted-foreground">
          {t('writing.protectionLimit', { max: limit })}
        </p>
      )}
      {phrases.length > 0 && (
        <details className="rounded-lg border p-2 text-sm">
          <summary className="cursor-pointer font-medium">{t('writing.protectedPhrases')}</summary>
          <p className="mt-2 text-muted-foreground">{t('writing.protectionHelp')}</p>
          <ul className="mt-2 space-y-2">
            {phrases.map(value => (
              <li className="flex flex-wrap items-center justify-between gap-2" key={value}>
                <span className="min-w-0 whitespace-pre-wrap break-words" dir="auto">
                  {value}
                </span>
                {!disabled && (
                  <Button
                    size="sm"
                    variant="ghost"
                    aria-label={t('writing.removeProtectionFor', { phrase: value })}
                    onClick={() => onChange(phrases.filter(candidate => candidate !== value))}
                  >
                    {t('writing.removeProtection')}
                  </Button>
                )}
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
