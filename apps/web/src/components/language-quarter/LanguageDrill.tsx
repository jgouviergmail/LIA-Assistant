'use client';

import { useId, useRef, useState, type ReactNode } from 'react';
import {
  CheckCheck,
  Dumbbell,
  Eraser,
  GraduationCap,
  ListChecks,
  Send,
  Square,
  Wand2,
} from '@/lib/icons';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { InfoBox } from '@/components/ui/info-box';
import { Input } from '@/components/ui/input';
import { SectionHeader } from '@/components/ui/section-header';
import { Textarea } from '@/components/ui/textarea';
import { useConfirm } from '@/components/ui/use-confirm';
import { useApiMutation } from '@/hooks/useApiMutation';
import type { TheatreController } from '@/hooks/useTheatre';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import {
  DRILL_OUTCOMES,
  drillKinds,
  drillTally,
  type DrillOutcome,
} from '@/lib/language-quarter/drill';
import { coachAwaited } from '@/lib/language-quarter/session';
import { answerGradeTone } from '@/lib/status-tone';
import { trainingRunBusy } from '@/lib/training-run';
import { generateUUID } from '@/lib/utils';
import type { DrillAnswer, DrillItem, DrillSet, ImmersionProfile } from '@/types/language';
import type {
  TrainingAttempt,
  TrainingReceipt,
  TrainingRevision,
  TrainingWorkspace,
} from '@/types/training';
import { useLanguageDraft } from './LanguageDraftProvider';

const GAP = '___';
/** How a reorder item gives its words, as the set writes them. */
const SEPARATOR = ' / ';

/** What an exercise set reads of the workspace controller, and the doors it acts through. */
export interface DrillController {
  canWrite: boolean;
  sequenceBusy: boolean;
  commands: Pick<TheatreController['commands'], 'status' | 'run'>;
  run: Pick<TheatreController['run'], 'status' | 'ask'>;
  control: TheatreController['control'];
  workspace: {
    data?:
      | (Pick<TrainingWorkspace, 'feedback' | 'unfinished_run' | 'unfinished_live'> & {
          bounds: Pick<TrainingWorkspace['bounds'], 'language_answer_chars'>;
        })
      | null;
  };
}

interface DrillProps {
  api: DrillController;
  attempt: TrainingAttempt;
  drill: DrillSet;
  profile: ImmersionProfile;
  lng: Language;
}

interface DrillContext {
  profile: ImmersionProfile;
  lng: Language;
}

type DrillAnswersRequest = TrainingRevision & { answers: { index: number; text: string }[] };

/** A sentence with its gap marked, the gap named for a reader that cannot see it. */
function Gapped({ text, context }: { text: string; context: DrillContext }) {
  const { t } = useTranslation(context.lng);
  const [before, ...rest] = text.split(GAP);
  return (
    <p lang={context.profile.language} className="text-base leading-relaxed">
      {before}
      {rest.length > 0 && (
        <>
          <span
            className="mx-1 inline-block w-16 border-b-2 border-primary align-baseline"
            aria-hidden="true"
          />
          <span className="sr-only" lang={context.lng}>
            {t('languageQuarter.review.gap')}
          </span>
          {rest.join(GAP)}
        </>
      )}
    </p>
  );
}

/** What an item asks: its instruction, then the sentence to complete, choose for or translate. */
function ItemPrompt({ item, context }: { item: DrillItem; context: DrillContext }) {
  return (
    <div className="space-y-2">
      <p lang={context.profile.explanation} className="font-medium">
        {item.prompt}
      </p>
      {(item.kind === 'cloze' || item.kind === 'choice') && (
        <Gapped text={item.text} context={context} />
      )}
      {item.kind === 'translate' && (
        <p lang={context.profile.explanation} className="text-base italic">
          {item.text}
        </p>
      )}
    </div>
  );
}

/** An item's place in the set and its kind, above what it asks. */
function ItemHeading({
  item,
  index,
  total,
  lng,
}: {
  item: DrillItem;
  index: number;
  total: number;
  lng: Language;
}) {
  const { t } = useTranslation(lng);
  return (
    <p className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
      <span>{t('languageQuarter.drill.position', { index: index + 1, count: total })}</span>
      <Badge variant="outline">{t(`languageQuarter.drill.kinds.${item.kind}`)}</Badge>
    </p>
  );
}

interface ControlProps {
  item: DrillItem;
  label: string;
  value: string;
  limit: number;
  context: DrillContext;
  onChange: (value: string) => void;
}

