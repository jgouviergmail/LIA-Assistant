/**
 * What the history block tells a reader about a ticket's past.
 *
 * Found by a cold review of lots 4 and 5 together: the release path writes an
 * « assigned » event when a connection ends, the block rendered every
 * « assigned » as « Handed over », and a person whose peer had just left read
 * the opposite of what happened on a ticket that had come back to them. The
 * harness echoes translation keys, so the assertions read the key each event
 * resolves to.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';

import { renderWithProviders, screen } from '@/__tests__/test-utils';
import {
  CommentsBlock,
  HistoryBlock,
  LastRunBlock,
  StepsBlock,
  TicketUsageBlock,
} from '@/components/workboard/TicketDetailSections';
import type { CommentRow, EventRow, TicketRow } from '@/types/workboard';
import { makeTicket } from '@/__tests__/factories';

// The figures follow the header's own « show figures » switch, exactly as
// the chat's per-message line does.
const account = vi.hoisted(() => ({ value: { id: 'me', tokens_display_enabled: true } }));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: account.value }) }));

beforeEach(() => {
  account.value = { id: 'me', tokens_display_enabled: true };
});

function event(overrides: Partial<EventRow> = {}): EventRow {
  return {
    id: 'e1',
    actor_kind: 'user',
    actor_user_id: 'me',
    kind: 'created',
    payload: null,
    created_at: '2026-09-09T10:00:00Z',
    ...overrides,
  };
}

/** The reader owns the ticket and is connected to Marie (`peer`). */
const READER = {
  ownerId: 'me',
  meId: 'me',
  peers: [{ peer_id: 'peer', peer_display_name: 'Marie' }],
};

describe('HistoryBlock', () => {
  it('says so when there is nothing to tell', () => {
    renderWithProviders(<HistoryBlock events={[]} locale="fr" {...READER} />);

    expect(screen.getByText('workboard.detail.no_history')).toBeInTheDocument();
  });

  it('names each event by its kind', () => {
    renderWithProviders(
      <HistoryBlock
        events={[event(), event({ id: 'e2', kind: 'status_changed' })]}
        locale="fr"
        {...READER}
      />
    );

    expect(screen.getByText(/workboard\.events\.created/)).toBeInTheDocument();
    expect(screen.getByText(/workboard\.events\.status_changed/)).toBeInTheDocument();
  });

  it('does NOT call a ticket that came back « handed over »', () => {
    renderWithProviders(
      <HistoryBlock
        events={[
          event({
            kind: 'assigned',
            actor_kind: 'user',
            actor_user_id: null,
            payload: { to_kind: 'human', reason: 'connection_removed' },
          }),
        ]}
        locale="fr"
        {...READER}
      />
    );

    expect(screen.getByText(/workboard\.events\.released/)).toBeInTheDocument();
    expect(screen.queryByText(/workboard\.events\.assigned/)).not.toBeInTheDocument();
  });

  it('tells a deliberate return from a hand-over', () => {
    renderWithProviders(
      <HistoryBlock
        events={[
          event({
            id: 'e1',
            kind: 'assigned',
            payload: { from_kind: 'human', from_user: null, to_kind: 'human', to_user: 'peer' },
          }),
          event({
            id: 'e2',
            kind: 'assigned',
            payload: { from_kind: 'human', from_user: 'peer', to_kind: 'human', to_user: null },
          }),
        ]}
        locale="fr"
        {...READER}
      />
    );

    expect(screen.getByText(/workboard\.events\.assigned/)).toBeInTheDocument();
    expect(screen.getByText(/workboard\.events\.returned/)).toBeInTheDocument();
  });

  it('says who held the ticket and who holds it now', () => {
    renderWithProviders(
      <HistoryBlock
        events={[
          event({
            kind: 'assigned',
            payload: { from_kind: 'human', from_user: null, to_kind: 'human', to_user: 'peer' },
          }),
        ]}
        locale="fr"
        {...READER}
      />
    );

    expect(
      screen.getByText(
        'workboard.history.holderworkboard.history.separatorworkboard.party.me → Marie'
      )
    ).toBeInTheDocument();
  });

  it('states the first holder on the creation entry', () => {
    renderWithProviders(
      <HistoryBlock
        events={[event({ payload: { status: 'todo', to_kind: 'lia', to_user: null } })]}
        locale="fr"
        {...READER}
      />
    );

    expect(
      screen.getByText('workboard.history.holderworkboard.history.separatorworkboard.party.lia')
    ).toBeInTheDocument();
  });

  it('lets each label carry its own punctuation', () => {
    // A literal « : » published French punctuation in six languages; the
    // separator is a translated key, beside the labels it joins.
    renderWithProviders(
      <HistoryBlock
        events={[event({ kind: 'priority_changed', payload: { from: 'medium', to: 'urgent' } })]}
        locale="fr"
        {...READER}
      />
    );

    expect(
      screen.getByText(/workboard\.history\.priorityworkboard\.history\.separator/)
    ).toBeInTheDocument();
    expect(screen.queryByText(/ : /)).not.toBeInTheDocument();
  });

  it('formats the instant in the reader locale', () => {
    renderWithProviders(<HistoryBlock events={[event()]} locale="fr" {...READER} />);

    // A French short date carries the day before the month.
    expect(screen.getByText(/09\/09\/2026/)).toBeInTheDocument();
  });
});

