/**
 * What a ticket says about itself — the four claims a card makes.
 *
 * Each test below is a way the board could state something nobody verified:
 * a peer's ticket labelled as mine, a finished ticket reproached for being
 * late, a step counter derived from a page that does not hold every step, and
 * a run refused for quota reported as a failure.
 */
import { describe, it, expect } from 'vitest';

import {
  assigneeParty,
  childProgress,
  isClosed,
  isOverdue,
  ownerParty,
  runState,
  eventLabelKey,
  heldBy,
  assignPatch,
  eventChanges,
  holderParty,
  eventLabelRepeatsChanges,
  compactEventStamp,
} from '@/lib/workboard/display';
import type { TicketRow } from '@/types/workboard';
import { makeTicket } from '@/__tests__/factories';

const ME = 'me-id';
const PEER = 'peer-id';
const PEERS = [{ peer_id: PEER, peer_display_name: 'Marie' }];

function ticket(overrides: Partial<TicketRow> = {}): TicketRow {
  return makeTicket({
    id: 't',
    owner_user_id: ME,
    title: 'T',
    effective_assignee_id: ME,
    ...overrides,
  });
}

describe('who holds it', () => {
  it('names LIA before anything else', () => {
    // `assignee_kind = lia` always runs on the OWNER's account, so the id would
    // read as "me" and hide the one fact that matters: nobody human holds it.
    expect(assigneeParty(ticket({ assignee_kind: 'lia' }), ME, PEERS)).toEqual({ kind: 'lia' });
  });

  it('names me, and names a peer', () => {
    expect(assigneeParty(ticket(), ME, PEERS)).toEqual({ kind: 'me' });
    expect(assigneeParty(ticket({ effective_assignee_id: PEER }), ME, PEERS)).toEqual({
      kind: 'peer',
      name: 'Marie',
    });
  });

  it('still says SOMEONE ELSE when the connection is gone', () => {
    // A removed connection leaves the ticket assigned until the peer hook
    // resets it. A blank there would read as « mine ».
    expect(assigneeParty(ticket({ effective_assignee_id: 'stranger' }), ME, PEERS)).toEqual({
      kind: 'unknown',
    });
  });

  it('says nothing about me when the account is not known yet', () => {
    // The session is still loading: claiming a ticket is mine before knowing
    // who I am is a guess.
    expect(assigneeParty(ticket(), undefined, PEERS)).toEqual({ kind: 'unknown' });
  });

  it('names the owner of a ticket a peer handed over', () => {
    expect(ownerParty(ticket({ owner_user_id: PEER }), ME, PEERS)).toEqual({
      kind: 'peer',
      name: 'Marie',
    });
    expect(ownerParty(ticket(), ME, PEERS)).toEqual({ kind: 'me' });
  });
});

describe('is it late', () => {
  const now = new Date('2026-09-09T12:00:00Z');

  it('is late only when a due date has passed', () => {
    expect(isOverdue(ticket({ due_at: '2026-09-08T12:00:00Z' }), now)).toBe(true);
    expect(isOverdue(ticket({ due_at: '2026-09-10T12:00:00Z' }), now)).toBe(false);
    expect(isOverdue(ticket(), now)).toBe(false);
  });

  it('never reproaches a finished ticket', () => {
    // Painting « en retard » on work the person completed is not a fact, it is
    // a reproach.
    for (const status of ['done']) {
      expect(isOverdue(ticket({ due_at: '2026-01-01T00:00:00Z', status }), now)).toBe(false);
    }
    expect(isClosed('done')).toBe(true);
    expect(isClosed('todo')).toBe(false);
  });

  it('says nothing rather than something wrong on an unreadable date', () => {
    expect(isOverdue(ticket({ due_at: 'not-a-date' }), now)).toBe(false);
  });
});

describe('how far along its steps are', () => {
  const parent = ticket({ id: 'p' });
  const children = [
    ticket({ id: 'c1', parent_id: 'p', status: 'done' }),
    ticket({ id: 'c2', parent_id: 'p', status: 'todo' }),
  ];

  it('counts the steps when the page holds the WHOLE board', () => {
    expect(childProgress(parent, [parent, ...children], 3)).toEqual({ done: 1, total: 2 });
  });

  it('says nothing at all when the page is not the whole board', () => {
    // ADR-185: a count shown to somebody is exact or it does not exist. Two
    // steps of five in hand would render « 1/2 » for a ticket with five.
    expect(childProgress(parent, [parent, ...children], 42)).toBeNull();
  });

  it('says nothing for a ticket with no steps', () => {
    expect(childProgress(parent, [parent], 1)).toBeNull();
  });
});

