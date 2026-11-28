import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const { post } = vi.hoisted(() => ({ post: vi.fn() }));
vi.mock('@/lib/api-client', async importOriginal => {
  const original = await importOriginal<typeof import('@/lib/api-client')>();
  return { ...original, default: { post } };
});
vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({
    t: (key: string, vars?: Record<string, unknown>) => {
      if (!vars) return key;
      const shown = Object.entries(vars)
        .map(([name, value]) => `${name}=${String(value)}`)
        .join(',');
      return `${key}(${shown})`;
    },
    i18n: { exists: () => false },
  }),
}));
import { EMPTY_TRAINING_PREPARATION } from '@/lib/training-preparation';
import type { DrillAnswer, DrillSet, ImmersionProfile } from '@/types/language';
import type { TrainingAttempt, TrainingOffer, TrainingReceipt } from '@/types/training';
import { DrillAnswering, DrillResults, type DrillController } from '../LanguageDrill';
import { LanguageDraftProvider, useLanguageDraft } from '../LanguageDraftProvider';

afterEach(cleanup);
beforeEach(() => {
  vi.resetAllMocks();
});

const PROFILE: ImmersionProfile = {
  language: 'it',
  variant: 'it-IT',
  level: 'B1',
  explanation: 'fr',
  activity: 'drill',
  situation: null,
  custom: null,
  npc: null,
  corrections: 'after',
  review_targets: [],
  focus: 'Le passé composé',
  goals: '',
};

const DRILL: DrillSet = {
  title: 'Il passato prossimo',
  focus: 'Le passé composé',
  items: [
    {
      kind: 'cloze',
      prompt: 'Complète la phrase.',
      text: 'Ieri ___ andato al mercato.',
      choices: [],
      answers: ['sono'],
      explanation: 'Andare se conjugue avec essere.',
      entry_id: null,
    },
    {
      kind: 'choice',
      prompt: 'Choisis l’auxiliaire.',
      text: 'Noi ___ mangiato bene.',
      choices: ['abbiamo', 'siamo', 'avete'],
      answers: ['abbiamo'],
      explanation: 'Mangiare se conjugue avec avere.',
      entry_id: null,
    },
    {
      kind: 'reorder',
      prompt: 'Remets les mots dans l’ordre.',
      text: 'andato / sono / Ieri',
      choices: [],
      answers: ['Ieri sono andato'],
      explanation: 'Le sujet sous-entendu, puis le verbe.',
      entry_id: null,
    },
    {
      kind: 'translate',
      prompt: 'Traduis.',
      text: 'Je suis allé au marché.',
      choices: [],
      answers: ['Sono andato al mercato.'],
      explanation: '',
      entry_id: null,
    },
  ],
};

const OFFER: TrainingOffer = { available: true, wait_seconds: 60, payer: 'instance', reason: null };

function attemptOf(overrides: Partial<TrainingAttempt> = {}): TrainingAttempt {
  return {
    id: 'set-1',
    usage: {
      recorded_runs: 1,
      pending_runs: 0,
      unavailable_runs: 0,
      prompt_tokens: 0,
      completion_tokens: 0,
      cached_tokens: 0,
      cost_eur: '0',
    },
    feature: 'language',
    opening_claimed: false,
    modality: 'written',
    live_generation: 0,
    exercise_id: 'exercise',
    parent_attempt_id: null,
    inherited_evidence_count: 0,
    revision: 3,
    policy_version: 'v1',
    phase: 'practising',
    created_at: '2026-11-19T10:00:00Z',
    expires_at: null,
    started_at: '2026-11-19T10:01:00Z',
    preparation: {
      ...EMPTY_TRAINING_PREPARATION,
      title: 'Exercices',
      goal: 'Le passé composé',
      immersion: PROFILE,
    },
    source: null,
    notes: '',
    evidence: [],
    feedback: [],
    research: [],
    drill: DRILL,
    drill_answers: [],
    ...overrides,
  };
}

const RECEIPT: TrainingReceipt = {
  command_id: 'c',
  revision: 4,
  resource_id: 'set-1',
  replayed: false,
  execution_id: null,
  checkpoint_id: null,
};

/** A workspace controller whose free commands run at once and whose paid runs are recorded. */
function controller(overrides: Partial<DrillController> = {}): DrillController {
  const commands: DrillController['commands'] = {
    status: 'idle',
    run: async (execute, acknowledge) => {
      const result = await execute(new AbortController().signal);
      if (result === undefined) return false;
      acknowledge?.(result);
      return true;
    },
  };
  return {
    canWrite: true,
    sequenceBusy: false,
    commands,
    run: { status: 'idle', ask: vi.fn(async () => true) },
    control: vi.fn(async () => true),
    workspace: {
      data: {
        feedback: OFFER,
        unfinished_run: null,
        unfinished_live: null,
        bounds: { language_answer_chars: 400 },
      },
    },
    ...overrides,
  };
}

