'use client';

import { useEffect, useId, useRef, useState, type FormEvent } from 'react';
import { ArrowRight, Check, Eye, Repeat, RotateCcw, Square, Volume2, X } from '@/lib/icons';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { RetryButton } from '@/components/ui/retry-button';
import { Card, CardContent } from '@/components/ui/card';
import { EmptyState } from '@/components/ui/empty-state';
import { InfoBox } from '@/components/ui/info-box';
import { Input } from '@/components/ui/input';
import { LoadingAnnouncement } from '@/components/ui/loading-announcement';
import { SectionHeader } from '@/components/ui/section-header';
import { Skeleton } from '@/components/ui/skeleton';
import { useReviewDoor, useReviewSession } from '@/hooks/useLanguageNotebook';
import { useLanguageVoice } from '@/hooks/useLanguageVoice';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { RATING_OF, grade } from '@/lib/language-quarter/answers';
import { choiceOptions, clozeOf, reviewMode } from '@/lib/language-quarter/review';
import { reviewRatingTone } from '@/lib/status-tone';
import { generateUUID } from '@/lib/utils';
import type {
  AnswerGrade,
  LanguageLearner,
  NotebookEntry,
  ReviewMode,
  ReviewRating,
} from '@/types/language';
import { LanguageReadFailure } from './LanguageReadFailure';

const RATINGS: readonly ReviewRating[] = [1, 2, 3, 4];

/** What the person answered for one card, and the rating it is filed under. */
interface Answer {
  rating: ReviewRating;
  /** A typed answer's grade; absent for a card the person graded themselves. */
  grade?: AnswerGrade;
  given?: string;
}

/** One card being answered: its command is drawn when it is asked, and resent unchanged. */
interface Turn {
  index: number;
  command: string;
  answer: Answer | null;
  /** The review could not be filed; the same command is sent again. */
  unfiled: boolean;
}

type Speak = ((text: string) => void) | null;

function newTurn(index: number): Turn {
  return { index, command: generateUUID(), answer: null, unfiled: false };
}

/** The entry's words, with its example and note, once the card is answered. */
function Reveal({
  entry,
  learner,
  speak,
  lng,
}: {
  entry: NotebookEntry;
  learner: LanguageLearner;
  speak: Speak;
  lng: Language;
}) {
  const { t } = useTranslation(lng);
  return (
    <div className="space-y-2 rounded-lg border bg-background p-3 text-sm">
      <p className="flex flex-wrap items-center gap-2">
        <span lang={learner.language} className="text-base font-semibold">
          {entry.term}
        </span>
        {speak && (
          <Button
            variant="ghost"
            size="icon"
            aria-label={t('languageQuarter.card.listen', { text: entry.term })}
            onClick={() => speak(entry.term)}
          >
            <Volume2 className="size-4" aria-hidden="true" />
          </Button>
        )}
        <span lang={learner.explanation_language} className="text-muted-foreground">
          — {entry.gloss}
        </span>
      </p>
      {entry.example && (
        <p lang={learner.language} className="italic text-muted-foreground">
          {entry.example}
        </p>
      )}
      {entry.note && <p lang={learner.explanation_language}>{entry.note}</p>}
    </div>
  );
}

/** What the card asks: the term (a card), the meaning (to write or choose), a gap in the example. */
function Prompt({
  entry,
  mode,
  learner,
  lng,
}: {
  entry: NotebookEntry;
  mode: ReviewMode;
  learner: LanguageLearner;
  lng: Language;
}) {
  const { t } = useTranslation(lng);
  const cloze = mode === 'cloze' ? clozeOf(entry) : null;
  if (cloze)
    return (
      <div className="space-y-2">
        <p className="text-sm text-muted-foreground">{t('languageQuarter.review.fillGap')}</p>
        <p lang={learner.language} className="text-lg leading-relaxed">
          {cloze.before}
          <span
            className="mx-1 inline-block min-w-16 border-b-2 border-primary"
            aria-hidden="true"
          />
          <span className="sr-only" lang={lng}>
            {t('languageQuarter.review.gap')}
          </span>
          {cloze.after}
        </p>
        <p lang={learner.explanation_language} className="text-sm text-muted-foreground">
          {entry.gloss}
        </p>
      </div>
    );
  if (mode === 'flashcard')
    return (
      <p lang={learner.language} className="text-2xl font-semibold">
        {entry.term}
      </p>
    );
  return (
    <div className="space-y-1">
      <p className="text-sm text-muted-foreground">
        {t(
          mode === 'choice'
            ? 'languageQuarter.review.chooseWord'
            : 'languageQuarter.review.writeWord',
          {
            language: t(`languageQuarter.names.${learner.language}`),
          }
        )}
      </p>
      <p lang={learner.explanation_language} className="text-2xl font-semibold">
        {entry.gloss}
      </p>
    </div>
  );
}