/** A reorder item: its words to tap in order, the sentence they make still editable. */
function Reorder({ item, label, value, limit, context, onChange }: ControlProps) {
  const { t } = useTranslation(context.lng);
  const words = item.text.split(SEPARATOR).filter(word => word.trim());
  return (
    <div className="space-y-3">
      <div
        role="group"
        aria-label={t('languageQuarter.drill.words')}
        className="flex flex-wrap gap-2"
      >
        {words.map((word, index) => (
          <Button
            key={`${word}-${index}`}
            type="button"
            variant="outline"
            className="min-h-11"
            lang={context.profile.language}
            onClick={() => onChange(value.trim() ? `${value.trim()} ${word.trim()}` : word.trim())}
          >
            {word.trim()}
          </Button>
        ))}
      </div>
      <div className="flex flex-wrap items-end gap-2">
        <div className="min-w-0 flex-1 basis-56">
          <Input
            label={label}
            lang={context.profile.language}
            value={value}
            maxLength={limit}
            autoComplete="off"
            spellCheck={false}
            onChange={event => onChange(event.target.value)}
          />
        </div>
        <Button type="button" variant="outline" className="min-h-11" onClick={() => onChange('')}>
          <Eraser className="size-4" aria-hidden="true" />
          {t('languageQuarter.drill.clear')}
        </Button>
      </div>
    </div>
  );
}

/** The options of a choice item: native radios, the whole row a target. */
function Choices({ item, label, value, context, onChange }: ControlProps) {
  const name = useId();
  return (
    <fieldset className="space-y-2">
      <legend className="sr-only">{label}</legend>
      {item.choices.map((choice, index) => (
        <label
          key={choice}
          htmlFor={`${name}-${index}`}
          className="flex min-h-11 cursor-pointer items-center gap-3 rounded-lg border bg-card px-3 has-[:checked]:border-primary has-[:checked]:bg-primary/5 has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-ring has-[:focus-visible]:ring-offset-2 has-[:focus-visible]:ring-offset-background"
        >
          <input
            id={`${name}-${index}`}
            type="radio"
            name={name}
            aria-labelledby={`${name}-${index}-text`}
            value={choice}
            checked={value === choice}
            className="size-4 accent-primary"
            onChange={() => onChange(choice)}
          />
          <span id={`${name}-${index}-text`} lang={context.profile.language}>
            {choice}
          </span>
        </label>
      ))}
    </fieldset>
  );
}

/** The control one item answers through, by its kind. */
function ItemControl(props: ControlProps) {
  const { item, label, value, limit, context, onChange } = props;
  if (item.kind === 'choice') return <Choices {...props} />;
  if (item.kind === 'reorder') return <Reorder {...props} />;
  if (item.kind === 'translate')
    return (
      <Textarea
        label={label}
        lang={context.profile.language}
        rows={2}
        value={value}
        maxLength={limit}
        onChange={event => onChange(event.target.value)}
      />
    );
  return (
    <Input
      label={label}
      lang={context.profile.language}
      value={value}
      maxLength={limit}
      autoComplete="off"
      spellCheck={false}
      onChange={event => onChange(event.target.value)}
    />
  );
}

/** The answers typed for one set, kept by the quarter's draft until they are sent. */
function useDrillDraft(attempt: string, size: number) {
  const cache = useLanguageDraft();
  const [given, setGiven] = useState<readonly string[]>(() => {
    const kept = cache.read().drill;
    return kept?.attempt === attempt && kept.answers.length === size
      ? kept.answers
      : Array.from({ length: size }, () => '');
  });
  // Two changes between renders each keep the other's words.
  const latest = useRef(given);
  const change = (index: number, value: string) => {
    const next = latest.current.map((text, at) => (at === index ? value : text));
    latest.current = next;
    cache.update({ drill: { attempt, answers: next } });
    setGiven(next);
  };
  const forget = () => {
    if (cache.read().drill?.attempt === attempt) cache.update({ drill: null });
  };
  return { given, change, forget };
}

/**
 * An exercise set being answered: every item by its kind, all the answers sent at once. Sending
 * is free and ends the set; blank answers count as wrong, so the person is asked first. A typed
 * answer survives a change of tab until it is sent.
 */
