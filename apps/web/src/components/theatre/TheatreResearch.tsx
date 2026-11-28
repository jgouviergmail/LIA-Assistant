'use client';

import { useId } from 'react';
import { Globe, ExternalLink } from '@/lib/icons';
import { Disclosure } from '@/components/ui/disclosure';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
import { safeAddress } from '@/lib/text-links';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { TrainingAttempt, TrainingPreparation, TrainingWorkspace } from '@/types/training';

const RESEARCH_OPTIONS = ['research_before', 'research_during'] as const;

/** Each opt-in belongs to this preparation, with unavailable combinations explained. */
export function TheatreResearchOptions({
  preparation,
  offer,
  modality,
  locked,
  busy,
  lng,
  onChange,
}: {
  preparation: TrainingPreparation;
  offer: TrainingWorkspace['research'];
  modality: 'written' | 'live';
  locked: boolean;
  busy: boolean;
  lng: Language;
  onChange: (preparation: TrainingPreparation) => void;
}) {
  const { t } = useTranslation(lng);
  const id = useId();
  const liveUnavailable = modality === 'live' && !offer.during_live_available;
  return (
    <Disclosure
      icon={Globe}
      title={t('theatre.research.title')}
      description={t('theatre.research.cost_hint')}
      surface="nested"
      defaultOpen={preparation.research_before || preparation.research_during}
      titleClassName="whitespace-normal"
    >
      <div className="space-y-4 border-t pt-4">
        {!offer.available && (
          <p className="text-sm text-muted-foreground">{t('theatre.research.disabled')}</p>
        )}
        {RESEARCH_OPTIONS.map(option => {
          const unavailable = !offer.available || (option === 'research_during' && liveUnavailable);
          const blocked = locked || (unavailable && !preparation[option]);
          return (
            <div
              key={option}
              className="flex items-start justify-between gap-4 rounded-lg border bg-background p-3"
            >
              <div className="min-w-0 space-y-1.5">
                <Label htmlFor={`${id}-${option}`}>{t(`theatre.research.${option}`)}</Label>
                <p
                  id={`${id}-${option}-hint`}
                  className="text-sm leading-relaxed text-muted-foreground"
                >
                  {t(`theatre.research.${option}_hint`)}
                  {option === 'research_during' &&
                    liveUnavailable &&
                    ` ${t('theatre.research.live_unavailable')}`}
                </p>
              </div>
              <Switch
                id={`${id}-${option}`}
                aria-describedby={`${id}-${option}-hint`}
                checked={preparation[option]}
                aria-disabled={blocked}
                busy={busy}
                onCheckedChange={enabled => {
                  if (!blocked) onChange({ ...preparation, [option]: enabled });
                }}
              />
            </div>
          );
        })}
      </div>
    </Disclosure>
  );
}

/** Research remains inspectable beside its repetition, including empty and failed results. */
export function TheatreResearchResults({
  records,
  lng,
}: {
  records: TrainingAttempt['research'];
  lng: Language;
}) {
  const { t } = useTranslation(lng);
  if (!records.length) return null;
  return (
    <Disclosure
      icon={Globe}
      title={t('theatre.research.results')}
      titleClassName="whitespace-normal"
      surface="nested"
    >
      <ol className="divide-y divide-border">
        {records.map(record => (
          <li key={record.execution_id} className="space-y-3 py-3 text-sm">
            <p className="font-medium">{t(`theatre.research.${record.purpose}`)}</p>
            <p
              className={
                record.status === 'unavailable' ? 'text-destructive' : 'text-muted-foreground'
              }
            >
              {t(`theatre.research.status.${record.status}`)}
            </p>
            {record.query && <p className="break-words">{record.query}</p>}
            <ul className="space-y-3">
              {record.sources.map((source, index) => {
                const address = safeAddress(source.url);
                return (
                  <li key={`${index}-${source.url}`} className="space-y-1">
                    {address ? (
                      <a
                        href={address.href}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex max-w-full items-start gap-2 break-words text-primary underline underline-offset-4"
                      >
                        <span className="min-w-0 break-words">{source.title || address.name}</span>
                        <ExternalLink className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
                      </a>
                    ) : (
                      <p className="break-words font-medium">{source.title}</p>
                    )}
                    <p className="whitespace-pre-wrap break-words leading-relaxed text-muted-foreground">
                      {source.excerpt}
                    </p>
                  </li>
                );
              })}
            </ul>
          </li>
        ))}
      </ol>
    </Disclosure>
  );
}
