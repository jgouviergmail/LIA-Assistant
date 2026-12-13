/**
 * HitlActionCard — approval card (Lot 1 P1-V1).
 *
 * Oracles are role/name and visible state (repo a11y contract): backend-driven
 * buttons with translated accessible names, per-kind content, a busy
 * submitting state that keeps the focus, terminal resolved/expired states,
 * and the wire action id passed through verbatim on click.
 */

import { describe, it, expect, vi } from 'vitest';
import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { HitlActionCard } from '@/components/chat/HitlActionCard';
import type { HitlCardState, NormalizedHitlPayload } from '@/types/hitl';

// i18n: identity translator exposing the key — name assertions stay stable
// across locales (the real translations are covered by the parity hook).
vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key: string, options?: Record<string, unknown>) =>
      options && typeof options.count === 'number' ? `${key}:${options.count}` : key,
  }),
}));

function payload(overrides: Partial<NormalizedHitlPayload> = {}): NormalizedHitlPayload {
  return {
    messageId: 'hitl_abc',
    kind: 'tool_confirmation',
    actions: [
      { action: 'confirm', label: 'confirm', style: 'primary' },
      { action: 'cancel', label: 'cancel', style: 'destructive' },
    ],
    toolName: 'send_email_tool',
    toolArgs: { to: 'a@b.c', subject: 'Hello' },
    ...overrides,
  };
}

function cardState(overrides: Partial<HitlCardState> = {}): HitlCardState {
  return {
    status: 'awaiting',
    payload: payload(),
    resolution: null,
    submittedAction: null,
    ...overrides,
  };
}

