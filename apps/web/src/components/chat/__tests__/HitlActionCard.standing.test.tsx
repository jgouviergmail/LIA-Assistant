/**
 * HitlActionCard — « Confirm and stop asking » (ADR-418).
 *
 * The button opens a second step that lists what LIA will no longer ask about — the act and
 * every target, as the server read them — and says the person stays responsible; only its
 * own confirmation sends `confirm_always`. Back and Escape return to the buttons with the
 * keyboard on the button that opened it. Oracles are role/name and visible state.
 */

import { describe, it, expect, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { HitlActionCard } from '@/components/chat/HitlActionCard';
import type { HitlCardState, NormalizedHitlPayload } from '@/types/hitl';

vi.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));

function draft(overrides: Partial<NormalizedHitlPayload> = {}): NormalizedHitlPayload {
  return {
    messageId: 'hitl_mail',
    kind: 'draft_critique',
    actions: [
      { action: 'confirm', label: 'confirm', style: 'primary' },
      { action: 'confirm_always', label: 'confirm_always', style: 'secondary' },
      { action: 'edit', label: 'edit', style: 'secondary' },
      { action: 'cancel', label: 'cancel', style: 'destructive' },
    ],
    draftId: 'draft-1',
    draftType: 'email',
    draftContent: { to: 'alice@example.com', subject: 'Hello' },
    standingOffer: {
      act: 'mail',
      targets: [
        { kind: 'address', key: 'alice@example.com' },
        { kind: 'address', key: 'bob@example.com' },
      ],
    },
    ...overrides,
  };
}

function state(payload: NormalizedHitlPayload, status: HitlCardState['status'] = 'awaiting') {
  return { status, payload, resolution: null, submittedAction: null } as HitlCardState;
}

describe('HitlActionCard — stop asking', () => {
  it('lists the act and every target before anything is sent', async () => {
    const onAction = vi.fn();
    render(<HitlActionCard hitl={state(draft())} onAction={onAction} />);

    await userEvent.click(screen.getByRole('button', { name: 'chat.hitl.actions.confirm_always' }));

    expect(onAction).not.toHaveBeenCalled();
    const offer = within(screen.getByRole('group', { name: 'chat.hitl.standing.title' }));
    expect(offer.getByText('settings.act_authorizations.acts.mail')).toBeInTheDocument();
    expect(offer.getByText('alice@example.com')).toBeInTheDocument();
    expect(offer.getByText('bob@example.com')).toBeInTheDocument();
    expect(offer.getByText('chat.hitl.standing.responsible')).toBeInTheDocument();
    expect(offer.getByRole('button', { name: 'chat.hitl.standing.confirm' })).toHaveFocus();
  });

  it('sends confirm_always only from its own confirmation', async () => {
    const onAction = vi.fn();
    render(<HitlActionCard hitl={state(draft())} onAction={onAction} />);

    await userEvent.click(screen.getByRole('button', { name: 'chat.hitl.actions.confirm_always' }));
    await userEvent.click(screen.getByRole('button', { name: 'chat.hitl.standing.confirm' }));

    expect(onAction).toHaveBeenCalledOnce();
    expect(onAction).toHaveBeenCalledWith('confirm_always', 'chat.hitl.standing.confirm');
  });

  it('names the own space in words, never by its key', async () => {
    const own = draft({ standingOffer: { act: 'task', targets: [{ kind: 'own', key: 'own' }] } });
    render(<HitlActionCard hitl={state(own)} onAction={vi.fn()} />);

    await userEvent.click(screen.getByRole('button', { name: 'chat.hitl.actions.confirm_always' }));

    const offer = within(screen.getByRole('group', { name: 'chat.hitl.standing.title' }));
    expect(offer.getByText('settings.act_authorizations.own_space')).toBeInTheDocument();
    expect(offer.queryByText('own')).not.toBeInTheDocument();
  });

  it.each([
    [
      'Back',
      async () => userEvent.click(screen.getByRole('button', { name: 'chat.hitl.standing.back' })),
    ],
    ['Escape', async () => userEvent.keyboard('{Escape}')],
  ])('%s returns to the buttons, the keyboard on the one that opened it', async (_how, leave) => {
    const onAction = vi.fn();
    render(<HitlActionCard hitl={state(draft())} onAction={onAction} />);
    await userEvent.click(screen.getByRole('button', { name: 'chat.hitl.actions.confirm_always' }));

    await leave();

    expect(screen.queryByText('chat.hitl.standing.title')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'chat.hitl.actions.confirm_always' })).toHaveFocus();
    expect(onAction).not.toHaveBeenCalled();
  });

  it('offers nothing to open without an offer', () => {
    const plain = draft({
      actions: [
        { action: 'confirm', label: 'confirm', style: 'primary' },
        { action: 'cancel', label: 'cancel', style: 'destructive' },
      ],
      standingOffer: undefined,
    });
    render(<HitlActionCard hitl={state(plain)} onAction={vi.fn()} />);

    expect(
      screen.queryByRole('button', { name: 'chat.hitl.actions.confirm_always' })
    ).not.toBeInTheDocument();
  });
});
