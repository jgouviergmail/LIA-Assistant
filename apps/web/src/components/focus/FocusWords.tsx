'use client';

import { useId } from 'react';

import { Circle, TrendingUp, Check, HelpCircle } from '@/lib/icons';
import { Textarea } from '@/components/ui/textarea';
import { GlyphSelect } from '@/components/workboard/GlyphSelect';
import type { FocusContent } from '@/types/focus';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';

export function FocusWords({
  lng,
  value,
  onChange,
  intentionMax,
  noteMax,
  recapOnly = false,
}: {
  lng: Language;
  value: FocusContent;
  onChange: (value: FocusContent) => void;
  intentionMax: number;
  noteMax: number;
  recapOnly?: boolean;
}) {
  const { t } = useTranslation(lng);
  const reportId = useId();
  const reports = [
    { value: 'unset', icon: Circle },
    { value: 'progress', icon: TrendingUp },
    { value: 'finished', icon: Check },
    { value: 'difficult', icon: HelpCircle },
  ];
  return (
    <div className="space-y-4">
      <GlyphSelect
        id={reportId}
        hideLabel={false}
        className="min-h-11 text-sm"
        label={t('focus.self_report')}
        value={value.self_report}
        items={reports.map(item => ({
          value: item.value,
          text: t(`focus.reports.${item.value}`),
          glyph: <item.icon className="size-4" aria-hidden="true" />,
        }))}
        onChange={selected => {
          if (
            selected === 'unset' ||
            selected === 'progress' ||
            selected === 'finished' ||
            selected === 'difficult'
          )
            onChange({ ...value, self_report: selected });
        }}
      />
      {(['intention', 'recap', 'next_step'] as const)
        .filter(field => !recapOnly || field !== 'intention')
        .map(field => (
          <Textarea
            key={field}
            label={t(`focus.${field}`)}
            aria-label={t(`focus.${field}`)}
            placeholder={
              field === 'recap'
                ? t('focus.recap_placeholder')
                : field === 'next_step'
                  ? t('focus.next_placeholder')
                  : undefined
            }
            rows={2}
            maxLength={field === 'intention' ? intentionMax : noteMax}
            value={value[field]}
            onChange={event => onChange({ ...value, [field]: event.target.value })}
          />
        ))}
    </div>
  );
}