describe('CommentsBlock', () => {
  function comment(overrides: Partial<CommentRow> = {}): CommentRow {
    return {
      id: 'c1',
      author_kind: 'lia',
      author_user_id: null,
      body: 'Deux créneaux possibles.',
      run_id: null,
      created_at: '2026-09-09T14:30:00Z',
      ...overrides,
    };
  }

  it('dates every entry, so a thread can be read in order', () => {
    // A run's question and the reply it drew are one conversation only if the
    // reader can see which came first.
    renderWithProviders(
      <CommentsBlock comments={[comment()]} locale="fr" meId="me" peers={[]}>
        <div />
      </CommentsBlock>
    );

    const stamp = screen.getByText(/09\/09\/2026/);
    expect(stamp.tagName).toBe('TIME');
    expect(stamp).toHaveAttribute('dateTime', '2026-09-09T14:30:00Z');
  });

  /** The thread as one reader sees it: who they are, whom they know, whom the page names. */
  function thread(
    rows: CommentRow[],
    reader: { meId?: string; peers?: { peer_id: string; peer_display_name: string }[] } = {},
    names: Record<string, string> = {}
  ) {
    renderWithProviders(
      <CommentsBlock
        comments={rows}
        locale="fr"
        meId={reader.meId ?? 'me'}
        peers={reader.peers ?? []}
        names={names}
      >
        <div />
      </CommentsBlock>
    );
  }

  it('still says who spoke', () => {
    thread([comment({ author_kind: 'user', author_user_id: 'me' })]);

    expect(screen.getByText('workboard.detail.author_user')).toBeInTheDocument();
  });

  it('says « you » of what the READER wrote, never of what the ticket’s owner wrote', () => {
    // The owner's words, read by the person holding their ticket: somebody
    // else's — it used to read « you » to whoever opened the thread.
    thread([comment({ author_kind: 'user', author_user_id: 'owner' })], {
      meId: 'holder',
      peers: [{ peer_id: 'owner', peer_display_name: 'Marie' }],
    });

    expect(screen.getByText('Marie')).toBeInTheDocument();
    expect(screen.queryByText('workboard.detail.author_user')).toBeNull();
  });

  it('says « you » of a holder’s own turn', () => {
    thread([comment({ author_kind: 'peer', author_user_id: 'holder' })], { meId: 'holder' });

    expect(screen.getByText('workboard.detail.author_user')).toBeInTheDocument();
  });

  it('names the administration to the author of a ticket it holds', () => {
    // Nobody names an administrator to the author: the role wrote it.
    thread([comment({ author_kind: 'admin', author_user_id: 'admin-1' })]);

    expect(screen.getByText('workboard.detail.author_admin')).toBeInTheDocument();
  });

  it('names the author and the other administrators to an administrator', () => {
    thread(
      [
        comment({ id: 'c1', author_kind: 'user', author_user_id: 'author' }),
        comment({ id: 'c2', author_kind: 'admin', author_user_id: 'admin-2' }),
        comment({ id: 'c3', author_kind: 'admin', author_user_id: 'admin-1' }),
      ],
      { meId: 'admin-1' },
      { author: 'Marie Curie', 'admin-2': 'Ada Admin' }
    );

    expect(screen.getByText('Marie Curie')).toBeInTheDocument();
    expect(screen.getByText('Ada Admin')).toBeInTheDocument();
    // Their own turn is theirs.
    expect(screen.getByText('workboard.detail.author_user')).toBeInTheDocument();
  });

  it('keeps the thread’s own word for somebody nobody names', () => {
    thread([comment({ author_kind: 'peer', author_user_id: 'gone' })]);

    expect(screen.getByText('workboard.detail.author_peer')).toBeInTheDocument();
  });

  it('says so when nothing has been said', () => {
    renderWithProviders(
      <CommentsBlock comments={[]} locale="fr" meId="me" peers={[]}>
        <div />
      </CommentsBlock>
    );

    expect(screen.getByText('workboard.detail.no_comment')).toBeInTheDocument();
  });
});