describe('what its last run did', () => {
  it('says nothing about a ticket no run touches', () => {
    expect(runState(ticket({ last_run_outcome: 'failed' }))).toBeNull();
  });

  it('reads the CLAIM before the previous outcome', () => {
    // A ticket LIA is running right now carries a claim; describing it with
    // the outcome of the run before would report a finished state on live work.
    expect(
      runState(
        ticket({
          assignee_kind: 'lia',
          status: 'in_progress',
          last_run_outcome: 'failed',
          run_claimed_at: '2026-09-09T10:00:00Z',
        })
      )
    ).toBe('running');
    expect(
      runState(ticket({ assignee_kind: 'lia', status: 'waiting', last_run_outcome: 'success' }))
    ).toBe('waiting');
  });

  it('reports a failure and a success', () => {
    expect(
      runState(ticket({ assignee_kind: 'lia', status: 'todo', last_run_outcome: 'failed' }))
    ).toBe('failed');
    expect(
      runState(ticket({ assignee_kind: 'lia', status: 'validating', last_run_outcome: 'success' }))
    ).toBe('succeeded');
  });

  it('never reports a skipped run as a failure', () => {
    // Quota refused it, or the conversation was busy: the run did not happen.
    // « Échoué » there would accuse LIA of something it never attempted.
    for (const outcome of ['skipped_quota', 'skipped_busy'] as const) {
      expect(
        runState(ticket({ assignee_kind: 'lia', status: 'todo', last_run_outcome: outcome }))
      ).toBeNull();
    }
  });
});

describe('what the history calls an event', () => {
  const at = '2026-09-09T10:00:00Z';

  it('keeps the kind for anything but a hand-over', () => {
    expect(eventLabelKey({ kind: 'created', payload: null })).toBe('workboard.events.created');
    expect(eventLabelKey({ kind: 'status_changed', payload: { from: 'todo', to: 'done' } })).toBe(
      'workboard.events.status_changed'
    );
  });

  it('calls a hand-over to somebody a hand-over', () => {
    expect(
      eventLabelKey({
        kind: 'assigned',
        payload: { from_kind: 'human', from_user: null, to_kind: 'human', to_user: 'peer' },
      })
    ).toBe('workboard.events.assigned');
  });

  it('calls a hand-over to LIA a hand-over too', () => {
    expect(
      eventLabelKey({
        kind: 'assigned',
        payload: { from_kind: 'human', from_user: null, to_kind: 'lia', to_user: null },
      })
    ).toBe('workboard.events.assigned');
  });

  it('calls a holder handing the ticket back a return', () => {
    expect(
      eventLabelKey({
        kind: 'assigned',
        payload: { from_kind: 'human', from_user: 'peer', to_kind: 'human', to_user: null },
      })
    ).toBe('workboard.events.returned');
  });

  it('names the connection ending when that is why the ticket came back', () => {
    // Written by the release path (lot 5): the actor is nobody, and the
    // reason is the only thing that tells this apart from a deliberate return.
    expect(
      eventLabelKey({
        kind: 'assigned',
        payload: { to_kind: 'human', reason: 'connection_removed' },
      })
    ).toBe('workboard.events.released');
  });

  it('survives an event with no payload at all', () => {
    expect(eventLabelKey({ kind: 'assigned', payload: null })).toBe('workboard.events.assigned');
    void at;
  });
});

describe('who the « holder » control shows, and what changing it sends', () => {
  const base = { owner_user_id: 'owner', assignee_kind: 'human', assignee_user_id: null };

  it('reads a NULL assignee as the owner', () => {
    // `null` IS « the owner holds it » — the convention the whole board rests
    // on, and the shape that lets a departing peer release a ticket.
    expect(heldBy(base)).toBe('me');
  });

  it('reads the owner named explicitly as the owner too', () => {
    expect(heldBy({ ...base, assignee_user_id: 'owner' })).toBe('me');
  });

  it('reads LIA whatever the id column says', () => {
    expect(heldBy({ ...base, assignee_kind: 'lia' })).toBe('lia');
    // The administration stores no account either: the kind is read first,
    // or a ticket filed in a built-in lane would read as its owner's.
    expect(heldBy({ ...base, assignee_kind: 'admin' })).toBe('admin');
  });

  it('names a peer by their id', () => {
    expect(heldBy({ ...base, assignee_user_id: 'marie' })).toBe('marie');
  });

  it('sends the keywords as keywords and an id as an id', () => {
    // Two different fields: a peer id sent as the keyword is refused, and
    // « me » sent as an id names nobody.
    expect(assignPatch('me')).toEqual({ assignee: 'me' });
    expect(assignPatch('lia')).toEqual({ assignee: 'lia' });
    expect(assignPatch('marie')).toEqual({ assignee_user_id: 'marie' });
  });
});

