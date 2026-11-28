import { useEffect } from 'react';
import { beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { renderWithProviders, screen, userEvent, waitFor } from '@/__tests__/test-utils';
import { ApiError } from '@/lib/api-client';
import { installRangeGeometry, typeInProposal } from '@/lib/writing/__tests__/codemirror-dom';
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
import {
  decidable,
  decisionKey,
  fittedPackages,
  ReviewRefusal,
  useProposalReview,
} from '@/hooks/useProposalReview';
import { ProposalReviewControls } from '../ProposalReviewControls';
import TextProposalReader from '../TextProposalReader';

function head(revision = 3): WritingSnapshot {
  return {
    document: {
      id: 'doc',
      title: 'Notes',
      format: 'md',
      revision,
      created_at: '2026-11-26T10:00:00Z',
      updated_at: '2026-11-26T10:00:00Z',
      archived: false,
      has_original: false,
    },
    text: 'A typo here',
  };
}

function proposal(overrides: Partial<WritingProposal> = {}): WritingProposal {
  return {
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
    ...overrides,
  };
}

const TEXT_REVIEW: WritingProposalReview = {
  proposal_id: 'proposal',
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

function Harness({
  shown,
  ready = true,
  onAccepted = () => undefined,
  onDecided,
}: {
  shown: WritingProposal;
  ready?: boolean;
  onAccepted?: (snapshot: WritingSnapshot) => void;
  onDecided?: () => void;
}) {
  const review = useProposalReview({ head: head(), ready, author: 'Jeanne', onAccepted });
  const { open } = review;
  useEffect(() => open(shown), [open, shown]);
  return (
    <>
      <ProposalReviewControls lng="en" review={review} onDecided={onDecided} />
      {review.inReader && <TextProposalReader lng="en" review={review} />}
    </>
  );
}

beforeAll(installRangeGeometry);

beforeEach(() => {
  post.mockReset().mockResolvedValue(head(4));
  get.mockReset().mockImplementation(async (url: string) => {
    if (url.endsWith('/review')) return TEXT_REVIEW;
    if (url.endsWith('/proposals')) return [proposal()];
    throw new Error(`unexpected ${url}`);
  });
});

describe('the packages an acceptance sends', () => {
  const blob = (size: number) => new Blob([new Uint8Array(size)]);

  it('fit within what the server admits, the tracked rendition left out first', () => {
    const final = blob(400_000);
    const tracked = blob(500_000);

    expect(fittedPackages({ final, tracked }, 2_000_000)).toEqual({ final, tracked });
    // Both would not fit: the document goes alone, its tracked download then has none.
    expect(fittedPackages({ final, tracked }, 900_000)).toEqual({ final, tracked: null });
  });

  it('refuse a document that does not fit alone, before anything is sent', () => {
    expect(() => fittedPackages({ final: blob(900_000), tracked: null }, 900_000)).toThrow(
      new ReviewRefusal('writing_review_too_large')
    );
  });
});

describe('deciding a proposal', () => {
  it('is possible only for a pending proposal on the saved head', () => {
    expect(decidable(proposal(), head(), true)).toBe(true);
    expect(decidable(proposal({ stale: true }), head(), true)).toBe(false);
    expect(decidable(proposal({ state: 'accepted' }), head(), true)).toBe(false);
    expect(decidable(proposal({ revision: 2 }), head(), true)).toBe(false);
    expect(decidable(proposal(), head(), false)).toBe(false);
    expect(decidable(null, head(), true)).toBe(false);
  });

  it('repeats a command only for the same proposal, decision and modification', () => {
    const first = decisionKey('p', 'accept', null);
    expect(decisionKey('p', 'accept', null)).toBe(first);
    expect(decisionKey('p', 'reject', null)).not.toBe(first);
    expect(decisionKey('p', 'accept', { epoch: 1, text: 'x' })).not.toBe(
      decisionKey('p', 'accept', { epoch: 1, text: 'y' })
    );
  });

  it('accepts as proposed, then reads the list again and hands the new head over', async () => {
    const accepted = vi.fn();
    renderWithProviders(<Harness shown={proposal()} onAccepted={accepted} />);

    await userEvent.click(await screen.findByRole('button', { name: 'Accept' }));

    expect(post).toHaveBeenCalledWith(
      '/writing/doc/proposals/proposal/decision',
      { command_id: expect.any(String), expected_revision: 3, decision: 'accept' },
      expect.anything()
    );
    expect(accepted).toHaveBeenCalledWith(head(4));
    expect(get).toHaveBeenCalledWith('/writing/doc/proposals', expect.anything());
  });

  it('sends the whole text the person modified, and the same command when retried', async () => {
    post.mockRejectedValueOnce(new ApiError('lost', 503));
    renderWithProviders(<Harness shown={proposal()} />);

    const proposalText = await screen.findByRole('textbox', { name: "LIA's proposal" });
    expect(proposalText).toHaveAttribute('aria-readonly', 'true');
    await userEvent.click(screen.getByRole('button', { name: 'Modify' }));
    expect(proposalText).not.toHaveAttribute('aria-readonly');
    typeInProposal('A better word here');
    await userEvent.click(screen.getByRole('button', { name: 'Accept' }));
    await screen.findByRole('alert');
    await userEvent.click(screen.getByRole('button', { name: 'Accept' }));

    const bodies = post.mock.calls.map(call => call[1] as Record<string, unknown>);
    expect(bodies).toHaveLength(2);
    expect(bodies[0]).toMatchObject({ decision: 'accept', text: 'A better word here' });
    expect(bodies[1].command_id).toBe(bodies[0].command_id);
  });

  it('says why an acceptance was refused, in the person’s words, and keeps them there', async () => {
    post.mockRejectedValueOnce(
      new ApiError('conflict', 409, { detail: { error_code: 'writing_selection_conflict' } })
    );
    const decided = vi.fn();
    renderWithProviders(<Harness shown={proposal()} onDecided={decided} />);

    await userEvent.click(await screen.findByRole('button', { name: 'Accept' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The document changed since this proposal: it can only be dismissed.'
    );
    // A refusal is not a decision: the focus has nowhere else to go.
    expect(decided).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole('button', { name: 'Dismiss' }));
    expect(decided).toHaveBeenCalledTimes(1);
  });

  it('keeps a stale proposal dismissable and refuses its acceptance without a request', async () => {
    renderWithProviders(<Harness shown={proposal({ stale: true })} />);

    const accept = await screen.findByRole('button', { name: 'Accept' });
    expect(accept).toHaveAttribute('aria-disabled', 'true');
    expect(screen.getByRole('button', { name: 'Modify' })).toHaveAttribute('aria-disabled', 'true');
    await userEvent.click(accept);
    expect(post).not.toHaveBeenCalled();

    await userEvent.click(screen.getByRole('button', { name: 'Dismiss' }));
    expect(post).toHaveBeenCalledWith(
      '/writing/doc/proposals/proposal/decision',
      { command_id: expect.any(String), expected_revision: 3, decision: 'reject' },
      expect.anything()
    );
  });

  it('offers only « Dismiss » for a note that changes nothing', async () => {
    renderWithProviders(
      <Harness shown={proposal({ summary: { ...proposal().summary, has_changes: false } })} />
    );

    expect(await screen.findByRole('button', { name: 'Dismiss' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Accept' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Modify' })).not.toBeInTheDocument();
    expect(get).not.toHaveBeenCalledWith(expect.stringMatching(/\/review$/), expect.anything());
  });

  it('never shows nor accepts another proposal’s material', async () => {
    // The previous answer is still held while this proposal's own is on its way.
    get.mockImplementation(async (url: string) => {
      if (url.endsWith('/review')) return { ...TEXT_REVIEW, proposal_id: 'another' };
      if (url.endsWith('/proposals')) return [proposal()];
      throw new Error(`unexpected ${url}`);
    });
    renderWithProviders(<Harness shown={proposal()} />);

    const accept = await screen.findByRole('button', { name: 'Accept' });
    await waitFor(() =>
      expect(get).toHaveBeenCalledWith(expect.stringMatching(/\/review$/), expect.anything())
    );
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
    expect(accept).toHaveAttribute('aria-disabled', 'true');
    await userEvent.click(accept);
    expect(post).not.toHaveBeenCalled();
  });

  it('reads the list again after a proposal was decided elsewhere, and says so', async () => {
    post.mockRejectedValueOnce(
      new ApiError('decided', 409, { detail: { error_code: 'writing_proposal_decided' } })
    );
    renderWithProviders(<Harness shown={proposal()} />);
    await screen.findByRole('textbox', { name: "LIA's proposal" });
    const reads = () => get.mock.calls.filter(([url]) => String(url).endsWith('/proposals')).length;
    const before = reads();

    await userEvent.click(screen.getByRole('button', { name: 'Accept' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'This proposal has already been decided.'
    );
    await waitFor(() => expect(reads()).toBeGreaterThan(before));
  });

  it('builds nothing to review for a proposal already decided', async () => {
    renderWithProviders(<Harness shown={proposal({ state: 'accepted', applied_revision: 4 })} />);

    // Read in the history only: the server is never asked to build its revision.
    await waitFor(() =>
      expect(get).toHaveBeenCalledWith('/writing/doc/proposals', expect.anything())
    );
    expect(get).not.toHaveBeenCalledWith(expect.stringMatching(/\/review$/), expect.anything());
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
  });
});

describe('accepting a Word proposal the person modified', () => {
  const WORD_REVIEW: WritingProposalReview = {
    ...TEXT_REVIEW,
    format: 'docx',
    initial: null,
    final: null,
    native: { revision: 3, file_base64: 'UEsDBA==' },
    revision_ids: ['1'],
    revision_author: 'LIA',
    revision_date: '2026-11-26T09:30:00Z',
  };

  /** A reader that exports what an acceptance uploads, as the Word reader does. */
  function wordReader(sizes: { final: number; tracked: number }): ProposalReader {
    return {
      show: () => undefined,
      first: async () => undefined,
      next: async () => undefined,
      previous: async () => undefined,
      modify: async () => undefined,
      withdraw: async () => false,
      acceptedPackages: async () => ({
        final: new Blob([new Uint8Array(sizes.final)]),
        tracked: new Blob([new Uint8Array(sizes.tracked)]),
      }),
      dispose: () => undefined,
    };
  }

  function WordHarness({ reader }: { reader: ProposalReader }) {
    const review = useProposalReview({
      head: head(),
      ready: true,
      author: 'Jeanne',
      onAccepted: () => undefined,
    });
    const { open, attach, setEngine } = review;
    useEffect(() => open(proposal()), [open]);
    useEffect(() => {
      if (!review.inReader) return;
      attach(reader);
      return () => attach(null);
    }, [review.inReader, attach, reader]);
    return (
      <>
        <ProposalReviewControls lng="en" review={review} />
        <button
          type="button"
          onClick={() => setEngine({ listed: true, total: 1, withdrawable: false, edited: true })}
        >
          Type a word
        </button>
      </>
    );
  }

  async function modifyThenAccept(reader: ProposalReader) {
    get.mockImplementation(async (url: string) => {
      if (url.endsWith('/review')) return WORD_REVIEW;
      if (url.endsWith('/proposals')) return [proposal()];
      throw new Error(`unexpected ${url}`);
    });
    renderWithProviders(<WordHarness reader={reader} />);
    const modify = await screen.findByRole('button', { name: 'Modify' });
    await waitFor(() => expect(modify).not.toHaveAttribute('aria-disabled'));
    await userEvent.click(modify);
    await userEvent.click(screen.getByRole('button', { name: 'Type a word' }));
    await userEvent.click(screen.getByRole('button', { name: 'Accept' }));
  }

  const uploads = () =>
    post.mock.calls
      .filter(([url]) => String(url).endsWith('/acceptance'))
      .map(([, form]) => form as FormData);

  it('uploads the clean document and its tracked rendition, under one command', async () => {
    await modifyThenAccept(wordReader({ final: 1_000, tracked: 2_000 }));

    await waitFor(() => expect(uploads()).toHaveLength(1));
    const form = uploads()[0];
    expect((form.get('file') as File).size).toBe(1_000);
    expect((form.get('tracked') as File).size).toBe(2_000);
    expect(JSON.parse(String(form.get('command')))).toMatchObject({ expected_revision: 3 });
  });

  it('sends the document again without its rendition when the server says it is too large', async () => {
    post.mockRejectedValueOnce(new ApiError('too large', 413));
    await modifyThenAccept(wordReader({ final: 1_000, tracked: 2_000 }));

    await waitFor(() => expect(uploads()).toHaveLength(2));
    const [first, second] = uploads();
    expect(second.get('tracked')).toBeNull();
    expect(JSON.parse(String(second.get('command'))).command_id).toBe(
      JSON.parse(String(first.get('command'))).command_id
    );
  });

  it('refuses, before sending anything, a document the server could not admit', async () => {
    await modifyThenAccept(wordReader({ final: 21_000_000, tracked: 10 }));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The modified document is too large to send.'
    );
    expect(uploads()).toHaveLength(0);
  });
});
