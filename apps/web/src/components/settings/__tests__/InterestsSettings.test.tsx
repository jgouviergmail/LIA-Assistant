/**
 * InterestsSettings — the interest manager: loading, the rendered interest, and
 * the row actions that change what the assistant may bring up on its own —
 * deletion, the **block** feedback (worded differently from ordinary feedback
 * because it is a standing refusal), and the reactivation of a dormant or
 * blocked interest. Every action reports its own failure.
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';

import { renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';

const { useInterests } = vi.hoisted(() => ({ useInterests: vi.fn() }));
// The module also exports data the component renders (category icons); keep the
// real exports and swap only the hook.
vi.mock('@/hooks/useInterests', async importOriginal => {
  const actual = await importOriginal<typeof import('@/hooks/useInterests')>();
  return { ...actual, useInterests };
});
const { toast } = vi.hoisted(() => ({ toast: { success: vi.fn(), error: vi.fn() } }));
vi.mock('sonner', () => ({ toast }));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { id: 'owned-interest-account' } }) }));

import { InterestsSettings } from '../InterestsSettings';
import type { Interest, useInterests as useInterestsFn } from '@/hooks/useInterests';

type InterestsHook = ReturnType<typeof useInterestsFn>;

function interest(over: Partial<Interest> = {}): Interest {
  return {
    id: 'i1',
    topic: 'Quantum computing',
    category: 'science',
    weight: 0.8,
    status: 'active',
    positive_signals: 3,
    negative_signals: 0,
    last_mentioned_at: null,
    last_notified_at: null,
    created_at: '2026-01-01T00:00:00Z',
    ...over,
  };
}

function hook(over: Partial<InterestsHook> = {}) {
  return {
    interests: [interest()],
    total: 1,
    blockedCount: 0,
    dormantCount: 0,
    categories: [],
    // The notification controls read these without an optional chain — an empty
    // settings object crashes the render.
    settings: {
      interests_notify_start_hour: 8,
      interests_notify_end_hour: 22,
      interests_notify_min_per_day: 1,
      interests_notify_max_per_day: 3,
    },
    loading: false,
    settingsLoading: false,
    creating: false,
    deleting: false,
    deletingAll: false,
    submittingFeedback: false,
    updatingSettings: false,
    updating: false,
    reactivating: false,
    createInterest: vi.fn(),
    deleteInterest: vi.fn(),
    deleteAllInterests: vi.fn(),
    submitFeedback: vi.fn(),
    updateSettings: vi.fn(),
    updateInterest: vi.fn(),
    reactivateInterest: vi.fn(),
    refetch: vi.fn(),
    ...over,
  };
}

function render() {
  return renderWithProviders(<InterestsSettings lng="en" />);
}

const DELETE = 'interests.delete';
const BLOCK = 'interests.block';
const REACTIVATE = 'interests.reactivate';

/**
 * Interests are grouped into collapsed accordion sections (one per category,
 * plus dedicated dormant/blocked ones), so a row is only reachable after the
 * user opens its section.
 */
async function openSection(user: ReturnType<typeof render>['user'], name: RegExp) {
  await user.click(await screen.findByRole('button', { name }));
}

beforeEach(() => vi.clearAllMocks());

describe('InterestsSettings — list', () => {
  it('shows a loading indicator while interests load', () => {
    useInterests.mockReturnValue(hook({ loading: true, interests: [] }));
    render();
    expect(screen.getByRole('status')).toBeInTheDocument();
  });

  it('keeps a category collapsed until it is opened, then lists its interests', async () => {
    useInterests.mockReturnValue(hook());
    const { user } = render();
    expect(screen.queryByText('Quantum computing')).not.toBeInTheDocument();
    await openSection(user, /science/i);
    expect(await screen.findByText('Quantum computing')).toBeInTheDocument();
  });
});

