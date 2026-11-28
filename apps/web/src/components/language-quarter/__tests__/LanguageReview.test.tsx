import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const { get, post } = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock('@/lib/api-client', async importOriginal => {
  const original = await importOriginal<typeof import('@/lib/api-client')>();
  return { ...original, default: { get, post } };
});
vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({
    t: (key: string, vars?: Record<string, unknown>) =>
      vars && 'count' in vars ? `${key}:${String(vars.count)}` : key,
    i18n: { exists: () => false },
  }),
}));
import type { LanguageLearner, NotebookEntry, ReviewQueue, ReviewRequest } from '@/types/language';
import { LanguageReview } from '../LanguageReview';

afterEach(cleanup);

const LEARNER: LanguageLearner = {
  language: 'it',
  level: 'A2',
  explanation_language: 'fr',
  variant: 'it-IT',
  goals: '',
  revision: 1,
  created_at: '2026-11-19T10:00:00Z',
  practised_at: null,
};

function card(id: string, overrides: Partial<NotebookEntry>): NotebookEntry {
  return {
    id,
    language: 'it',
    kind: 'word',
    term: id,
    gloss: `gloss ${id}`,
    example: '',
    note: '',
    origin: 'debrief',
    source_attempt_id: null,
    status: 'review',
    due_at: '2026-11-19T08:00:00Z',
    last_review_at: '2026-11-12T08:00:00Z',
    reps: 3,
    lapses: 0,
    revision: 1,
    created_at: '2026-11-01T08:00:00Z',
    ...overrides,
  };
}

// One card per mode, in review order: a gap, a meaning to write, a choice, a card to recall.
const QUEUE: ReviewQueue = {
  language: 'it',
  due_total: 4,
  new_total: 0,
  new_allowance: 15,
  items: [
    card('il binario', { example: 'Il treno parte dal binario tre.', gloss: 'le quai' }),
    card('la stazione', { gloss: 'la gare' }),
    card('il biglietto', { status: 'learning', gloss: 'le billet' }),
    card('Il condizionale', { kind: 'grammar', gloss: 'Pour demander poliment.' }),
  ],
};

/** What each review sent, in order: its address and its body. */
let filed: { url: string; body: ReviewRequest }[] = [];

function sent(): ReviewRequest[] {
  return filed.map(item => item.body);
}

function answer(text: string) {
  fireEvent.change(screen.getByRole('textbox', { name: 'languageQuarter.review.answer' }), {
    target: { value: text },
  });
  fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.review.check' }));
}

async function next() {
  const forward = await screen.findByRole('button', {
    name: /languageQuarter\.review\.(next|finish)/,
  });
  await waitFor(() => expect(forward).not.toHaveAttribute('aria-busy', 'true'));
  fireEvent.click(forward);
}

beforeEach(() => {
  vi.resetAllMocks();
  filed = [];
  get.mockResolvedValue(QUEUE);
  post.mockImplementation(async (url: string, body: ReviewRequest) => {
    filed.push({ url, body });
    return { entry: QUEUE.items[0], replayed: false };
  });
});

