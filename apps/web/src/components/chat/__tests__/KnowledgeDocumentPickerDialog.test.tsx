/**
 * KnowledgeDocumentPickerDialog — the « + » offers the person's own documents.
 *
 * The dialog opens on the person's knowledge spaces, active or not (a paused
 * one is named and badged, never hidden), each with the number of its indexed
 * documents. Choosing a space lists ITS documents, searched within it;
 * « All spaces » goes back, the focus on the space it came from; typing before
 * choosing searches every space at once. The selection is kept from one space
 * to the next, bounded by the room left in the message, and each pick becomes
 * an attachment through the copy endpoint — a refused one told by its reason,
 * the rest still landing.
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';
import { act, render, screen, fireEvent, waitFor, within } from '@testing-library/react';

import type { AttachableDocument, RAGSpace } from '@/types/rag-spaces';
import { ApiError } from '@/lib/api-client';

const { api, toast } = vi.hoisted(() => ({
  api: { get: vi.fn(), post: vi.fn() },
  toast: { success: vi.fn(), error: vi.fn() },
}));
vi.mock('sonner', () => ({ toast }));
vi.mock('@/lib/api-client', async importOriginal => ({
  ...(await importOriginal<typeof import('@/lib/api-client')>()),
  default: api,
}));

import { KnowledgeDocumentPickerDialog } from '../KnowledgeDocumentPickerDialog';

const LEASE: AttachableDocument = {
  id: 'doc-1',
  space_id: 'space-a',
  space_name: 'Contracts',
  space_is_active: true,
  original_filename: 'lease 2026.pdf',
  content_type: 'application/pdf',
  file_size: 20480,
  created_at: '2026-09-10T09:00:00Z',
  original_available: true,
};

const OLD_LEASE: AttachableDocument = {
  id: 'doc-2',
  space_id: 'space-b',
  space_name: 'Archive',
  space_is_active: false,
  original_filename: 'old lease 2019.pdf',
  content_type: 'application/pdf',
  file_size: 10240,
  created_at: '2026-08-01T09:00:00Z',
  original_available: true,
};

function space(over: Partial<RAGSpace>): RAGSpace {
  return {
    id: 'space-a',
    name: 'Contracts',
    description: null,
    is_active: true,
    is_favorite: false,
    kind: null,
    document_count: 1,
    ready_document_count: 1,
    total_size: 20480,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-02T00:00:00Z',
    ...over,
  };
}

const SPACES = {
  spaces: [
    space({}),
    space({ id: 'space-b', name: 'Archive', is_active: false, ready_document_count: 1 }),
  ],
  total: 2,
};

/** A listed document as the API sends it — an older one without the presence fact. */
type Listed = Omit<AttachableDocument, 'original_available'> & { original_available?: boolean };

function listing(items: Listed[], total = items.length) {
  return { items, total, limit: 50, offset: 0, max_limit: 100 };
}

/** What the API holds for this test: the switch, the spaces, and the documents it lists. */
let appConfig: { features: { rag_spaces_enabled: boolean } } = {
  features: { rag_spaces_enabled: true },
};
let documents: Listed[] = [LEASE, OLD_LEASE];
let documentsTotal: number | null = null;

function route(path: string, config?: { params?: Record<string, unknown> }) {
  if (path === '/config') return Promise.resolve(appConfig);
  if (path === '/rag-spaces') return Promise.resolve(SPACES);
  if (path === '/rag-spaces/documents') {
    const params = config?.params ?? {};
    const inSpace = params.space_id
      ? documents.filter(doc => doc.space_id === params.space_id)
      : documents;
    const q = typeof params.q === 'string' ? params.q : '';
    const found = q ? inSpace.filter(doc => doc.original_filename.includes(q)) : inSpace;
    return Promise.resolve(listing(found, documentsTotal ?? found.length));
  }
  return Promise.reject(new Error(`unexpected read ${path}`));
}

const onAttached = vi.fn(() => ({ ok: true as const }));
const onOpenChange = vi.fn();

function renderDialog(remaining = 5) {
  return render(
    <KnowledgeDocumentPickerDialog
      open
      onOpenChange={onOpenChange}
      remaining={remaining}
      onAttached={onAttached}
    />
  );
}

function documentReads(): Array<Record<string, unknown>> {
  return api.get.mock.calls
    .filter(([path]) => path === '/rag-spaces/documents')
    .map(([, config]) => config.params);
}

async function openSpace(name: string) {
  await act(async () =>
    fireEvent.click(await screen.findByRole('button', { name: new RegExp(name) }))
  );
}