export function DrillAnswering({ api, attempt, drill, profile, lng }: DrillProps) {
  const { t } = useTranslation(lng);
  const { confirm, confirmDialog } = useConfirm();
  const draft = useDrillDraft(attempt.id, drill.items.length);
  const post = useApiMutation<DrillAnswersRequest, TrainingReceipt>({
    method: 'POST',
    componentName: 'LanguageDrillAnswers',
    retainResponse: false,
    config: { cache: 'no-store' },
  });
  const limit = api.workspace.data!.bounds.language_answer_chars;
  const busy = api.commands.status === 'busy';
  const blanks = draft.given.filter(text => !text.trim()).length;
  const context = { profile, lng };
  // The button holds the double send off while a command runs (`isLoading`), and the command
  // runner refuses a second one: the handler asks about blanks, then sends once.
  const send = async () => {
    if (
      blanks > 0 &&
      !(await confirm({
        title: t('languageQuarter.drill.blankTitle', { count: blanks }),
        description: t('languageQuarter.drill.blankNotice'),
        confirmLabel: t('languageQuarter.drill.submitAnyway'),
        destructive: false,
      }))
    )
      return;
    const body: DrillAnswersRequest = {
      command_id: generateUUID(),
      revision: attempt.revision,
      answers: draft.given.map((text, index) => ({ index, text: text.trim() })),
    };
    void api.commands.run(
      signal => post.mutate(`/training/attempts/${attempt.id}/drill-answers`, body, { signal }),
      draft.forget
    );
  };
  return (
    <div className="space-y-5">
      <SectionHeader
        level={3}
        icon={Dumbbell}
        title={drill.title}
        description={t('languageQuarter.drill.intro', { focus: drill.focus })}
      />
      <ol className="space-y-4">
        {drill.items.map((item, index) => (
          <li key={index} className="space-y-3 rounded-lg border bg-background p-4">
            <ItemHeading item={item} index={index} total={drill.items.length} lng={lng} />
            <ItemPrompt item={item} context={context} />
            <ItemControl
              item={item}
              label={t('languageQuarter.drill.answer', { number: index + 1 })}
              value={draft.given[index]}
              limit={limit}
              context={context}
              onChange={value => draft.change(index, value)}
            />
          </li>
        ))}
      </ol>
      <div className="flex flex-wrap items-center gap-3 border-t pt-4">
        <Button className="min-h-11" isLoading={busy} onClick={() => void send()}>
          <Send className="size-4" aria-hidden="true" />
          {t('languageQuarter.drill.submit')}
        </Button>
        <p className="min-w-0 flex-1 basis-56 text-sm text-muted-foreground">
          {t('languageQuarter.drill.submitHint', {
            count: drill.items.length - blanks,
            total: drill.items.length,
          })}
        </p>
      </div>
      {confirmDialog}
    </div>
  );
}

