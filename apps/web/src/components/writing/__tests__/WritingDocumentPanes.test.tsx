import { useEffect, useRef, useState, type ComponentType } from 'react';
import { beforeEach, expect, it, vi } from 'vitest';
import { renderWithProviders, screen, userEvent, waitFor } from '@/__tests__/test-utils';
import type { ProposalReviewModel } from '@/hooks/useProposalReview';
import type { NativeWritingDraft } from '@/hooks/useWritingNativeDraft';
import type { WritingLanding } from '@/lib/writing/first-change';
import type { ProposalReader } from '@/lib/writing/proposal-reader';
import type { WritingProposal, WritingProposalReview, WritingSnapshot } from '@/types/writing';

const { get, post } = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock('@/i18n/client', async () => {
  const { createInstance } = await import('i18next');
  const translation = (await import('../../../../locales/en/translation.json')).default;
  const i18n = createInstance();
  await i18n.init({ lng: 'en', resources: { en: { translation } } });
  return { useTranslation: () => ({ t: i18n.t.bind(i18n) }) };
});
vi.mock('@/lib/api-client', async importOriginal => {
  const actual = await importOriginal<typeof import('@/lib/api-client')>();
  return { ...actual, default: { ...actual.default, get, post } };
});
vi.mock('@/hooks/useMediaQuery', () => ({ useMediaQuery: () => true }));

const READER: ProposalReader = {
  show: () => undefined,
  first: async () => undefined,
  next: async () => undefined,
  previous: async () => undefined,
  modify: async () => undefined,
  withdraw: async () => false,
  dispose: () => undefined,
};

/** The Word engine's two surfaces, reduced to what the panes decide about them. */
function WordEditor(props: {
  native: NativeWritingDraft;
  readOnly: boolean;
  landing?: WritingLanding | null;
  onLanded?: () => void;
}) {
  return (
    <div
      data-testid="word-editor"
      data-read-only={String(props.readOnly)}
      data-landing={props.landing ? JSON.stringify(props.landing.place) : 'none'}
    >
      <button type="button" onClick={() => props.native.bind(async () => new Blob())}>
        Editor ready
      </button>
      <button type="button" onClick={() => props.onLanded?.()}>
        Landed
      </button>
    </div>
  );
}

function WordReader({ review }: { review: ProposalReviewModel }) {
  return (
    <div data-testid="word-reader">
      <button type="button" onClick={() => review.attach(READER)}>
        Reader ready
      </button>
      <button type="button" onClick={() => review.setReaderFailed(true)}>
        Reader failed
      </button>
      <button type="button" onClick={review.remount}>
        Open again
      </button>
    </div>
  );
}

vi.mock('next/dynamic', () => ({
  default: (loader: () => unknown): ComponentType<never> => {
    const source = String(loader);
    // Both stand-ins take the props the panes give their engine: no prop is invented here.
    return source.includes('NativeWordEditor') ? WordEditor : WordReader;
  },
}));

import { useProposalReview } from '@/hooks/useProposalReview';
import { useWritingDraft } from '@/hooks/useWritingDraft';
import { useWritingNativeDraft } from '@/hooks/useWritingNativeDraft';
import { WritingDocumentPanes } from '../WritingDocumentPanes';

function head(format: 'md' | 'docx'): WritingSnapshot {
  return {
    document: {
      id: 'doc',
      title: 'Notes',
      format,
      revision: 3,
      created_at: '2026-11-26T10:00:00Z',
      updated_at: '2026-11-26T10:00:00Z',
      archived: false,
      has_original: false,
    },
    text: 'A typo here',
    ...(format === 'docx' && {
      word_blocks: [{ id: 0, text: 'A typo here', editable: true, heading: null }],
      native_editor: { revision: 3, file_base64: 'UEsDBA==', anchors: [] },
    }),
  };
}

const PENDING: WritingProposal = {
  id: 'proposal',
  revision: 3,
  state: 'pending',
  stale: false,
  created_at: '2026-11-26T10:05:00Z',
  applied_revision: null,
  summary: {
    note: 'One word fixed.',
    partial: false,
    source_status: { web: 'not_requested', knowledge: 'not_requested' },
    sources: [],
    has_changes: true,
  },
};

function material(format: 'md' | 'docx'): WritingProposalReview {
  return {
    proposal_id: 'proposal',
    upload_max_bytes: 21_000_000,
    format,
    initial: format === 'docx' ? null : 'A typo here',
    final: format === 'docx' ? null : 'A word here',
    native: format === 'docx' ? { revision: 3, file_base64: 'UEsDBA==' } : null,
    revision_ids: [],
    revision_author: null,
    revision_date: null,
    pending_word_revisions: false,
  };
}

function Workspace({
  format,
  shown,
  arrival = null,
}: {
  format: 'md' | 'docx';
  shown: WritingProposal | null;
  arrival?: WritingLanding | null;
}) {
  const [initial] = useState(() => head(format));
  const native = useWritingNativeDraft(format === 'docx');
  const draft = useWritingDraft('owner', initial, true, native);
  const review = useProposalReview({
    head: draft.base,
    ready: true,
    author: 'Jeanne',
    onAccepted: () => undefined,
  });
  const editor = useRef<HTMLTextAreaElement>(null);
  const [landing, setLanding] = useState(arrival);
  const { open } = review;
  useEffect(() => open(shown), [open, shown]);
  return (
    <WritingDocumentPanes
      lng="en"
      native={native}
      proposal={review}
      review={<p>Assistant</p>}
      history={<p>Versions</p>}
      document={{
        lng: 'en',
        saveStatus: null,
        draft,
        editor,
        readOnly: false,
        selection: null,
        onSelect: () => undefined,
        landing,
        onLanded: () => setLanding(null),
      }}
    />
  );
}