/** A typed answer: written in the practised language, graded like the server grades it. */
function TypedAnswer({
  entry,
  mode,
  learner,
  lng,
  onAnswer,
}: {
  entry: NotebookEntry;
  mode: ReviewMode;
  learner: LanguageLearner;
  lng: Language;
  onAnswer: (answer: Answer) => void;
}) {
  const { t } = useTranslation(lng);
  const [given, setGiven] = useState('');
  const expected = mode === 'cloze' ? [clozeOf(entry)?.answer ?? entry.term] : [entry.term];
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const graded = grade(expected, given, learner.language);
    onAnswer({ rating: RATING_OF[graded], grade: graded, given });
  };
  return (
    <form className="flex flex-wrap items-end gap-2" onSubmit={submit}>
      <div className="min-w-0 flex-1 basis-56">
        <Input
          label={t('languageQuarter.review.answer')}
          lang={learner.language}
          value={given}
          autoComplete="off"
          autoCapitalize="off"
          spellCheck={false}
          onChange={event => setGiven(event.target.value)}
        />
      </div>
      <Button type="submit" className="min-h-11">
        <Check className="size-4" aria-hidden="true" />
        {t('languageQuarter.review.check')}
      </Button>
    </form>
  );
}

/** A choice among the term and others of its kind: right is Good, wrong is Again. */
function ChoiceAnswer({
  entry,
  pool,
  learner,
  lng,
  onAnswer,
}: {
  entry: NotebookEntry;
  pool: readonly NotebookEntry[];
  learner: LanguageLearner;
  lng: Language;
  onAnswer: (answer: Answer) => void;
}) {
  const { t } = useTranslation(lng);
  return (
    <div
      role="group"
      aria-label={t('languageQuarter.review.options')}
      className="grid gap-2 sm:grid-cols-2"
    >
      {choiceOptions(entry, pool).map(option => (
        <Button
          key={option}
          variant="outline"
          className="h-auto min-h-11 justify-start whitespace-normal text-start"
          lang={learner.language}
          onClick={() => onAnswer({ rating: option === entry.term ? 3 : 1, given: option })}
        >
          {option}
        </Button>
      ))}
    </div>
  );
}

/** A card the person grades themselves once they saw the answer. */
function SelfGrade({ lng, onAnswer }: { lng: Language; onAnswer: (answer: Answer) => void }) {
  const { t } = useTranslation(lng);
  const [shown, setShown] = useState(false);
  if (!shown)
    return (
      <Button className="min-h-11" onClick={() => setShown(true)}>
        <Eye className="size-4" aria-hidden="true" />
        {t('languageQuarter.review.show')}
      </Button>
    );
  return (
    <div
      role="group"
      aria-label={t('languageQuarter.review.howWell')}
      className="grid grid-cols-2 gap-2 sm:grid-cols-4"
    >
      {RATINGS.map(rating => (
        <Button
          key={rating}
          variant={rating === 1 ? 'outline' : 'default'}
          className="min-h-11"
          onClick={() => onAnswer({ rating })}
        >
          {t(`languageQuarter.review.ratings.${rating}`)}
        </Button>
      ))}
    </div>
  );
}

