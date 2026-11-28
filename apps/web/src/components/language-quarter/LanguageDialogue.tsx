'use client';

import { useRef, useState } from 'react';
import {
  Lightbulb,
  MessageSquare,
  PenLine,
  RotateCcw,
  Send,
  User,
  UserRound,
  Volume2,
} from '@/lib/icons';
import { LimitedTextarea } from '@/components/ui/textarea';
import { Button } from '@/components/ui/button';
import { RowActions, type RowAction } from '@/components/ui/row-actions';
import { SectionHeader } from '@/components/ui/section-header';
import { useApiMutation } from '@/hooks/useApiMutation';
import type { TheatreController } from '@/hooks/useTheatre';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { notesByTurn, turnActions, type TurnAction } from '@/lib/language-quarter/session';
import { firstWindowedReply, liveEvidenceLabel } from '@/lib/training-evidence-view';
import { exchangeSettled, trainingRunBusy } from '@/lib/training-run';
import { cn, generateUUID } from '@/lib/utils';
import type { ImmersionProfile, InlineNote } from '@/types/language';
import type {
  TheatrePreparationSeed,
  TrainingAttempt,
  TrainingEvidence,
  TrainingReceipt,
  TrainingRevision,
} from '@/types/training';
import { useLanguageDraft } from './LanguageDraftProvider';

interface DialogueProps {
  api: TheatreController;
  attempt: TrainingAttempt;
  profile: ImmersionProfile;
  partner: string;
  lng: Language;
  speak: ((text: string) => void) | null;
  onRetry: (seed: TheatrePreparationSeed) => void;
}

/** A discreet correction under the learner's turn: never said by the partner. */
function Note({
  note,
  profile,
  lng,
}: {
  note: InlineNote;
  profile: ImmersionProfile;
  lng: Language;
}) {
  const { t } = useTranslation(lng);
  return (
    <div className="space-y-1 rounded-lg border border-warning/30 bg-warning/5 p-3 text-sm">
      <p className="flex items-center gap-2 font-medium">
        <Lightbulb className="size-4 shrink-0 text-warning" aria-hidden="true" />
        {t('languageQuarter.session.note')}
      </p>
      <p>
        <span lang={profile.language} className="line-through decoration-warning/70">
          {note.quote}
        </span>{' '}
        →{' '}
        <span lang={profile.language} className="font-medium">
          {note.correction}
        </span>
      </p>
      <p lang={profile.explanation} className="text-muted-foreground">
        {note.explanation}
      </p>
    </div>
  );
}

/** What the learner meant, written after an uncertain spoken caption; the original is kept. */
function CaptionCorrection({
  api,
  attempt,
  piece,
  lng,
  onDone,
}: {
  api: TheatreController;
  attempt: TrainingAttempt;
  piece: TrainingEvidence;
  lng: Language;
  onDone: () => void;
}) {
  const { t } = useTranslation(lng);
  const [words, setWords] = useState(piece.text);
  const [revision] = useState(attempt.revision);
  const post = useApiMutation<TrainingRevision & { text: string }, TrainingReceipt>({
    method: 'POST',
    componentName: 'LanguageCaption',
    retainResponse: false,
    config: { cache: 'no-store' },
  });
  return (
    <form
      className="space-y-2"
      onSubmit={event => {
        event.preventDefault();
        const body = { text: words.trim(), revision, command_id: generateUUID() };
        void api.commands.run(
          signal =>
            post.mutate(`/training/attempts/${attempt.id}/captions/${piece.id}/confirm`, body, {
              signal,
            }),
          onDone
        );
      }}
    >
      <LimitedTextarea
        label={t('languageQuarter.meant')}
        value={words}
        maxLength={api.workspace.data!.bounds.message_chars}
        onChange={event => setWords(event.target.value)}
      />
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={!words.trim() || revision !== attempt.revision}>
          {t('languageQuarter.confirmWords')}
        </Button>
        <Button type="button" variant="ghost" onClick={onDone}>
          {t('common.cancel')}
        </Button>
      </div>
    </form>
  );
}

