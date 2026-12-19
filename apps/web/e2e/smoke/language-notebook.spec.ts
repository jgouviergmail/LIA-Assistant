/**
 * The Language Quarter's memory and exercises (ADR-396) through the production dashboard, with
 * HTTP alone replaced: the notebook (an entry added, found, set aside and deleted), the spaced
 * review of what is due, kept in place while the person looks at another tab, the progress of
 * the language, then an exercise set written on request, answered in one go, graded at once,
 * and its translation corrected by the coach on request.
 */
import { test, expect, idleNotificationStream } from '../fixtures';
import type { MockRoute } from '../fixtures/api-mock';
import { minimizeCompanion } from '../fixtures/companion';
import {
  languageAttempt,
  languageStoreRoutes,
  learner,
  notebookEntry,
  reviewQueue,
} from '../fixtures/language';
import { look, receipt, unmockedCalls, workspaceRoute } from '../fixtures/language-journey';
import en from '../../locales/en/translation.json';
import type {
  DrillSet,
  EntryCreate,
  EntryKnown,
  EntryRevision,
  NotebookEntry,
  NotebookPage,
  ProgressView,
  ReviewRequest,
} from '../../src/types/language';
import type {
  TrainingAttempt,
  TrainingControl,
  TrainingCreate,
  TrainingRun,
  TrainingRunRequest,
} from '../../src/types/training';
import { suiteIso, suiteNow } from '../fixtures/clock';

const LQ = en.languageQuarter;
const PAST = '2026-11-01T08:00:00Z';
const FUTURE = '2027-06-01T08:00:00Z';

const count = (text: string, value: number) => text.replace('{{count}}', String(value));

/** A notebook the journey changes, read and written as the server would. */
function notebookStore(initial: NotebookEntry[]) {
  const entries = [...initial];
  const reviews: ReviewRequest[] = [];
  const due = () =>
    entries.filter(entry => entry.status !== 'known' && Date.parse(entry.due_at) <= suiteNow());
  const find = (url: string) => {
    const id = new URL(url).pathname.split('/')[5];
    const entry = entries.find(item => item.id === id);
    if (!entry) throw new Error('No entry ' + id);
    return entry;
  };
  const page = (url: URL): NotebookPage => {
    const kind = url.searchParams.get('kind');
    const status = url.searchParams.get('status');
    const query = (url.searchParams.get('q') ?? '').toLowerCase();
    const items = entries.filter(
      entry =>
        (!kind || entry.kind === kind) &&
        (!status || entry.status === status) &&
        (!query || (entry.term + ' ' + entry.gloss).toLowerCase().includes(query))
    );
    return {
      items,
      total: items.length,
      offset: 0,
      limit: 30,
      bounds: {
        term_chars: 200,
        gloss_chars: 300,
        example_chars: 400,
        note_chars: 600,
        entries_max: 3000,
        page_size: 30,
      },
    };
  };
  const routes: MockRoute[] = [
    {
      url: /\/api\/v1\/language\/notebook\?/,
      method: 'GET',
      handler: route => route.fulfill({ json: page(new URL(route.request().url())) }),
    },
    {
      url: /\/api\/v1\/language\/notebook$/,
      method: 'POST',
      handler: route => {
        const request: EntryCreate = route.request().postDataJSON();
        const entry: NotebookEntry = {
          ...notebookEntry('added-' + entries.length, request.term, request.gloss),
          kind: request.kind,
          example: request.example,
          note: request.note,
          origin: 'manual',
          status: 'new',
          due_at: FUTURE,
          reps: 0,
        };
        entries.push(entry);
        return route.fulfill({ json: entry });
      },
    },
    {
      url: /\/api\/v1\/language\/notebook\/[^/]+\/known$/,
      method: 'POST',
      handler: route => {
        const entry = find(route.request().url());
        const request: EntryKnown = route.request().postDataJSON();
        expect(request.revision).toBe(entry.revision);
        entry.status = request.known ? 'known' : 'review';
        entry.revision++;
        return route.fulfill({ json: entry });
      },
    },
    {
      url: /\/api\/v1\/language\/notebook\/[^/]+\/reviews$/,
      method: 'POST',
      handler: route => {
        const entry = find(route.request().url());
        reviews.push(route.request().postDataJSON());
        entry.due_at = FUTURE;
        entry.reps++;
        entry.revision++;
        return route.fulfill({ json: { entry, replayed: false } });
      },
    },
    {
      url: /\/api\/v1\/language\/notebook\/[^/?]+$/,
      method: 'DELETE',
      handler: route => {
        const entry = find(route.request().url());
        const request: EntryRevision = route.request().postDataJSON();
        expect(request.revision).toBe(entry.revision);
        entries.splice(entries.indexOf(entry), 1);
        return route.fulfill({ status: 204, body: '' });
      },
    },
  ];
  return { entries, reviews, routes, queue: () => reviewQueue(due()) };
}

