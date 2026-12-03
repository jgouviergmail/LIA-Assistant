/**
 * The space page (ADR-259): selecting documents shows the bar; the archive
 * link carries the ids; a move goes through the dialog and reports what moved
 * and what was skipped; a bulk delete asks first and refreshes.
 */

import { describe, expect, it, vi, beforeEach } from 'vitest';

import { renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import type { RAGDocument, RAGSpace, RAGSpaceDetail } from '@/types/rag-spaces';

const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn(), info: vi.fn() }));
vi.mock('sonner', () => ({ toast }));

const detail = vi.hoisted(() => ({
  space: null as RAGSpaceDetail | null,
  loading: false,
  refetch: vi.fn(),
  setData: vi.fn(),
}));
const list = vi.hoisted(() => ({ spaces: [] as RAGSpace[] }));
vi.mock('@/hooks/useSpaces', () => ({
  useSpaceDetail: () => detail,
  useSpaces: () => ({ spaces: list.spaces, loading: false, error: null, refetch: vi.fn() }),
}));

const docs = vi.hoisted(() => ({
  moveDocuments: vi.fn(),
  bulkDeleteDocuments: vi.fn(),
  deleteDocument: vi.fn(),
  moving: false,
  bulkDeleting: false,
}));
vi.mock('@/hooks/useSpaceDocuments', () => ({
  useSpaceDocuments: () => ({
    uploads: [],
    isUploading: false,
    uploadDocument: vi.fn(),
    deleteDocument: docs.deleteDocument,
    dismissUpload: vi.fn(),
    clearCompletedUploads: vi.fn(),
    deleting: false,
    moveDocuments: docs.moveDocuments,
    bulkDeleteDocuments: docs.bulkDeleteDocuments,
    moving: docs.moving,
    bulkDeleting: docs.bulkDeleting,
    downloadHref: (id: string) => `https://api.test/rag-spaces/s1/documents/${id}/download`,
    archiveHref: (ids: string[]) =>
      `https://api.test/rag-spaces/s1/documents/archive?ids=${ids.join(',')}`,
  }),
}));
vi.mock('@/hooks/useDriveSources', () => ({
  useDriveSources: () => ({
    linkFolder: vi.fn(),
    unlinkFolder: vi.fn(),
    syncFolder: vi.fn(),
    linking: false,
    syncing: false,
  }),
  useDrivePreflight: () => ({ preflightFolder: vi.fn() }),
  useDriveFolderBrowser: () => ({
    folders: [],
    files: [],
    loading: false,
    error: null,
    breadcrumb: [{ id: 'root', name: null }],
    currentFolderId: 'root',
    navigateToFolder: vi.fn(),
    navigateBack: vi.fn(),
    reset: vi.fn(),
    refetch: vi.fn(),
  }),
}));
vi.mock('@/hooks/useApiMutation', () => ({
  useApiMutation: () => ({ mutate: vi.fn(), loading: false, error: null }),
}));
// The Gmail label section (ADR-262) is gated on the INSTANCE flag: an
// instance that does not run it must not advertise it.
const features = vi.hoisted(() => ({ mailSync: false, spaces: false }));
vi.mock('@/hooks/useAppConfig', () => ({
  useAppConfig: () => ({
    config: {
      features: {
        rag_spaces_mail_sync_enabled: features.mailSync,
        rag_spaces_enabled: features.spaces,
      },
    },
    loading: false,
    error: null,
  }),
}));
// Rédaction opens what its formats take (owner request 2026-12-03): the hook's own act is its
// test's; here, which rows offer it and what a press hands it.
const writing = vi.hoisted(() => ({
  open: vi.fn(async () => undefined),
  pending: null as string | null,
}));
vi.mock('@/hooks/useOpenInWriting', () => ({
  useOpenInWriting: () => ({
    canOpen: (name: string) => name.endsWith('.md'),
    open: writing.open,
    pending: writing.pending,
  }),
  sourceKey: (fields: Record<string, string>) => JSON.stringify(fields),
}));
vi.mock('@/hooks/useMailSources', () => ({
  useMailSources: () => ({
    linkLabel: vi.fn(),
    unlinkLabel: vi.fn(),
    syncLabel: vi.fn(),
    linking: false,
    syncing: false,
  }),
  useGmailLabels: () => ({ labels: [], loading: false, error: null, refetch: vi.fn() }),
}));
const push = vi.fn();
vi.mock('@/hooks/useLocalizedRouter', () => ({
  useLocalizedRouter: () => ({ push, replace: vi.fn(), back: vi.fn() }),
}));
const confirm = vi.hoisted(() => ({ answer: true, calls: [] as unknown[] }));
vi.mock('@/components/ui/use-confirm', () => ({
  useConfirm: () => ({
    confirm: async (options: unknown) => {
      confirm.calls.push(options);
      return confirm.answer;
    },
    confirmDialog: null,
  }),
}));