/** Who speaks a turn: the partner by name, or the learner. */
function Speaker({
  piece,
  partner,
  lng,
}: {
  piece: TrainingEvidence;
  partner: string;
  lng: Language;
}) {
  const { t } = useTranslation(lng);
  const Icon = piece.speaker === 'actor' ? UserRound : User;
  return (
    <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
      <Icon className="size-4 text-primary" aria-hidden="true" />
      {piece.speaker === 'actor' ? partner : t('languageQuarter.session.you')}
    </p>
  );
}

/** One turn of the conversation, with what it offers once the exchange is stopped. */
function DialogueTurn({
  api,
  attempt,
  profile,
  partner,
  lng,
  speak,
  index,
  actions,
  note,
  correcting,
  windowed,
  onRetry,
  onCorrect,
}: Omit<DialogueProps, 'speak'> & {
  speak: ((text: string) => void) | null;
  index: number;
  actions: TurnAction[];
  note: InlineNote | undefined;
  correcting: boolean;
  /** The first reply written without the conversation's beginning: it says so. */
  windowed: boolean;
  onCorrect: (id: string | null) => void;
}) {
  const { t } = useTranslation(lng);
  const piece = attempt.evidence[index];
  const label = liveEvidenceLabel(piece, t);
  const menu: Record<TurnAction, RowAction> = {
    retry: {
      key: 'retry',
      icon: RotateCcw,
      label: t('languageQuarter.retryPassage'),
      loading: api.commands.status === 'busy',
      // The server keeps this many leading turns: up to this one, included.
      onSelect: () =>
        void api.checkpoint(attempt, index + 1, seed => onRetry({ ...seed, modality: 'written' })),
    },
    correct: {
      key: 'correct',
      icon: PenLine,
      label: t('languageQuarter.correct'),
      onSelect: () => onCorrect(piece.id),
    },
  };
  const partnerLine = piece.speaker === 'actor';
  return (
    <li
      className={cn(
        'space-y-3 rounded-lg border p-4 sm:w-5/6',
        partnerLine ? 'ml-auto border-primary/20 bg-primary/5' : 'bg-background'
      )}
    >
      <div className="flex items-center justify-between gap-3">
        <Speaker piece={piece} partner={partner} lng={lng} />
        <div className="flex items-center gap-1">
          {partnerLine && speak && (
            <Button
              variant="ghost"
              size="icon"
              aria-label={t('languageQuarter.session.listen')}
              title={t('languageQuarter.session.listen')}
              onClick={() => speak(piece.text)}
            >
              <Volume2 className="size-4" aria-hidden="true" />
            </Button>
          )}
          {actions.length > 0 && (
            <RowActions
              menuLabel={t('languageQuarter.session.turnActions', { number: piece.sequence })}
              actions={actions.map(action => menu[action])}
            />
          )}
        </div>
      </div>
      <p
        lang={profile.language}
        className="max-w-reading whitespace-pre-wrap break-words text-sm leading-relaxed"
      >
        {piece.text}
      </p>
      {label && <p className="text-xs text-muted-foreground">{label}</p>}
      {windowed && (
        <p className="text-xs text-muted-foreground">
          {t('theatre.window.reply', { count: piece.omitted_turns ?? 0 })}
        </p>
      )}
      {piece.confirmed_from && (
        <p className="text-xs text-muted-foreground">{t('languageQuarter.confirmedCaption')}</p>
      )}
      {note && <Note note={note} profile={profile} lng={lng} />}
      {correcting && (
        <CaptionCorrection
          api={api}
          attempt={attempt}
          piece={piece}
          lng={lng}
          onDone={() => onCorrect(null)}
        />
      )}
    </li>
  );
}

