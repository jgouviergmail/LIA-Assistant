/**
 * The library's two doors, a blank document and an imported file, say why they were refused.
 *
 * Every failure used to read « Couldn't open the document. Check its format and encoding. »,
 * a library at its document ceiling and a blank document included, and offered to try again a
 * request bound to be refused again. A refusal now names its cause; « Try again » is offered
 * only where trying again can succeed, and resends the same request.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { emulateChromeBlur } from '@/__tests__/chrome-focus';
import {
  act,
  fireEvent,
  renderWithProviders,
  screen,
  waitFor,
  within,
} from '@/__tests__/test-utils';
import { authenticatedSession } from '@/__tests__/auth-fixture';
import type { WritingLifecycleAction } from '@/hooks/useWritingLifecycle';
import type { Language } from '@/i18n/settings';
import { ApiError } from '@/lib/api-client';
import type { WritingCreate, WritingDocument, WritingPage, WritingSnapshot } from '@/types/writing';
import type { WritingImportPick } from '../WritingImportPickers';

vi.mock('@/i18n/client', async () => {
  const { createInstance } = await import('i18next');
  const translation = (await import('../../../../locales/en/translation.json')).default;
  const i18n = createInstance();
  await i18n.init({ lng: 'en', resources: { en: { translation } } });
  return { useTranslation: () => ({ t: i18n.t.bind(i18n) }) };
});
import en from '../../../../locales/en/translation.json';
import { WritingLibrary } from '../WritingLibrary';

const create = vi.hoisted(() =>
  vi.fn<(endpoint: string, body: WritingCreate) => Promise<WritingSnapshot | undefined>>()
);
const upload = vi.hoisted(() =>
  vi.fn<(endpoint: string, body: FormData) => Promise<WritingSnapshot | undefined>>()
);
const copy = vi.hoisted(() =>
  vi.fn<
    (
      endpoint: string,
      body: Readonly<Record<string, string>>
    ) => Promise<WritingSnapshot | undefined>
  >()
);
/** What the library's read says at an offset: as `useApiQuery`, a failure keeps the last answer. */
interface PageRead {
  data: WritingPage | undefined;
  loading: boolean;
  error?: Error;
}
/** The page the library reads at an offset: none by default, as before a first answer. */
const library = vi.hoisted(() => ({
  pageAt: (offset: number): PageRead => {
    void offset;
    return { data: undefined, loading: false };
  },
  /** The current request read again (a Retry, a pager pressed toward the page that failed). */
  refetch: vi.fn<() => Promise<void>>(),
}));
vi.mock('@/hooks/useWriting', async importOriginal => ({
  ...(await importOriginal<typeof import('@/hooks/useWriting')>()),
  useWritingLibrary: (_archived: boolean, offset: number) => ({
    page: { error: null, ...library.pageAt(offset), refreshing: false, refetch: library.refetch },
    create,
    upload,
    copy,
  }),
}));
// The pickers read their sources (their own tests); here, what the library does with ONE pick.
const picked = vi.hoisted(() => ({ next: null as WritingImportPick | null }));
vi.mock('@/components/writing/WritingImportPickers', () => {
  function Picker(props: {
    open: boolean;
    onOpenChange: (open: boolean) => void;
    onPick: (pick: WritingImportPick) => void;
    name: string;
  }) {
    if (!props.open) return null;
    return (
      <div role="dialog" aria-label={props.name}>
        <button
          type="button"
          onClick={() => {
            props.onOpenChange(false);
            if (picked.next) props.onPick(picked.next);
          }}
        >
          Pick
        </button>
      </div>
    );
  }
  return {
    WritingKnowledgePicker: (props: Omit<Parameters<typeof Picker>[0], 'name'>) => (
      <Picker {...props} name="knowledge picker" />
    ),
    WritingDrivePicker: (props: Omit<Parameters<typeof Picker>[0], 'name'>) => (
      <Picker {...props} name="drive picker" />
    ),
  };
});
// A lifecycle act settles every document it is given, once its answer comes.
vi.mock('@/hooks/useWritingLifecycle', async () => {
  const { useState } = await import('react');
  return {
    useWritingLifecycle: (_lng: Language, _owner: string, onBusy?: (busy: boolean) => void) => {
      const [busy, setBusy] = useState(false);
      return {
        busy,
        run: async (_action: WritingLifecycleAction, documents: readonly WritingDocument[]) => {
          setBusy(true);
          onBusy?.(true);
          await Promise.resolve();
          setBusy(false);
          onBusy?.(false);
          return { completed: documents.map(doc => ({ id: doc.id })), failed: [], refusal: null };
        },
      };
    },
  };
});
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => authenticatedSession('owner') }));
vi.mock('@/hooks/useApplicationAccountLifetime', () => ({
  useApplicationAccountLifetime: () => ({ isCurrent: () => true }),
}));
const WRITING = { writing_enabled: true, writing_docx_enabled: true };
const appConfig = vi.hoisted(() => ({ features: {} as Record<string, boolean> }));
vi.mock('@/hooks/useAppConfig', () => ({
  useAppConfig: () => ({ config: appConfig, loading: false, error: null }),
}));
const navigation = vi.hoisted(() => ({ push: vi.fn<(href: string) => void>() }));
vi.mock('next/navigation', () => ({
  useRouter: () => ({ push: navigation.push, replace: vi.fn() }),
  usePathname: () => '/',
  useSearchParams: () => new URLSearchParams(),
}));

