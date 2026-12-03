/**
 * Rédaction's imports from what the person already holds (owner request 2026-12-03): the chat's
 * own sources, ONE pick handed to the library, and only a name Rédaction opens can be picked — any
 * other is listed with its reason. The spaces' door is read by the picker and handed down.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { fireEvent, renderWithProviders, screen, within } from '@/__tests__/test-utils';
import type { AttachableDocument, RAGSpace } from '@/types/rag-spaces';
import type { WorkbenchDriveItem } from '@/lib/workbench/types';

const state = vi.hoisted(() => ({
  features: {} as Record<string, boolean>,
  capabilities: {} as Record<string, { enabled: boolean; family: string }>,
  spaces: [] as RAGSpace[],
  documents: [] as AttachableDocument[],
  documentReads: [] as { needle: string; enabled: boolean; spaceId: string | null }[],
  files: [] as WorkbenchDriveItem[],
}));
vi.mock('@/hooks/useAppConfig', () => ({
  useAppConfig: () => ({
    config: { features: state.features, capabilities: state.capabilities },
    loading: false,
    error: null,
  }),
}));
vi.mock('@/hooks/useAttachableSpaces', () => ({
  useAttachableSpaces: (enabled: boolean) => ({
    spaces: enabled ? state.spaces : [],
    loading: false,
    error: false,
  }),
}));
vi.mock('@/hooks/useAttachableDocuments', () => ({
  useAttachableDocuments: (needle: string, enabled: boolean, spaceId: string | null = null) => {
    state.documentReads.push({ needle, enabled, spaceId });
    const items = enabled ? state.documents : [];
    return { items, total: items.length, loading: false, error: false };
  },
}));
vi.mock('@/hooks/useWorkbenchAvailability', () => ({
  useWorkbenchAvailability: (enabled: boolean) => ({
    availability: enabled
      ? {
          tools: [
            {
              tool: 'files',
              state: 'ready',
              provider: 'microsoft_onedrive',
              features: [],
              bounds: {},
            },
          ],
        }
      : undefined,
    loading: false,
    refreshing: false,
    error: null,
    refetch: vi.fn(),
  }),
}));
vi.mock('@/hooks/useWorkbenchPage', () => ({
  useWorkbenchPage: (path: string | null) => ({
    items: path ? state.files : [],
    loading: false,
    error: null,
    nextToken: null,
    loadMore: vi.fn(),
    loadingMore: false,
  }),
}));

import { WritingDrivePicker, WritingKnowledgePicker } from '../WritingImportPickers';

function space(over: Partial<RAGSpace> = {}): RAGSpace {
  return {
    id: 's1',
    name: 'Projects',
    description: null,
    is_active: true,
    is_favorite: false,
    kind: null,
    document_count: 2,
    ready_document_count: 2,
    total_size: 4096,
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-01T00:00:00Z',
    ...over,
  };
}

function document(over: Partial<AttachableDocument> = {}): AttachableDocument {
  return {
    id: 'd1',
    space_id: 's1',
    space_name: 'Projects',
    space_is_active: true,
    original_filename: 'notes.md',
    content_type: 'text/markdown',
    file_size: 2048,
    created_at: '2026-12-01T00:00:00Z',
    original_available: true,
    ...over,
  };
}

function file(over: Partial<WorkbenchDriveItem> = {}): WorkbenchDriveItem {
  return {
    id: 'f1',
    name: 'minutes.txt',
    kind: 'file',
    mime_type: 'text/plain',
    modified_at: null,
    size: 512,
    web_url: null,
    target_id: null,
    target_kind: null,
    formats: [],
    downloadable: true,
    starred: false,
    previewable: true,
    editable: true,
    ...over,
  };
}

/** A row's checkbox, found by the name its row shows. */
function rowOf(name: string): HTMLElement {
  const row = screen.getByText(name).closest('li');
  if (!row) throw new Error(`No row for ${name}`);
  return row;
}

const onPick = vi.fn();
const onOpenChange = vi.fn();