type Cache = ReturnType<typeof useLanguageDraft>;

function CacheProbe({ onCache }: { onCache: (cache: Cache) => void }) {
  onCache(useLanguageDraft());
  return null;
}

/** The dashboard keeps its draft cache while the quarter's panels come and go. */
function Page({
  api,
  attempt,
  shown,
  onCache,
}: {
  api: DrillController;
  attempt: TrainingAttempt;
  shown: boolean;
  onCache: (cache: Cache) => void;
}) {
  return (
    <LanguageDraftProvider>
      <CacheProbe onCache={onCache} />
      {shown && (
        <DrillAnswering api={api} attempt={attempt} drill={DRILL} profile={PROFILE} lng="fr" />
      )}
    </LanguageDraftProvider>
  );
}

function answering(api = controller(), attempt = attemptOf()) {
  let cache: Cache | undefined;
  const keep = (value: Cache) => (cache = value);
  const view = render(<Page api={api} attempt={attempt} shown onCache={keep} />);
  if (!cache) throw new Error('no draft cache');
  const show = (next: TrainingAttempt | null) =>
    view.rerender(
      <Page api={api} attempt={next ?? attempt} shown={next !== null} onCache={keep} />
    );
  return { view, cache, api, show };
}

function field(number: number) {
  return screen.getByLabelText(`languageQuarter.drill.answer(number=${number})`);
}

function answerEverything() {
  fireEvent.change(field(1), { target: { value: '  sono ' } });
  fireEvent.click(screen.getByRole('radio', { name: 'abbiamo' }));
  const words = screen.getByRole('group', { name: 'languageQuarter.drill.words' });
  for (const word of ['Ieri', 'sono', 'andato'])
    fireEvent.click(within(words).getByRole('button', { name: word }));
  fireEvent.change(field(4), { target: { value: 'Sono andato al mercato.' } });
}