const draft: WritingSnapshot = {
  document: {
    id: '0a023551-fa03-4cd8-ba25-53bed38500a8',
    title: 'Notes',
    format: 'md',
    revision: 1,
    created_at: '2026-11-26T08:00:00Z',
    updated_at: '2026-11-26T08:00:00Z',
    archived: false,
    has_original: false,
  },
  text: '',
};

function refused(code: string, status: number): ApiError {
  return new ApiError(code, status, { detail: { error_code: code } });
}

function importInput(): HTMLInputElement {
  const input = document.querySelector<HTMLInputElement>('input[type="file"]');
  if (!input) throw new Error('The library renders no file input');
  return input;
}

function chooseFile(name: string) {
  fireEvent.change(importInput(), { target: { files: [new File(['# Notes'], name)] } });
}

let restoreBlur: () => void = () => {};
beforeEach(() => {
  create.mockReset();
  upload.mockReset();
  copy.mockReset();
  picked.next = null;
  appConfig.features = { ...WRITING };
  navigation.push.mockReset();
  library.refetch.mockReset().mockResolvedValue(undefined);
  library.pageAt = () => ({ data: undefined, loading: false });
});
afterEach(() => restoreBlur());

describe('a blank document', () => {
  async function createNotes(user: ReturnType<typeof renderWithProviders>['user']) {
    await user.click(screen.getByRole('button', { name: en.writing.new }));
    await user.type(screen.getByRole('textbox', { name: en.writing.documentTitle }), 'Notes');
    await user.click(screen.getByRole('button', { name: en.writing.create }));
  }

  it('says the document ceiling, and offers no retry bound to be refused again', async () => {
    create.mockRejectedValueOnce(refused('writing_document_quota', 429));
    const { user } = renderWithProviders(<WritingLibrary lng="en" />);

    await createNotes(user);

    expect(await screen.findByRole('alert')).toHaveTextContent(
      en.writing.sourceRefusal.documentLimit
    );
    expect(screen.queryByText(en.writing.fileError)).toBeNull();
    expect(screen.queryByRole('button', { name: en.writing.retry })).toBeNull();
    expect(navigation.push).not.toHaveBeenCalled();
  });

  it('says a lost answer as a failed creation, and resends the same request', async () => {
    create.mockRejectedValueOnce(new Error('Connection lost')).mockResolvedValueOnce(draft);
    const { user } = renderWithProviders(<WritingLibrary lng="en" />);

    await createNotes(user);
    expect(await screen.findByRole('alert')).toHaveTextContent(
      en.writing.sourceRefusal.createFailed
    );

    await user.click(screen.getByRole('button', { name: en.writing.retry }));

    await waitFor(() =>
      expect(navigation.push).toHaveBeenCalledExactlyOnceWith(
        `/en/dashboard/writing/${draft.document.id}`
      )
    );
    expect(create).toHaveBeenCalledTimes(2);
    expect(create.mock.calls[1]).toEqual(create.mock.calls[0]);
    expect(create.mock.calls[0]).toEqual([
      '/writing',
      { command_id: expect.stringMatching(/^[a-f0-9-]{36}$/), title: 'Notes', format: 'md' },
    ]);
    expect(screen.queryByRole('alert')).toBeNull();
  });
});