describe('LastRunBlock', () => {
  function ticket(overrides: Partial<TicketRow> = {}): TicketRow {
    return makeTicket({
      id: 't1',
      owner_user_id: 'me',
      title: 'Réserver la salle',
      status: 'validating',
      assignee_kind: 'lia',
      effective_assignee_id: 'me',
      run_count: 1,
      last_run_at: '2026-09-09T08:30:00Z',
      last_run_outcome: 'success',
      last_run_tokens_in: 1840,
      last_run_tokens_out: 260,
      last_run_tokens_cache: 1200,
      last_run_google_requests: 0,
      last_run_cost_eur: 0.012,
      total_tokens_in: 1840,
      total_tokens_out: 260,
      total_cost_eur: 0.012,
      ...overrides,
    });
  }

  it("says the run's verdict in its own words, never the column", () => {
    // A failed run leaves the ticket in the column it was found in, so the
    // column under « last run » said nothing about the run (cold review).
    renderWithProviders(<LastRunBlock ticket={ticket()} locale="fr" />);

    expect(screen.getByText('workboard.detail.outcome_success')).toBeInTheDocument();
    expect(screen.queryByText('workboard.columns.validating')).not.toBeInTheDocument();
  });

  it("shows the run's own figures in the meter's vocabulary, to the cent of a cent", () => {
    renderWithProviders(<LastRunBlock ticket={ticket()} locale="fr" />);

    expect(screen.getByText(/1 840 IN|1,840 IN/)).toBeInTheDocument();
    expect(screen.getByText(/260 OUT/)).toBeInTheDocument();
    // Six decimals, as a message's own line shows its cost.
    expect(screen.getByText(/0,012000|0\.012000/)).toBeInTheDocument();
  });

  it('keeps the figures for itself while the reader has them switched off', () => {
    account.value = { id: 'me', tokens_display_enabled: false };
    renderWithProviders(<LastRunBlock ticket={ticket()} locale="fr" />);

    expect(screen.getByText('workboard.detail.outcome_success')).toBeInTheDocument();
    expect(screen.queryByText(/IN$/)).not.toBeInTheDocument();
  });

  it('says why a postponed run did nothing, and shows no figure', () => {
    // A quota refusal is not a failure (ADR-272): it is named, not blamed.
    renderWithProviders(
      <LastRunBlock
        ticket={ticket({ last_run_outcome: 'skipped_quota', last_run_cost_eur: null })}
        locale="fr"
      />
    );

    expect(screen.getByText('workboard.detail.outcome_skipped_quota')).toBeInTheDocument();
    expect(screen.queryByText(/IN$/)).not.toBeInTheDocument();
    expect(screen.queryByText(/€/)).not.toBeInTheDocument();
  });

  it('says WHY a run failed in the reader’s language, with the evidence under it', () => {
    // The stored shape is `code: technical message`, and the panel used to
    // print it whole — so `workboard_run_failed` was the sentence a person
    // read, in English, in all six languages.
    renderWithProviders(
      <LastRunBlock
        ticket={ticket({
          last_run_outcome: 'failed',
          last_run_error: 'workboard_run_failed: Agenda injoignable',
        })}
        locale="fr"
      />
    );

    expect(screen.getByText('workboard.detail.outcome_failed')).toBeInTheDocument();
    expect(screen.getByText('workboard.run_errors.run_failed')).toBeInTheDocument();
    // The evidence stays, under the sentence and muted — never as the heading.
    expect(screen.getByText('Agenda injoignable')).toBeInTheDocument();
    expect(screen.queryByText(/workboard_run_failed:/)).not.toBeInTheDocument();
  });

  it('shows a bare code as its sentence and nothing else', () => {
    renderWithProviders(
      <LastRunBlock
        ticket={ticket({ last_run_outcome: 'failed', last_run_error: 'workboard_run_reaped' })}
        locale="fr"
      />
    );

    expect(screen.getByText('workboard.run_errors.run_reaped')).toBeInTheDocument();
    expect(screen.queryByText('workboard_run_reaped')).not.toBeInTheDocument();
  });

  it('renders nothing before any run', () => {
    const { container } = renderWithProviders(
      <LastRunBlock ticket={ticket({ last_run_outcome: null })} locale="fr" />
    );

    expect(container).toBeEmptyDOMElement();
  });

  it("states the run's cache and Google figures, as the ticket's total does", () => {
    // Owner report 2026-10-21: the total beside it showed CACHE and GOOGLE,
    // the last run showed neither.
    renderWithProviders(<LastRunBlock ticket={ticket()} locale="fr" />);

    expect(screen.getByText(/1 200 CACHE|1,200 CACHE/)).toBeInTheDocument();
    expect(screen.getByText(/0 GOOGLE/)).toBeInTheDocument();
  });

  it("leaves out a figure the run's ledger no longer states, never a zero", () => {
    renderWithProviders(
      <LastRunBlock
        ticket={ticket({ last_run_tokens_cache: null, last_run_google_requests: null })}
        locale="fr"
      />
    );

    expect(screen.getByText(/260 OUT/)).toBeInTheDocument();
    expect(screen.queryByText(/CACHE/)).not.toBeInTheDocument();
    expect(screen.queryByText(/GOOGLE/)).not.toBeInTheDocument();
  });

  it("states the ticket's cost to the cent of a cent, never a free-looking 0,00 €", () => {
    // Owner report 2026-10-21: 0,002576 € was drawn at two decimals.
    renderWithProviders(
      <TicketUsageBlock ticket={ticket({ total_cost_eur: 0.002576, total_tokens_cache: 8832 })} />
    );

    expect(screen.getByText(/0,002576|0\.002576/)).toBeInTheDocument();
    expect(screen.queryByText(/^0,00 €$|^€0\.00$/)).not.toBeInTheDocument();
  });
});