describe('a review', () => {
  it('asks each card by how well it is known, files each one, and sums them up', async () => {
    const onDone = vi.fn();
    render(<LanguageReview lng="fr" learner={LEARNER} onDone={onDone} />);

    // A learned word with an example: its gap, graded like the server grades it.
    expect(await screen.findByText(/Il treno parte dal/)).toHaveAttribute('lang', 'it');
    // The gap is named in the reader's language, not read with the practised language's voice.
    expect(screen.getByText('languageQuarter.review.gap')).toHaveAttribute('lang', 'fr');
    answer('Binario');
    expect(await screen.findByText('languageQuarter.review.grades.exact')).toBeInTheDocument();
    await next();

    // The next learned word: its meaning, to write.
    expect(screen.getByText('la gare')).toHaveAttribute('lang', 'fr');
    answer('il treno');
    expect(await screen.findByText('languageQuarter.review.grades.wrong')).toBeInTheDocument();
    await next();

    // A word still being learned: recognised among the others.
    fireEvent.click(screen.getByRole('button', { name: 'il biglietto' }));
    await next();

    // A grammar point: recalled, then graded by the person.
    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.review.show' }));
    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.review.ratings.4' }));
    await next();

    expect(sent().map(request => [request.mode, request.rating])).toEqual([
      ['cloze', 3],
      ['typing', 1],
      ['choice', 3],
      ['flashcard', 4],
    ]);
    expect(filed.map(item => item.url)).toEqual([
      '/language/notebook/il binario/reviews',
      '/language/notebook/la stazione/reviews',
      '/language/notebook/il biglietto/reviews',
      '/language/notebook/Il condizionale/reviews',
    ]);
    expect(new Set(sent().map(request => request.command_id)).size).toBe(4);
    expect(screen.getByRole('status')).toHaveTextContent('languageQuarter.review.done:4');
    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.review.back' }));
    expect(onDone).toHaveBeenCalledOnce();
  });

  it('hands the focus to the way on once a card is answered', async () => {
    render(<LanguageReview lng="fr" learner={LEARNER} onDone={vi.fn()} />);
    await screen.findByText(/Il treno parte dal/);

    answer('binario');

    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'languageQuarter.review.next' })).toHaveFocus()
    );
  });

  it('files a card lost on the way again under the same command, and holds it until then', async () => {
    post.mockImplementationOnce(async (url: string, body: ReviewRequest) => {
      filed.push({ url, body });
      throw new TypeError('Failed to fetch');
    });
    render(<LanguageReview lng="fr" learner={LEARNER} onDone={vi.fn()} />);
    await screen.findByText(/Il treno parte dal/);

    answer('binario');
    expect(await screen.findByRole('alert')).toHaveTextContent('languageQuarter.review.unfiled');
    const forward = screen.getByRole('button', { name: 'languageQuarter.review.next' });
    expect(forward).toHaveAttribute('aria-disabled', 'true');
    fireEvent.click(forward);
    expect(screen.queryByText('la gare')).toBeNull();

    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.errors.retry' }));
    await waitFor(() => expect(screen.queryByRole('alert')).toBeNull());
    expect(sent()[1].command_id).toBe(sent()[0].command_id);
    await next();
    expect(screen.getByText('la gare')).toBeInTheDocument();
  });

  it('reads a failed queue once on request, then hands the keyboard to the review heading', async () => {
    // An empty queue: no card takes the keyboard for itself, the recovery must hand it on.
    const second = Promise.withResolvers<ReviewQueue>();
    let reads = 0;
    get.mockImplementation(async (url: string) => {
      if (!url.includes('review-queue')) return QUEUE;
      reads += 1;
      if (reads === 1) throw new Error('offline');
      return second.promise;
    });
    render(<LanguageReview lng="fr" learner={LEARNER} onDone={vi.fn()} />);
    const retry = await screen.findByRole('button', { name: 'languageQuarter.errors.retry' });
    retry.focus();
    fireEvent.click(retry);

    // Busy, never removed: the pressed Retry keeps the keyboard and refuses a second read.
    expect(retry).toHaveAttribute('aria-busy', 'true');
    expect(retry).toHaveFocus();
    fireEvent.click(retry);
    expect(reads).toBe(2);

    await act(async () => second.resolve({ ...QUEUE, due_total: 0, items: [] }));
    expect(await screen.findByText('languageQuarter.review.nothing')).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByRole('heading', { name: 'languageQuarter.review.title' })).toHaveFocus()
    );
  });

  it('says there is nothing to review, with the way back', async () => {
    get.mockResolvedValue({ ...QUEUE, due_total: 0, items: [] });
    const onDone = vi.fn();
    render(<LanguageReview lng="fr" learner={LEARNER} onDone={onDone} />);

    fireEvent.click(await screen.findByRole('button', { name: 'languageQuarter.review.back' }));
    expect(onDone).toHaveBeenCalledOnce();
    expect(screen.getByText('languageQuarter.review.nothing')).toBeInTheDocument();
  });
});