beforeEach(() => {
  appConfig = { features: { rag_spaces_enabled: true } };
  documents = [LEASE, OLD_LEASE];
  documentsTotal = null;
  api.get.mockReset();
  api.post.mockReset();
  onAttached.mockClear();
  onOpenChange.mockReset();
  toast.error.mockReset();
  api.get.mockImplementation(route);
  // The created row is the truth about the COPY (same bytes as the listing's file).
  api.post.mockImplementation(async (_url: string, body: { document_id: string }) => ({
    id: `att-${body.document_id}`,
    original_filename: 'x',
    mime_type: 'application/pdf',
    file_size: documents.find(d => d.id === body.document_id)?.file_size ?? 0,
    content_type: 'document',
    created_at: '2026-09-17T09:00:00Z',
  }));
});

describe('KnowledgeDocumentPickerDialog — the spaces come first', () => {
  it('opens on the spaces, each with its indexed documents, the paused one badged', async () => {
    await act(async () => renderDialog());

    const list = await screen.findByRole('list', { name: 'chat.knowledge_picker.spaces_label' });
    const [contracts, archive] = within(list).getAllByRole('button');
    expect(contracts).toHaveTextContent('Contracts');
    expect(contracts).toHaveTextContent('chat.knowledge_picker.space_documents');
    expect(archive).toHaveTextContent('Archive');
    expect(within(archive).getByText('chat.knowledge_picker.inactive_badge')).toBeInTheDocument();
    // No document is read before a space is chosen or a name typed.
    expect(documentReads()).toEqual([]);
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument();
  });

  it('opening a space lists its documents alone, its way back focused', async () => {
    await act(async () => renderDialog());
    await openSpace('Contracts');

    const [only] = await screen.findAllByRole('checkbox');
    expect(screen.getAllByRole('checkbox')).toHaveLength(1);
    expect(screen.getByText('lease 2026.pdf')).toBeInTheDocument();
    expect(documentReads().at(-1)).toEqual({
      space_id: 'space-a',
      q: undefined,
      limit: 50,
      offset: 0,
    });
    // The rows no longer repeat the space: the toolbar names it.
    const row = only.closest('li') as HTMLElement;
    expect(within(row).queryByText('Contracts')).not.toBeInTheDocument();
    const back = screen.getByRole('button', { name: /chat\.knowledge_picker\.all_spaces/ });
    expect(back).toHaveFocus();
    // A short placeholder a phone can show whole; the scope lives in the name.
    const search = screen.getByRole('searchbox', {
      name: 'chat.knowledge_picker.search_in_space_label',
    });
    expect(search).toHaveAttribute('placeholder', 'chat.knowledge_picker.search_placeholder');
  });

  it('names the search by its scope at each step, the placeholder kept short', async () => {
    await act(async () => renderDialog());
    const every = await screen.findByRole('searchbox', {
      name: 'chat.knowledge_picker.search_label',
    });
    expect(every).toHaveAttribute('placeholder', 'chat.knowledge_picker.search_placeholder');
  });

  it('searches within the chosen space', async () => {
    await act(async () => renderDialog());
    await openSpace('Archive');
    await screen.findAllByRole('checkbox');

    await act(async () =>
      fireEvent.change(screen.getByRole('searchbox'), { target: { value: 'old' } })
    );

    await waitFor(() =>
      expect(documentReads().at(-1)).toEqual({
        space_id: 'space-b',
        q: 'old',
        limit: 50,
        offset: 0,
      })
    );
  });

  it('typing before choosing searches every space, each row naming its space', async () => {
    await act(async () => renderDialog());
    await screen.findByRole('list', { name: 'chat.knowledge_picker.spaces_label' });

    await act(async () =>
      fireEvent.change(screen.getByRole('searchbox'), { target: { value: 'lease' } })
    );

    await waitFor(() => expect(screen.getAllByRole('checkbox')).toHaveLength(2));
    expect(documentReads().at(-1)).toEqual({ q: 'lease', limit: 50, offset: 0 });
    const archived = screen.getByText('old lease 2019.pdf').closest('li') as HTMLElement;
    expect(within(archived).getByText('Archive')).toBeInTheDocument();
    expect(within(archived).getByText('chat.knowledge_picker.inactive_badge')).toBeInTheDocument();
  });

  it('« All spaces » goes back, the focus on the space it came from', async () => {
    await act(async () => renderDialog());
    await openSpace('Archive');
    await screen.findAllByRole('checkbox');

    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: /chat\.knowledge_picker\.all_spaces/ }))
    );

    const list = await screen.findByRole('list', { name: 'chat.knowledge_picker.spaces_label' });
    await waitFor(() =>
      expect(within(list).getByRole('button', { name: /Archive/ })).toHaveFocus()
    );
    expect(screen.getByRole('searchbox')).toHaveValue('');
  });

  it('keeps the selection from one space to the next', async () => {
    await act(async () => renderDialog());
    await openSpace('Contracts');
    await act(async () => fireEvent.click(await screen.findByRole('checkbox')));
    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: /chat\.knowledge_picker\.all_spaces/ }))
    );
    await openSpace('Archive');
    await waitFor(() => expect(screen.getByText('old lease 2019.pdf')).toBeInTheDocument());
    await act(async () => fireEvent.click(screen.getByRole('checkbox')));

    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: /chat\.knowledge_picker\.attach/ }))
    );

    await waitFor(() => expect(onAttached).toHaveBeenCalledTimes(2));
    const copied = api.post.mock.calls.map(([, body]) => body.document_id);
    expect(copied).toEqual(['doc-1', 'doc-2']);
  });

  it('pictures the spaces while their first read runs, announced once', async () => {
    api.get.mockImplementation((path, config) =>
      path === '/rag-spaces' ? new Promise<never>(() => undefined) : route(path, config)
    );
    await act(async () => renderDialog());

    const coming = await screen.findByRole('status', {
      name: 'chat.knowledge_picker.spaces_loading',
    });
    // One announcement; the rows it pictures are decorative.
    expect(screen.getAllByRole('status')).toHaveLength(1);
    expect(within(coming).queryAllByRole('listitem')).toHaveLength(0);
    expect(coming.querySelectorAll('li').length).toBeGreaterThan(1);
    expect(
      screen.queryByRole('list', { name: 'chat.knowledge_picker.spaces_label' })
    ).not.toBeInTheDocument();
  });

  it('says when there is no space yet', async () => {
    api.get.mockImplementation(path =>
      path === '/rag-spaces' ? Promise.resolve({ spaces: [], total: 0 }) : route(path)
    );
    await act(async () => renderDialog());
    expect(await screen.findByText('chat.knowledge_picker.no_spaces')).toBeInTheDocument();
    expect(screen.getByTestId('empty-state')).toHaveAttribute('data-reason', 'no-data');
  });

  it('says when the spaces cannot be listed', async () => {
    api.get.mockImplementation(path =>
      path === '/rag-spaces' ? Promise.reject(new Error('boom')) : route(path)
    );
    await act(async () => renderDialog());
    expect(await screen.findByText('chat.knowledge_picker.spaces_error')).toBeInTheDocument();
  });

  it('says when a space holds no indexed document, and when its search finds nothing', async () => {
    documents = [];
    await act(async () => renderDialog());
    await openSpace('Contracts');
    expect(await screen.findByText('chat.knowledge_picker.empty_space')).toBeInTheDocument();
    // Nothing exists yet is not nothing matched: two reasons, two exits.
    expect(screen.getByTestId('empty-state')).toHaveAttribute('data-reason', 'no-data');
    await act(async () =>
      fireEvent.change(screen.getByRole('searchbox'), { target: { value: 'zzz' } })
    );
    expect(await screen.findByText('chat.knowledge_picker.empty_search')).toBeInTheDocument();
    expect(screen.getByTestId('empty-state')).toHaveAttribute('data-reason', 'no-match');
  });

  it("pictures a space's documents while their first read runs", async () => {
    api.get.mockImplementation((path, config) =>
      path === '/rag-spaces/documents' ? new Promise<never>(() => undefined) : route(path, config)
    );
    await act(async () => renderDialog());
    await openSpace('Contracts');

    expect(
      await screen.findByRole('status', { name: 'chat.knowledge_picker.loading' })
    ).toBeInTheDocument();
    // ONE loading announcement: the search box's spinner stands aside for the picture.
    expect(screen.getAllByRole('status')).toHaveLength(1);
    // A picture of rows, never a row that could be ticked.
    expect(screen.queryAllByRole('checkbox')).toHaveLength(0);
  });

  it('starts over on the spaces when it opens again', async () => {
    const { rerender } = await act(async () => renderDialog());
    await openSpace('Contracts');
    await screen.findAllByRole('checkbox');

    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'common.cancel' })));
    expect(onOpenChange).toHaveBeenCalledWith(false);
    rerender(
      <KnowledgeDocumentPickerDialog
        open={false}
        onOpenChange={onOpenChange}
        remaining={5}
        onAttached={onAttached}
      />
    );
    rerender(
      <KnowledgeDocumentPickerDialog
        open
        onOpenChange={onOpenChange}
        remaining={5}
        onAttached={onAttached}
      />
    );

    expect(
      await screen.findByRole('list', { name: 'chat.knowledge_picker.spaces_label' })
    ).toBeInTheDocument();
  });
});