describe('an imported file', () => {
  it.each([
    ['writing_invalid_encoding', 409, en.writing.fileError],
    ['writing_file_too_large', 413, en.writing.sourceRefusal.tooLarge],
    ['writing_storage_quota', 429, en.writing.sourceRefusal.storageLimit],
  ])('names %s as its cause, with nothing to retry', async (code, status, sentence) => {
    upload.mockRejectedValueOnce(refused(code, status));
    renderWithProviders(<WritingLibrary lng="en" />);

    chooseFile('notes.md');

    expect(await screen.findByRole('alert')).toHaveTextContent(sentence);
    expect(screen.queryByRole('button', { name: en.writing.retry })).toBeNull();
  });

  it('lets an import refused for going too fast be tried again', async () => {
    const limited = new ApiError('Too many', 429, { detail: { error: 'rate_limit_exceeded' } });
    upload.mockRejectedValueOnce(limited).mockResolvedValueOnce(draft);
    const { user } = renderWithProviders(<WritingLibrary lng="en" />);

    chooseFile('notes.md');
    expect(await screen.findByRole('alert')).toHaveTextContent(en.writing.sourceRefusal.busy);
    await user.click(screen.getByRole('button', { name: en.writing.retry }));

    await waitFor(() => expect(navigation.push).toHaveBeenCalledOnce());
    expect(upload).toHaveBeenCalledTimes(2);
    expect(upload.mock.calls[1]?.[1]).toBe(upload.mock.calls[0]?.[1]);
  });

  it('keeps the focus on « Import » while the import runs', async () => {
    const pending = Promise.withResolvers<WritingSnapshot | undefined>();
    upload.mockReturnValueOnce(pending.promise);
    renderWithProviders(<WritingLibrary lng="en" />);
    const importButton = screen.getByRole('button', { name: en.writing.import });
    importButton.focus();

    chooseFile('notes.md');

    await waitFor(() => expect(importButton).toHaveAttribute('aria-disabled', 'true'));
    expect(importButton).not.toBeDisabled();
    expect(importButton).toHaveFocus();
    expect(screen.getByRole('button', { name: en.writing.new })).toHaveAttribute(
      'aria-disabled',
      'true'
    );
    pending.resolve(draft);
    await waitFor(() => expect(navigation.push).toHaveBeenCalledOnce());
  });
});