describe('what a history entry says changed', () => {
  it('gives a column move its two ends', () => {
    // « Colonne modifiée » is a fact nobody can act on.
    expect(eventChanges({ kind: 'status_changed', payload: { from: 'todo', to: 'done' } })).toEqual(
      [{ field: 'status', from: 'todo', to: 'done' }]
    );
  });

  it('gives a priority change its two ends', () => {
    expect(
      eventChanges({ kind: 'priority_changed', payload: { from: 'low', to: 'urgent' } })
    ).toEqual([{ field: 'priority', from: 'low', to: 'urgent' }]);
  });

  it('reports ONLY the date that actually moved', () => {
    // Setting a due date must not claim the start date changed too.
    expect(
      eventChanges({
        kind: 'dates_changed',
        payload: {
          from_start: null,
          to_start: null,
          from_due: null,
          to_due: '2026-10-15T00:00:00Z',
        },
      })
    ).toEqual([{ field: 'due', from: null, to: '2026-10-15T00:00:00Z' }]);
  });

  it('reports both dates when both moved', () => {
    expect(
      eventChanges({
        kind: 'dates_changed',
        payload: {
          from_start: '2026-09-01T00:00:00Z',
          to_start: '2026-09-05T00:00:00Z',
          from_due: '2026-09-30T00:00:00Z',
          to_due: null,
        },
      })
    ).toHaveLength(2);
  });

  it('reads a follow flag as the boolean it is', () => {
    expect(eventChanges({ kind: 'follow_changed', payload: { to: true } })).toEqual([
      { field: 'follow', on: true },
    ]);
  });

  it('gives a hand-over its two ends', () => {
    expect(
      eventChanges({
        kind: 'assigned',
        payload: { from_kind: 'human', from_user: null, to_kind: 'lia', to_user: null },
      })
    ).toEqual([
      { field: 'holder', from: { kind: 'human', user: null }, to: { kind: 'lia', user: null } },
    ]);
  });

  it('names the new holder alone when an old entry never filed the previous one', () => {
    // Before 2026-10-22 a run's hand-back and a removed connection filed the
    // destination only: inventing where the ticket came from would be a claim.
    expect(
      eventChanges({ kind: 'assigned', payload: { to_kind: 'human', reason: 'handed_back' } })
    ).toEqual([{ field: 'holder', from: null, to: { kind: 'human', user: null } }]);
  });

  it('states the first holder of a ticket created for LIA or a connection', () => {
    expect(
      eventChanges({ kind: 'created', payload: { status: 'todo', to_kind: 'lia', to_user: null } })
    ).toEqual([
      { field: 'created_in', to: 'todo' },
      { field: 'holder', from: null, to: { kind: 'lia', user: null } },
    ]);
    expect(
      eventChanges({
        kind: 'created',
        payload: { status: 'todo', to_kind: 'human', to_user: PEER },
      })
    ).toEqual([
      { field: 'created_in', to: 'todo' },
      { field: 'holder', from: null, to: { kind: 'human', user: PEER } },
    ]);
  });

  it('keeps quiet about the owner holding the ticket they created', () => {
    // « Held by: me » on every ticket a person creates for themselves would
    // repeat the obvious on every board.
    expect(
      eventChanges({
        kind: 'created',
        payload: { status: 'todo', to_kind: 'human', to_user: null },
      })
    ).toEqual([{ field: 'created_in', to: 'todo' }]);
  });

  it('says nothing about an entry that carries no payload', () => {
    expect(eventChanges({ kind: 'created', payload: null })).toEqual([]);
    expect(eventChanges({ kind: 'run_started', payload: { run_id: 'r' } })).toEqual([]);
  });
});

