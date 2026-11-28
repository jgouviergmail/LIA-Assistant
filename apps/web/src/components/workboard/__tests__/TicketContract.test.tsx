/**
 * The contract « Terminé quand… » in a ticket's detail (lot 29b).
 *
 * Each test is a way the panel could cost the person something: a point typed
 * and never saved, a contract rewritten by somebody who does not own the words,
 * a « kept » the check never said, a question from LIA nobody is shown.
 * The harness echoes translation keys.
 */
import { describe, expect, it, vi, beforeEach } from 'vitest';
import userEvent from '@testing-library/user-event';

import { renderWithProviders, screen, within } from '@/__tests__/test-utils';
import { makeTicket } from '@/__tests__/factories';
import { TicketContract, type TicketContractProps } from '@/components/workboard/TicketContract';
import type { ContractVerdict, TicketRow } from '@/types/workboard';

const onPatch = vi.fn(async (_id: string, _body: unknown) => ({ ok: true }));

const LIMITS = { maxChars: 1500, maxCriteria: 10, maxPasses: 2 };

function ticket(over: Partial<TicketRow> = {}): TicketRow {
  return makeTicket({ id: 't1', owner_user_id: 'me', ...over });
}

function verdict(over: Partial<ContractVerdict> = {}): ContractVerdict {
  return {
    outcome: 'unmet',
    criteria: [
      { text: 'The venue is booked', status: 'met', evidence: 'Booking confirmed' },
      { text: 'Paul has the list', status: 'missing', evidence: 'No e-mail to Paul' },
    ],
    question: '',
    reason: null,
    passes: 0,
    ...over,
  };
}

function render(over: Partial<TicketContractProps> = {}) {
  return renderWithProviders(
    <TicketContract ticket={ticket()} iAmOwner limits={LIMITS} onPatch={onPatch} {...over} />
  );
}

beforeEach(() => {
  vi.clearAllMocks();
});

describe('the owner writes when the ticket is done', () => {
  it('offers the field even on a ticket with no contract yet', () => {
    render();

    expect(screen.getByRole('region', { name: 'workboard.contract.title' })).toBeInTheDocument();
    expect(screen.getByLabelText('workboard.contract.field')).toHaveValue('');
  });

  it('shows the points as written', () => {
    render({ ticket: ticket({ done_when: '- The venue is booked\n- Paul has the list' }) });

    expect(screen.getByLabelText('workboard.contract.field')).toHaveValue(
      '- The venue is booked\n- Paul has the list'
    );
  });

  it('saves what was typed once the field is left', async () => {
    const user = userEvent.setup();
    render();

    await user.type(screen.getByLabelText('workboard.contract.field'), 'The venue is booked');
    await user.tab();

    expect(onPatch).toHaveBeenCalledWith('t1', { done_when: 'The venue is booked' });
  });

  it('writes nothing when the field is left as it was', async () => {
    const user = userEvent.setup();
    render({ ticket: ticket({ done_when: 'The venue is booked' }) });

    await user.click(screen.getByLabelText('workboard.contract.field'));
    await user.tab();

    expect(onPatch).not.toHaveBeenCalled();
  });

  it('removes the contract when the field is emptied: an empty string, never an absent field', async () => {
    const user = userEvent.setup();
    render({ ticket: ticket({ done_when: 'The venue is booked' }) });

    await user.clear(screen.getByLabelText('workboard.contract.field'));
    await user.tab();

    expect(onPatch).toHaveBeenCalledWith('t1', { done_when: '' });
  });

  it('states the bound it is held to, and stops typing at it', () => {
    render();

    const field = screen.getByLabelText('workboard.contract.field');
    expect(field).toHaveAttribute('maxlength', '1500');
    expect(field).toHaveAccessibleDescription('workboard.contract.hint');
  });

  it('says what the field is for even before the bounds are known', () => {
    render({ limits: null });

    const field = screen.getByLabelText('workboard.contract.field');
    expect(field).not.toHaveAttribute('maxlength');
    expect(field).toHaveAccessibleDescription('workboard.contract.hint_plain');
  });
});