beforeEach(() => {
  post.mockReset();
  get.mockReset();
});

function serve(format: 'md' | 'docx') {
  get.mockImplementation(async (url: string) => {
    if (url.endsWith('/review')) return material(format);
    if (url.endsWith('/proposals')) return [PENDING];
    throw new Error(`unexpected ${url}`);
  });
}

/** The block the document stands in: hidden only once the reader took its place. */
function editorLayer() {
  const layer = screen.getByTestId('word-editor').parentElement;
  if (!layer) throw new Error('The editor must stand in its layer');
  return layer;
}

it('offers the document and its history, and no preview of what the editor already shows', () => {
  serve('docx');
  renderWithProviders(<Workspace format="docx" shown={null} />);

  expect(screen.getAllByRole('tab').map(tab => tab.textContent)).toEqual(['Edit', 'History']);
});

it('keeps the document on screen, read-only, until the reader of a proposal is laid out', async () => {
  serve('docx');
  renderWithProviders(<Workspace format="docx" shown={PENDING} />);
  const reader = await screen.findByTestId('word-reader');

  // The reader opens under the document: nothing is taken off the page while it loads.
  expect(editorLayer()).toBeVisible();
  expect(screen.getByTestId('word-editor')).toHaveAttribute('data-read-only', 'true');
  expect(reader.closest('.invisible')).not.toBeNull();

  await userEvent.click(screen.getByRole('button', { name: 'Reader ready' }));

  expect(editorLayer()).not.toBeVisible();
  expect(reader.closest('.invisible')).toBeNull();
  expect(screen.getByRole('region', { name: "LIA's proposal in the document" })).toBeVisible();
});

it('brings the reader on screen to tell that it could not open the proposal', async () => {
  serve('docx');
  renderWithProviders(<Workspace format="docx" shown={PENDING} />);
  const reader = await screen.findByTestId('word-reader');

  await userEvent.click(screen.getByRole('button', { name: 'Reader failed' }));

  expect(reader.closest('.invisible')).toBeNull();
  expect(editorLayer()).not.toBeVisible();

  // Opened again, it has nothing to tell yet: the document comes back until it is laid out.
  await userEvent.click(screen.getByRole('button', { name: 'Open again' }));
  expect(screen.getByTestId('word-reader').closest('.invisible')).not.toBeNull();
  expect(editorLayer()).toBeVisible();
});

it('leaves the document editable when no proposal is open, or when one only says a note', async () => {
  serve('docx');
  const note: WritingProposal = { ...PENDING, summary: { ...PENDING.summary, has_changes: false } };
  const view = renderWithProviders(<Workspace format="docx" shown={null} />);
  expect(screen.getByTestId('word-editor')).toHaveAttribute('data-read-only', 'false');

  view.rerender(<Workspace format="docx" shown={note} />);

  await waitFor(() => expect(get).toHaveBeenCalled());
  expect(screen.getByTestId('word-editor')).toHaveAttribute('data-read-only', 'false');
  expect(screen.queryByTestId('word-reader')).not.toBeInTheDocument();
});

it('shows where a version changed only once the document stands in front again', async () => {
  serve('docx');
  const arrival: WritingLanding = { revision: 3, place: { blockId: 0, offset: 2 } };
  const view = renderWithProviders(<Workspace format="docx" shown={PENDING} arrival={arrival} />);
  await screen.findByTestId('word-reader');
  await userEvent.click(screen.getByRole('button', { name: 'Reader ready' }));

  // Under the reader, the document is told nothing: it could not show the place.
  expect(screen.getByTestId('word-editor')).toHaveAttribute('data-landing', 'none');

  view.rerender(<Workspace format="docx" shown={null} arrival={arrival} />);
  await waitFor(() =>
    expect(screen.getByTestId('word-editor')).toHaveAttribute(
      'data-landing',
      JSON.stringify(arrival.place)
    )
  );
  await userEvent.click(screen.getByRole('button', { name: 'Landed' }));
  expect(screen.getByTestId('word-editor')).toHaveAttribute('data-landing', 'none');
});

it('opens a text proposal over the field without taking the field off the page first', async () => {
  serve('md');
  renderWithProviders(<Workspace format="md" shown={PENDING} />);
  const reader = await screen.findByTestId('word-reader');
  const field = screen.getByRole('textbox', { name: 'Content' });

  expect(field).toBeVisible();
  expect(field).toHaveAttribute('readonly');
  expect(reader.closest('.invisible')).not.toBeNull();

  await userEvent.click(screen.getByRole('button', { name: 'Reader ready' }));

  expect(screen.queryByRole('textbox', { name: 'Content' })).not.toBeInTheDocument();
  expect(reader.closest('.invisible')).toBeNull();
});