describe('who an end of a hand-over names', () => {
  it('reads a person-less end as the OWNER, never as the reader', () => {
    // NULL means « the owner holds it » (ADR-276): on a ticket a peer owns,
    // that end is the peer, not the person reading it.
    expect(holderParty({ kind: 'human', user: null }, PEER, ME, PEERS)).toEqual({
      kind: 'peer',
      name: 'Marie',
    });
    expect(holderParty({ kind: 'human', user: null }, ME, ME, PEERS)).toEqual({ kind: 'me' });
  });

  it('names LIA, a connection, and somebody no longer connected', () => {
    expect(holderParty({ kind: 'lia', user: null }, ME, ME, PEERS)).toEqual({ kind: 'lia' });
    expect(holderParty({ kind: 'human', user: PEER }, ME, ME, PEERS)).toEqual({
      kind: 'peer',
      name: 'Marie',
    });
    expect(holderParty({ kind: 'human', user: 'gone' }, ME, ME, PEERS)).toEqual({
      kind: 'unknown',
    });
  });
});

describe('what the card says a run did', () => {
  const lia = { status: 'in_progress', assignee_kind: 'lia' as const };

  it('reads « running » from the CLAIM, not from the column', () => {
    // A run in flight still carries the PREVIOUS run's outcome, so reading the
    // outcome first would report a finished state on live work.
    expect(
      runState({ ...lia, last_run_outcome: 'failed', run_claimed_at: '2026-09-09T10:00:00Z' })
    ).toBe('running');
  });

  it('says a run FAILED even though the column still reads « in progress »', () => {
    // A failure leaves the ticket where the run found it. Reading the column
    // said « LIA y travaille » for good, and hid the error line, which only
    // renders on `failed`.
    expect(runState({ ...lia, last_run_outcome: 'failed', run_claimed_at: null })).toBe('failed');
  });

  it('says nothing once the ticket is back in a person hands', () => {
    expect(
      runState({
        status: 'waiting',
        assignee_kind: 'human',
        last_run_outcome: 'waiting',
        run_claimed_at: null,
      })
    ).toBeNull();
  });
});

describe('a ticket LIA gave back', () => {
  it('says LIA handed it back to the reader, never « handed over » nor a bare « returned »', () => {
    // « Rendu » alone meant nothing to the owner (2026-09-09): the label names
    // who gave it and to whom.
    expect(
      eventLabelKey({ kind: 'assigned', payload: { to_kind: 'human', reason: 'handed_back' } })
    ).toBe('workboard.events.returned_by_run');
  });

  it('keeps « returned to the owner » for a peer who hands it back', () => {
    expect(
      eventLabelKey({
        kind: 'assigned',
        payload: { from_kind: 'human', from_user: 'peer', to_kind: 'human', to_user: null },
      })
    ).toBe('workboard.events.returned');
  });
});

describe('what the history calls an answer to a confirmation', () => {
  // Lot 7: the person's word moved the ticket; the wording says which word.
  it('names an approval', () => {
    expect(
      eventLabelKey({
        kind: 'status_changed',
        payload: { from: 'confirming', to: 'todo', reason: 'approve' },
      })
    ).toBe('workboard.events.approved');
  });

  it('names an amendment', () => {
    expect(
      eventLabelKey({
        kind: 'status_changed',
        payload: { from: 'confirming', to: 'todo', reason: 'amend' },
      })
    ).toBe('workboard.events.amended');
  });

  it('names a refusal', () => {
    expect(
      eventLabelKey({
        kind: 'status_changed',
        payload: { from: 'confirming', to: 'done', reason: 'refuse' },
      })
    ).toBe('workboard.events.refused');
  });

  it('keeps the hand-over to LIA that follows an answer a hand-over', () => {
    expect(
      eventLabelKey({
        kind: 'assigned',
        payload: {
          from_kind: 'human',
          from_user: null,
          to_kind: 'lia',
          to_user: null,
          reason: 'approve',
        },
      })
    ).toBe('workboard.events.assigned');
  });

  it('ignores a reason it does not know', () => {
    expect(
      eventLabelKey({ kind: 'status_changed', payload: { from: 'a', to: 'b', reason: 'later' } })
    ).toBe('workboard.events.status_changed');
  });
});