describe('an import from what the person already holds (owner request 2026-12-03)', () => {
  async function importFrom(
    user: ReturnType<typeof renderWithProviders>['user'],
    entry: string,
    picker: string
  ) {
    await user.click(screen.getByRole('button', { name: en.writing.import }));
    await user.click(await screen.findByRole('menuitem', { name: entry }));
    const dialog = await screen.findByRole('dialog', { name: picker });
    await user.click(within(dialog).getByRole('button', { name: 'Pick' }));
  }

  it('offers the device, a knowledge space and the drive where each is offered', async () => {
    appConfig.features = { ...WRITING, rag_spaces_enabled: true, workbench_enabled: true };
    const { user } = renderWithProviders(<WritingLibrary lng="en" />);
    await user.click(screen.getByRole('button', { name: en.writing.import }));
    const menu = await screen.findByRole('menu');
    expect(
      within(menu)
        .getAllByRole('menuitem')
        .map(item => item.textContent)
    ).toEqual([
      en.writing.importFrom.device,
      en.writing.importFrom.knowledge,
      en.writing.importFrom.drive,
    ]);
  });

  it('keeps « Import » the device’s own picker where no other source is offered', () => {
    renderWithProviders(<WritingLibrary lng="en" />);
    expect(screen.getByRole('button', { name: en.writing.import })).not.toHaveAttribute(
      'aria-haspopup'
    );
    // The picker offers what Rédaction opens, and nothing it would refuse.
    expect(importInput()).toHaveAttribute('accept', '.txt,.md,.markdown,.docx');
  });

  it('copies a knowledge document through its door, then opens the draft', async () => {
    appConfig.features = { ...WRITING, rag_spaces_enabled: true };
    copy.mockResolvedValueOnce(draft);
    picked.next = { source: 'knowledge', space_id: 's1', document_id: 'd1' };
    const { user } = renderWithProviders(<WritingLibrary lng="en" />);

    await importFrom(user, en.writing.importFrom.knowledge, 'knowledge picker');

    await waitFor(() =>
      expect(navigation.push).toHaveBeenCalledExactlyOnceWith(
        `/en/dashboard/writing/${draft.document.id}`
      )
    );
    expect(copy).toHaveBeenCalledExactlyOnceWith('/writing/from-knowledge-document', {
      space_id: 's1',
      document_id: 'd1',
      command_id: expect.stringMatching(/^[a-f0-9-]{36}$/),
    });
  });

  it('says a lost answer as a failed import, and resends the same command', async () => {
    appConfig.features = { ...WRITING, workbench_enabled: true };
    copy.mockRejectedValueOnce(new Error('Connection lost')).mockResolvedValueOnce(draft);
    picked.next = { source: 'drive', file_id: 'file-1' };
    const { user } = renderWithProviders(<WritingLibrary lng="en" />);

    await importFrom(user, en.writing.importFrom.drive, 'drive picker');
    expect(await screen.findByRole('alert')).toHaveTextContent(
      en.writing.sourceRefusal.importFailed
    );
    await user.click(screen.getByRole('button', { name: en.writing.retry }));

    await waitFor(() => expect(navigation.push).toHaveBeenCalledOnce());
    expect(copy).toHaveBeenCalledTimes(2);
    expect(copy.mock.calls[1]).toEqual(copy.mock.calls[0]);
    expect(copy.mock.calls[0]?.[0]).toBe('/writing/from-drive');
    expect(copy.mock.calls[0]?.[1]).toMatchObject({ file_id: 'file-1' });
  });

  it('names a library at its ceiling, with nothing to retry', async () => {
    appConfig.features = { ...WRITING, workbench_enabled: true };
    copy.mockRejectedValueOnce(refused('writing_document_quota', 429));
    picked.next = { source: 'drive', file_id: 'file-1' };
    const { user } = renderWithProviders(<WritingLibrary lng="en" />);

    await importFrom(user, en.writing.importFrom.drive, 'drive picker');

    expect(await screen.findByRole('alert')).toHaveTextContent(
      en.writing.sourceRefusal.documentLimit
    );
    expect(screen.queryByRole('button', { name: en.writing.retry })).toBeNull();
  });
});