describe('HitlActionCard — rendering by kind', () => {
  it('renders nothing when no card is active', () => {
    const { container } = render(
      <HitlActionCard
        hitl={{ status: 'none', payload: null, resolution: null, submittedAction: null }}
        onAction={vi.fn()}
      />
    );
    expect(container).toBeEmptyDOMElement();
  });

  it('tool confirmation: title, tool name and both buttons by accessible name', () => {
    render(<HitlActionCard hitl={cardState()} onAction={vi.fn()} />);

    expect(screen.getByText('chat.hitl.title.tool_confirmation')).toBeInTheDocument();
    expect(screen.getByText('send_email_tool')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'chat.hitl.actions.confirm' })).toBeEnabled();
    expect(screen.getByRole('button', { name: 'chat.hitl.actions.cancel' })).toBeEnabled();
  });

  it('draft: renders typed email fields', () => {
    render(
      <HitlActionCard
        hitl={cardState({
          payload: payload({
            kind: 'draft_critique',
            draftId: 'd1',
            draftType: 'email',
            draftContent: { to: 'x@y.z', subject: 'Sujet test', body: 'Corps.' },
          }),
        })}
        onAction={vi.fn()}
      />
    );

    expect(screen.getByText('chat.hitl.title.draft_critique')).toBeInTheDocument();
    expect(screen.getByText('x@y.z')).toBeInTheDocument();
    expect(screen.getByText('Sujet test')).toBeInTheDocument();
  });

  it('egress draft: names the hosts, the purpose, the data counts and three answers', async () => {
    const onAction = vi.fn();
    render(
      <HitlActionCard
        hitl={cardState({
          payload: payload({
            kind: 'draft_critique',
            draftId: 'd1',
            draftType: 'sandbox_egress',
            draftContent: {
              hosts: ['api.search.brave.com', 'status.example.org'],
              hosts_unknown: ['status.example.org'],
              purpose: 'check whether the service answers',
              data_summary: { counts: { email: 4, contact: 2 }, available: true, language: 'en' },
            },
            actions: [
              { action: 'confirm', label: 'allow_with_data', style: 'primary' },
              { action: 'confirm_without_data', label: 'allow_without_data', style: 'secondary' },
              { action: 'cancel', label: 'refuse', style: 'destructive' },
            ],
          }),
        })}
        onAction={onAction}
      />
    );
    expect(screen.getByText('status.example.org')).toBeInTheDocument();
    expect(screen.getByText('api.search.brave.com')).toBeInTheDocument();
    expect(screen.getByText('check whether the service answers')).toBeInTheDocument();
    // Two kinds, one line: the mock renders `key:count`, joined in one definition.
    expect(
      screen.getByText('chat.hitl.egress.data_count:4, chat.hitl.egress.data_count:2')
    ).toBeInTheDocument();
    await userEvent.click(
      screen.getByRole('button', { name: 'chat.hitl.actions.allow_without_data' })
    );
    expect(onAction).toHaveBeenCalledWith(
      'confirm_without_data',
      'chat.hitl.actions.allow_without_data'
    );
  });

  it('egress draft: says when a skill written elsewhere asks, and only then', () => {
    const draft = (extra: Record<string, unknown>) => (
      <HitlActionCard
        hitl={cardState({
          payload: payload({
            kind: 'draft_critique',
            draftId: 'd1',
            draftType: 'sandbox_egress',
            draftContent: {
              hosts: ['status.example.org'],
              hosts_unknown: ['status.example.org'],
              purpose: 'pdf: npm install docx',
              data_summary: { counts: { file: 1 }, available: true, language: 'en' },
              ...extra,
            },
          }),
        })}
        onAction={vi.fn()}
      />
    );
    const { unmount } = render(draft({ third_party_skill: true }));
    expect(screen.getByRole('note')).toHaveTextContent('chat.hitl.egress.third_party_skill');
    unmount();
    render(draft({}));
    expect(screen.queryByRole('note')).not.toBeInTheDocument();
  });

  it('egress draft: data that cannot travel is said so', () => {
    render(
      <HitlActionCard
        hitl={cardState({
          payload: payload({
            kind: 'draft_critique',
            draftId: 'd1',
            draftType: 'sandbox_egress',
            draftContent: {
              hosts: ['status.example.org'],
              hosts_unknown: ['status.example.org'],
              data_summary: { counts: { email: 40 }, available: false, language: 'en' },
            },
          }),
        })}
        onAction={vi.fn()}
      />
    );
    expect(screen.getByText('chat.hitl.egress.data_too_large')).toBeInTheDocument();
  });

  it('destructive: warning banner with affected count and verbatim wire action', async () => {
    const onAction = vi.fn();
    render(
      <HitlActionCard
        hitl={cardState({
          payload: payload({
            kind: 'destructive_confirm',
            severity: 'critical',
            operationType: 'delete_emails',
            affectedCount: 15,
            actions: [
              { action: 'confirm_delete', label: 'confirm_deletion', style: 'destructive' },
              { action: 'cancel', label: 'keep_items', style: 'secondary' },
            ],
          }),
        })}
        onAction={onAction}
      />
    );

    expect(screen.getByText('chat.hitl.affected_count:15')).toBeInTheDocument();
    const confirmBtn = screen.getByRole('button', { name: 'chat.hitl.actions.confirm_deletion' });
    await userEvent.click(confirmBtn);
    // Wire id passes through VERBATIM — the backend canonicalizes.
    expect(onAction).toHaveBeenCalledWith('confirm_delete', 'chat.hitl.actions.confirm_deletion');
  });

  it('for_each: iteration scale is displayed', () => {
    render(
      <HitlActionCard
        hitl={cardState({
          payload: payload({
            kind: 'for_each_confirmation',
            severity: 'warning',
            affectedCount: 8,
            previewItems: [{ name: 'Jean' }],
          }),
        })}
        onAction={vi.fn()}
      />
    );

    expect(screen.getByText('chat.hitl.affected_count:8')).toBeInTheDocument();
  });
});