describe('answering an exercise set', () => {
  it('asks each item by its kind: a sentence with its gap, options, words to order, a sentence to translate', () => {
    answering();

    expect(screen.getByText(/Ieri/, { selector: 'p' })).toHaveTextContent(
      'Ieri languageQuarter.review.gap andato al mercato.'
    );
    expect(screen.getByText(/Noi/, { selector: 'p' })).toHaveTextContent(
      'Noi languageQuarter.review.gap mangiato bene.'
    );
    // The gap is named in the reader's language, not read with the practised language's voice.
    for (const gap of screen.getAllByText('languageQuarter.review.gap'))
      expect(gap).toHaveAttribute('lang', 'fr');
    expect(
      within(screen.getByRole('group', { name: 'languageQuarter.drill.answer(number=2)' }))
        .getAllByRole('radio')
        .map(radio => radio.getAttribute('value'))
    ).toEqual(['abbiamo', 'siamo', 'avete']);
    expect(
      within(screen.getByRole('group', { name: 'languageQuarter.drill.words' }))
        .getAllByRole('button')
        .map(button => button.textContent)
    ).toEqual(['andato', 'sono', 'Ieri']);
    expect(screen.getByText('Je suis allé au marché.')).toHaveAttribute('lang', 'fr');
    expect(field(4).tagName).toBe('TEXTAREA');
  });

  it('builds the sentence from the words tapped, and starts it again on request', () => {
    answering();
    const words = screen.getByRole('group', { name: 'languageQuarter.drill.words' });

    fireEvent.click(within(words).getByRole('button', { name: 'Ieri' }));
    fireEvent.click(within(words).getByRole('button', { name: 'sono' }));
    expect(field(3)).toHaveValue('Ieri sono');

    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.drill.clear' }));
    expect(field(3)).toHaveValue('');
  });

  it('sends every answer at once, trimmed, under the set revision, then forgets the draft', async () => {
    post.mockResolvedValue(RECEIPT);
    const { cache } = answering();
    answerEverything();

    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.drill.submit' }));

    await waitFor(() => expect(post).toHaveBeenCalledOnce());
    const [url, body] = post.mock.calls[0];
    expect(url).toBe('/training/attempts/set-1/drill-answers');
    expect(body).toEqual({
      command_id: expect.any(String),
      revision: 3,
      answers: [
        { index: 0, text: 'sono' },
        { index: 1, text: 'abbiamo' },
        { index: 2, text: 'Ieri sono andato' },
        { index: 3, text: 'Sono andato al mercato.' },
      ],
    });
    await waitFor(() => expect(cache.read().drill).toBeNull());
  });

  it('asks before sending blank answers, and sends nothing when the person goes back to them', async () => {
    post.mockResolvedValue(RECEIPT);
    answering();
    fireEvent.change(field(1), { target: { value: 'sono' } });

    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.drill.submit' }));
    const question = await screen.findByRole('alertdialog');
    expect(question).toHaveTextContent('languageQuarter.drill.blankTitle(count=3)');
    fireEvent.keyDown(question, { key: 'Escape' });
    await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
    expect(post).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.drill.submit' }));
    fireEvent.click(
      within(await screen.findByRole('alertdialog')).getByRole('button', {
        name: 'languageQuarter.drill.submitAnyway',
      })
    );
    await waitFor(() => expect(post).toHaveBeenCalledOnce());
    expect(post.mock.calls[0][1].answers).toEqual([
      { index: 0, text: 'sono' },
      { index: 1, text: '' },
      { index: 2, text: '' },
      { index: 3, text: '' },
    ]);
  });

  it('sends nothing while another command of the workspace is under way', async () => {
    const api = controller();
    answering({ ...api, commands: { ...api.commands, status: 'busy' } });
    answerEverything();

    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.drill.submit' }));

    await act(async () => {});
    expect(post).not.toHaveBeenCalled();
  });

  it('keeps the answers typed for this set when the page comes back, never for another set', () => {
    const { show } = answering();
    fireEvent.change(field(1), { target: { value: 'sono' } });

    show(null);
    show(attemptOf());
    expect(field(1)).toHaveValue('sono');

    show(null);
    show(attemptOf({ id: 'set-2' }));
    expect(field(1)).toHaveValue('');
  });

  it('holds every answer to the length the server accepts', () => {
    answering(
      controller({
        workspace: {
          data: {
            feedback: OFFER,
            unfinished_run: null,
            unfinished_live: null,
            bounds: { language_answer_chars: 120 },
          },
        },
      })
    );

    for (const number of [1, 3, 4]) expect(field(number)).toHaveAttribute('maxlength', '120');
  });
});

const GRADED: DrillAnswer[] = [
  { index: 0, given: 'sono', grade: 'exact', verdict: null, correction: '', explanation: '' },
  { index: 1, given: 'siamo', grade: 'wrong', verdict: null, correction: '', explanation: '' },
  {
    index: 2,
    given: 'Ieri sono andat',
    grade: 'typo',
    verdict: null,
    correction: '',
    explanation: '',
  },
  {
    index: 3,
    given: 'Sono andato a mercato',
    grade: 'pending',
    verdict: null,
    correction: '',
    explanation: '',
  },
];

function results(attempt: TrainingAttempt, api = controller()) {
  render(<DrillResults api={api} attempt={attempt} drill={DRILL} profile={PROFILE} lng="fr" />);
  return api;
}

function resultItems() {
  return within(screen.getByRole('list', { name: 'languageQuarter.drill.results' })).getAllByRole(
    'listitem'
  );
}

/** The line a shown value stands on, read whole. */
function lineOf(scope: HTMLElement, value: string) {
  const line = within(scope).getByText(value).closest('p');
  if (!line) throw new Error(`${value} stands on no line`);
  return line;
}

