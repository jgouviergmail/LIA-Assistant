/**
 * The « + » attaches a file of the person's drive (owner request 2026-12-03).
 *
 * The drive opens at its top, a folder opens in the list and the way back names where the person
 * stands, a search reads the whole drive; a file the chat does not read is listed with its reason,
 * never ticked; each pick is copied through the Tools' download (`/workbench/files/to-chat`). With
 * the Tools switched off, or no drive connected, nothing is read and the dialog says why — and the
 * attachments' switch stops every pick, since each one becomes an upload.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { fireEvent, renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import { appConfigFixture } from '@/__tests__/fixtures/app-config';
import type { AppConfig } from '@/hooks/useAppConfig';
import { ApiError } from '@/lib/api-client';
import type { WorkbenchDriveItem } from '@/lib/workbench/types';

const { api } = vi.hoisted(() => ({ api: { get: vi.fn(), post: vi.fn() } }));
const toast = vi.hoisted(() => ({ error: vi.fn() }));
vi.mock('sonner', () => ({ toast }));
vi.mock('@/lib/api-client', async importOriginal => ({
  ...(await importOriginal<typeof import('@/lib/api-client')>()),
  default: api,
}));

const state = vi.hoisted(() => ({
  config: null as AppConfig | null,
  files: 'ready' as string | null,
  pages: new Map<string, WorkbenchDriveItem[]>(),
  nextToken: null as string | null,
  reads: [] as { path: string | null; params: Record<string, unknown> }[],
  loadMore: vi.fn(async () => undefined),
}));
vi.mock('@/hooks/useAppConfig', () => ({
  useAppConfig: () => ({ config: state.config, loading: false, error: null }),
}));
vi.mock('@/hooks/useWorkbenchAvailability', () => ({
  useWorkbenchAvailability: (enabled: boolean) => ({
    availability:
      enabled && state.files !== null
        ? {
            tools: [
              {
                tool: 'files',
                state: state.files,
                provider: 'google_drive',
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
  useWorkbenchPage: (path: string | null, params: Record<string, unknown>) => {
    state.reads.push({ path, params });
    const key = JSON.stringify(params);
    return {
      items: path ? (state.pages.get(key) ?? []) : [],
      loading: false,
      error: null,
      nextToken: path ? state.nextToken : null,
      loadMore: state.loadMore,
      loadingMore: false,
    };
  },
}));

import { chatRefusalOf, DriveFilePickerDialog } from '../DriveFilePickerDialog';

function item(over: Partial<WorkbenchDriveItem> = {}): WorkbenchDriveItem {
  return {
    id: 'file-1',
    name: 'notes.pdf',
    kind: 'file',
    mime_type: 'application/pdf',
    modified_at: null,
    size: 2048,
    web_url: null,
    target_id: null,
    target_kind: null,
    formats: [],
    downloadable: true,
    starred: false,
    previewable: true,
    editable: false,
    ...over,
  };
}

const FOLDER = item({ id: 'folder-1', name: 'Projects', kind: 'folder', size: null });
const FORMATS = { image_types: ['image/png'], document_extensions: ['.pdf', '.docx'] };
const onAttached = vi.fn(() => ({ ok: true as const }));

function offered(over: Partial<AppConfig> = {}): AppConfig {
  return appConfigFixture({ features: { workbench_enabled: true }, attachments: FORMATS, ...over });
}

function open(remaining = 3) {
  return renderWithProviders(
    <DriveFilePickerDialog
      open
      onOpenChange={vi.fn()}
      remaining={remaining}
      onAttached={onAttached}
    />
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  state.config = offered();
  state.files = 'ready';
  state.nextToken = null;
  state.reads = [];
  state.pages = new Map([
    [JSON.stringify({}), [FOLDER, item()]],
    [JSON.stringify({ folder_id: 'folder-1' }), [item({ id: 'file-2', name: 'plan.docx' })]],
  ]);
  api.post.mockResolvedValue({
    id: 'att-1',
    original_filename: 'notes.pdf',
    mime_type: 'application/pdf',
    file_size: 2048,
    content_type: 'document',
  });
});

describe('DriveFilePickerDialog', () => {
  it('opens a folder in the list, and the way back returns to the top', () => {
    open();
    expect(state.reads.at(-1)).toEqual({ path: '/workbench/files', params: {} });
    fireEvent.click(screen.getByRole('button', { name: /Projects/ }));
    expect(state.reads.at(-1)).toEqual({
      path: '/workbench/files',
      params: { folder_id: 'folder-1' },
    });
    expect(screen.getByText('plan.docx')).toBeInTheDocument();

    const back = screen.getByRole('button', { name: 'chat.drive_picker.back' });
    expect(back).toHaveFocus(); // the folder pressed is gone: the focus lands on the way back
    fireEvent.click(back);
    expect(state.reads.at(-1)).toEqual({ path: '/workbench/files', params: {} });
  });

  it('attaches each pick as a copy through the Tools’ download', async () => {
    open();
    fireEvent.click(screen.getByRole('checkbox', { name: /notes\.pdf/ }));
    fireEvent.click(screen.getByRole('button', { name: /chat\.drive_picker\.attach/ }));
    await waitFor(() => expect(onAttached).toHaveBeenCalledTimes(1));
    expect(api.post).toHaveBeenCalledWith('/workbench/files/to-chat', { file_id: 'file-1' });
    expect(onAttached).toHaveBeenCalledWith(
      expect.objectContaining({ id: 'att-1', filename: 'notes.pdf' })
    );
  });

  it('says a refusal by its reason, the other picks still attached', async () => {
    state.pages.set(JSON.stringify({}), [item(), item({ id: 'file-3', name: 'huge.pdf' })]);
    api.post.mockImplementation(async (_path: string, body: { file_id: string }) => {
      if (body.file_id === 'file-3') {
        throw Object.assign(new Error('too large'), { data: { detail: { code: 'too_large' } } });
      }
      return {
        id: 'att-1',
        original_filename: 'notes.pdf',
        mime_type: 'application/pdf',
        file_size: 2048,
        content_type: 'document',
      };
    });
    open();
    fireEvent.click(screen.getByRole('checkbox', { name: /notes\.pdf/ }));
    fireEvent.click(screen.getByRole('checkbox', { name: /huge\.pdf/ }));
    fireEvent.click(screen.getByRole('button', { name: /chat\.drive_picker\.attach/ }));
    await waitFor(() => expect(api.post).toHaveBeenCalledTimes(2));
    expect(onAttached).toHaveBeenCalledTimes(1);
    expect(toast.error).toHaveBeenCalledWith('chat.drive_picker.too_large');
  });

  it('lists a file the chat does not read with its reason, never ticked', () => {
    state.pages.set(JSON.stringify({}), [
      item({ id: 'song', name: 'song.mp3', mime_type: 'audio/mpeg' }),
    ]);
    open();
    const row = screen.getByText('song.mp3').closest('li');
    expect(row).not.toBeNull();
    expect(within(row!).getByRole('checkbox')).toBeDisabled();
    expect(within(row!).getByText('chat.drive_picker.not_read')).toBeInTheDocument();
  });

  it.each([
    [413, 'chat.drive_picker.too_large'],
    [415, 'chat.drive_picker.not_read_named'],
    [500, 'chat.drive_picker.attach_error'],
  ])('says an upload refused with no code by its status (%s)', async (status, said) => {
    // The upload's own bounds refuse with a status alone: past the attachments' size, a type
    // its bytes show the chat does not read.
    api.post.mockRejectedValueOnce(new ApiError('refused', status, { detail: 'File refused' }));
    open();
    fireEvent.click(screen.getByRole('checkbox', { name: /notes\.pdf/ }));
    fireEvent.click(screen.getByRole('button', { name: /chat\.drive_picker\.attach/ }));
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith(said));
    expect(onAttached).not.toHaveBeenCalled();
  });

  it('reads the next page when asked: a drive states no total', () => {
    state.nextToken = 'token-2';
    open();
    fireEvent.click(screen.getByRole('button', { name: 'chat.attach_picker.more' }));
    expect(state.loadMore).toHaveBeenCalledTimes(1);
    expect(screen.queryByText('chat.knowledge_picker.more_hint')).not.toBeInTheDocument();
  });

  it('searches the whole drive', () => {
    open();
    fireEvent.change(screen.getByRole('searchbox', { name: 'chat.drive_picker.search_label' }), {
      target: { value: 'budget' },
    });
    return waitFor(() =>
      expect(state.reads.at(-1)).toEqual({ path: '/workbench/files', params: { q: 'budget' } })
    );
  });

  it('says no drive is connected, with the way to connect one, and reads nothing', () => {
    state.files = 'not_connected';
    open();
    expect(screen.getByText('chat.drive_picker.not_connected')).toBeInTheDocument();
    expect(
      screen.getByRole('link', { name: 'workbench.states.open_connectors' })
    ).toBeInTheDocument();
    expect(state.reads.every(read => read.path === null)).toBe(true);
  });

  it('reads nothing and says why once the Tools are switched off', () => {
    state.config = offered({ capabilities: { workbench: { enabled: false, family: 'work' } } });
    open();
    expect(screen.getByText('chat.drive_picker.unavailable')).toBeInTheDocument();
    expect(state.reads.every(read => read.path === null)).toBe(true);
  });

  it('takes no pick once the attachments are switched off', () => {
    state.config = offered({ capabilities: { attachments: { enabled: false, family: 'media' } } });
    open();
    expect(screen.getByRole('checkbox', { name: /notes\.pdf/ })).toBeDisabled();
  });
});

describe('chatRefusalOf', () => {
  it('takes a picture by its type and a document by its name', () => {
    expect(chatRefusalOf(item({ name: 'photo.png', mime_type: 'image/png' }), FORMATS)).toBeNull();
    expect(chatRefusalOf(item({ name: 'Plan.DOCX' }), FORMATS)).toBeNull();
    expect(
      chatRefusalOf(item({ name: 'archive.zip', mime_type: 'application/zip' }), FORMATS)
    ).toBe('chat.drive_picker.not_read');
  });

  it('takes a Google document by the format it first exports to', () => {
    const doc = item({
      name: 'Minutes',
      mime_type: 'application/vnd.google-apps.document',
      size: null,
      formats: ['pdf', 'docx'],
    });
    expect(chatRefusalOf(doc, FORMATS)).toBeNull();
    expect(chatRefusalOf({ ...doc, formats: ['xlsx'] }, FORMATS)).toBe(
      'chat.drive_picker.not_read'
    );
  });

  it('says a file that cannot leave the drive', () => {
    expect(chatRefusalOf(item({ downloadable: false }), FORMATS)).toBe(
      'chat.drive_picker.not_downloadable'
    );
  });
});