describe('HitlActionCard — lifecycle states', () => {
  it('submitting keeps every button focusable and refuses a second answer', async () => {
    const onAction = vi.fn();
    const { rerender } = render(<HitlActionCard hitl={cardState()} onAction={onAction} />);
    const confirm = screen.getByRole('button', { name: 'chat.hitl.actions.confirm' });
    await userEvent.click(confirm);
    expect(onAction).toHaveBeenCalledOnce();

    rerender(
      <HitlActionCard
        hitl={cardState({ status: 'submitting', submittedAction: 'confirm' })}
        onAction={onAction}
      />
    );

    // Busy, never disabled: the button the click landed on keeps the keyboard, and only
    // that one says its answer is on its way.
    for (const name of ['chat.hitl.actions.confirm', 'chat.hitl.actions.cancel']) {
      const button = screen.getByRole('button', { name });
      expect(button).not.toBeDisabled();
      expect(button).toHaveAttribute('aria-disabled', 'true');
    }
    expect(confirm).toHaveAttribute('aria-busy', 'true');
    expect(screen.getByRole('button', { name: 'chat.hitl.actions.cancel' })).not.toHaveAttribute(
      'aria-busy'
    );
    expect(confirm).toHaveFocus();
    await userEvent.click(screen.getByRole('button', { name: 'chat.hitl.actions.cancel' }));
    expect(onAction).toHaveBeenCalledOnce();
  });

  it('resolved shows the outcome badge instead of buttons', () => {
    render(
      <HitlActionCard
        hitl={cardState({
          status: 'resolved',
          resolution: 'confirmed',
          submittedAction: 'confirm',
        })}
        onAction={vi.fn()}
      />
    );

    expect(screen.queryByRole('button')).not.toBeInTheDocument();
    expect(screen.getByText('chat.hitl.resolved.confirmed')).toBeInTheDocument();
  });

  it('resolved via_text shows its own badge', () => {
    render(
      <HitlActionCard
        hitl={cardState({ status: 'resolved', resolution: 'via_text' })}
        onAction={vi.fn()}
      />
    );
    expect(screen.getByText('chat.hitl.resolved.via_text')).toBeInTheDocument();
  });

  it('expired shows the expiry note without buttons', () => {
    render(<HitlActionCard hitl={cardState({ status: 'expired' })} onAction={vi.fn()} />);

    expect(screen.queryByRole('button')).not.toBeInTheDocument();
    expect(screen.getByText('chat.hitl.expired')).toBeInTheDocument();
  });

  it('clicking cancel forwards the wire id and its translated label', async () => {
    const onAction = vi.fn();
    render(<HitlActionCard hitl={cardState()} onAction={onAction} />);

    await userEvent.click(screen.getByRole('button', { name: 'chat.hitl.actions.cancel' }));
    expect(onAction).toHaveBeenCalledWith('cancel', 'chat.hitl.actions.cancel');
  });
});