describe('closing the ticket once its contract is kept', () => {
  it('is asked only of a ticket that has a contract', () => {
    render();

    expect(screen.queryByRole('switch')).toBeNull();
  });

  it('is the owner’s choice for this ticket, off unless they said so', () => {
    render({ ticket: ticket({ done_when: 'The venue is booked' }) });

    expect(
      screen.getByRole('switch', { name: 'workboard.contract.close_when_met' })
    ).not.toBeChecked();
  });

  it('is written straight through', async () => {
    const user = userEvent.setup();
    render({ ticket: ticket({ done_when: 'The venue is booked' }) });

    await user.click(screen.getByRole('switch', { name: 'workboard.contract.close_when_met' }));

    expect(onPatch).toHaveBeenCalledWith('t1', { close_when_met: true });
  });
});

describe('a holder who does not own the words', () => {
  it('reads the points, and is offered no control the service would refuse', () => {
    render({
      iAmOwner: false,
      ticket: ticket({ owner_user_id: 'peer', done_when: '- The venue is booked' }),
    });

    expect(screen.getByText('- The venue is booked')).toBeInTheDocument();
    expect(screen.queryByRole('textbox')).toBeNull();
    expect(screen.queryByRole('switch')).toBeNull();
  });

  it('is shown nothing for a ticket whose owner wrote no contract', () => {
    const { container } = render({ iAmOwner: false, ticket: ticket({ owner_user_id: 'peer' }) });

    expect(container).toBeEmptyDOMElement();
  });
});

describe('what the last check found', () => {
  it('says nothing while nothing was checked', () => {
    render({ ticket: ticket({ done_when: 'The venue is booked' }) });

    expect(screen.queryByText('workboard.contract.last_check')).toBeNull();
  });

  it('names each point with its status and what the check found', () => {
    render({
      ticket: ticket({ done_when: 'x', contract_verdict: verdict() }),
    });

    const points = within(screen.getByRole('list', { name: 'workboard.contract.last_check' }));
    const [kept, missing] = points.getAllByRole('listitem');
    expect(kept).toHaveTextContent('The venue is booked');
    expect(kept).toHaveTextContent('workboard.contract.status.met');
    expect(kept).toHaveTextContent('Booking confirmed');
    expect(missing).toHaveTextContent('Paul has the list');
    expect(missing).toHaveTextContent('workboard.contract.status.missing');
    expect(missing).toHaveTextContent('No e-mail to Paul');
  });

  it('says what the check decided first', () => {
    render({ ticket: ticket({ done_when: 'x', contract_verdict: verdict() }) });

    expect(screen.getByText('workboard.contract.verdict.unmet')).toBeInTheDocument();
  });

  it('shows the question LIA needs answered', () => {
    render({
      ticket: ticket({
        done_when: 'x',
        contract_verdict: verdict({
          outcome: 'blocked',
          question: 'Menu A (25 €) or menu B (40 €)?',
          criteria: [{ text: 'The menu is chosen', status: 'blocked', evidence: 'Two options' }],
        }),
      }),
    });

    expect(screen.getByText('workboard.contract.verdict.blocked')).toBeInTheDocument();
    expect(screen.getByText('Menu A (25 €) or menu B (40 €)?')).toBeInTheDocument();
    expect(screen.getByText('workboard.contract.status.blocked')).toBeInTheDocument();
  });

  it('says why nothing was judged, and lists no point nobody judged', () => {
    render({
      ticket: ticket({
        done_when: 'x',
        contract_verdict: verdict({ outcome: 'unverified', criteria: [], reason: 'quota' }),
      }),
    });

    expect(screen.getByText('workboard.contract.unverified.quota')).toBeInTheDocument();
    expect(screen.queryByRole('list', { name: 'workboard.contract.last_check' })).toBeNull();
  });

  it('is shown to a holder too: it is what LIA did on the ticket they hold', () => {
    render({
      iAmOwner: false,
      ticket: ticket({ owner_user_id: 'peer', done_when: 'x', contract_verdict: verdict() }),
    });

    expect(screen.getByText('workboard.contract.verdict.unmet')).toBeInTheDocument();
  });
});
