'use client';

import { Button } from '@/components/ui/button';
import { ArrowRight, Sparkles } from '@/lib/icons';
import type { FocusController } from '@/hooks/useFocus';
import { usePressedButton } from '@/hooks/usePressedButton';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { FocusAttempt } from '@/types/focus';
import { stillReadable } from '@/lib/retention';

/** Show the latest requested help and let the person adopt its next step. */
export function FocusAttemptCard({
  attempt,
  focus,
  lng,
  onNextStep,
}: {
  attempt: FocusAttempt;
  focus: FocusController;
  lng: Language;
  onNextStep?: (text: string) => void;
}) {
  const { t } = useTranslation(lng);
  const busy = focus.status === 'busy' || focus.status === 'uncertain';
  // The cancel spins only for its own request on its way; the next step starts no write: it
  // refuses meanwhile, focusable, and never spins.
  const cancel = usePressedButton<'cancel'>(busy, focus.status === 'busy');
  return (
    <div className="space-y-4 rounded-lg border bg-background p-4">
      <p role="status" className="text-sm font-medium">
        {t(
          attempt.phase === 'closed'
            ? `focus.attempts.${attempt.outcome}`
            : 'focus.attempts.pending'
        )}
      </p>
      {attempt.answer && stillReadable(attempt.expires_at, focus.now) && (
        <>
          <div className="space-y-2">
            <h3 className="flex items-center gap-2 text-sm font-medium">
              <Sparkles className="size-4 text-primary" aria-hidden="true" />
              {t('focus.coach_suggestion')}
            </h3>
            <p className="whitespace-pre-wrap break-words text-sm leading-relaxed">
              {attempt.answer.suggestion}
            </p>
          </div>
          <div className="space-y-2 border-t pt-3">
            <h3 className="flex items-center gap-2 text-sm font-medium">
              <ArrowRight className="size-4 text-primary" aria-hidden="true" />
              {t('focus.coach_next_step')}
            </h3>
            <p className="whitespace-pre-wrap break-words text-sm leading-relaxed">
              {attempt.answer.next_step}
            </p>
          </div>
          {onNextStep && (
            <Button
              variant="outline"
              className="min-h-11 h-auto whitespace-normal"
              aria-disabled={busy || undefined}
              onClick={() => {
                if (!busy) onNextStep(attempt.answer!.next_step);
              }}
            >
              <ArrowRight className="size-4" aria-hidden="true" />
              {t('focus.use_next_step')}
            </Button>
          )}
        </>
      )}
      <AttemptReceipt attempt={attempt} lng={lng} />
      {!attempt.revoked && attempt.phase !== 'closed' && (
        <Button variant="outline" {...cancel('cancel', () => void focus.cancelAttempt(attempt.id))}>
          {t('focus.cancel_coach')}
        </Button>
      )}
    </div>
  );
}

function AttemptReceipt({ attempt, lng }: { attempt: FocusAttempt; lng: Language }) {
  const { t } = useTranslation(lng);
  return (
    <div className="space-y-1 text-xs text-muted-foreground">
      <p>
        {attempt.cost_eur === null
          ? t('focus.cost_unavailable')
          : t('focus.cost', {
              amount: new Intl.NumberFormat(lng, {
                style: 'currency',
                currency: 'EUR',
                minimumFractionDigits: 4,
              }).format(attempt.cost_eur),
            })}
      </p>
    </div>
  );
}