/** What a written set holds, before it starts: its focus and its items by kind. */
export function DrillSummary({ drill, lng }: { drill: DrillSet; lng: Language }) {
  const { t } = useTranslation(lng);
  return (
    <div className="space-y-3 rounded-lg border bg-background p-4">
      <p className="flex items-center gap-2 font-medium">
        <Dumbbell className="size-5 shrink-0 text-primary" aria-hidden="true" />
        <span className="min-w-0 break-words">{drill.title}</span>
      </p>
      <p className="text-sm text-muted-foreground">
        {t('languageQuarter.drill.ready', { count: drill.items.length, focus: drill.focus })}
      </p>
      <ul className="flex flex-wrap gap-2" aria-label={t('languageQuarter.drill.contents')}>
        {drillKinds(drill.items).map(([kind, count]) => (
          <li key={kind}>
            <Badge variant="default">
              {t(`languageQuarter.drill.kindCount.${kind}`, { count })}
            </Badge>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** A labelled value on its own line: what was given, accepted or corrected. */
function ResultLine({
  label,
  lang,
  children,
}: {
  label: string;
  lang: string;
  children: ReactNode;
}) {
  return (
    <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
      <span className="text-muted-foreground">{label}</span>
      <span lang={lang} className="font-medium">
        {children}
      </span>
    </p>
  );
}

/** What an item expects, shown under an answer that missed it, or for a set never answered. */
function expected(item: DrillItem, answer: DrillAnswer | undefined) {
  if (answer?.correction)
    return { key: 'languageQuarter.drill.corrected', text: answer.correction };
  const key =
    item.kind === 'translate'
      ? 'languageQuarter.drill.reference'
      : 'languageQuarter.drill.accepted';
  return { key, text: item.answers.join(' · ') };
}

/**
 * One item once graded: the answer given and its grade, what was expected, and why. A
 * translation a closed set never had graded says so: the coach can no longer be asked.
 */
function ItemResult({
  item,
  answer,
  index,
  total,
  closed,
  context,
}: {
  item: DrillItem;
  answer: DrillAnswer | undefined;
  index: number;
  total: number;
  closed: boolean;
  context: DrillContext;
}) {
  const { t } = useTranslation(context.lng);
  const graded = answer ? (answer.verdict ?? answer.grade) : null;
  const grade = graded === 'pending' && closed ? 'ungraded' : graded;
  const shown = expected(item, answer);
  return (
    <li className="space-y-3 rounded-lg border bg-background p-4 text-sm">
      <ItemHeading item={item} index={index} total={total} lng={context.lng} />
      <ItemPrompt item={item} context={context} />
      {answer && grade && (
        <div className="flex flex-wrap items-center gap-2">
          <ResultLine label={t('languageQuarter.drill.yours')} lang={context.profile.language}>
            {answer.given || t('languageQuarter.drill.blank')}
          </ResultLine>
          <Badge variant={answerGradeTone(grade)}>
            {t(`languageQuarter.drill.grades.${grade}`)}
          </Badge>
        </div>
      )}
      {grade !== 'exact' && grade !== 'correct' && (
        <ResultLine label={t(shown.key)} lang={context.profile.language}>
          {shown.text}
        </ResultLine>
      )}
      {(answer?.explanation || item.explanation) && (
        <p lang={context.profile.explanation} className="text-muted-foreground">
          {answer?.explanation || item.explanation}
        </p>
      )}
    </li>
  );
}

/** How many answers earned each outcome; an outcome nobody earned is left out. */
function DrillTally({ tally, lng }: { tally: Record<DrillOutcome, number>; lng: Language }) {
  const { t } = useTranslation(lng);
  return (
    <ul className="flex flex-wrap gap-2" aria-label={t('languageQuarter.drill.tally')}>
      {DRILL_OUTCOMES.filter(outcome => tally[outcome] > 0).map(outcome => (
        <li key={outcome}>
          <Badge variant={answerGradeTone(outcome)}>
            {t(`languageQuarter.drill.outcomes.${outcome}`, { count: tally[outcome] })}
          </Badge>
        </li>
      ))}
    </ul>
  );
}

/** While translations wait: the one paid request that has the coach grade them, or why not. */
function CoachGrading({ api, attempt, lng }: Pick<DrillProps, 'api' | 'attempt' | 'lng'>) {
  const { t } = useTranslation(lng);
  const data = api.workspace.data!;
  const busy = trainingRunBusy(api);
  if (!coachAwaited(attempt) || !api.canWrite) return null;
  if (!data.feedback.available)
    return (
      <InfoBox role="status" className="text-sm">
        {t('languageQuarter.drill.coachUnavailable')}
      </InfoBox>
    );
  return (
    <div className="flex flex-wrap items-center gap-3 rounded-lg border bg-background p-3">
      <Button
        className="min-h-11"
        isLoading={busy}
        onClick={() => {
          if (!busy) void api.run.ask(attempt, 'feedback', data.feedback);
        }}
      >
        <Wand2 className="size-4" aria-hidden="true" />
        {t('languageQuarter.drill.gradeTranslations')}
      </Button>
      <p className="min-w-0 flex-1 basis-56 text-sm text-muted-foreground">
        {t('languageQuarter.drill.gradeHint')}
      </p>
    </div>
  );
}

/**
 * A finished exercise set: how many answers earned what, each item with the answer given, what
 * was expected and why; while translations wait, the request that has the coach grade them. A
 * set ended before it was answered still gives its answers, grading nobody.
 */
export function DrillResults({ api, attempt, drill, profile, lng }: DrillProps) {
  const { t } = useTranslation(lng);
  const answers = new Map((attempt.drill_answers ?? []).map(answer => [answer.index, answer]));
  const closed = attempt.phase === 'closed';
  const tally = drillTally([...answers.values()], closed);
  const context = { profile, lng };
  const complete = answers.size > 0 && tally.right === drill.items.length;
  return (
    <Card>
      <CardContent className="space-y-5 p-4 sm:p-6">
        <SectionHeader
          level={2}
          icon={GraduationCap}
          title={t('languageQuarter.drill.results')}
          description={
            answers.size
              ? t('languageQuarter.drill.score', { count: tally.right, total: drill.items.length })
              : t('languageQuarter.drill.unanswered')
          }
        />
        {answers.size > 0 && <DrillTally tally={tally} lng={lng} />}
        <CoachGrading api={api} attempt={attempt} lng={lng} />
        <ol className="space-y-4" aria-label={t('languageQuarter.drill.results')}>
          {drill.items.map((item, index) => (
            <ItemResult
              key={index}
              item={item}
              answer={answers.get(index)}
              index={index}
              total={drill.items.length}
              closed={closed}
              context={context}
            />
          ))}
        </ol>
        <p className="flex items-center gap-2 text-xs text-muted-foreground">
          {complete ? (
            <CheckCheck className="size-4 shrink-0 text-primary" aria-hidden="true" />
          ) : (
            <ListChecks className="size-4 shrink-0 text-primary" aria-hidden="true" />
          )}
          {t('languageQuarter.drill.notebookNote')}
        </p>
        {attempt.phase === 'review' && (
          <div className="border-t pt-4">
            <Button
              variant="outline"
              className="min-h-11"
              isLoading={api.commands.status === 'busy'}
              onClick={() => void api.control(attempt, 'close')}
            >
              <Square className="size-4" aria-hidden="true" />
              {t('languageQuarter.debrief.close')}
            </Button>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