/** Every read the dialog made of the spaces' routes. */
function spaceReads(): unknown[] {
  return api.get.mock.calls.filter(([path]) => String(path).startsWith('/rag-spaces'));
}

describe("KnowledgeDocumentPickerDialog — the operator's switch (ADR-280)", () => {
  it('reads nothing, and says why, when the spaces are switched off', async () => {
    appConfig = { features: { rag_spaces_enabled: false } };
    await act(async () => renderDialog());

    expect(await screen.findByText('chat.knowledge_picker.unavailable')).toBeInTheDocument();
    // A name typed changes nothing: there is nothing the dialog may read.
    await act(async () =>
      fireEvent.change(screen.getByRole('searchbox'), { target: { value: 'lease' } })
    );
    expect(screen.getByText('chat.knowledge_picker.unavailable')).toBeInTheDocument();
    expect(spaceReads()).toEqual([]);
  });

  it('reads nothing before the configuration says the spaces are on', async () => {
    api.get.mockImplementation((path, config) =>
      path === '/config' ? new Promise<never>(() => undefined) : route(path, config)
    );
    await act(async () => renderDialog());

    expect(
      await screen.findByRole('status', { name: 'chat.knowledge_picker.spaces_loading' })
    ).toBeInTheDocument();
    expect(spaceReads()).toEqual([]);
  });

  it('says so when the configuration cannot be read', async () => {
    api.get.mockImplementation((path, config) =>
      path === '/config' ? Promise.reject(new Error('down')) : route(path, config)
    );
    await act(async () => renderDialog());

    expect(await screen.findByText('chat.knowledge_picker.spaces_error')).toBeInTheDocument();
    expect(spaceReads()).toEqual([]);
  });
});

