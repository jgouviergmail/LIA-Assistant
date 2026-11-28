'use client';

import { useId, useState } from 'react';
import { Sparkles } from '@/lib/icons';
import { FocusAttemptCard } from './FocusAttemptCard';
import { Button } from '@/components/ui/button';
import { ListSkeleton } from '@/components/ui/skeleton';
import { Textarea } from '@/components/ui/textarea';
import { Checkbox } from '@/components/ui/checkbox';
import { Label } from '@/components/ui/label';
import { Card, CardContent } from '@/components/ui/card';
import { InfoBox } from '@/components/ui/info-box';
import { SectionHeader } from '@/components/ui/section-header';
import { useApiQuery } from '@/hooks/useApiQuery';
import type { FocusController } from '@/hooks/useFocus';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { FocusInterval, FocusSource, CoachRequest } from '@/types/focus';

interface CoachProps {
  interval: FocusInterval;
  focus: FocusController;
  lng: Language;
  onNextStep?: (text: string) => void;
  contextText?: string;
}

/** One predicate for the card and for the layout that makes room beside the session. */
export function focusCoachOffered(focus: FocusController, interval: FocusInterval): boolean {
  const data = focus.data!;
  return data.can_coach || data.attempts.some(row => row.interval_id === interval.id);
}

export function FocusCoach({ interval, focus, lng, onNextStep, contextText }: CoachProps) {
  const { t } = useTranslation(lng);
  const controlId = useId();
  const [open, setOpen] = useState(false);
  const attempt = focus.data!.attempts.find(row => row.interval_id === interval.id);
  const running =
    focus.coachStatus === 'busy' || focus.data!.attempts.some(row => row.phase !== 'closed');
  const purpose =
    interval.phase === 'prepared'
      ? 'prepare'
      : ['active', 'paused'].includes(interval.phase)
        ? 'help'
        : 'recap';
  if (!focusCoachOffered(focus, interval)) return null;
  return (
    <Card>
      <CardContent className="space-y-4 p-4 sm:p-6">
        <SectionHeader
          level={2}
          icon={Sparkles}
          title={t('focus.coach')}
          description={t(`focus.ai_hints.${purpose}`)}
          className="border-b pb-4"
        />
        <CoachStatus focus={focus} lng={lng} />
        {focus.data!.can_coach &&
          !running &&
          (open ? (
            <CoachForm
              interval={interval}
              focus={focus}
              lng={lng}
              purpose={purpose}
              controlId={controlId}
              contextText={contextText}
              onClose={() => setOpen(false)}
            />
          ) : (
            <Button
              variant="outline"
              className="min-h-11 h-auto w-full whitespace-normal sm:w-auto"
              aria-expanded={false}
              aria-controls={`${controlId}-form`}
              onClick={() => setOpen(true)}
            >
              <Sparkles className="size-4" aria-hidden="true" />
              {t(`focus.coach_purpose.${purpose}`)}
            </Button>
          ))}
        {attempt && (
          <FocusAttemptCard
            key={attempt.id}
            attempt={attempt}
            focus={focus}
            lng={lng}
            onNextStep={onNextStep}
          />
        )}
      </CardContent>
    </Card>
  );
}

function CoachStatus({ focus, lng }: Omit<CoachProps, 'interval'>) {
  const { t } = useTranslation(lng);
  if (focus.coachStatus === 'busy')
    return (
      <p role="status" className="text-sm text-muted-foreground">
        {t('focus.attempts.pending')}
      </p>
    );
  if (focus.coachStatus === 'refused')
    return (
      <InfoBox variant="error" role="alert" className="text-sm text-destructive">
        {t('focus.refused')}
      </InfoBox>
    );
  if (focus.coachStatus === 'uncertain')
    return (
      <InfoBox variant="warning" role="alert" className="space-y-3 text-sm">
        <p>{t('focus.uncertain')}</p>
        <Button variant="outline" onClick={() => void focus.recoverCoach()}>
          {t('focus.retry')}
        </Button>
      </InfoBox>
    );
  return null;
}