const PROGRESS: ProgressView = {
  language: 'it',
  notebook: {
    total: 42,
    by_kind: { word: 30, expression: 12 },
    by_status: { new: 5, learning: 10, review: 15, mature: 9, known: 3 },
    due_now: 7,
  },
  reviews: { last_7_days: 23, last_30_days: 80, recall_rate_30_days: 0.856 },
  weeks: [
    { week_start: '2026-10-26', entries_added: 3, reviews: 12, sessions: 1 },
    { week_start: '2026-11-02', entries_added: 5, reviews: 18, sessions: 2 },
    { week_start: '2026-11-09', entries_added: 6, reviews: 20, sessions: 2 },
    { week_start: '2026-11-16', entries_added: 4, reviews: 23, sessions: 3 },
  ],
  sessions: {
    total: 12,
    last_30_days: 5,
    by_activity: { situation: 8, review: 4 },
    objectives_met: 20,
    objectives_total: 31,
  },
  corrections: {
    recent: { conjugation: 1, article: 4 },
    previous: { conjugation: 5, article: 2 },
  },
  level: { current: 'A2', suggestion: 'up' },
};

test('the notebook keeps what was learned, and its review keeps its place across tabs', async ({
  page,
  authenticate,
  mockApi,
}, testInfo) => {
  test.setTimeout(300_000);
  await authenticate();
  await minimizeCompanion(page);
  await page.setViewportSize({ width: 1280, height: 900 });
  const leaks = unmockedCalls(page);
  const store = notebookStore([
    {
      ...notebookEntry('e1', 'il binario', 'the platform'),
      status: 'review',
      example: 'Il treno parte dal binario tre.',
      due_at: PAST,
    },
    { ...notebookEntry('e2', 'il biglietto', 'the ticket'), status: 'review', due_at: PAST },
    {
      ...notebookEntry('e3', 'in bocca al lupo', 'good luck'),
      kind: 'expression',
      status: 'mature',
      due_at: FUTURE,
    },
  ]);
  const created: EntryCreate[] = [];
  page.on('request', request => {
    if (request.method() === 'POST' && /\/language\/notebook$/.test(request.url()))
      created.push(request.postDataJSON());
  });
  await mockApi([
    idleNotificationStream,
    ...languageStoreRoutes(
      { learners: [learner(), learner({ language: 'es', variant: 'es-ES' })] },
      { queue: store.queue }
    ),
    workspaceRoute(() => null),
    ...store.routes,
    { url: /\/api\/v1\/language\/progress\?/, json: PROGRESS },
  ]);

  await page.goto('/en/dashboard/language');
  const area = page.getByRole('region', { name: LQ.title });
  await area.getByRole('tab', { name: LQ.tabs.notebook }).click();
  const notebook = area.getByRole('tabpanel', { name: LQ.tabs.notebook });
  const list = notebook.getByRole('list', { name: LQ.notebook.list });
  await expect(list.getByRole('listitem')).toHaveCount(3);
  await expect(notebook.getByText(count(LQ.notebook.count_other, 3))).toBeVisible();
  await expect(list.getByText('il binario', { exact: true })).toHaveAttribute('lang', 'it');
  await look(page, testInfo, 'notebook');

  // An expression of the person's own, added with its meaning and an example.
  await notebook.getByRole('button', { name: LQ.notebook.addEntry }).click();
  const form = page.getByRole('dialog', { name: LQ.notebook.addTitle });
  await form.getByRole('combobox', { name: LQ.notebook.kind }).selectOption('expression');
  await form
    .getByRole('textbox', { name: LQ.notebook.term.replace('{{language}}', LQ.names.it) })
    .fill('  Che ne dici?  ');
  await form.getByRole('textbox', { name: LQ.notebook.gloss }).fill('What do you say?');
  await form.getByRole('textbox', { name: LQ.notebook.example }).fill('Che ne dici di un caffè?');
  await look(page, testInfo, 'notebook-add');
  await form.getByRole('button', { name: LQ.notebook.add, exact: true }).click();
  await expect(form).toBeHidden();
  await expect(list.getByRole('listitem')).toHaveCount(4);
  expect(created).toEqual([
    {
      language: 'it',
      kind: 'expression',
      term: 'Che ne dici?',
      gloss: 'What do you say?',
      example: 'Che ne dici di un caffè?',
      note: '',
    },
  ]);

  // Found by its words, then the search let go.
  await notebook.getByRole('searchbox', { name: LQ.notebook.search }).fill('binario');
  await expect(notebook.getByText(count(LQ.notebook.found_one, 1))).toBeVisible();
  await expect(list.getByRole('listitem')).toHaveCount(1);
  await notebook.getByRole('button', { name: LQ.notebook.clearSearch }).click();
  await expect(list.getByRole('listitem')).toHaveCount(4);

  // A well-known expression set aside, an entry deleted after a question.
  const lupo = list.getByRole('listitem').filter({ hasText: 'in bocca al lupo' });
  await lupo
    .getByRole('button', {
      name: LQ.notebook.markKnown.replace('{{term}}', 'in bocca al lupo'),
    })
    .click();
  await expect(lupo.getByText(LQ.notebook.states.known, { exact: true })).toBeVisible();
  const added = list.getByRole('listitem').filter({ hasText: 'What do you say?' });
  await added
    .getByRole('button', { name: LQ.notebook.delete.replace('{{term}}', 'Che ne dici?') })
    .click();
  const question = page.getByRole('alertdialog');
  await expect(question).toContainText(LQ.notebook.deleteNotice);
  await question.getByRole('button', { name: LQ.notebook.deleteShort }).click();
  await expect(list.getByRole('listitem')).toHaveCount(3);

  // The review of what is due: a gap in the example first, then the word from its meaning.
  await notebook.getByRole('button', { name: count(LQ.notebook.review_other, 2) }).click();
  await expect(notebook.getByText(LQ.review.fillGap)).toBeVisible();
  await notebook.getByRole('textbox', { name: LQ.review.answer }).fill('binario');
  await notebook.getByRole('button', { name: LQ.review.check }).click();
  await expect(notebook.getByText(LQ.review.grades.exact, { exact: true })).toBeVisible();
  await look(page, testInfo, 'review-card');
  await notebook.getByRole('button', { name: LQ.review.next }).click();

  // Looking at the progress meanwhile leaves the review where it was.
  await area.getByRole('tab', { name: LQ.tabs.progress }).click();
  const progress = area.getByRole('tabpanel', { name: LQ.tabs.progress });
  await expect(progress.getByText('86%')).toBeVisible();
  await expect(progress.getByText(LQ.progress.level.up.replace('{{level}}', 'A2'))).toBeVisible();
  await look(page, testInfo, 'progress');
  await area.getByRole('tab', { name: LQ.tabs.notebook }).click();
  await expect(
    notebook.getByText(LQ.review.position.replace('{{index}}', '2').replace('{{count}}', '2'))
  ).toBeVisible();

  await notebook.getByRole('textbox', { name: LQ.review.answer }).fill('il biglietto');
  await notebook.getByRole('button', { name: LQ.review.check }).click();
  await notebook.getByRole('button', { name: LQ.review.finish }).click();
  await expect(notebook.getByText(count(LQ.review.done_other, 2))).toBeVisible();
  await notebook.getByRole('button', { name: LQ.review.back }).click();
  // Nothing is due any more: the notebook says so where the review was offered.
  await expect(notebook.getByRole('button', { name: LQ.notebook.nothingDue })).toBeVisible();

  // Another language opens its own notebook: what was searched in Italian stays behind.
  await notebook.getByRole('searchbox', { name: LQ.notebook.search }).fill('lupo');
  // The switcher shows each language's flag and level; its name says the language in words.
  await area
    .getByRole('group', { name: LQ.languages.label })
    .getByRole('button', { name: new RegExp(`^${LQ.names.es} · `) })
    .click();
  await expect(
    area
      .getByRole('tabpanel', { name: LQ.tabs.notebook })
      .getByRole('searchbox', { name: LQ.notebook.search })
  ).toHaveValue('');

  expect(store.reviews.map(({ rating, mode }) => ({ rating, mode }))).toEqual([
    { rating: 3, mode: 'cloze' },
    { rating: 3, mode: 'typing' },
  ]);
  expect(new Set(store.reviews.map(review => review.command_id)).size).toBe(2);
  expect(leaks).toEqual([]);
});