describe('KnowledgeDocumentPickerDialog — attaching', () => {
  it('attaches each pick through the copy endpoint and closes', async () => {
    await act(async () => renderDialog());
    await openSpace('Contracts');
    await act(async () => fireEvent.click(await screen.findByRole('checkbox')));
    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: /chat\.knowledge_picker\.attach/ }))
    );
    await waitFor(() => expect(onAttached).toHaveBeenCalledTimes(1));
    expect(api.post).toHaveBeenCalledWith('/attachments/from-knowledge-document', {
      space_id: 'space-a',
      document_id: 'doc-1',
    });
    expect(onAttached).toHaveBeenCalledWith({
      id: 'att-doc-1',
      filename: 'lease 2026.pdf',
      mimeType: 'application/pdf',
      size: 20480,
      contentType: 'document',
    });
    await waitFor(() => expect(onOpenChange).toHaveBeenCalledWith(false));
  });

  it('bounds the selection by the room left in the message', async () => {
    await act(async () => renderDialog(1));
    await act(async () =>
      fireEvent.change(await screen.findByRole('searchbox'), { target: { value: 'lease' } })
    );
    await waitFor(() => expect(screen.getAllByRole('checkbox')).toHaveLength(2));
    const [first, second] = screen.getAllByRole('checkbox');
    await act(async () => fireEvent.click(first));
    expect(second).toBeDisabled();
    expect(screen.getByText('chat.knowledge_picker.remaining')).toBeInTheDocument();
  });

  it('tells a refused document by its reason and still attaches the others', async () => {
    api.post.mockImplementation(async (_url: string, body: { document_id: string }) => {
      if (body.document_id === 'doc-2') {
        throw new ApiError('conflict', 409, { detail: { code: 'document_not_ready' } });
      }
      return {
        id: 'att-doc-1',
        original_filename: 'x',
        mime_type: 'application/pdf',
        file_size: 1,
        content_type: 'document',
        created_at: '2026-09-17T09:00:00Z',
      };
    });
    await act(async () => renderDialog());
    await act(async () =>
      fireEvent.change(await screen.findByRole('searchbox'), { target: { value: 'lease' } })
    );
    await waitFor(() => expect(screen.getAllByRole('checkbox')).toHaveLength(2));
    const [first, second] = screen.getAllByRole('checkbox');
    await act(async () => fireEvent.click(first));
    await act(async () => fireEvent.click(second));
    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: /chat\.knowledge_picker\.attach/ }))
    );
    await waitFor(() => expect(onAttached).toHaveBeenCalledTimes(1));
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith('chat.knowledge_picker.not_ready')
    );
  });

  it('says when the documents cannot be listed', async () => {
    api.get.mockImplementation(path =>
      path === '/rag-spaces/documents' ? Promise.reject(new Error('boom')) : route(path)
    );
    await act(async () => renderDialog());
    await openSpace('Contracts');
    expect(await screen.findByText('chat.knowledge_picker.error')).toBeInTheDocument();
  });

  it('keeps « Attach » focused while it works, and when every pick was refused', async () => {
    let refuse: (reason: unknown) => void = () => undefined;
    api.post.mockImplementation(
      () =>
        new Promise((_, reject) => {
          refuse = reject;
        })
    );
    await act(async () => renderDialog());
    await openSpace('Contracts');
    await act(async () => fireEvent.click(await screen.findByRole('checkbox')));
    const attach = screen.getByRole('button', { name: /chat\.knowledge_picker\.attach/ });
    attach.focus();
    await act(async () => fireEvent.click(attach));

    // Busy, never disabled: a disabled control that holds the focus drops it.
    await waitFor(() => expect(attach).toHaveAttribute('aria-busy', 'true'));
    expect(attach).not.toBeDisabled();
    expect(attach).toHaveFocus();
    // A second press while it works sends nothing more.
    await act(async () => fireEvent.click(attach));
    expect(api.post).toHaveBeenCalledTimes(1);

    refuse(new ApiError('conflict', 409, { detail: { code: 'document_not_ready' } }));
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith('chat.knowledge_picker.not_ready')
    );
    // Nothing landed: the dialog stays, the focus where the person left it.
    await waitFor(() => expect(attach).not.toHaveAttribute('aria-busy'));
    expect(attach).toHaveFocus();
    expect(onOpenChange).not.toHaveBeenCalledWith(false);
  });
});