/** What the answer was worth, before the next card. */
function Verdict({ answer, lng }: { answer: Answer; lng: Language }) {
  const { t } = useTranslation(lng);
  const right = answer.rating >= 3;
  return (
    <p role="status" className="flex flex-wrap items-center gap-2 text-sm">
      <Badge variant={reviewRatingTone(answer.rating)}>
        {right ? (
          <Check className="mr-1 size-3.5" aria-hidden="true" />
        ) : (
          <X className="mr-1 size-3.5" aria-hidden="true" />
        )}
        {answer.grade
          ? t(`languageQuarter.review.grades.${answer.grade}`)
          : t(`languageQuarter.review.ratings.${answer.rating}`)}
      </Badge>
    </p>
  );
}

/** The end of a review: how the words came back, and the way back to the notebook. */
function Summary({
  answers,
  lng,
  onDone,
}: {
  answers: Answer[];
  lng: Language;
  onDone: () => void;
}) {
  const { t } = useTranslation(lng);
  return (
    <div className="space-y-4">
      <p role="status" className="text-base">
        {t('languageQuarter.review.done', { count: answers.length })}
      </p>
      <ul
        className="grid grid-cols-2 gap-2 sm:grid-cols-4"
        aria-label={t('languageQuarter.review.summary')}
      >
        {RATINGS.map(rating => (
          <li key={rating} className="rounded-lg border bg-background p-3 text-center">
            <span className="block text-2xl font-semibold tabular-nums">
              {answers.filter(answer => answer.rating === rating).length}
            </span>
            <span className="text-xs text-muted-foreground">
              {t(`languageQuarter.review.ratings.${rating}`)}
            </span>
          </li>
        ))}
      </ul>
      <Button className="min-h-11" onClick={onDone}>
        <ArrowRight className="size-4" aria-hidden="true" />
        {t('languageQuarter.review.back')}
      </Button>
    </div>
  );
}

/** How one card is answered, by its mode. */
function AnswerZone({
  entry,
  mode,
  pool,
  learner,
  lng,
  onAnswer,
}: {
  entry: NotebookEntry;
  mode: ReviewMode;
  pool: readonly NotebookEntry[];
  learner: LanguageLearner;
  lng: Language;
  onAnswer: (answer: Answer) => void;
}) {
  const zone = useRef<HTMLDivElement>(null);
  // A new card hands the focus to its first control: the previous card's controls are gone.
  useEffect(() => {
    zone.current?.querySelector<HTMLElement>('input, button')?.focus();
  }, []);
  let control;
  if (mode === 'choice')
    control = (
      <ChoiceAnswer entry={entry} pool={pool} learner={learner} lng={lng} onAnswer={onAnswer} />
    );
  else if (mode === 'flashcard') control = <SelfGrade lng={lng} onAnswer={onAnswer} />;
  else
    control = (
      <TypedAnswer entry={entry} mode={mode} learner={learner} lng={lng} onAnswer={onAnswer} />
    );
  return <div ref={zone}>{control}</div>;
}

/**
 * A review of the words due in one language: each card asked by how well the word is known
 * (recognised, written from its meaning or into its example's gap, or recalled and self-graded),
 * filed once on its own command, and a summary at the end. Nothing is read again between two
 * cards: the review keeps the queue it opened on.
 */
