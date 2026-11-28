import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import type { ComponentProps } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const { get, post, patch, remove, toast } = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  patch: vi.fn(),
  remove: vi.fn(),
  toast: { success: vi.fn(), info: vi.fn() },
}));
vi.mock('@/lib/api-client', async importOriginal => {
  const original = await importOriginal<typeof import('@/lib/api-client')>();
  return { ...original, default: { get, post, patch, delete: remove } };
});
vi.mock('sonner', () => ({ toast }));
vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({
    t: (key: string, vars?: Record<string, unknown>) => {
      if (vars && 'count' in vars) return `${key}:${String(vars.count)}`;
      return vars && 'date' in vars ? `${key}:${String(vars.date)}` : key;
    },
    i18n: { exists: (key: string) => key.endsWith('language_notebook_full') },
  }),
}));
import { ApiError } from '@/lib/api-client';
import type { LanguageLearner, NotebookEntry, NotebookPage } from '@/types/language';
import { LanguageNotebook } from '../LanguageNotebook';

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
const NOW = Date.parse('2026-11-19T12:00:00Z');

function entry(id: string, overrides: Partial<NotebookEntry> = {}): NotebookEntry {
  return {
    id,
    language: 'it',
    kind: 'word',
    term: `parola ${id}`,
    gloss: `mot ${id}`,
    example: '',
    note: '',
    origin: 'debrief',
    source_attempt_id: null,
    status: 'learning',
    due_at: '2026-11-19T08:00:00Z',
    last_review_at: null,
    reps: 1,
    lapses: 0,
    revision: 2,
    created_at: '2026-11-18T08:00:00Z',
    ...overrides,
  };
}

