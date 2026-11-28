'use client';

import { useState } from 'react';
import { Sparkles, ArrowRight, Target, Timer } from '@/lib/icons';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { SectionHeader } from '@/components/ui/section-header';
import { DescribedField } from '@/components/ui/described-field';
import { FilterChip } from '@/components/ui/filter-chip';
import { FormSection } from '@/components/ui/form-section';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { FocusController } from '@/hooks/useFocus';
import { formatFocusDuration } from '@/lib/focus/clock';
import { EMPTY_FOCUS_CONTENT, type FocusPreparationSeed } from '@/types/focus';
import { FocusTicketPicker } from './FocusTicketPicker';
import { FocusStage } from './FocusStage';

/** Common lengths offered beside the field; the server's bounds decide which are shown. */
const DURATION_PRESETS_MINUTES = [15, 25, 45, 60] as const;

export function FocusPreparation({
  focus,
  lng,
  busy,
  onPrepared,
  onCancel,
  seed,
}: {
  focus: FocusController;
  lng: Language;
  busy: boolean;
  onPrepared: () => void;
  /** Absent when there is nothing to cancel: the page's blank preparation. */
  onCancel?: () => void;
  seed: FocusPreparationSeed | null;
}) {
  const { t } = useTranslation(lng);
  const bounds = focus.data!.bounds;
  const [intention, setIntention] = useState(seed?.intention ?? '');
  const [minutes, setMinutes] = useState((seed?.duration_seconds ?? bounds.duration_default) / 60);
  const [ticket, setTicket] = useState<string | null>(seed?.ticket_id ?? null);
  const titleLabel = t(seed?.resume_from ? 'focus.step_title' : 'focus.intention');
  const presets = DURATION_PRESETS_MINUTES.filter(
    value => value * 60 >= bounds.duration_min && value * 60 <= bounds.duration_max
  );
  return (
    <FocusStage step={0} lng={lng}>
      <Card>
        <CardContent className="@container space-y-5 p-4 sm:p-6">
          <SectionHeader
            level={2}
            icon={Target}
            title={t('focus.prepare_title')}
            description={t('focus.prepare_hint')}
            className="border-b pb-4"
          />
          <form
            className="space-y-5"
            onSubmit={event => {
              event.preventDefault();
              if (!busy)
                void focus
                  .prepare(
                    minutes * 60,
                    { ...EMPTY_FOCUS_CONTENT, intention },
                    ticket,
                    seed?.resume_from
                  )
                  .then(ok => {
                    if (ok) onPrepared();
                  });
            }}
          >
            {seed?.session_title && (
              <p className="text-sm text-muted-foreground">
                {t('focus.part_of_session', { title: seed.session_title })}
              </p>
            )}
            <div className="grid items-start gap-6 @3xl:grid-cols-2">
              <FormSection icon={Target} title={t('focus.session')} className="min-w-0 space-y-5">
                <DescribedField label={titleLabel} description={t('focus.intention_hint')}>
                  {hint => (
                    <Textarea
                      id={`${hint}-control`}
                      aria-describedby={hint}
                      placeholder={t('focus.intention_placeholder')}
                      value={intention}
                      maxLength={bounds.intention_chars}
                      onChange={event => setIntention(event.target.value)}
                      rows={2}
                    />
                  )}
                </DescribedField>
                <FocusTicketPicker lng={lng} selected={ticket} onSelect={setTicket} />
              </FormSection>
              <FormSection
                icon={Timer}
                title={t('focus.time_planned')}
                className="min-w-0 space-y-5"
              >
                <DescribedField label={t('focus.minutes')} description={t('focus.duration_hint')}>
                  {hint => (
                    <div className="flex flex-wrap items-center gap-3">
                      <div className="w-28 shrink-0">
                        <Input
                          id={`${hint}-control`}
                          aria-describedby={hint}
                          type="number"
                          min={bounds.duration_min / 60}
                          max={bounds.duration_max / 60}
                          step={1}
                          required
                          value={minutes}
                          onChange={event => setMinutes(event.target.valueAsNumber)}
                        />
                      </div>
                      {presets.length > 0 && (
                        <div
                          role="group"
                          aria-label={t('focus.duration_presets')}
                          className="flex flex-wrap gap-2"
                        >
                          {presets.map(value => (
                            <FilterChip
                              key={value}
                              active={minutes === value}
                              label={formatFocusDuration(value * 60, lng)}
                              onToggle={() => setMinutes(value)}
                            />
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                </DescribedField>
              </FormSection>
            </div>
            {focus.data!.can_coach && (
              <div className="flex items-start gap-3 rounded-lg border bg-background p-4 text-sm">
                <Sparkles className="mt-0.5 size-5 shrink-0 text-primary" aria-hidden="true" />
                <div>
                  <p className="font-medium">{t('focus.ai_prepare_title')}</p>
                  <p className="mt-1 leading-relaxed text-muted-foreground">
                    {t('focus.ai_prepare_intro')}
                  </p>
                </div>
              </div>
            )}
            <div className="space-y-3 border-t pt-4">
              <p className="text-sm text-muted-foreground">{t('focus.prepare_next')}</p>
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  type="submit"
                  isLoading={busy}
                  disabled={intention.length > bounds.intention_chars}
                  className="min-h-11 w-full sm:w-auto"
                >
                  {t('focus.prepare')}
                  <ArrowRight className="size-4" aria-hidden="true" />
                </Button>
                {onCancel && (
                  <Button type="button" variant="ghost" isLoading={busy} onClick={onCancel}>
                    {t('focus.cancel_preparation')}
                  </Button>
                )}
              </div>
            </div>
          </form>
        </CardContent>
      </Card>
      <p className="text-xs leading-relaxed text-muted-foreground">
        {bounds.resume_seconds === 0
          ? t('focus.private_notice_kept')
          : t('focus.private_notice', { hours: bounds.resume_seconds / 3600 })}
      </p>
    </FocusStage>
  );
}