function CoachForm({
  interval,
  focus,
  lng,
  purpose,
  controlId,
  onClose,
  contextText,
}: CoachProps & { purpose: CoachRequest['purpose']; controlId: string; onClose: () => void }) {
  const { t } = useTranslation(lng);
  const [text, setText] = useState(contextText ?? interval.content?.intention ?? '');
  const [withTicket, setWithTicket] = useState(false);
  const source = useApiQuery<FocusSource>(`/focus/sources/${interval.ticket_id}`, {
    componentName: 'FocusCoachSource',
    enabled: withTicket && !!interval.ticket_id,
    config: { cache: 'no-store' },
  });
  const count = [...text].length + selectedLength(withTicket, source.data);
  const busy = ['busy', 'uncertain'].includes(focus.status) || focus.coachStatus === 'uncertain';
  const contextMax = focus.data!.bounds.coach_input_chars;
  const ready =
    !busy &&
    count > 0 &&
    count <= contextMax &&
    (!withTicket || (!!source.data && !source.loading && !source.error));
  return (
    <form
      id={`${controlId}-form`}
      className="space-y-4"
      onSubmit={event => {
        event.preventDefault();
        if (!ready) return;
        void focus
          .ask(interval, {
            purpose,
            selected_text: text,
            consent: true,
            ticket_id: withTicket ? interval.ticket_id : null,
            ticket_digest: withTicket ? source.data!.digest : null,
          })
          .then(ok => {
            if (ok) {
              onClose();
            }
          });
      }}
    >
      <Textarea
        label={t('focus.selected_context')}
        aria-label={t('focus.selected_context')}
        placeholder={t(`focus.ai_placeholders.${purpose}`)}
        rows={3}
        maxLength={contextMax}
        value={text}
        onChange={event => {
          setText(event.target.value);
        }}
      />
      {interval.ticket_id && (
        <div className="flex items-start gap-2">
          <Checkbox
            id={`${controlId}-ticket`}
            checked={withTicket}
            onChange={event => {
              setWithTicket(event.target.checked);
            }}
          />
          <Label htmlFor={`${controlId}-ticket`} className="leading-relaxed">
            {t('focus.include_ticket')}
          </Label>
        </div>
      )}
      {withTicket && <SourcePreview source={source} lng={lng} />}
      <p className="text-xs text-muted-foreground">
        {t('focus.context_count', { count, max: contextMax })}
      </p>
      <p className="text-sm leading-relaxed text-muted-foreground">{t('focus.coach_notice')}</p>
      <div className="flex flex-wrap gap-2">
        {/* Refused, never disabled: the submit handler's guard refuses an ask that is not
            ready, and the button keeps the keyboard whatever makes it so. */}
        <Button type="submit" aria-disabled={!ready} className="min-h-11">
          {t('focus.ask_lia')}
        </Button>
        <Button
          type="button"
          variant="ghost"
          onClick={() => {
            onClose();
          }}
        >
          {t('focus.not_now')}
        </Button>
      </div>
    </form>
  );
}

function selectedLength(selected: boolean, source: FocusSource | undefined) {
  return selected && source ? [...source.text].length : 0;
}

function SourcePreview({
  source,
  lng,
}: {
  source: ReturnType<typeof useApiQuery<FocusSource>>;
  lng: Language;
}) {
  const { t } = useTranslation(lng);
  return (
    <div>
      {source.loading && !source.data && <ListSkeleton rows={2} label={t('focus.loading')} />}
      {source.error && <p role="alert">{t('focus.source_unavailable')}</p>}
      {source.data && (
        <p className="whitespace-pre-wrap break-words rounded-lg border bg-background p-3 text-sm">
          {source.data.text}
        </p>
      )}
    </div>
  );
}
