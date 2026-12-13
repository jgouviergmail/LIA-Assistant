import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi } from 'vitest';
import { DiscussionPurgeDialog, type DiscussionPurgeReview } from '../DiscussionPurgeDialog';

vi.mock('@/i18n/client', () => ({ useTranslation: () => ({ t: (key: string) => key }) }));

const review: DiscussionPurgeReview = {
  scope: ['fictional-item'],
  expected_epoch: 3,
  expected_generation: 7,
  affected_count: 2,
  pending: false,
  failed: false,
  token: 1,
};

describe('exact context purge review', () => {
  it('requires a completed preview and submits the reviewed scope and fences', async () => {
    const contextAction = vi.fn(async () => true);
    const onClose = vi.fn();
    const controls = { saving: false, error: false, contextAction };
    const { rerender } = render(
      <DiscussionPurgeDialog
        lng="fr"
        review={{ ...review, pending: true, affected_count: null }}
        controls={controls}
        onClose={onClose}
        restoreFocus={() => {}}
      />
    );
    const confirm = screen.getByRole('button', { name: 'discussions.confirm_purge' });
    // Refused while the scope is read, focusable: never `disabled`.
    expect(confirm).toHaveAttribute('aria-disabled', 'true');
    expect(confirm).not.toBeDisabled();
    await userEvent.click(confirm);
    expect(contextAction).not.toHaveBeenCalled();
    rerender(
      <DiscussionPurgeDialog
        lng="fr"
        review={review}
        controls={controls}
        onClose={onClose}
        restoreFocus={() => {}}
      />
    );
    await userEvent.click(confirm);
    await waitFor(() => expect(onClose).toHaveBeenCalledOnce());
    expect(contextAction).toHaveBeenCalledWith('purge', ['fictional-item'], {
      expected_epoch: 3,
      expected_generation: 7,
    });
  });

  it('says the purge is on its way on the pressed confirmation, which keeps the keyboard', async () => {
    const contextAction = vi.fn(() => new Promise<boolean>(() => {}));
    const props = { lng: 'fr' as const, review, onClose: vi.fn(), restoreFocus: () => {} };
    const { rerender } = render(
      <DiscussionPurgeDialog {...props} controls={{ saving: false, error: false, contextAction }} />
    );
    const confirm = screen.getByRole('button', { name: 'discussions.confirm_purge' });

    await userEvent.click(confirm);
    // The controls say the purge is on its way.
    rerender(
      <DiscussionPurgeDialog {...props} controls={{ saving: true, error: false, contextAction }} />
    );

    expect(confirm).toHaveAttribute('aria-busy', 'true');
    expect(confirm).toHaveFocus();
    expect(confirm).not.toBeDisabled();
    await userEvent.click(confirm);
    expect(contextAction).toHaveBeenCalledOnce();
  });

  it('keeps the review open after an unacknowledged mutation', async () => {
    const onClose = vi.fn();
    render(
      <DiscussionPurgeDialog
        lng="fr"
        review={review}
        controls={{ saving: false, error: true, contextAction: vi.fn(async () => false) }}
        onClose={onClose}
        restoreFocus={() => {}}
      />
    );
    await userEvent.click(screen.getByRole('button', { name: 'discussions.confirm_purge' }));
    expect(onClose).not.toHaveBeenCalled();
    expect(screen.getByRole('alert')).toHaveTextContent('discussions.operation_unconfirmed');
    expect(screen.getByRole('alert')).not.toHaveTextContent('discussions.purge_scope_read_error');
  });

  it('says that the scope could not be counted, and erases nothing', async () => {
    const contextAction = vi.fn(async () => true);
    render(
      <DiscussionPurgeDialog
        lng="fr"
        review={{ ...review, failed: true, affected_count: null }}
        controls={{ saving: false, error: false, contextAction }}
        onClose={vi.fn()}
        restoreFocus={() => {}}
      />
    );

    expect(screen.getByRole('alert')).toHaveTextContent('discussions.purge_scope_read_error');
    expect(screen.getByRole('alert')).not.toHaveTextContent('discussions.operation_unconfirmed');
    await userEvent.click(screen.getByRole('button', { name: 'discussions.confirm_purge' }));
    expect(contextAction).not.toHaveBeenCalled();
  });
});