describe('what the history says about the order between tickets', () => {
  // Lot 29a: the entry is on the FOLLOWING ticket, whose wait changed.
  it('names a ticket it now comes after', () => {
    expect(eventLabelKey({ kind: 'link_added', payload: { predecessor_id: 'a' } })).toBe(
      'workboard.events.link_added'
    );
  });

  it('tells the owner removing the order from a deletion taking it', () => {
    // « Ne vient plus après un ticket » on a ticket whose predecessor was
    // deleted would hide why the wait ended.
    expect(
      eventLabelKey({ kind: 'link_removed', payload: { predecessor_id: 'a', reason: 'removed' } })
    ).toBe('workboard.events.link_removed');
    expect(
      eventLabelKey({ kind: 'link_removed', payload: { predecessor_id: 'a', reason: 'deleted' } })
    ).toBe('workboard.events.link_deleted');
  });

  it('shows no change line: the id of the ticket before is never drawn', () => {
    expect(
      eventChanges({ kind: 'link_removed', payload: { predecessor_id: 'a', reason: 'deleted' } })
    ).toEqual([]);
  });
});

describe('what the history says a checked run decided', () => {
  // Lot 29b: « LIA a terminé » alone would hide why the ticket went back to
  // work, or who closed it.
  it.each(['met', 'retry', 'unmet', 'blocked', 'unverified'])(
    'names the decision « %s »',
    outcome => {
      expect(
        eventLabelKey({
          kind: 'run_finished',
          payload: { run_id: 'r', outcome: 'success', contract: outcome },
        })
      ).toBe(`workboard.events.contract_${outcome}`);
    }
  );

  it('says the kept contract closed the ticket when it did', () => {
    expect(
      eventLabelKey({
        kind: 'run_finished',
        payload: { run_id: 'r', outcome: 'success', contract: 'met', closed: true },
      })
    ).toBe('workboard.events.contract_met_closed');
  });

  it('keeps the plain wording for a run nobody checked', () => {
    expect(
      eventLabelKey({ kind: 'run_finished', payload: { run_id: 'r', outcome: 'success' } })
    ).toBe('workboard.events.run_finished');
  });

  it('never builds a key from a decision it does not know', () => {
    // A raw `workboard.events.contract_something` on screen, in six languages.
    expect(
      eventLabelKey({
        kind: 'run_finished',
        payload: { run_id: 'r', outcome: 'success', contract: 'something' },
      })
    ).toBe('workboard.events.run_finished');
  });
});

describe('a history entry on a phone', () => {
  it('draws the change alone where the wording only names the field it changed', () => {
    expect(
      eventLabelRepeatsChanges({ kind: 'status_changed', payload: { from: 'todo', to: 'done' } })
    ).toBe(true);
    expect(
      eventLabelRepeatsChanges({ kind: 'priority_changed', payload: { from: 'low', to: 'high' } })
    ).toBe(true);
    expect(
      eventLabelRepeatsChanges({
        kind: 'assigned',
        payload: { from_kind: 'human', from_user: null, to_kind: 'lia', to_user: null },
      })
    ).toBe(true);
  });

  it('keeps a wording that says more than the change, or that has no change to say it', () => {
    // An approval says WHY the column moved; a hand-back, who gave it back.
    expect(
      eventLabelRepeatsChanges({
        kind: 'status_changed',
        payload: { from: 'review', to: 'doing', reason: 'approve' },
      })
    ).toBe(false);
    expect(
      eventLabelRepeatsChanges({
        kind: 'assigned',
        payload: { from_kind: 'human', from_user: 'peer', to_kind: 'human', to_user: null },
      })
    ).toBe(false);
    expect(eventLabelRepeatsChanges({ kind: 'created', payload: { status: 'todo' } })).toBe(false);
    expect(eventLabelRepeatsChanges({ kind: 'run_started', payload: null })).toBe(false);
    // A dates event whose dates did not move carries no change line: its wording stays.
    expect(
      eventLabelRepeatsChanges({
        kind: 'dates_changed',
        payload: { from_due: '2026-11-24', to_due: '2026-11-24' },
      })
    ).toBe(false);
  });

  it('writes the same instant shorter, the year only when it is not this one', () => {
    const instant = new Date(2026, 10, 24, 10, 32).toISOString();
    expect(compactEventStamp(instant, 'fr', 2026)).toBe('24/11 10:32');
    expect(compactEventStamp(instant, 'fr', 2027)).toBe('24/11/26 10:32');
  });
});