describe('the pages of the library', () => {
  const doc = (id: string, title: string): WritingDocument => ({
    ...draft.document,
    id,
    title,
  });
  const FIRST: WritingPage = { documents: [doc('d1', 'First')], total: 2, page_size: 1 };
  const LAST: WritingPage = { documents: [doc('d2', 'Last')], total: 2, page_size: 1 };

  it('spins the button pressed alone, then hands the keyboard on when it leaves', async () => {
    let landed = false;
    // The second page is read while the first stays on screen, until it lands.
    library.pageAt = offset =>
      offset === 0
        ? { data: FIRST, loading: false }
        : { data: landed ? LAST : FIRST, loading: !landed };
    const { user, rerender } = renderWithProviders(<WritingLibrary lng="en" />);
    const next = screen.getByRole('button', { name: en.writing.next });

    await user.click(next);

    // The first page stays on screen, its pager with it: the button pressed says it reads.
    expect(next).toHaveAttribute('aria-busy', 'true');
    expect(next).toHaveFocus();
    expect(screen.getByText('First')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: en.writing.previous })).toBeNull();

    landed = true;
    rerender(<WritingLibrary lng="en" />);

    // The last page has no « Next »: the button pressed hands the keyboard to « Previous ».
    expect(await screen.findByText('Last')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: en.writing.next })).toBeNull();
    const previous = screen.getByRole('button', { name: en.writing.previous });
    await waitFor(() => expect(previous).toHaveFocus());
    expect(previous).not.toHaveAttribute('aria-disabled');
  });

  it('stays on the page shown while the page asked failed, and reads that page again', async () => {
    const first: WritingPage = { ...FIRST, total: 3 };
    const third: WritingPage = { documents: [doc('d3', 'Third')], total: 3, page_size: 1 };
    // Page 2 fails: its answer is still page 1's.
    library.pageAt = offset =>
      offset === 0
        ? { data: first, loading: false }
        : offset === 1
          ? { data: first, loading: false, error: new Error('down') }
          : { data: third, loading: false };
    const { user } = renderWithProviders(<WritingLibrary lng="en" />);

    await user.click(screen.getByRole('button', { name: en.writing.next }));

    // The failure is said over page 1's rows, under page 1's pager.
    expect(screen.getByRole('alert')).toHaveTextContent(en.writing.loadError);
    expect(screen.getByText('First')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: en.writing.previous })).toBeNull();

    // « Next » from page 1 reads page 2 again, as its Retry does: never page 3.
    await user.click(screen.getByRole('button', { name: en.writing.next }));
    await user.click(screen.getByRole('button', { name: en.writing.retry }));
    expect(library.refetch).toHaveBeenCalledTimes(2);
    expect(screen.queryByText('Third')).toBeNull();
  });

  it('keeps the keyboard on the page checkbox when a bulk act empties the last page', async () => {
    let archivedLast = false;
    let backLanded = false;
    library.pageAt = offset =>
      offset === 1
        ? { data: LAST, loading: false }
        : archivedLast && !backLanded
          ? // Going back: page 1 is read while the emptied page's answer lingers.
            { data: LAST, loading: true }
          : { data: FIRST, loading: false };
    const { user, rerender } = renderWithProviders(<WritingLibrary lng="en" />);
    await user.click(screen.getByRole('button', { name: en.writing.next }));
    expect(await screen.findByText('Last')).toBeInTheDocument();

    // Chrome blurs a focused node React removes: a list remounted would show it.
    restoreBlur = emulateChromeBlur();
    await user.click(screen.getByRole('checkbox', { name: en.writing.bulk.selectPage }));
    const archive = screen.getByRole('button', { name: en.writing.bulk.archive });
    act(() => archive.focus());
    archivedLast = true;
    await user.keyboard('{Enter}');
    // The bar's actions left with the selection: its page checkbox holds the keyboard.
    const checkbox = screen.getByRole('checkbox', { name: en.writing.bulk.selectPage });
    await waitFor(() => expect(checkbox).toHaveFocus());

    // The previous page lands: its rows replace the emptied page's, the checkbox keeps the
    // keyboard, and the report of the act stays with the page it was made on.
    backLanded = true;
    rerender(<WritingLibrary lng="en" />);
    expect(await screen.findByText('First')).toBeInTheDocument();
    await act(async () => {});
    expect(checkbox).toHaveFocus();
    expect(screen.queryByText('1 document processed.')).toBeNull();
  });

  it('starts every page with nothing selected, a page met again included', async () => {
    // The page that landed last is the answer on screen while another one is read.
    let page = 0;
    library.pageAt = offset => ({ data: page === 1 ? LAST : FIRST, loading: offset !== page });
    const { user, rerender } = renderWithProviders(<WritingLibrary lng="en" />);
    await user.click(screen.getByRole('checkbox', { name: 'Select First' }));

    await user.click(screen.getByRole('button', { name: en.writing.next }));
    page = 1;
    rerender(<WritingLibrary lng="en" />);
    expect(await screen.findByRole('checkbox', { name: 'Select Last' })).not.toBeChecked();

    await user.click(screen.getByRole('button', { name: en.writing.previous }));
    page = 0;
    rerender(<WritingLibrary lng="en" />);
    expect(await screen.findByRole('checkbox', { name: 'Select First' })).not.toBeChecked();
  });
});