/**
 * The conversation in the practised language: the learner on the left, the partner on the
 * right, a partner's line read aloud on request, a private note under the turn it corrects.
 */
export function LanguageDialogue(props: DialogueProps) {
  const { api, attempt, profile, lng } = props;
  const { t } = useTranslation(lng);
  const [correcting, setCorrecting] = useState<string | null>(null);
  const notes = notesByTurn(attempt);
  const windowed = firstWindowedReply(attempt.evidence);
  const settled = exchangeSettled(api, attempt);
  const language = t(`languageQuarter.names.${profile.language}`);
  return (
    <div className="space-y-5">
      <SectionHeader
        level={3}
        icon={MessageSquare}
        title={t('languageQuarter.session.dialogue')}
        description={t('languageQuarter.session.fiction', { language })}
      />
      {!attempt.evidence.length && (
        <p className="text-sm text-muted-foreground">
          {t('languageQuarter.session.empty', { language })}
        </p>
      )}
      <ol className="max-w-reading space-y-4" aria-label={t('languageQuarter.session.dialogue')}>
        {attempt.evidence.map((piece, index) => (
          <DialogueTurn
            key={piece.id}
            {...props}
            index={index}
            actions={turnActions(attempt, index, settled)}
            note={notes.get(piece.id)}
            correcting={correcting === piece.id}
            windowed={index === windowed}
            onCorrect={setCorrecting}
          />
        ))}
      </ol>
      {attempt.modality === 'written' && (
        <WrittenTurn api={api} attempt={attempt} profile={profile} lng={lng} />
      )}
      {attempt.phase === 'paused' && (
        <p role="status" className="text-sm text-muted-foreground">
          {t('languageQuarter.session.paused')}
        </p>
      )}
    </div>
  );
}

/** The learner's next line, kept across tabs until it is sent; a partner-first opening is explicit. */
function WrittenTurn({
  api,
  attempt,
  profile,
  lng,
}: {
  api: TheatreController;
  attempt: TrainingAttempt;
  profile: ImmersionProfile;
  lng: Language;
}) {
  const { t } = useTranslation(lng);
  const cache = useLanguageDraft();
  const [text, setText] = useState(() => {
    const { reply } = cache.read();
    return reply?.attempt === attempt.id ? reply.text : '';
  });
  // What is typed while a line is being sent stays: only the words sent are cleared.
  const latest = useRef(text);
  const workspace = api.workspace.data!;
  const busy = trainingRunBusy(api);
  const offered = workspace.actor.available && api.canWrite;
  const needsOpening =
    attempt.preparation.opener === 'actor' && !attempt.evidence.length && !attempt.opening_claimed;
  const change = (value: string) => {
    cache.update({ reply: { attempt: attempt.id, text: value } });
    latest.current = value;
    setText(value);
  };
  if (attempt.phase !== 'practising') return null;
  if (needsOpening)
    return (
      <Button
        className="min-h-11"
        disabled={!offered}
        isLoading={busy}
        onClick={() => {
          if (!busy) void api.opening(attempt);
        }}
      >
        {t('languageQuarter.session.partnerOpens')}
      </Button>
    );
  return (
    <form
      className="max-w-reading space-y-3 border-t pt-4"
      onSubmit={event => {
        event.preventDefault();
        if (!text.trim() || busy || !offered) return;
        const sent = text;
        void api.send(attempt, sent).then(accepted => {
          if (accepted && latest.current === sent) change('');
        });
      }}
    >
      <LimitedTextarea
        label={t('languageQuarter.session.reply', {
          language: t(`languageQuarter.names.${profile.language}`),
        })}
        lang={profile.language}
        value={text}
        rows={3}
        maxLength={workspace.bounds.message_chars}
        onChange={event => change(event.target.value)}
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
          {t('languageQuarter.session.send')}
        </Button>
        <p className="min-w-0 flex-1 basis-48 text-xs text-muted-foreground">
          {t('languageQuarter.session.cost')}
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