describe('InterestsSettings — row actions', () => {
  it('deletes an interest by id', async () => {
    const deleteInterest = vi.fn().mockResolvedValue(undefined);
    useInterests.mockReturnValue(hook({ deleteInterest }));
    const { user } = render();
    await openSection(user, /science/i);
    await user.click(await screen.findByRole('button', { name: DELETE }));
    // The confirmation action carries the same label as the row trigger.
    const confirms = await screen.findAllByRole('button', { name: DELETE });
    await user.click(confirms[confirms.length - 1]);
    await waitFor(() => expect(deleteInterest).toHaveBeenCalledWith('i1'));
    expect(toast.success).toHaveBeenCalledWith('interests.delete_success');
  });

  it('reports a failed deletion', async () => {
    useInterests.mockReturnValue(
      hook({ deleteInterest: vi.fn().mockRejectedValue(new Error('boom')) })
    );
    const { user } = render();
    await openSection(user, /science/i);
    await user.click(await screen.findByRole('button', { name: DELETE }));
    // The confirmation action carries the same label as the row trigger.
    const confirms = await screen.findAllByRole('button', { name: DELETE });
    await user.click(confirms[confirms.length - 1]);
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('interests.delete_error'));
  });

  it('words a block differently from ordinary feedback', async () => {
    const submitFeedback = vi.fn().mockResolvedValue(undefined);
    useInterests.mockReturnValue(hook({ submitFeedback }));
    const { user } = render();
    await openSection(user, /science/i);
    await user.click(await screen.findByRole('button', { name: BLOCK }));
    await waitFor(() => expect(submitFeedback).toHaveBeenCalledWith('i1', 'block'));
    // A standing refusal gets its own confirmation, not the generic one.
    expect(toast.success).toHaveBeenCalledWith('interests.blocked_success');
    expect(toast.success).not.toHaveBeenCalledWith('interests.feedback_success');
  });

  it('reports a failed feedback submission', async () => {
    useInterests.mockReturnValue(
      hook({ submitFeedback: vi.fn().mockRejectedValue(new Error('boom')) })
    );
    const { user } = render();
    await openSection(user, /science/i);
    await user.click(await screen.findByRole('button', { name: BLOCK }));
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('interests.feedback_error'));
  });

  it('reactivates a dormant interest', async () => {
    const reactivateInterest = vi.fn().mockResolvedValue(undefined);
    useInterests.mockReturnValue(
      hook({ interests: [interest({ status: 'dormant' })], dormantCount: 1, reactivateInterest })
    );
    const { user } = render();
    await openSection(user, /dormant/);
    await user.click(await screen.findByRole('button', { name: REACTIVATE }));
    await waitFor(() => expect(reactivateInterest).toHaveBeenCalledWith('i1'));
    expect(toast.success).toHaveBeenCalledWith('interests.reactivate_success');
  });

  it('reports a failed reactivation', async () => {
    useInterests.mockReturnValue(
      hook({
        interests: [interest({ status: 'dormant' })],
        dormantCount: 1,
        reactivateInterest: vi.fn().mockRejectedValue(new Error('boom')),
      })
    );
    const { user } = render();
    await openSection(user, /dormant/);
    await user.click(await screen.findByRole('button', { name: REACTIVATE }));
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('interests.reactivate_error'));
  });
});

/**
 * A control busy with its own action stays focusable: `disabled` on the control holding the
 * focus throws a keyboard user back to <body>. Busy means `aria-disabled`, and a second
 * activation runs nothing.
 */