describe('StepsBlock', () => {
  // A step is born in its parent's lane, and may be filed elsewhere afterwards.
  // Repeating the parent's own category on every line would say nothing; the
  // one that DIFFERS is the information.
  const nameOf = (id: string) => ({ home: 'Maison', work: 'Travail' })[id];
  const step = (id: string, category_id: string | null) =>
    makeTicket({ id, title: `Étape ${id}`, parent_id: 'parent', category_id });

  it('names the lane of a step filed apart from its ticket', () => {
    renderWithProviders(
      <StepsBlock
        steps={[step('a', 'home'), step('b', 'work')]}
        parentCategoryId="home"
        categoryName={nameOf}
      />
    );

    const badges = screen.getAllByTestId('category-badge');
    expect(badges).toHaveLength(1);
    expect(badges[0]).toHaveTextContent('Travail');
    expect(screen.getByText('Étape b').closest('li')).toContainElement(badges[0]);
  });

  it('says nothing of a step that sits in its ticket’s own lane, or in none', () => {
    renderWithProviders(
      <StepsBlock
        steps={[step('a', 'home'), step('b', null)]}
        parentCategoryId="home"
        categoryName={nameOf}
      />
    );

    expect(screen.queryByTestId('category-badge')).toBeNull();
  });

  it('shows no badge for a category nobody can name', () => {
    renderWithProviders(<StepsBlock steps={[step('a', 'gone')]} parentCategoryId={null} />);

    expect(screen.queryByTestId('category-badge')).toBeNull();
    expect(screen.getByText('Étape a')).toBeInTheDocument();
  });
});