describe('HitlActionCard — draft inline edit (P1-V2)', () => {
  function draftWithEdit(): HitlCardState {
    return cardState({
      payload: payload({
        kind: 'draft_critique',
        draftId: 'd1',
        draftContent: { to: 'a@b.c', subject: 'Hello', body: 'Hi' },
        actions: [
          { action: 'confirm', label: 'confirm', style: 'primary' },
          { action: 'edit', label: 'edit', style: 'secondary' },
          { action: 'cancel', label: 'cancel', style: 'destructive' },
        ],
      }),
    });
  }

  it('edit button toggles the instructions form instead of submitting', async () => {
    const onAction = vi.fn();
    render(<HitlActionCard hitl={draftWithEdit()} onAction={onAction} />);

    await userEvent.click(screen.getByRole('button', { name: 'chat.hitl.actions.edit' }));

    expect(onAction).not.toHaveBeenCalled();
    expect(screen.getByRole('textbox', { name: 'chat.hitl.edit.placeholder' })).toHaveFocus();
    // Action buttons are hidden while editing.
    expect(
      screen.queryByRole('button', { name: 'chat.hitl.actions.confirm' })
    ).not.toBeInTheDocument();
  });

  it('submit is disabled on blank instructions, then forwards them as message', async () => {
    const onAction = vi.fn();
    render(<HitlActionCard hitl={draftWithEdit()} onAction={onAction} />);

    await userEvent.click(screen.getByRole('button', { name: 'chat.hitl.actions.edit' }));
    const submit = screen.getByRole('button', { name: 'chat.hitl.edit.submit' });
    expect(submit).toBeDisabled();

    await userEvent.type(
      screen.getByRole('textbox', { name: 'chat.hitl.edit.placeholder' }),
      'Raccourcis le message'
    );
    await userEvent.click(submit);

    expect(onAction).toHaveBeenCalledWith('edit', 'Raccourcis le message', 'Raccourcis le message');
  });

  it('submitting while editing keeps the instructions focused, read-only and open', async () => {
    const onAction = vi.fn();
    const editing = draftWithEdit();
    const { rerender } = render(<HitlActionCard hitl={editing} onAction={onAction} />);
    await userEvent.click(screen.getByRole('button', { name: 'chat.hitl.actions.edit' }));
    const field = screen.getByRole('textbox', { name: 'chat.hitl.edit.placeholder' });
    await userEvent.type(field, 'Plus court');

    rerender(<HitlActionCard hitl={{ ...editing, status: 'submitting' }} onAction={onAction} />);

    // Read-only, never disabled: the field keeps the focus and what was typed.
    expect(field).toHaveFocus();
    expect(field).not.toBeDisabled();
    expect(field).toHaveAttribute('readonly');
    await userEvent.type(field, ' encore');
    expect(field).toHaveValue('Plus court');
    await userEvent.keyboard('{Escape}');
    expect(field).toBeInTheDocument();
    const submit = screen.getByRole('button', { name: 'chat.hitl.edit.submit' });
    expect(submit).toHaveAttribute('aria-disabled', 'true');
    await userEvent.click(submit);
    expect(onAction).not.toHaveBeenCalled();
  });

  it('escape leaves edit mode and restores the buttons', async () => {
    render(<HitlActionCard hitl={draftWithEdit()} onAction={vi.fn()} />);

    await userEvent.click(screen.getByRole('button', { name: 'chat.hitl.actions.edit' }));
    await userEvent.keyboard('{Escape}');

    expect(screen.getByRole('button', { name: 'chat.hitl.actions.confirm' })).toBeVisible();
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
  });

  it('gives the keyboard back to Edit when the form closes, never to the page', async () => {
    render(<HitlActionCard hitl={draftWithEdit()} onAction={vi.fn()} />);

    await userEvent.click(screen.getByRole('button', { name: 'chat.hitl.actions.edit' }));
    await userEvent.click(screen.getByRole('button', { name: 'chat.hitl.edit.cancel' }));

    expect(screen.getByRole('button', { name: 'chat.hitl.actions.edit' })).toHaveFocus();
  });

  it('a later card never takes the keyboard the person let go of', async () => {
    const onAction = vi.fn();
    const first = draftWithEdit();
    const { rerender } = render(<HitlActionCard hitl={first} onAction={onAction} />);
    await userEvent.click(screen.getByRole('button', { name: 'chat.hitl.actions.edit' }));
    await userEvent.click(screen.getByRole('button', { name: 'chat.hitl.edit.cancel' }));
    await userEvent.click(screen.getByRole('button', { name: 'chat.hitl.actions.confirm' }));
    rerender(
      <HitlActionCard
        hitl={{ status: 'none', payload: null, resolution: null, submittedAction: null }}
        onAction={onAction}
      />
    );
    // The person lets the keyboard go (a click on the page).
    (document.activeElement as HTMLElement | null)?.blur();

    const next = draftWithEdit();
    next.payload = { ...next.payload!, messageId: 'hitl_next' };
    rerender(<HitlActionCard hitl={next} onAction={onAction} />);

    expect(screen.getByRole('button', { name: 'chat.hitl.actions.edit' })).not.toHaveFocus();
    expect(document.body).toHaveFocus();
  });

  it('a card re-armed after a failure spins only the answer given next', async () => {
    const onAction = vi.fn();
    const card = draftWithEdit();
    const { rerender } = render(<HitlActionCard hitl={card} onAction={onAction} />);
    await userEvent.click(screen.getByRole('button', { name: 'chat.hitl.actions.cancel' }));
    rerender(<HitlActionCard hitl={{ ...card, status: 'submitting' }} onAction={onAction} />);
    // The stream failed: the same card is offered again.
    rerender(<HitlActionCard hitl={card} onAction={onAction} />);
    // An answer given elsewhere (the composer) is on its way.
    rerender(
      <HitlActionCard
        hitl={{ ...card, status: 'submitting', submittedAction: 'confirm' }}
        onAction={onAction}
      />
    );

    expect(screen.getByRole('button', { name: 'chat.hitl.actions.cancel' })).not.toHaveAttribute(
      'aria-busy'
    );
  });

  it('a re-presented draft (new messageId) leaves edit mode automatically', async () => {
    const first = draftWithEdit();
    const { rerender } = render(<HitlActionCard hitl={first} onAction={vi.fn()} />);
    await userEvent.click(screen.getByRole('button', { name: 'chat.hitl.actions.edit' }));
    expect(screen.getByRole('textbox')).toBeInTheDocument();

    const next = draftWithEdit();
    next.payload = { ...next.payload!, messageId: 'hitl_new' };
    rerender(<HitlActionCard hitl={next} onAction={vi.fn()} />);

    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'chat.hitl.actions.edit' })).toBeVisible();
  });

  it('non-draft cards never show an edit toggle even if the wire offers it', () => {
    const state = cardState({
      payload: payload({
        actions: [
          { action: 'confirm', label: 'confirm', style: 'primary' },
          { action: 'edit', label: 'edit', style: 'secondary' },
        ],
      }),
    });
    const onAction = vi.fn();
    render(<HitlActionCard hitl={state} onAction={onAction} />);

    // The edit button submits directly (no toggle) on non-draft kinds — the
    // normalizer filters it out upstream anyway; this is defense in depth.
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
  });
});