export function LanguageReview({
  lng,
  learner,
  onDone,
}: {
  lng: Language;
  learner: LanguageLearner;
  onDone: () => void;
}) {
  const { t } = useTranslation(lng);
  const headingId = useId();
  const heading = useRef<HTMLHeadingElement>(null);
  const queue = useReviewSession(learner.language, true);
  const door = useReviewDoor();
  const reading = useLanguageVoice(learner.language, learner.variant);
  const [cards, setCards] = useState<NotebookEntry[] | null>(null);
  if (cards === null && queue.data) setCards(queue.data.items);
  const [turn, setTurn] = useState<Turn>(() => newTurn(0));
  const [answers, setAnswers] = useState<Answer[]>([]);
  const forward = useRef<HTMLButtonElement>(null);
  // An answered card's controls are gone: the focus goes to the way on.
  useEffect(() => {
    if (turn.answer) forward.current?.focus();
  }, [turn.answer]);
  const file = async (current: Turn, answer: Answer) => {
    if (!cards || door.busy) return;
    const entry = cards[current.index];
    const mode = reviewMode(entry, cards, current.index);
    // A card filed again keeps its failure said, and its Retry, until the answer lands.
    setTurn({ ...current, answer });
    const filed = await door.review(entry, {
      command_id: current.command,
      rating: answer.rating,
      mode,
    });
    setTurn(next => (next.command === current.command ? { ...next, unfiled: !filed.ok } : next));
  };
  const next = () => {
    const answer = turn.answer;
    // A card not filed yet is not passed: the retry says why, the summary counts what was filed.
    if (!answer || turn.unfiled || door.busy) return;
    setAnswers(done => [...done, answer]);
    setTurn(newTurn(turn.index + 1));
  };
  const header = (
    <SectionHeader
      id={headingId}
      headingRef={heading}
      level={2}
      icon={Repeat}
      title={t('languageQuarter.review.title')}
      description={t('languageQuarter.review.intro', {
        language: t(`languageQuarter.names.${learner.language}`),
      })}
    />
  );
  // One element in both views, at one place: it stays mounted when the queue arrives, so it hands
  // the keyboard its Retry held on to the heading. Nothing reads the queue again once its cards
  // are drawn, so it says nothing there.
  const failure = (
    <LanguageReadFailure reads={[queue]} lng={lng} onRecovered={() => heading.current?.focus()} />
  );
  if (!cards)
    return (
      <section className="space-y-5" aria-labelledby={headingId}>
        {header}
        {failure}
        {!queue.error && (
          <>
            <LoadingAnnouncement />
            <Skeleton className="h-48 w-full" />
          </>
        )}
      </section>
    );
  const entry = cards[turn.index];
  return (
    <section className="space-y-5" aria-labelledby={headingId}>
      {header}
      {failure}
      {!cards.length && (
        <EmptyState
          icon={Repeat}
          description={t('languageQuarter.review.nothing')}
          action={{ label: t('languageQuarter.review.back'), onClick: onDone }}
        />
      )}
      {cards.length > 0 && !entry && <Summary answers={answers} lng={lng} onDone={onDone} />}
      {entry && (
        <Card>
          <CardContent className="space-y-5 p-4 sm:p-6">
            <p className="flex items-center justify-between gap-3 text-sm text-muted-foreground">
              <span>
                {t('languageQuarter.review.position', {
                  index: turn.index + 1,
                  count: cards.length,
                })}
              </span>
              <Button variant="ghost" className="min-h-11" onClick={onDone}>
                <Square className="size-4" aria-hidden="true" />
                {t('languageQuarter.review.stop')}
              </Button>
            </p>
            <Prompt
              entry={entry}
              mode={reviewMode(entry, cards, turn.index)}
              learner={learner}
              lng={lng}
            />
            {turn.answer ? (
              <div className="space-y-4">
                <Verdict answer={turn.answer} lng={lng} />
                <Reveal
                  entry={entry}
                  learner={learner}
                  speak={reading.available ? reading.speak : null}
                  lng={lng}
                />
                {turn.unfiled && (
                  <InfoBox variant="error" role="alert" className="space-y-3 bg-card text-sm">
                    <p>{t('languageQuarter.review.unfiled')}</p>
                    <RetryButton
                      busy={door.busy}
                      onRetry={() => turn.answer && void file(turn, turn.answer)}
                    >
                      <RotateCcw className="size-4" aria-hidden="true" />
                      {t('languageQuarter.errors.retry')}
                    </RetryButton>
                  </InfoBox>
                )}
                <Button
                  ref={forward}
                  className="min-h-11"
                  isLoading={door.busy}
                  aria-disabled={turn.unfiled || undefined}
                  onClick={next}
                >
                  <ArrowRight className="size-4" aria-hidden="true" />
                  {t(
                    turn.index + 1 < cards.length
                      ? 'languageQuarter.review.next'
                      : 'languageQuarter.review.finish'
                  )}
                </Button>
              </div>
            ) : (
              <AnswerZone
                key={turn.command}
                entry={entry}
                mode={reviewMode(entry, cards, turn.index)}
                pool={cards}
                learner={learner}
                lng={lng}
                onAnswer={answer => void file(turn, answer)}
              />
            )}
          </CardContent>
        </Card>
      )}
    </section>
  );
}
