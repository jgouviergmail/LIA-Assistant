/**
 * FileList — a failed read with nothing to keep replaces the list; a failed « more » keeps the
 * rows already shown and says it beside the button that asks again (owner rule 2026-11-26: a
 * read never takes away what is on screen, nor the focus on « more »).
 */
import { describe, expect, it, vi } from 'vitest';

import { renderWithProviders, screen } from '@/__tests__/test-utils';
import type { WorkbenchPageState } from '@/hooks/useWorkbenchPage';
import type { WorkbenchDriveItem } from '@/lib/workbench/types';

import { FileList, type FileListProps } from '../FileList';

function item(overrides: Partial<WorkbenchDriveItem> = {}): WorkbenchDriveItem {
  return {
    id: 'p1',
    name: 'Budget.pdf',
    kind: 'file',
    mime_type: 'application/pdf',
    modified_at: '2026-10-30T09:15:00Z',
    size: 200,
    web_url: 'https://drive.google.com/file/d/p1/view',
    target_id: null,
    target_kind: null,
    formats: [],
    downloadable: true,
    starred: false,
    previewable: true,
    editable: false,
    ...overrides,
  };
}

function page(
  over: Partial<WorkbenchPageState<WorkbenchDriveItem>> = {}
): WorkbenchPageState<WorkbenchDriveItem> {
  return {
    items: [],
    nextToken: null,
    loading: false,
    refreshing: false,
    loadingMore: false,
    skipped: 0,
    truncated: false,
    error: null,
    read: 1,
    loadMore: vi.fn().mockResolvedValue(undefined),
    refresh: vi.fn().mockResolvedValue(undefined),
    replaceItem: vi.fn(),
    keepItem: vi.fn(),
    ...over,
  };
}

function draw(list: WorkbenchPageState<WorkbenchDriveItem>) {
  const props: FileListProps = {
    lng: 'en',
    list,
    emptyKey: 'workbench.files.empty',
    selected: new Set(),
    onToggle: vi.fn(),
    openFile: null,
    zone: undefined,
    folderHref: id => `/folders/${id}`,
    fileHref: id => `/files/${id}`,
    linkRef: vi.fn(),
  };
  return renderWithProviders(<FileList {...props} />);
}

describe('FileList read failures', () => {
  it('replaces the list with the failure when nothing is shown yet', () => {
    draw(page({ error: new Error('offline') }));
    expect(screen.getByText('workbench.files.failed')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'workbench.states.retry' })).toBeInTheDocument();
  });

  it('keeps the shown rows and « more » when a next page failed', () => {
    draw(
      page({
        items: [item(), item({ id: 'p2', name: 'Notes.txt' })],
        nextToken: 'next',
        error: new Error('offline'),
      })
    );
    expect(screen.getByText('Budget.pdf')).toBeInTheDocument();
    expect(screen.getByText('Notes.txt')).toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent('workbench.files.failed');
    expect(screen.getByRole('button', { name: 'workbench.files.more' })).toBeInTheDocument();
  });
});