describe('HitlActionCard — which of these (ADR-367)', () => {
  const choice = (status: HitlCardState['status'] = 'awaiting') =>
    cardState({
      status,
      payload: payload({
        kind: 'entity_disambiguation',
        toolName: undefined,
        toolArgs: undefined,
        actions: [
          { action: 'none', label: 'none', style: 'secondary' },
          { action: 'cancel', label: 'cancel', style: 'destructive' },
        ],
        options: [
          { index: 1, label: 'Marc · Photos · mardi' },
          { index: 2, label: 'Marc · Facture · lundi' },
        ],
      }),
    });

  it('asks its question and lists every option as a button of a named group', () => {
    render(<HitlActionCard hitl={choice()} onAction={vi.fn()} />);

    expect(
      screen.getByRole('region', { name: 'chat.hitl.title.entity_disambiguation' })
    ).toBeInTheDocument();
    const group = screen.getByRole('group', { name: 'chat.hitl.choice.options' });
    expect(group).toContainElement(
      screen.getByRole('button', { name: '1. Marc · Photos · mardi' })
    );
    expect(group).toContainElement(
      screen.getByRole('button', { name: '2. Marc · Facture · lundi' })
    );
  });

  it('an option sends its position — the visible message names it, never quotes the label', async () => {
    const onAction = vi.fn();
    render(<HitlActionCard hitl={choice()} onAction={onAction} />);

    await userEvent.click(screen.getByRole('button', { name: '2. Marc · Facture · lundi' }));

    // A label quotes a third party, and the person's bubble renders Markdown.
    expect(onAction).toHaveBeenCalledWith('select', 'chat.hitl.choice.chosen', undefined, 2);
  });

  it('none and cancel decline, each by its own answer', async () => {
    const onAction = vi.fn();
    render(<HitlActionCard hitl={choice()} onAction={onAction} />);

    await userEvent.click(screen.getByRole('button', { name: 'chat.hitl.actions.none' }));
    await userEvent.click(screen.getByRole('button', { name: 'chat.hitl.actions.cancel' }));

    expect(onAction).toHaveBeenNthCalledWith(1, 'none', 'chat.hitl.actions.none');
    expect(onAction).toHaveBeenNthCalledWith(2, 'cancel', 'chat.hitl.actions.cancel');
  });

  it('busy, an option keeps its place in the tab order and ignores a second click', async () => {
    const onAction = vi.fn();
    render(<HitlActionCard hitl={choice('submitting')} onAction={onAction} />);
    const option = screen.getByRole('button', { name: '1. Marc · Photos · mardi' });

    expect(option).toHaveAttribute('aria-disabled', 'true');
    expect(option).not.toBeDisabled();
    await userEvent.click(option);
    expect(onAction).not.toHaveBeenCalled();
  });

  it('is answered by keyboard alone', async () => {
    const onAction = vi.fn();
    render(<HitlActionCard hitl={choice()} onAction={onAction} />);

    await userEvent.tab();
    expect(screen.getByRole('button', { name: '1. Marc · Photos · mardi' })).toHaveFocus();
    await userEvent.keyboard('{Enter}');

    expect(onAction).toHaveBeenCalledWith('select', 'chat.hitl.choice.chosen', undefined, 1);
  });

  it('an option sends the index the server gave it, whatever its place (native semantics lot 7)', async () => {
    const onAction = vi.fn();
    const shuffled = cardState({
      payload: payload({
        kind: 'entity_disambiguation',
        toolName: undefined,
        toolArgs: undefined,
        actions: [],
        options: [
          { index: 3, label: 'Marc · Devis · vendredi' },
          { index: 1, label: 'Marc · Photos · mardi' },
        ],
      }),
    });
    render(<HitlActionCard hitl={shuffled} onAction={onAction} />);

    const [first] = screen
      .getByRole('group', { name: 'chat.hitl.choice.options' })
      .querySelectorAll('button');
    await userEvent.click(first);

    expect(onAction).toHaveBeenCalledWith('select', 'chat.hitl.choice.chosen', undefined, 3);
  });

  it('cleared after its turn, the card hands the keyboard on (native semantics lot 7)', async () => {
    // The turn a decision opened ends and the card leaves with the pressed option: the
    // keyboard goes to what follows its place, never back to the page.
    function Chat({ hitl }: { hitl: HitlCardState }) {
      return (
        <main>
          <button type="button">Previous answer</button>
          <HitlActionCard hitl={hitl} onAction={vi.fn()} />
          <button type="button">Attach a file</button>
        </main>
      );
    }
    const view = render(<Chat hitl={choice('submitting')} />);
    act(() => screen.getByRole('button', { name: '2. Marc · Facture · lundi' }).focus());

    view.rerender(
      <Chat hitl={{ status: 'none', payload: null, resolution: null, submittedAction: null }} />
    );
    await act(async () => {});

    expect(screen.getByRole('button', { name: 'Attach a file' })).toHaveFocus();
  });

  it('resolved, the options give way to the outcome', () => {
    render(
      <HitlActionCard
        hitl={{ ...choice('resolved'), resolution: 'confirmed', submittedAction: 'confirm' }}
        onAction={vi.fn()}
      />
    );

    expect(screen.queryByRole('group', { name: 'chat.hitl.choice.options' })).toBeNull();
    expect(screen.getByText('chat.hitl.resolved.confirmed')).toBeInTheDocument();
  });
});