describe('InterestsSettings — busy, never disabled', () => {
  it('keeps the create button focused and refuses a second creation while one runs', async () => {
    const createInterest = vi.fn();
    useInterests.mockReturnValue(hook({ createInterest }));
    const { user, rerender } = render();
    await user.click(screen.getByRole('button', { name: 'interests.create' }));
    await user.type(screen.getByLabelText(/interests\.field_topic/), 'Rust');
    const create = screen.getByRole('button', { name: 'interests.create_button' });
    create.focus();

    useInterests.mockReturnValue(hook({ createInterest, creating: true }));
    rerender(<InterestsSettings lng="en" />);

    expect(create).toHaveAttribute('aria-disabled', 'true');
    expect(create).toHaveAttribute('aria-busy', 'true');
    expect(create).not.toBeDisabled();
    expect(create).toHaveFocus();
    await user.click(create);
    expect(createInterest).not.toHaveBeenCalled();
  });

  it('keeps the edit save focused and refuses a second update while one runs', async () => {
    const updateInterest = vi.fn();
    useInterests.mockReturnValue(hook({ updateInterest }));
    const { user, rerender } = render();
    await openSection(user, /science/i);
    await user.click(await screen.findByRole('button', { name: 'interests.edit' }));
    const topic = screen.getByLabelText(/interests\.field_topic/);
    await user.clear(topic);
    await user.type(topic, 'Quantum physics');
    const save = screen.getByRole('button', { name: 'interests.edit_button' });
    save.focus();

    useInterests.mockReturnValue(hook({ updateInterest, updating: true }));
    rerender(<InterestsSettings lng="en" />);

    expect(save).toHaveAttribute('aria-disabled', 'true');
    expect(save).toHaveAttribute('aria-busy', 'true');
    expect(save).not.toBeDisabled();
    expect(save).toHaveFocus();
    await user.click(save);
    expect(updateInterest).not.toHaveBeenCalled();
  });

  it('keeps the delete-all button focused while the mass deletion runs', async () => {
    useInterests.mockReturnValue(hook());
    const { user, rerender } = render();
    const deleteAll = screen.getByRole('button', { name: 'interests.delete_all' });
    // The confirmation hands the focus back to this button as the deletion starts.
    deleteAll.focus();

    useInterests.mockReturnValue(hook({ deletingAll: true }));
    rerender(<InterestsSettings lng="en" />);

    expect(deleteAll).toHaveAttribute('aria-disabled', 'true');
    expect(deleteAll).toHaveAttribute('aria-busy', 'true');
    expect(deleteAll).not.toBeDisabled();
    expect(deleteAll).toHaveFocus();
    await user.click(deleteAll);
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
  });

  it('keeps the delete-all button focused once nothing is left, refusing it', async () => {
    useInterests.mockReturnValue(hook());
    const { user, rerender } = render();
    const deleteAll = screen.getByRole('button', { name: 'interests.delete_all' });
    deleteAll.focus();

    // The mass deletion landed: nothing left to delete, its very result.
    useInterests.mockReturnValue(hook({ interests: [], total: 0 }));
    rerender(<InterestsSettings lng="en" />);

    expect(deleteAll).toHaveAttribute('aria-disabled', 'true');
    expect(deleteAll).not.toBeDisabled();
    expect(deleteAll).toHaveFocus();
    await user.click(deleteAll);
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
  });

  it('keeps the delete confirmation focusable and refuses it while a deletion runs', async () => {
    const deleteInterest = vi.fn();
    useInterests.mockReturnValue(hook({ deleteInterest }));
    const { user, rerender } = render();
    await openSection(user, /science/i);
    await user.click(await screen.findByRole('button', { name: DELETE }));
    const confirm = within(await screen.findByRole('alertdialog')).getByRole('button', {
      name: DELETE,
    });

    useInterests.mockReturnValue(hook({ deleteInterest, deleting: true }));
    rerender(<InterestsSettings lng="en" />);

    expect(confirm).toHaveAttribute('aria-disabled', 'true');
    expect(confirm).not.toBeDisabled();
    await user.click(confirm);
    expect(confirm).toHaveFocus();
    expect(deleteInterest).not.toHaveBeenCalled();
    expect(screen.getByRole('alertdialog')).toBeInTheDocument();
  });
});

/**
 * The two counts are a bounded memory (ADR-407): the form says the bound where
 * they are typed and keeps a typed value under it, so what is saved is what was
 * shown — the server brings their SUM under it, in proportion.
 */
describe('InterestsSettings — editing the signals', () => {
  async function openEdit(over: Partial<InterestsHook> = {}) {
    useInterests.mockReturnValue(hook(over));
    const view = render();
    await openSection(view.user, /science/i);
    await view.user.click(await screen.findByRole('button', { name: 'interests.edit' }));
    return view;
  }

  it('states the published bound and attaches it to both counts', async () => {
    await openEdit({ evidenceCap: 20 });

    const positive = screen.getByLabelText('interests.field_positive_signals');
    const negative = screen.getByLabelText('interests.field_negative_signals');
    expect(positive).toHaveAccessibleDescription('interests.edit_signals_hint');
    expect(negative).toHaveAccessibleDescription('interests.edit_signals_hint');
    expect(positive).toHaveAttribute('max', '20');
  });

  it('keeps a typed count under the bound and saves what it shows', async () => {
    const updateInterest = vi.fn().mockResolvedValue(interest());
    const { user } = await openEdit({ evidenceCap: 20, updateInterest });

    const positive = screen.getByLabelText('interests.field_positive_signals');
    await user.clear(positive);
    await user.type(positive, '75');
    expect(positive).toHaveValue(20);

    await user.click(screen.getByRole('button', { name: 'interests.edit_button' }));
    await waitFor(() =>
      expect(updateInterest).toHaveBeenCalledWith('i1', { positive_signals: 20 })
    );
  });

  it('says nothing about a bound the list did not answer', async () => {
    await openEdit();

    expect(screen.queryByText('interests.edit_signals_hint')).not.toBeInTheDocument();
    expect(screen.getByLabelText('interests.field_positive_signals')).not.toHaveAttribute('max');
  });
});

/**
 * Export stays a VISIBLE button at every size (owner request 2026-08-05):
 * folded into the phone "⋯" menu it read as absent. With export pinned and
 * nothing else foldable, the "⋯" trigger must not render at all.
 */
describe('InterestsSettings — pinned export', () => {
  it('keeps Export inline with no size gating and no "⋯" menu', async () => {
    render();
    const exportBtn = await screen.findByRole('button', { name: 'interests.export' });
    expect(exportBtn.closest('.hidden')).toBeNull();
    expect(screen.queryByRole('button', { name: 'common.more_actions' })).toBeNull();
  });
});