function page(items: NotebookEntry[], total = items.length): NotebookPage {
  return {
    items,
    total,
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
}

type Props = ComponentProps<typeof LanguageNotebook>;

function show(overrides: Partial<Props> = {}) {
  const props: Props = {
    lng: 'fr',
    learner: LEARNER,
    timezone: 'Europe/Rome',
    now: NOW,
    dueTotal: 3,
    onReview: vi.fn(),
    onChanged: vi.fn().mockResolvedValue(undefined),
    ...overrides,
  };
  render(<LanguageNotebook {...props} />);
  return props;
}

function row(term: string): HTMLElement {
  const item = screen.getByText(term).closest('li');
  if (!item) throw new Error(`no row for ${term}`);
  return item;
}

beforeEach(() => {
  vi.resetAllMocks();
  get.mockResolvedValue(
    page([
      entry('e1', { example: 'Dal binario tre.', note: 'Masculin.' }),
      entry('e2', { status: 'known', due_at: '2026-12-01T08:00:00Z' }),
    ])
  );
});

describe('the notebook', () => {
  it('lists each entry with its words in their languages, its memory and when it comes back', async () => {
    show();

    expect(await screen.findByText('parola e1')).toHaveAttribute('lang', 'it');
    expect(screen.getByText('— mot e1')).toHaveAttribute('lang', 'fr');
    expect(screen.getByText('Dal binario tre.')).toHaveAttribute('lang', 'it');
    expect(screen.getByText('Masculin.')).toHaveAttribute('lang', 'fr');
    expect(
      within(row('parola e1')).getByText('languageQuarter.notebook.dueNow')
    ).toBeInTheDocument();
    expect(
      within(row('parola e2')).getByText('languageQuarter.notebook.setAside')
    ).toBeInTheDocument();
    expect(
      within(row('parola e2')).getByText('languageQuarter.notebook.states.known')
    ).toBeInTheDocument();
  });

  it("says the day an entry comes back in the person's own timezone", async () => {
    const due = '2026-12-01T12:00:00Z';
    get.mockResolvedValue(page([entry('e3', { status: 'review', due_at: due })]));
    show({ timezone: 'Pacific/Kiritimati' });
    const there = new Intl.DateTimeFormat('fr-FR', {
      dateStyle: 'medium',
      timeZone: 'Pacific/Kiritimati',
    }).format(new Date(due));

    // Already the next day there: the browser's own day would say the wrong one.
    expect(there).not.toBe(
      new Intl.DateTimeFormat('fr-FR', { dateStyle: 'medium', timeZone: 'UTC' }).format(
        new Date(due)
      )
    );
    expect(await screen.findByText(`languageQuarter.notebook.next:${there}`)).toBeInTheDocument();
  });

  it('brings an entry set aside back into the reviews, at the revision it was read', async () => {
    post.mockResolvedValueOnce(entry('e2', { status: 'review', revision: 3 }));
    show();
    await screen.findByText('parola e2');

    expect(
      within(row('parola e2')).queryByRole('button', { name: 'languageQuarter.notebook.markKnown' })
    ).toBeNull();
    fireEvent.click(
      within(row('parola e2')).getByRole('button', { name: 'languageQuarter.notebook.again' })
    );

    await waitFor(() =>
      expect(post).toHaveBeenCalledWith(
        '/language/notebook/e2/known',
        { revision: 2, known: false },
        expect.anything()
      )
    );
  });

  it('finds an entry by its words, and says when a search matched nothing', async () => {
    get.mockResolvedValue(page([]));
    show();
    expect(await screen.findByText('languageQuarter.notebook.empty')).toBeInTheDocument();

    fireEvent.change(screen.getByRole('searchbox', { name: 'languageQuarter.notebook.search' }), {
      target: { value: 'treno' },
    });

    expect(await screen.findByText('languageQuarter.notebook.noMatch')).toBeInTheDocument();
    expect(screen.getByText('languageQuarter.notebook.found:0')).toBeInTheDocument();
  });

  it('turns the page from the server total, the selection left on the page it was made', async () => {
    get.mockResolvedValue(page([entry('e1'), entry('e2')], 45));
    show();
    await screen.findByText('parola e1');
    fireEvent.click(within(row('parola e1')).getByRole('checkbox'));
    expect(
      screen.getByRole('region', { name: 'languageQuarter.notebook.selection' })
    ).toBeInTheDocument();

    const pages = screen.getByRole('navigation');
    fireEvent.click(within(pages).getAllByRole('button')[1]);

    await waitFor(() =>
      expect(get).toHaveBeenLastCalledWith(
        '/language/notebook',
        expect.objectContaining({ params: expect.objectContaining({ offset: 30 }) })
      )
    );
    expect(screen.queryByRole('region', { name: 'languageQuarter.notebook.selection' })).toBeNull();
  });

  it('offers no pages for a notebook that holds on one', async () => {
    show();
    await screen.findByText('parola e1');

    expect(screen.queryByRole('navigation')).toBeNull();
  });

  it('narrows to a kind, from the first page', async () => {
    show();
    await screen.findByText('parola e1');

    fireEvent.click(
      screen.getByRole('button', { name: 'languageQuarter.notebook.kinds.expression' })
    );

    await waitFor(() =>
      expect(get).toHaveBeenLastCalledWith(
        '/language/notebook',
        expect.objectContaining({
          params: expect.objectContaining({ kind: 'expression', offset: 0 }),
        })
      )
    );
  });

  it('adds an entry by hand, held to the published bounds, and closes once saved', async () => {
    post.mockResolvedValueOnce(entry('e3'));
    const props = show();
    await screen.findByText('parola e1');

    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.notebook.addEntry' }));
    const dialog = await screen.findByRole('dialog');
    const term = within(dialog).getByRole('textbox', { name: 'languageQuarter.notebook.term' });
    expect(term).toHaveAttribute('maxLength', '200');
    expect(term).toHaveAttribute('lang', 'it');
    fireEvent.change(term, { target: { value: '  il treno ' } });
    fireEvent.change(
      within(dialog).getByRole('textbox', { name: 'languageQuarter.notebook.gloss' }),
      {
        target: { value: 'le train' },
      }
    );
    fireEvent.click(within(dialog).getByRole('button', { name: 'languageQuarter.notebook.add' }));

    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(post).toHaveBeenCalledWith(
      '/language/notebook',
      { kind: 'word', term: 'il treno', gloss: 'le train', example: '', note: '', language: 'it' },
      expect.anything()
    );
    expect(props.onChanged).toHaveBeenCalled();
  });

  it('keeps the dialog and its words when the notebook is full, saying why', async () => {
    post.mockRejectedValueOnce(
      new ApiError('full', 409, { detail: { error_code: 'language_notebook_full' } })
    );
    show();
    await screen.findByText('parola e1');

    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.notebook.addEntry' }));
    const dialog = await screen.findByRole('dialog');
    fireEvent.change(
      within(dialog).getByRole('textbox', { name: 'languageQuarter.notebook.term' }),
      {
        target: { value: 'il treno' },
      }
    );
    fireEvent.change(
      within(dialog).getByRole('textbox', { name: 'languageQuarter.notebook.gloss' }),
      {
        target: { value: 'le train' },
      }
    );
    fireEvent.click(within(dialog).getByRole('button', { name: 'languageQuarter.notebook.add' }));

    expect(await within(dialog).findByRole('alert')).toHaveTextContent(
      'languageQuarter.errors.language_notebook_full'
    );
    expect(
      within(dialog).getByRole('textbox', { name: 'languageQuarter.notebook.term' })
    ).toHaveValue('il treno');
  });

  it('changes an entry at the revision it was read', async () => {
    patch.mockResolvedValueOnce(entry('e1', { gloss: 'quai', revision: 3 }));
    show();
    await screen.findByText('parola e1');

    fireEvent.click(
      within(row('parola e1')).getByRole('button', { name: 'languageQuarter.notebook.edit' })
    );
    const dialog = await screen.findByRole('dialog');
    const gloss = within(dialog).getByRole('textbox', { name: 'languageQuarter.notebook.gloss' });
    expect(gloss).toHaveValue('mot e1');
    fireEvent.change(gloss, { target: { value: 'quai' } });
    fireEvent.click(within(dialog).getByRole('button', { name: 'languageQuarter.notebook.save' }));

    await waitFor(() =>
      expect(patch).toHaveBeenCalledWith(
        '/language/notebook/e1',
        expect.objectContaining({ gloss: 'quai', revision: 2 }),
        expect.anything()
      )
    );
  });

  it('removes an entry only once the person confirms', async () => {
    remove.mockResolvedValueOnce(undefined);
    show();
    await screen.findByText('parola e1');

    fireEvent.click(
      within(row('parola e1')).getByRole('button', { name: 'languageQuarter.notebook.delete' })
    );
    // Dismissed, the question removes nothing.
    fireEvent.keyDown(await screen.findByRole('alertdialog'), { key: 'Escape' });
    await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
    expect(remove).not.toHaveBeenCalled();

    fireEvent.click(
      within(row('parola e1')).getByRole('button', { name: 'languageQuarter.notebook.delete' })
    );
    const confirmation = await screen.findByRole('alertdialog');
    fireEvent.click(
      within(confirmation).getByRole('button', { name: 'languageQuarter.notebook.deleteShort' })
    );

    await waitFor(() =>
      expect(remove).toHaveBeenCalledWith(
        '/language/notebook/e1',
        expect.objectContaining({ body: JSON.stringify({ revision: 2 }) })
      )
    );
  });

  it('removes a selection at once and says what was left', async () => {
    post.mockResolvedValueOnce({ deleted: ['e1'], skipped: [{ id: 'e2', code: 'not_found' }] });
    show();
    await screen.findByText('parola e1');

    fireEvent.click(within(row('parola e1')).getByRole('checkbox'));
    fireEvent.click(within(row('parola e2')).getByRole('checkbox'));
    const deleteSelected = () =>
      fireEvent.click(
        screen.getByRole('button', { name: 'languageQuarter.notebook.deleteSelected' })
      );
    // Dismissed, the question removes nothing.
    deleteSelected();
    fireEvent.keyDown(await screen.findByRole('alertdialog'), { key: 'Escape' });
    await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
    expect(post).not.toHaveBeenCalled();

    deleteSelected();
    const confirmation = await screen.findByRole('alertdialog');
    fireEvent.click(
      within(confirmation).getByRole('button', { name: 'languageQuarter.notebook.deleteSelected' })
    );

    await waitFor(() =>
      expect(post).toHaveBeenCalledWith(
        '/language/notebook/bulk-delete',
        {
          items: [
            { id: 'e1', revision: 2 },
            { id: 'e2', revision: 2 },
          ],
        },
        expect.anything()
      )
    );
    expect(toast.success).toHaveBeenCalledWith('languageQuarter.notebook.bulk.deleted:1');
    expect(toast.info).toHaveBeenCalled();
    // Answered, the selection is let go: what is left on the page is not chosen again.
    await waitFor(() =>
      expect(
        screen.queryByRole('region', { name: 'languageQuarter.notebook.selection' })
      ).toBeNull()
    );
  });

  it('opens a review only when something is due, saying why not otherwise', async () => {
    const quiet = show({ dueTotal: 0 });
    await screen.findByText('parola e1');
    const review = screen.getByRole('button', { name: 'languageQuarter.notebook.nothingDue' });

    expect(review).toHaveAttribute('aria-disabled', 'true');
    fireEvent.click(review);
    expect(quiet.onReview).not.toHaveBeenCalled();
    expect(toast.info).toHaveBeenCalledWith('languageQuarter.notebook.nothingDueHint');

    cleanup();
    const due = show({ dueTotal: 3 });
    await screen.findByText('parola e1');
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.notebook.review:3' }));
    });
    expect(due.onReview).toHaveBeenCalledOnce();
  });

  it('says why it is empty: nothing kept yet, or nothing matching', async () => {
    get.mockResolvedValue(page([]));
    show();

    expect(await screen.findByText('languageQuarter.notebook.empty')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'languageQuarter.notebook.states.mature' }));
    expect(await screen.findByText('languageQuarter.notebook.noMatch')).toBeInTheDocument();
  });
});