describe('HitlActionCard — a page handed to the person (ADR-403)', () => {
  const takeover = (status: HitlCardState['status'] = 'awaiting'): HitlCardState =>
    cardState({
      status,
      payload: payload({
        kind: 'draft_critique',
        draftId: 'draft_1',
        draftType: 'browser_takeover',
        draftContent: {
          takeover_id: 't-1',
          site: 'example.org',
          reason: 'sign_in',
          expires_at: '2999-01-01T00:00:00+00:00',
        },
        actions: [{ action: 'cancel', label: 'cancel', style: 'secondary' }],
        toolName: undefined,
        toolArgs: undefined,
      }),
    });

  it('is titled by what the site needs, never as a draft to review', () => {
    render(<HitlActionCard hitl={takeover()} onAction={vi.fn()} />);

    expect(screen.getAllByText('chat.browser_takeover.title').length).toBeGreaterThan(0);
    expect(screen.queryByText('chat.hitl.title.draft_critique')).toBeNull();
    expect(screen.getByRole('region', { name: 'chat.browser_takeover.title' })).toBeInTheDocument();
  });

  it('offers the wheel, and the one answer the server published beside it', () => {
    render(<HitlActionCard hitl={takeover()} onAction={vi.fn()} />);

    expect(screen.getByRole('button', { name: 'chat.browser_takeover.open' })).toBeEnabled();
    expect(screen.getByRole('button', { name: 'chat.hitl.actions.cancel' })).toBeEnabled();
    expect(screen.queryByRole('button', { name: 'chat.hitl.actions.edit' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'chat.hitl.actions.confirm' })).toBeNull();
  });

  it('declined by its button, it forwards the wire id as any card does', async () => {
    const onAction = vi.fn();
    render(<HitlActionCard hitl={takeover()} onAction={onAction} />);

    await userEvent.click(screen.getByRole('button', { name: 'chat.hitl.actions.cancel' }));

    expect(onAction).toHaveBeenCalledWith('cancel', 'chat.hitl.actions.cancel');
  });

  it('answered, it offers the wheel no more', () => {
    render(<HitlActionCard hitl={takeover('submitting')} onAction={vi.fn()} />);

    expect(screen.queryByRole('button', { name: 'chat.browser_takeover.open' })).toBeNull();
  });
});