beforeEach(() => {
  vi.clearAllMocks();
  state.features = { writing_enabled: true, rag_spaces_enabled: true, workbench_enabled: true };
  state.capabilities = {};
  state.spaces = [space()];
  state.documents = [document(), document({ id: 'd2', original_filename: 'report.pdf' })];
  state.documentReads = [];
  state.files = [file(), file({ id: 'f2', name: 'plan.docx' })];
});

describe('WritingKnowledgePicker', () => {
  it('opens on the spaces, then hands ONE document of a space to the library', () => {
    renderWithProviders(
      <WritingKnowledgePicker open onOpenChange={onOpenChange} onPick={onPick} />
    );
    expect(
      screen.getByRole('dialog', { name: 'writing.importFrom.knowledge_title' })
    ).toBeVisible();
    fireEvent.click(screen.getByRole('button', { name: /Projects/ }));
    expect(state.documentReads.at(-1)).toEqual({ needle: '', enabled: true, spaceId: 's1' });

    fireEvent.click(within(rowOf('notes.md')).getByRole('checkbox'));
    // One pick at a time: the next waits.
    expect(within(rowOf('report.pdf')).getByRole('checkbox')).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: 'writing.importFrom.open' }));
    return vi.waitFor(() =>
      expect(onPick).toHaveBeenCalledExactlyOnceWith({
        source: 'knowledge',
        space_id: 's1',
        document_id: 'd1',
      })
    );
  });

  it('lists what Rédaction does not open with its reason, never ticked', () => {
    renderWithProviders(
      <WritingKnowledgePicker open onOpenChange={onOpenChange} onPick={onPick} />
    );
    fireEvent.click(screen.getByRole('button', { name: /Projects/ }));
    const pdf = rowOf('report.pdf');
    expect(within(pdf).getByRole('checkbox')).toBeDisabled();
    expect(within(pdf).getByText('writing.importFrom.not_opened')).toBeInTheDocument();
  });

  it('reads nothing and says why once the operator switched the spaces off', () => {
    state.capabilities = { rag_spaces: { enabled: false, family: 'knowledge' } };
    renderWithProviders(
      <WritingKnowledgePicker open onOpenChange={onOpenChange} onPick={onPick} />
    );
    expect(screen.getByText('chat.knowledge_picker.unavailable')).toBeInTheDocument();
    expect(state.documentReads.every(read => !read.enabled)).toBe(true);
  });
});

describe('WritingDrivePicker', () => {
  it('hands ONE file of the drive to the library, and lists the others with their reason', () => {
    state.files = [
      file(),
      file({ id: 'f2', name: 'plan.docx' }),
      file({
        id: 'f3',
        name: 'Minutes',
        mime_type: 'application/vnd.google-apps.document',
        size: null,
        formats: ['pdf'],
      }),
    ];
    renderWithProviders(<WritingDrivePicker open onOpenChange={onOpenChange} onPick={onPick} />);
    expect(screen.getByRole('dialog', { name: 'writing.importFrom.drive_title' })).toBeVisible();
    // Word is not offered on this instance; a Google document exports to no format it opens.
    for (const name of ['plan.docx', 'Minutes']) {
      expect(within(rowOf(name)).getByRole('checkbox')).toBeDisabled();
      expect(within(rowOf(name)).getByText('writing.importFrom.not_opened')).toBeInTheDocument();
    }
    fireEvent.click(within(rowOf('minutes.txt')).getByRole('checkbox'));
    fireEvent.click(screen.getByRole('button', { name: 'writing.importFrom.open' }));
    return vi.waitFor(() =>
      expect(onPick).toHaveBeenCalledExactlyOnceWith({ source: 'drive', file_id: 'f1' })
    );
  });

  it('opens a Word file where the instance offers Word', () => {
    state.features = { ...state.features, writing_docx_enabled: true };
    renderWithProviders(<WritingDrivePicker open onOpenChange={onOpenChange} onPick={onPick} />);
    expect(within(rowOf('plan.docx')).getByRole('checkbox')).not.toBeDisabled();
  });
});