describe('KnowledgeDocumentPickerDialog — an original that is gone (ADR-395)', () => {
  it('shows the document, says why, and never lets it be picked', async () => {
    documents = [{ ...LEASE, original_available: false }, OLD_LEASE];
    await act(async () => renderDialog());
    await act(async () =>
      fireEvent.change(await screen.findByRole('searchbox'), { target: { value: 'lease' } })
    );
    await waitFor(() => expect(screen.getAllByRole('checkbox')).toHaveLength(2));
    const [lost, kept] = screen.getAllByRole('checkbox');

    expect(lost).toBeDisabled();
    expect(kept).toBeEnabled();
    // The reason is the checkbox's description: a screen reader hears why.
    expect(lost).toHaveAccessibleDescription('chat.knowledge_picker.original_missing');
    await act(async () => fireEvent.click(lost));
    expect(lost).not.toBeChecked();
  });

  it('a document without the fact is never greyed out on a guess', async () => {
    const { original_available: _unused, ...withoutTheFact } = LEASE;
    documents = [withoutTheFact];
    await act(async () => renderDialog());
    await openSpace('Contracts');

    expect(await screen.findByRole('checkbox')).toBeEnabled();
  });

  it('tells an original erased after the list was read by its own words', async () => {
    api.post.mockRejectedValue(
      new ApiError('not found', 404, { detail: { code: 'document_file_missing' } })
    );
    await act(async () => renderDialog());
    await openSpace('Contracts');
    await act(async () => fireEvent.click(await screen.findByRole('checkbox')));
    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: /chat\.knowledge_picker\.attach/ }))
    );

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith('chat.knowledge_picker.file_missing')
    );
    expect(onAttached).not.toHaveBeenCalled();
  });
});

describe('KnowledgeDocumentPickerDialog — a cut page is stated', () => {
  it('says how many documents the page shows out of the exact total', async () => {
    documentsTotal = 120;
    await act(async () => renderDialog());
    await openSpace('Contracts');
    await waitFor(() =>
      expect(screen.getByText('chat.knowledge_picker.more_hint')).toBeInTheDocument()
    );
  });

  it('says nothing about a cut on the spaces, nor when the page holds the whole set', async () => {
    await act(async () => renderDialog());
    await screen.findByRole('list', { name: 'chat.knowledge_picker.spaces_label' });
    expect(screen.queryByText('chat.knowledge_picker.more_hint')).not.toBeInTheDocument();
    await openSpace('Contracts');
    await waitFor(() => expect(screen.getAllByRole('checkbox')).toHaveLength(1));
    expect(screen.queryByText('chat.knowledge_picker.more_hint')).not.toBeInTheDocument();
  });
});
