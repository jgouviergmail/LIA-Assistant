'use client';

import { useState } from 'react';
import { CircleHelp, Languages, Lightbulb, LifeBuoy, Send, Volume2 } from '@/lib/icons';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { LimitedTextarea } from '@/components/ui/textarea';
import { SectionHeader } from '@/components/ui/section-header';
import type { TheatreController } from '@/hooks/useTheatre';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { helpOffer } from '@/lib/language-quarter/session';
import { trainingRunBusy } from '@/lib/training-run';
import type { ImmersionProfile, LanguageHelpRecord, LanguageHelpRequest } from '@/types/language';
import type { TrainingAttempt } from '@/types/training';

function Answer({
  record,
  profile,
  lng,
  speak,
}: {
  record: LanguageHelpRecord;
  profile: ImmersionProfile;
  lng: Language;
  speak: ((text: string) => void) | null;
}) {
  const { t } = useTranslation(lng);
  return (
    <li className="space-y-2 rounded-lg border bg-background p-3 text-sm">
      <p className="flex flex-wrap items-center gap-2">
        <Badge variant="info">{t(`languageQuarter.help.kinds.${record.kind}`)}</Badge>
        {record.question && <span className="text-muted-foreground">« {record.question} »</span>}
      </p>
      <p lang={profile.explanation} className="whitespace-pre-wrap leading-relaxed">
        {record.answer}
      </p>
      {record.examples.length > 0 && (
        <ul className="space-y-1">
          {record.examples.map(example => (
            <li key={example} className="flex items-center gap-2">
              <span lang={profile.language} className="min-w-0 flex-1 font-medium">
                {example}
              </span>
              {speak && (
                <Button
                  variant="ghost"
                  size="icon"
                  className="shrink-0"
                  aria-label={t('languageQuarter.card.listen', { text: example })}
                  title={t('languageQuarter.card.listen', { text: example })}
                  onClick={() => speak(example)}
                >
                  <Volume2 className="size-4" aria-hidden="true" />
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}

/** The three ways to ask: a hint, a translation of the partner's last line, a question. */
function HelpActions({
  allowed,
  busy,
  translate,
  asking,
  lng,
  onRequest,
  onAsk,
}: {
  allowed: boolean;
  busy: boolean;
  translate: boolean;
  asking: boolean;
  lng: Language;
  onRequest: (help: LanguageHelpRequest) => void;
  onAsk: () => void;
}) {
  const { t } = useTranslation(lng);
  // A request under way keeps the buttons in the tab order: the handler refuses, not the DOM.
  const waiting = busy || undefined;
  return (
    <div className="flex flex-wrap gap-2">
      <Button
        variant="outline"
        className="min-h-11"
        disabled={!allowed}
        aria-disabled={waiting}
        onClick={() => onRequest({ kind: 'hint' })}
      >
        <Lightbulb className="size-4" aria-hidden="true" />
        {t('languageQuarter.help.kinds.hint')}
      </Button>
      <Button
        variant="outline"
        className="min-h-11"
        disabled={!allowed || !translate}
        aria-disabled={waiting}
        onClick={() => onRequest({ kind: 'translate' })}
      >
        <Languages className="size-4" aria-hidden="true" />
        {t('languageQuarter.help.kinds.translate')}
      </Button>
      <Button
        variant="outline"
        className="min-h-11"
        disabled={!allowed}
        aria-expanded={asking}
        onClick={onAsk}
      >
        <CircleHelp className="size-4" aria-hidden="true" />
        {t('languageQuarter.help.kinds.ask')}
      </Button>
    </div>
  );
}

/** The person's own question, sent as one request. */
function HelpQuestion({
  question,
  maxChars,
  busy,
  lng,
  onChange,
  onRequest,
}: {
  question: string;
  maxChars: number;
  busy: boolean;
  lng: Language;
  onChange: (value: string) => void;
  onRequest: (help: LanguageHelpRequest) => void;
}) {
  const { t } = useTranslation(lng);
  const text = question.trim();
  return (
    <form
      className="flex flex-wrap items-end gap-2"
      onSubmit={event => {
        event.preventDefault();
        if (text) onRequest({ kind: 'ask', question: text });
      }}
    >
      <div className="min-w-0 flex-1 basis-56">
        {/* A question may hold a pasted paragraph to check or translate: its lines stay. */}
        <LimitedTextarea
          label={t('languageQuarter.help.question')}
          value={question}
          rows={2}
          maxLength={maxChars}
          onChange={event => onChange(event.target.value)}
        />
      </div>
      <Button
        type="submit"
        className="min-h-11"
        isLoading={busy}
        aria-disabled={!text || undefined}
      >
        <Send className="size-4" aria-hidden="true" />
        {t('languageQuarter.help.send')}
      </Button>
    </form>
  );
}

/** Why no help can be asked now: a spoken session pauses first, a stopped one has ended. */
function closedReason(attempt: TrainingAttempt): string {
  return attempt.modality === 'live' && attempt.phase === 'practising'
    ? 'languageQuarter.help.pauseFirst'
    : 'languageQuarter.help.closed';
}

/**
 * The coach beside the conversation: a hint toward the next objective, a translation of the
 * partner's last line, or how to say something. Each answer stays here, never in the dialogue,
 * and each is one paid request the person asks for.
 */
export function LanguageHelpPanel({
  api,
  attempt,
  profile,
  lng,
  speak,
}: {
  api: TheatreController;
  attempt: TrainingAttempt;
  profile: ImmersionProfile;
  lng: Language;
  speak: ((text: string) => void) | null;
}) {
  const { t } = useTranslation(lng);
  const data = api.workspace.data!;
  const offer = helpOffer(attempt);
  const [asking, setAsking] = useState(false);
  const [question, setQuestion] = useState('');
  const busy = trainingRunBusy(api);
  const allowed = offer.available && data.feedback.available && api.canWrite;
  const request = (help: LanguageHelpRequest) => {
    if (!allowed || busy) return;
    void api.run.ask(attempt, 'help', data.feedback, null, false, help).then(sent => {
      if (sent && help.kind === 'ask') {
        setQuestion('');
        setAsking(false);
      }
    });
  };
  const answers = [...(attempt.help ?? [])].reverse();
  return (
    <section className="space-y-4">
      <SectionHeader
        level={3}
        icon={LifeBuoy}
        title={t('languageQuarter.help.title')}
        description={t('languageQuarter.help.intro')}
      />
      {offer.available ? (
        <>
          <HelpActions
            allowed={allowed}
            busy={busy}
            translate={offer.translate}
            asking={asking}
            lng={lng}
            onRequest={request}
            onAsk={() => setAsking(open => !open)}
          />
          {asking && (
            <HelpQuestion
              question={question}
              maxChars={data.bounds.help_question_chars}
              busy={busy}
              lng={lng}
              onChange={setQuestion}
              onRequest={request}
            />
          )}
          <p className="text-xs text-muted-foreground">{t('languageQuarter.help.cost')}</p>
        </>
      ) : (
        <p className="text-sm text-muted-foreground">{t(closedReason(attempt))}</p>
      )}
      {answers.length > 0 ? (
        <ol className="space-y-3" aria-label={t('languageQuarter.help.answers')}>
          {answers.map(record => (
            <Answer
              key={record.execution_id}
              record={record}
              profile={profile}
              lng={lng}
              speak={speak}
            />
          ))}
        </ol>
      ) : (
        <p className="text-sm text-muted-foreground">{t('languageQuarter.help.empty')}</p>
      )}
    </section>
  );
}
