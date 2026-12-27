/**
 * ResidentNotebookSettings — the notebook of the model that lives in an account, read from
 * that account's own settings (spec 2026-12-22).
 *
 * What the page owes its reader: every note under the number the model knows it by, word for
 * word, how full the notebook is, and nothing to write with — the model alone does. The hook,
 * the schema and the English sentences are the real ones: only the API client is replaced.
 */

import { createInstance } from 'i18next';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import en from '../../../../locales/en/translation.json';
import { renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';

const language = createInstance();
await language.init({ lng: 'en', resources: { en: { translation: en } } });
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: language.t, i18n: language }) }));
vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({ t: language.t, i18n: language }),
}));

const { get } = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock('@/lib/api-client', async importOriginal => ({
  ...(await importOriginal<typeof import('@/lib/api-client')>()),
  default: { get },
}));
vi.mock('@/lib/logger', () => ({
  logger: { error: vi.fn(), warn: vi.fn(), info: vi.fn(), debug: vi.fn() },
}));

import { ApiError } from '@/lib/api-client';
import ResidentNotebookSettings from '../ResidentNotebookSettings';

const SAID = en.settings.resident_notebook;
const said = (key: string, values: Record<string, unknown>) =>
  language.t(`settings.resident_notebook.${key}`, values);

const render = () => renderWithProviders(<ResidentNotebookSettings lng="en" />);

beforeEach(() => {
  vi.clearAllMocks();
});

describe('ResidentNotebookSettings', () => {
  it('shows every note under its own number, word for word', async () => {
    get.mockResolvedValue({
      notes: [
        { number: 1, text: 'Ada prefers mornings.\nNever call before nine.' },
        { number: 2, text: '<b>not markup</b> and **not Markdown**' },
      ],
      size: 1240,
      limit: 8000,
    });
    render();
    const list = await screen.findByRole('list', { name: SAID.title });
    const notes = within(list).getAllByRole<HTMLLIElement>('listitem');
    expect(notes.map(note => note.value)).toEqual([1, 2]);
    expect(notes[0].textContent).toBe('Ada prefers mornings.\nNever call before nine.');
    expect(notes[1].textContent).toBe('<b>not markup</b> and **not Markdown**');
    expect(screen.getByText(said('size', { size: '1,240', limit: '8,000' }))).toBeInTheDocument();
    expect(get.mock.calls.map(([asked]) => asked)).toEqual(['/residents/me/notebook']);
  });

  it('offers nothing to write with', async () => {
    get.mockResolvedValue({ notes: [{ number: 1, text: 'A note' }], size: 6, limit: 8000 });
    render();
    await screen.findByText('A note');
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
    expect(screen.queryByRole('button')).not.toBeInTheDocument();
  });

  it('says that nothing is written yet', async () => {
    get.mockResolvedValue({ notes: [], size: 0, limit: 8000 });
    render();
    expect(await screen.findByText(SAID.empty)).toBeInTheDocument();
    expect(screen.queryByRole('list')).not.toBeInTheDocument();
  });

  it('announces its reading, claiming nothing meanwhile', async () => {
    get.mockReturnValue(new Promise(() => {}));
    render();
    expect(screen.getByRole('status')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: SAID.title })).toBeInTheDocument();
    expect(screen.queryByText(SAID.empty)).not.toBeInTheDocument();
  });

  it('says that it could not be read, and reads it again', async () => {
    get.mockRejectedValueOnce(new ApiError('boom', 500));
    get.mockResolvedValue({ notes: [{ number: 1, text: 'A note' }], size: 6, limit: 8000 });
    const { user } = render();
    expect(await screen.findByText(SAID.load_error)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: en.common.retry }));
    expect(await screen.findByText('A note')).toBeInTheDocument();
    expect(screen.queryByText(SAID.load_error)).not.toBeInTheDocument();
  });

  it('renders nothing for an account no model lives in any more', async () => {
    // Nothing to retry: the pane says that the section is not there.
    get.mockRejectedValue(new ApiError('Not Found', 404));
    const { container } = render();
    await waitFor(() => expect(container).toBeEmptyDOMElement());
  });
});