const DRILL: DrillSet = {
  title: 'Il passato prossimo',
  focus: 'the perfect tense with essere and avere',
  items: [
    {
      kind: 'cloze',
      prompt: 'Complete the sentence.',
      text: 'Ieri ___ andato al mercato.',
      choices: [],
      answers: ['sono'],
      explanation: 'Andare takes essere.',
      entry_id: null,
    },
    {
      kind: 'choice',
      prompt: 'Choose the auxiliary.',
      text: 'Noi ___ mangiato bene.',
      choices: ['abbiamo', 'siamo', 'avete'],
      answers: ['abbiamo'],
      explanation: 'Mangiare takes avere.',
      entry_id: null,
    },
    {
      kind: 'reorder',
      prompt: 'Put the words in order.',
      text: 'andato / sono / Ieri',
      choices: [],
      answers: ['Ieri sono andato'],
      explanation: 'The subject is implied; the verb comes first.',
      entry_id: null,
    },
    {
      kind: 'translate',
      prompt: 'Translate.',
      text: 'I went to the market.',
      choices: [],
      answers: ['Sono andato al mercato.'],
      explanation: '',
      entry_id: null,
    },
  ],
};

const ANSWERED: TrainingRun = {
  id: 'paid',
  attempt_id: languageAttempt().id,
  phase: 'closed',
  outcome: 'answered',
  revoked: false,
  usage_state: 'available',
  cost_eur: '0.002',
  decision_available: true,
  failure_code: null,
};

