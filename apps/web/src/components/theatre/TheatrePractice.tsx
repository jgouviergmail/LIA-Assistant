'use client';

import { useState } from 'react';
import { Drama, User, MessageSquare, RotateCcw, Send } from '@/lib/icons';
import { cn } from '@/lib/utils';
import { firstWindowedReply, liveEvidenceLabel } from '@/lib/training-evidence-view';
import { exchangeSettled, trainingRunBusy } from '@/lib/training-run';
import { LimitedTextarea } from '@/components/ui/textarea';
import { Button } from '@/components/ui/button';
import { SectionHeader } from '@/components/ui/section-header';
import { RowActions } from '@/components/ui/row-actions';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { TheatreController } from '@/hooks/useTheatre';
import type { TheatrePreparationSeed, TrainingAttempt, TrainingEvidence } from '@/types/training';

/** The dialogue is fiction; the coach never speaks as another participant in it. */
export function TheatrePractice({
  theatre,
  attempt,
  lng,
  onRetry,
}: {
  theatre: TheatreController;
  attempt: TrainingAttempt;
  lng: Language;
  onRetry: (seed: TheatrePreparationSeed) => void;
}) {
  const { t } = useTranslation(lng);
  const settled = exchangeSettled(theatre, attempt);
  const windowed = firstWindowedReply(attempt.evidence);
  return (
    <div className="space-y-5">
      <SectionHeader
        level={2}
        icon={MessageSquare}
        title={t('theatre.dialogue')}
        description={t('theatre.fiction_notice')}
      />
      {/* The person stands on the left and the counterpart on the right, as in
          the chat. Both bubbles leave the card's ground: the person's takes the
          page background, the counterpart's the tint of a voice that is not theirs. */}
      <ol className="max-w-reading space-y-4" aria-label={t('theatre.dialogue')}>
        {attempt.evidence.map((piece, index) => (
          <li
            key={piece.id}
            className={cn(
              'space-y-3 rounded-lg border p-4 sm:w-5/6',
              piece.speaker === 'actor' ? 'ml-auto border-primary/20 bg-primary/5' : 'bg-background'
            )}
          >
            <div className="flex items-center justify-between gap-3">
              <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
                {piece.speaker === 'actor' ? (
                  <Drama className="size-4 text-primary" aria-hidden="true" />
                ) : (
                  <User className="size-4 text-primary" aria-hidden="true" />
                )}
                {t(`theatre.speakers.${piece.speaker}`)}
                {index < attempt.inherited_evidence_count && (
                  <span className="ml-2 font-normal text-muted-foreground">
                    {t('theatre.inherited')}
                  </span>
                )}
              </p>
              {settled && (
                <RowActions
                  menuLabel={t('theatre.passage_actions', { number: piece.sequence })}
                  actions={[
                    {
                      key: 'retry',
                      icon: RotateCcw,
                      label: t('theatre.retry_before'),
                      loading: theatre.commands.status === 'busy',
                      onSelect: () => {
                        void theatre.checkpoint(attempt, index, onRetry);
                      },
                    },
                  ]}
                />
              )}
            </div>
            <p className="max-w-reading whitespace-pre-wrap break-words text-sm leading-relaxed">
              {piece.text}
            </p>
            <EvidenceOrigin piece={piece} lng={lng} />
            {index === windowed && (
              <p className="text-xs text-muted-foreground">
                {t('theatre.window.reply', { count: piece.omitted_turns ?? 0 })}
              </p>
            )}
          </li>
        ))}
      </ol>
      {attempt.modality === 'written' && (
        <WrittenTurn theatre={theatre} attempt={attempt} lng={lng} />
      )}
      {attempt.phase === 'paused' && (
        <p role="status" className="text-sm text-muted-foreground">
          {t('theatre.paused_hint')}
        </p>
      )}
    </div>
  );
}

/** A caption states its observed limits beside its words on every private reading. */
function EvidenceOrigin({ piece, lng }: { piece: TrainingEvidence; lng: Language }) {
  const { t } = useTranslation(lng);
  const label = liveEvidenceLabel(piece, t);
  return label ? <p className="text-xs text-muted-foreground">{label}</p> : null;
}

/** A counterpart-first opening is explicit; the person cannot accidentally replace it. */
function WrittenTurn({
  theatre,
  attempt,
  lng,
}: {
  theatre: TheatreController;
  attempt: TrainingAttempt;
  lng: Language;
}) {
  const { t } = useTranslation(lng);
  const [text, setText] = useState('');
  const workspace = theatre.workspace.data!;
  const busy = trainingRunBusy(theatre);
  const offered = workspace.actor.available && theatre.canWrite;
  const needsOpening =
    attempt.preparation.opener === 'actor' && !attempt.evidence.length && !attempt.opening_claimed;
  if (attempt.phase !== 'practising') return null;
  if (needsOpening)
    return (
      <Button
        disabled={!offered}
        isLoading={busy}
        onClick={() => {
          if (!busy) void theatre.opening(attempt);
        }}
      >
        {t('theatre.actor_open')}
      </Button>
    );
  return (
    <form
      className="max-w-reading space-y-3 border-t pt-4"
      onSubmit={event => {
        event.preventDefault();
        if (!text.trim() || busy || !offered) return;
        const sent = text;
        void theatre.send(attempt, sent).then(accepted => {
          if (accepted) setText(current => (current === sent ? '' : current));
        });
      }}
    >
      <LimitedTextarea
        label={t('theatre.your_reply')}
        value={text}
        rows={3}
        maxLength={workspace.bounds.message_chars}
        onChange={event => setText(event.target.value)}
      />
      <div className="flex flex-wrap items-center gap-3">
        <Button
          type="submit"
          className="min-h-11"
          isLoading={busy}
          disabled={!offered}
          aria-disabled={busy || !text.trim()}
        >
          <Send className="size-4" aria-hidden="true" />
          {t('theatre.reply')}
        </Button>
        <p className="min-w-0 flex-1 basis-48 text-xs text-muted-foreground">
          {t('theatre.platform_cost')}
        </p>
      </div>
      {!offered && (
        <p role="status" className="text-sm text-muted-foreground">
          {t('theatre.errors.training_configuration_unavailable')}
        </p>
      )}
    </form>
  );
}