describe('the results of an exercise set', () => {
  it('states how many answers earned each outcome, an outcome nobody earned left out', () => {
    results(attemptOf({ phase: 'review', drill_answers: GRADED.slice(0, 3) }));

    const tally = screen.getByRole('list', { name: 'languageQuarter.drill.tally' });
    expect(
      within(tally)
        .getAllByRole('listitem')
        .map(item => item.textContent)
    ).toEqual([
      'languageQuarter.drill.outcomes.right(count=1)',
      'languageQuarter.drill.outcomes.nearly(count=1)',
      'languageQuarter.drill.outcomes.wrong(count=1)',
    ]);
    // The score counts the answers right, out of every item of the set: nearly is not right.
    expect(screen.getByText('languageQuarter.drill.score(count=1,total=4)')).toBeInTheDocument();
  });

  it('shows under a missed answer the accepted one, under a right one only why', () => {
    results(attemptOf({ phase: 'review', drill_answers: GRADED }));
    const [right, missed, nearly, waiting] = resultItems();

    expect(right).not.toHaveTextContent('languageQuarter.drill.accepted');
    expect(right).toHaveTextContent('Andare se conjugue avec essere.');
    expect(lineOf(missed, 'abbiamo')).toHaveTextContent('languageQuarter.drill.accepted');
    expect(within(missed).getByText('languageQuarter.drill.grades.wrong')).toBeInTheDocument();
    expect(lineOf(nearly, 'Ieri sono andato')).toHaveTextContent('languageQuarter.drill.accepted');
    expect(lineOf(waiting, 'Sono andato al mercato.')).toHaveTextContent(
      'languageQuarter.drill.reference'
    );
    expect(within(waiting).getByText('languageQuarter.drill.grades.pending')).toBeInTheDocument();
  });

  it('offers the coach for the translations that wait, as one paid request', () => {
    const api = results(attemptOf({ phase: 'review', drill_answers: GRADED }));

    fireEvent.click(
      screen.getByRole('button', { name: 'languageQuarter.drill.gradeTranslations' })
    );

    expect(api.run.ask).toHaveBeenCalledWith(
      expect.objectContaining({ id: 'set-1' }),
      'feedback',
      OFFER
    );
  });

  it('says the coach is out of reach rather than offering a request that cannot run', () => {
    results(
      attemptOf({ phase: 'review', drill_answers: GRADED }),
      controller({
        workspace: {
          data: {
            feedback: { ...OFFER, available: false, reason: 'training_configuration_unavailable' },
            unfinished_run: null,
            unfinished_live: null,
            bounds: { language_answer_chars: 400 },
          },
        },
      })
    );

    expect(
      screen.queryByRole('button', { name: 'languageQuarter.drill.gradeTranslations' })
    ).toBeNull();
    expect(screen.getByText('languageQuarter.drill.coachUnavailable')).toBeInTheDocument();
  });

  it("shows the coach's verdict, correction and explanation once given, and asks for them no more", () => {
    const graded = GRADED.map(answer =>
      answer.index === 3
        ? {
            ...answer,
            verdict: 'partial' as const,
            correction: 'Sono andato al mercato.',
            explanation: 'Au marché : al, a + il.',
          }
        : answer
    );
    results(attemptOf({ phase: 'review', drill_answers: graded }));
    const waiting = resultItems()[3];

    expect(
      screen.queryByRole('button', { name: 'languageQuarter.drill.gradeTranslations' })
    ).toBeNull();
    expect(within(waiting).getByText('languageQuarter.drill.grades.partial')).toBeInTheDocument();
    expect(lineOf(waiting, 'Sono andato al mercato.')).toHaveTextContent(
      'languageQuarter.drill.corrected'
    );
    expect(waiting).toHaveTextContent('Au marché : al, a + il.');
  });

  it('gives the answers of a set ended before it was answered, without grading anyone', () => {
    results(attemptOf({ phase: 'review', drill_answers: [] }));

    expect(screen.getByText('languageQuarter.drill.unanswered')).toBeInTheDocument();
    const items = resultItems();
    expect(items).toHaveLength(4);
    expect(lineOf(items[0], 'sono')).toHaveTextContent('languageQuarter.drill.accepted');
    expect(screen.queryByText(/languageQuarter\.drill\.grades\./)).toBeNull();
  });

  it('says a translation of a closed session will not be graded, and asks the coach for nothing', () => {
    results(attemptOf({ phase: 'closed', drill_answers: GRADED }));

    const tally = screen.getByRole('list', { name: 'languageQuarter.drill.tally' });
    expect(
      within(tally)
        .getAllByRole('listitem')
        .map(item => item.textContent)
    ).toContain('languageQuarter.drill.outcomes.ungraded(count=1)');
    expect(
      within(resultItems()[3]).getByText('languageQuarter.drill.grades.ungraded')
    ).toBeInTheDocument();
    expect(screen.queryByText('languageQuarter.drill.grades.pending')).toBeNull();
    expect(
      screen.queryByRole('button', { name: 'languageQuarter.drill.gradeTranslations' })
    ).toBeNull();
  });

  it('closes a session under review, and offers no close once it is closed', () => {
    const api = results(attemptOf({ phase: 'review', drill_answers: GRADED }));

    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.debrief.close' }));
    expect(api.control).toHaveBeenCalledWith(expect.objectContaining({ id: 'set-1' }), 'close');
    cleanup();

    results(attemptOf({ phase: 'closed', drill_answers: GRADED }));
    expect(screen.queryByRole('button', { name: 'languageQuarter.debrief.close' })).toBeNull();
  });
});