import SpaceDetailPage from '../page';

function document(over: Partial<RAGDocument> = {}): RAGDocument {
  return {
    id: 'd1',
    original_filename: 'report.pdf',
    file_size: 2048,
    content_type: 'application/pdf',
    status: 'ready',
    error_message: null,
    error_code: null,
    chunk_count: 3,
    embedding_model: 'm',
    embedding_tokens: 0,
    embedding_cost_eur: 0,
    source_type: 'upload',
    drive_file_id: null,
    created_at: '2026-09-02T10:00:00Z',
    ...over,
  };
}

function space(over: Partial<RAGSpace> = {}): RAGSpace {
  return {
    id: 's1',
    name: 'Projets',
    description: null,
    is_active: true,
    kind: null,
    is_favorite: false,
    document_count: 2,
    ready_document_count: 2,
    total_size: 4096,
    created_at: '2026-09-01T00:00:00Z',
    updated_at: '2026-09-01T00:00:00Z',
    ...over,
  };
}

const ROUTE = { lng: 'en', id: 's1' };
const params = Object.assign(Promise.resolve(ROUTE), { status: 'fulfilled', value: ROUTE });

beforeEach(() => {
  vi.clearAllMocks();
  confirm.answer = true;
  confirm.calls = [];
  features.spaces = false;
  writing.pending = null;
  detail.space = {
    ...space(),
    documents: [document(), document({ id: 'd2', original_filename: 'notes.md' })],
    drive_sources: [],
    mail_sources: [],
    active_drive: null,
  };
  detail.loading = false;
  list.spaces = [space(), space({ id: 's2', name: 'Archives', document_count: 4 })];
  docs.moveDocuments.mockResolvedValue({
    done: ['d1'],
    skipped: [{ id: 'd2', code: 'document_busy' }],
  });
  docs.bulkDeleteDocuments.mockResolvedValue({ done: ['d1', 'd2'], skipped: [] });
});

async function selectBoth(user: ReturnType<typeof renderWithProviders>['user']) {
  await user.click(
    within(screen.getByRole('listitem', { name: 'report.pdf' })).getByRole('checkbox')
  );
  await user.click(
    within(screen.getByRole('listitem', { name: 'notes.md' })).getByRole('checkbox')
  );
}

