import { afterEach, beforeAll, beforeEach, expect, it, vi } from 'vitest';
import { act, renderWithProviders, screen, userEvent, waitFor } from '@/__tests__/test-utils';
import {
  installRangeGeometry,
  proposalEditor,
  typeInProposal,
} from '@/lib/writing/__tests__/codemirror-dom';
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
import { useProposalReview } from '@/hooks/useProposalReview';
import TextProposalReader from '../TextProposalReader';
import { WritingReviewPanel } from '../WritingReviewPanel';
import { WRITING_BESIDE_QUERY } from '../WritingTools';

const HEAD: WritingSnapshot = {
  document: {
    id: 'doc',
    title: 'Notes',
    format: 'md',
    revision: 3,
    created_at: '2026-11-26T10:00:00Z',
    updated_at: '2026-11-26T10:00:00Z',
    archived: false,
    has_original: false,
  },
  text: 'A typo here',
};

function proposal(id: string, note: string): WritingProposal {
  return {
    id,
    revision: 3,
    state: 'pending',
    stale: false,
    created_at: '2026-11-26T10:05:00Z',
    applied_revision: null,
    summary: {
      note,
      partial: false,
      source_status: { web: 'not_requested', knowledge: 'not_requested' },
      sources: [],
      has_changes: true,
    },
  };
}

const REVIEW: WritingProposalReview = {
  proposal_id: 'first',
  upload_max_bytes: 21_000_000,
  format: 'md',
  initial: 'A typo here',
  final: 'A word here',
  native: null,
  revision_ids: [],
  revision_author: null,
  revision_date: null,
  pending_word_revisions: false,
};

function Workspace() {
  const review = useProposalReview({
    head: HEAD,
    ready: true,
    author: 'Jeanne',
    onAccepted: () => undefined,
  });
  return (
    <>
      <WritingReviewPanel lng="en" review={review}>
        {(_refresh, reveal) => (
          <>
            <button type="button" onClick={() => reveal('first')}>
              First ready
            </button>
            <button type="button" onClick={() => reveal('second')}>
              Second ready
            </button>
          </>
        )}
      </WritingReviewPanel>
      {review.inReader && <TextProposalReader lng="en" review={review} />}
    </>
  );
}

beforeAll(installRangeGeometry);

beforeEach(() => {
  // A wide screen: the proposal's controls stand in the panel, beside the reader.
  vi.spyOn(window, 'matchMedia').mockImplementation(query => ({
    matches: query === WRITING_BESIDE_QUERY,
    media: query,
    onchange: null,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: () => false,
  }));
  post.mockReset();
  get.mockReset().mockImplementation(async (url: string) => {
    // Each proposal's own material, named by the proposal it shows.
    if (url.endsWith('/review')) return { ...REVIEW, proposal_id: url.split('/').at(-2) };
    if (url.endsWith('/proposals'))
      return [proposal('second', 'The second note.'), proposal('first', 'The first note.')];
    throw new Error(`unexpected ${url}`);
  });
});

afterEach(() => {
  vi.restoreAllMocks();
});

it('opens a proposal that just arrived and keeps one being modified', async () => {
  renderWithProviders(<Workspace />);

  await userEvent.click(screen.getByRole('button', { name: 'First ready' }));
  expect(await screen.findByText('The first note.')).toBeVisible();

  await screen.findByRole('textbox', { name: "LIA's proposal" });
  await userEvent.click(await screen.findByRole('button', { name: 'Modify' }));
  typeInProposal('A word here indeed');
  await userEvent.click(screen.getByRole('button', { name: 'Second ready' }));

  expect(screen.getByText('The first note.')).toBeVisible();
  expect(proposalEditor().state.doc.toString()).toBe('A word here indeed');
});

it('asks before closing the proposals over a modification, and keeps it when asked to', async () => {
  renderWithProviders(<Workspace />);
  await userEvent.click(screen.getByRole('button', { name: 'First ready' }));
  await screen.findByRole('textbox', { name: "LIA's proposal" });
  await userEvent.click(await screen.findByRole('button', { name: 'Modify' }));
  typeInProposal('A word here!');

  await userEvent.click(screen.getByText('Proposal history'));
  const dialog = await screen.findByRole('alertdialog');
  expect(dialog).toHaveTextContent('Discard your changes to this proposal?');
  await userEvent.click(screen.getByRole('button', { name: 'Keep editing' }));

  expect(proposalEditor().state.doc.toString()).toBe('A word here!');
  expect(screen.getByRole('button', { name: 'Accept' })).toBeVisible();
});

it('keeps the pressed Retry of a review that failed busy, reads once, then hands the keyboard on', async () => {
  // The proposal's first read fails; the retry's read waits for the test to land it.
  let land: (answer: WritingProposalReview) => void = () => {};
  let reviewReads = 0;
  get.mockImplementation(async (url: string) => {
    if (url.endsWith('/proposals'))
      return [proposal('second', 'The second note.'), proposal('first', 'The first note.')];
    if (!url.endsWith('/review')) throw new Error(`unexpected ${url}`);
    reviewReads += 1;
    if (reviewReads === 1) throw new Error('down');
    return new Promise<WritingProposalReview>(resolve => {
      land = resolve;
    });
  });
  renderWithProviders(<Workspace />);
  await userEvent.click(screen.getByRole('button', { name: 'First ready' }));
  const retry = await screen.findByRole('button', { name: 'Try again' });

  await userEvent.click(retry);
  await waitFor(() => expect(retry).toHaveAttribute('aria-busy', 'true'));
  await userEvent.click(retry);

  expect(reviewReads).toBe(2);
  expect(retry).toHaveFocus();

  await act(async () => land(REVIEW));

  await waitFor(() => expect(screen.queryByRole('button', { name: 'Try again' })).toBeNull());
  expect(document.activeElement).not.toBe(document.body);
});