/** How the server grades what was sent: exact when accepted, a translation waits for the coach. */
function graded(answers: { index: number; text: string }[]) {
  return answers.map(({ index, text }) => {
    const item = DRILL.items[index];
    const grade =
      item.kind === 'translate' && text
        ? ('pending' as const)
        : item.answers.includes(text)
          ? ('exact' as const)
          : ('wrong' as const);
    return { index, given: text, grade, verdict: null, correction: '', explanation: '' };
  });
}

test('an exercise set is written on request, answered at once, graded, then corrected by the coach', async ({
  page,
  authenticate,
  mockApi,
}, testInfo) => {
  test.setTimeout(300_000);
  await authenticate();
  await minimizeCompanion(page);
  await page.setViewportSize({ width: 1280, height: 900 });
  const leaks = unmockedCalls(page);
  const due = [
    { ...notebookEntry('e1', 'il binario', 'the platform'), due_at: PAST },
    { ...notebookEntry('e2', 'la coincidenza', 'the connection'), due_at: PAST },
  ];
  let attempt: TrainingAttempt | null = null;
  const created: TrainingCreate[] = [];
  const runs: string[] = [];
  const sent: unknown[] = [];
  const id = languageAttempt().id;
  const endpoint = '**/api/v1/training/attempts/' + id;
  await mockApi([
    idleNotificationStream,
    ...languageStoreRoutes({ learners: [learner()] }, { queue: reviewQueue(due) }),
    workspaceRoute(() => attempt),
    {
      url: '**/api/v1/training/language/grants',
      method: 'POST',
      handler: route =>
        route.fulfill({
          json: {
            resource_id: id,
            grant: 'fixture',
            expires_at: suiteIso(60000),
          },
        }),
    },
    {
      url: '**/api/v1/training/language/attempts',
      method: 'POST',
      handler: route => {
        const request: TrainingCreate = route.request().postDataJSON();
        created.push(request);
        attempt = languageAttempt({ preparation: request.preparation, modality: request.modality });
        return route.fulfill({ json: receipt(attempt, request.command_id) });
      },
    },
    { url: endpoint, handler: route => route.fulfill({ json: attempt }) },
    {
      url: endpoint + '/controls',
      method: 'POST',
      handler: route => {
        const request: TrainingControl = route.request().postDataJSON();
        if (!attempt) return route.fulfill({ status: 404 });
        const phases = { start: 'practising', stop: 'review', close: 'closed' } as const;
        if (request.action === 'start' || request.action === 'stop' || request.action === 'close')
          attempt.phase = phases[request.action];
        attempt.revision++;
        return route.fulfill({ json: receipt(attempt, request.command_id) });
      },
    },
    {
      url: endpoint + '/drill-answers',
      method: 'POST',
      handler: route => {
        const request = route.request().postDataJSON();
        if (!attempt) return route.fulfill({ status: 404 });
        expect(request.revision).toBe(attempt.revision);
        sent.push(request.answers);
        attempt.drill_answers = graded(request.answers);
        attempt.phase = 'review';
        attempt.revision++;
        return route.fulfill({ json: receipt(attempt, request.command_id) });
      },
    },
    {
      url: endpoint + '/runs',
      method: 'POST',
      handler: route => {
        const request: TrainingRunRequest = route.request().postDataJSON();
        if (!attempt) return route.fulfill({ status: 404 });
        expect(request.revision).toBe(attempt.revision);
        runs.push(request.purpose);
        attempt.revision++;
        if (request.purpose === 'prepare') attempt.drill = DRILL;
        if (request.purpose === 'feedback')
          attempt.drill_answers = (attempt.drill_answers ?? []).map(answer =>
            answer.grade === 'pending'
              ? {
                  ...answer,
                  verdict: 'partial' as const,
                  correction: 'Sono andato al mercato.',
                  explanation: 'To the market: al, from a + il.',
                }
              : answer
          );
        return route.fulfill({ json: receipt(attempt, request.command_id) });
      },
    },
    { url: '**/api/v1/training/commands/*/run', json: ANSWERED },
  ]);

  await page.goto('/en/dashboard/language');
  const area = page.getByRole('region', { name: LQ.title });

  // Prepared for free: what to work on, the words due brought back.
  await area.getByRole('button', { name: new RegExp(LQ.catalogue.drill.title) }).click();
  await area.getByRole('textbox', { name: LQ.prepare.focus }).fill('  Il passato prossimo ');
  await expect(
    area.getByRole('checkbox', { name: count(LQ.prepare.withDue_other, 2) })
  ).toBeChecked();
  await look(page, testInfo, 'prepare-drill');
  await area.getByRole('button', { name: LQ.prepare.create }).click();
  await expect(area.getByRole('button', { name: LQ.prepare.drillCard })).toBeVisible();
  expect(created).toHaveLength(1);
  expect(created[0].modality).toBe('written');
  expect(created[0].preparation.title).toBe(
    LQ.prepare.drillTitle.replace('{{focus}}', 'Il passato prossimo')
  );
  expect(created[0].preparation.immersion).toEqual(
    expect.objectContaining({
      activity: 'drill',
      focus: 'Il passato prossimo',
      review_targets: due.map(entry => ({
        entry_id: entry.id,
        term: entry.term,
        gloss: entry.gloss,
      })),
    })
  );

  // The set is written on request, then read before it starts.
  expect(runs).toEqual([]);
  await area.getByRole('button', { name: LQ.prepare.drillCard }).click();
  const contents = area.getByRole('list', { name: LQ.drill.contents });
  await expect(contents.getByRole('listitem')).toHaveCount(4);
  await look(page, testInfo, 'drill-ready');
  await area.getByRole('button', { name: LQ.controls.startDrill }).click();

  // Answered item by item, sent at once.
  const answer = (number: number) =>
    area.getByLabel(LQ.drill.answer.replace('{{number}}', String(number)), { exact: true });
  await answer(1).fill('sono');
  await area.getByRole('radio', { name: 'siamo' }).check();
  const words = area.getByRole('group', { name: LQ.drill.words });
  for (const word of ['Ieri', 'sono', 'andato'])
    await words.getByRole('button', { name: word, exact: true }).click();
  await expect(answer(3)).toHaveValue('Ieri sono andato');
  await answer(4).fill('Sono andato a mercato');
  await look(page, testInfo, 'drill-answering');
  await area.getByRole('button', { name: LQ.drill.submit }).click();

  // Graded at once: what was right, what was missed, what waits for the coach.
  const tally = area.getByRole('list', { name: LQ.drill.tally });
  await expect(tally.getByRole('listitem')).toHaveText([
    count(LQ.drill.outcomes.right_other, 2),
    count(LQ.drill.outcomes.wrong_one, 1),
    count(LQ.drill.outcomes.awaiting_one, 1),
  ]);
  await look(page, testInfo, 'drill-results');
  await area.getByRole('button', { name: LQ.drill.gradeTranslations }).click();
  await expect(tally.getByRole('listitem')).toHaveText([
    count(LQ.drill.outcomes.right_other, 2),
    count(LQ.drill.outcomes.nearly_one, 1),
    count(LQ.drill.outcomes.wrong_one, 1),
  ]);
  await expect(area.getByText('To the market: al, from a + il.')).toBeVisible();
  await expect(area.getByRole('button', { name: LQ.drill.gradeTranslations })).toHaveCount(0);
  await look(page, testInfo, 'drill-corrected');
  await area.getByRole('button', { name: LQ.debrief.close }).click();
  await expect(area.getByRole('button', { name: LQ.debrief.close })).toHaveCount(0);

  expect(sent).toEqual([
    [
      { index: 0, text: 'sono' },
      { index: 1, text: 'siamo' },
      { index: 2, text: 'Ieri sono andato' },
      { index: 3, text: 'Sono andato a mercato' },
    ],
  ]);
  expect(runs).toEqual(['prepare', 'feedback']);
  expect(leaks).toEqual([]);
});