describe('SpaceDetailPage — selection (ADR-259)', () => {
  it('keeps the selection and focus while the detail refreshes in the background', async () => {
    const { user, rerender } = renderWithProviders(<SpaceDetailPage params={params} />);
    const checkbox = within(screen.getByRole('listitem', { name: 'report.pdf' })).getByRole(
      'checkbox'
    );
    await user.click(checkbox);
    expect(checkbox).toHaveFocus();

    detail.loading = true;
    rerender(<SpaceDetailPage params={params} />);

    expect(screen.getByRole('listitem', { name: 'report.pdf' })).toBeVisible();
    expect(checkbox).toBeChecked();
    expect(checkbox).toHaveFocus();

    detail.loading = false;
    detail.space = {
      ...space({ document_count: 3 }),
      documents: [
        document(),
        document({ id: 'd2', original_filename: 'notes.md' }),
        document({ id: 'd3', original_filename: 'new.md' }),
      ],
      drive_sources: [],
      mail_sources: [],
      active_drive: null,
    };
    rerender(<SpaceDetailPage params={params} />);

    expect(screen.getByRole('listitem', { name: 'new.md' })).toBeVisible();
    expect(checkbox).toBeChecked();
    expect(checkbox).toHaveFocus();
  });

  it('waits for the initial detail before showing documents', () => {
    detail.space = null;
    detail.loading = true;
    renderWithProviders(<SpaceDetailPage params={params} />);
    expect(screen.queryByText('spaces.not_found')).not.toBeInTheDocument();
    expect(screen.queryByRole('listitem', { name: 'report.pdf' })).not.toBeInTheDocument();
  });

  it('shows the bar once a row is selected, with the archive link carrying the ids', async () => {
    const { user } = renderWithProviders(<SpaceDetailPage params={params} />);
    expect(screen.queryByRole('region', { name: 'spaces.documents.selection_region' })).toBeNull();
    await selectBoth(user);
    expect(
      screen.getByRole('link', { name: 'spaces.documents.download_selected' })
    ).toHaveAttribute('href', 'https://api.test/rag-spaces/s1/documents/archive?ids=d1,d2');
  });

  it('moves the selection through the dialog and reports moved and skipped', async () => {
    const { user } = renderWithProviders(<SpaceDetailPage params={params} />);
    await selectBoth(user);
    await user.click(screen.getByRole('button', { name: 'spaces.documents.move_selected' }));
    await user.click(
      await screen.findByRole('combobox', { name: 'spaces.documents.move_dialog.target_label' })
    );
    await user.click(await screen.findByRole('option', { name: /Archives/ }));
    await user.click(screen.getByRole('button', { name: 'spaces.documents.move_dialog.submit' }));
    await waitFor(() => expect(docs.moveDocuments).toHaveBeenCalledWith(['d1', 'd2'], 's2'));
    expect(toast.success).toHaveBeenCalledWith('spaces.documents.moved');
    expect(toast.info).toHaveBeenCalledWith('spaces.documents.skipped');
    expect(screen.queryByRole('region', { name: 'spaces.documents.selection_region' })).toBeNull();
  });

  it('deletes the selection after confirmation', async () => {
    const { user } = renderWithProviders(<SpaceDetailPage params={params} />);
    await selectBoth(user);
    await user.click(screen.getByRole('button', { name: 'spaces.documents.delete_selected' }));
    expect(confirm.calls).toHaveLength(1);
    await waitFor(() => expect(docs.bulkDeleteDocuments).toHaveBeenCalledWith(['d1', 'd2']));
    expect(toast.success).toHaveBeenCalledWith('spaces.documents.bulk_deleted');
  });

  it('does nothing when the deletion is declined', async () => {
    confirm.answer = false;
    const { user } = renderWithProviders(<SpaceDetailPage params={params} />);
    await selectBoth(user);
    await user.click(screen.getByRole('button', { name: 'spaces.documents.delete_selected' }));
    expect(docs.bulkDeleteDocuments).not.toHaveBeenCalled();
  });

  it('moves one row from its own action', async () => {
    const { user } = renderWithProviders(<SpaceDetailPage params={params} />);
    const row = screen.getByRole('listitem', { name: 'report.pdf' });
    await user.click(within(row).getByRole('button', { name: 'spaces.documents.move' }));
    await user.click(
      await screen.findByRole('combobox', { name: 'spaces.documents.move_dialog.target_label' })
    );
    await user.click(await screen.findByRole('option', { name: /Archives/ }));
    await user.click(screen.getByRole('button', { name: 'spaces.documents.move_dialog.submit' }));
    await waitFor(() => expect(docs.moveDocuments).toHaveBeenCalledWith(['d1'], 's2'));
  });
});

describe('Space detail — Gmail label section (ADR-262)', () => {
  it('is absent when the instance does not run the mail source', () => {
    features.mailSync = false;
    renderWithProviders(<SpaceDetailPage params={params} />);
    expect(screen.queryByText('spaces.mail.title')).not.toBeInTheDocument();
  });

  it('is offered, and empty, when the instance runs it', () => {
    features.mailSync = true;
    renderWithProviders(<SpaceDetailPage params={params} />);
    expect(screen.getByText('spaces.mail.title')).toBeInTheDocument();
    expect(screen.getByText('spaces.mail.empty')).toBeInTheDocument();
    features.mailSync = false;
  });
});

describe('Space detail — a document opened in Rédaction (owner request 2026-12-03)', () => {
  it('offers Rédaction on the documents it opens, and hands it the space and the document', async () => {
    features.spaces = true;
    const { user } = renderWithProviders(<SpaceDetailPage params={params} />);
    const report = screen.getByRole('listitem', { name: 'report.pdf' });
    expect(
      within(report).queryByRole('button', { name: 'writing.openInWriting' })
    ).not.toBeInTheDocument();

    const notes = screen.getByRole('listitem', { name: 'notes.md' });
    await user.click(within(notes).getByRole('button', { name: 'writing.openInWriting' }));
    expect(writing.open).toHaveBeenCalledWith({ space_id: 's1', document_id: 'd2' });
  });

  it('says on its row alone that the copy is being opened', () => {
    features.spaces = true;
    writing.pending = JSON.stringify({ space_id: 's1', document_id: 'd2' });
    renderWithProviders(<SpaceDetailPage params={params} />);
    const notes = screen.getByRole('listitem', { name: 'notes.md' });
    expect(within(notes).getByRole('button', { name: 'writing.openInWriting' })).toHaveAttribute(
      'aria-busy',
      'true'
    );
  });

  it('offers none once the operator switched the spaces off', () => {
    features.spaces = false;
    renderWithProviders(<SpaceDetailPage params={params} />);
    expect(screen.queryByRole('button', { name: 'writing.openInWriting' })).not.toBeInTheDocument();
  });
});
