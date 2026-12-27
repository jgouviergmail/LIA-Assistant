/**
 * What the creation form sends, from what it holds.
 *
 * The body is where a form's choices become a write the server judges: a
 * holder named beside a built-in lane is refused, a category deleted while the
 * form was open is unknown, a contract with no point is no contract. Each case
 * is one of those rules, read on the body itself.
 */
import { describe, it, expect } from 'vitest';

import { creationBody, type CreationDraft } from '@/lib/workboard/creation';
import { UNFILED_LANE } from '@/lib/workboard/lanes';

const PEERS = [{ peer_id: 'peer-1', peer_display_name: 'Marie' }];
const CATEGORIES = [{ id: 'home', name: 'Home' }];

function draft(overrides: Partial<CreationDraft> = {}): CreationDraft {
  return {
    title: '  The reminder never rang  ',
    description: '',
    doneWhen: '',
    closeWhenMet: false,
    after: [],
    priority: 'medium',
    assignee: 'me',
    lane: UNFILED_LANE,
    dueAt: '',
    executionMode: 'react',
    follow: false,
    ...overrides,
  };
}

describe('creationBody', () => {
  it('sends an ordinary ticket to its holder, filed nowhere', () => {
    const body = creationBody(draft(), PEERS, CATEGORIES);
    expect(body.title).toBe('The reminder never rang');
    expect(body.description).toBeNull();
    expect(body.assignee).toBe('me');
    expect(body.follow).toBe(false);
    expect(body).not.toHaveProperty('category_id');
    expect(body).not.toHaveProperty('feedback_lane');
    expect(body).not.toHaveProperty('done_when');
    expect(body).not.toHaveProperty('after');
  });

  it.each(['ideas', 'bugs'] as const)(
    'files in the built-in lane %s and names NO holder — the lane decides it',
    lane => {
      // The holder field still holds what the person chose before picking the lane.
      for (const assignee of ['me', 'lia', 'peer-1']) {
        const body = creationBody(draft({ lane, assignee }), PEERS, CATEGORIES);
        expect(body.feedback_lane).toBe(lane);
        expect(body).not.toHaveProperty('assignee');
        expect(body).not.toHaveProperty('assignee_user_id');
        expect(body).not.toHaveProperty('category_id');
      }
    }
  );

  it('turns the follow flag on for a built-in lane, whatever the switch said', () => {
    expect(creationBody(draft({ lane: 'bugs', follow: false }), PEERS, CATEGORIES).follow).toBe(
      true
    );
    expect(creationBody(draft({ follow: true }), PEERS, CATEGORIES).follow).toBe(true);
  });

  it('sends a category only while the reader still has it', () => {
    expect(creationBody(draft({ lane: 'home' }), PEERS, CATEGORIES).category_id).toBe('home');
    // Deleted while the form was open: the ticket is created unfiled.
    expect(creationBody(draft({ lane: 'gone' }), PEERS, CATEGORIES)).not.toHaveProperty(
      'category_id'
    );
  });

  it('names a connected person by id and the two keywords as keywords', () => {
    expect(creationBody(draft({ assignee: 'peer-1' }), PEERS, CATEGORIES)).toMatchObject({
      assignee_user_id: 'peer-1',
    });
    expect(creationBody(draft({ assignee: 'lia' }), PEERS, CATEGORIES)).toMatchObject({
      assignee: 'lia',
    });
  });

  it('sends a contract only when it has points, with the choice to close a kept one', () => {
    const body = creationBody(
      draft({ doneWhen: '  The report is sent  ', closeWhenMet: true }),
      PEERS,
      CATEGORIES
    );
    expect(body).toMatchObject({ done_when: 'The report is sent', close_when_met: true });
    expect(
      creationBody(draft({ doneWhen: '   ', closeWhenMet: true }), PEERS, [])
    ).not.toHaveProperty('close_when_met');
  });

  it('sends the order with the creation', () => {
    const after = [
      { id: 't-1', title: 'Write the report', status: 'todo' },
      { id: 't-2', title: 'Review it', status: 'todo' },
    ];
    expect(creationBody(draft({ after }), PEERS, CATEGORIES).after).toEqual(['t-1', 't-2']);
  });
});
