/**
 * hitl-payload — « Confirm and stop asking » travels with what it grants (ADR-418).
 *
 * The fixture mirrors what the server sends (`services/hitl/action_requests.draft_card_controls`
 * and `authority/offer.standing_offer`): the button and its offer, both or neither. A button
 * whose offer is missing or partial is dropped, never shown with nothing to list.
 */

import { describe, it, expect } from 'vitest';

import { normalizeHitlPayload } from '@/lib/hitl-payload';

function wire(request: Record<string, unknown>): Record<string, unknown> {
  return {
    message_id: 'hitl_mail',
    action_requests: [
      {
        type: 'draft_critique',
        draft_type: 'email',
        draft_id: 'draft-1',
        draft_content: { to: 'alice@example.com', subject: 'Hello' },
        available_actions: [
          { action: 'confirm', label: 'confirm', style: 'primary' },
          { action: 'confirm_always', label: 'confirm_always', style: 'secondary' },
          { action: 'edit', label: 'edit', style: 'secondary' },
          { action: 'cancel', label: 'cancel', style: 'destructive' },
        ],
        ...request,
      },
    ],
  };
}

const OFFER = { act: 'mail', targets: [{ kind: 'address', key: 'alice@example.com' }] };

describe('normalizeHitlPayload — stop asking', () => {
  it('keeps the button with the offer it grants', () => {
    const result = normalizeHitlPayload(wire({ standing_offer: OFFER }));

    expect(result?.standingOffer).toEqual(OFFER);
    expect(result?.actions.map(option => option.action)).toEqual([
      'confirm',
      'confirm_always',
      'edit',
      'cancel',
    ]);
  });

  it.each([
    ['no offer', {}],
    ['an offer without targets', { standing_offer: { act: 'mail', targets: [] } }],
    [
      'an offer with a partial target',
      { standing_offer: { act: 'mail', targets: [{ kind: 'address' }] } },
    ],
    ['an offer without an act', { standing_offer: { targets: OFFER.targets } }],
  ])('drops the button with %s', (_case, request) => {
    const result = normalizeHitlPayload(wire(request));

    expect(result?.standingOffer).toBeUndefined();
    expect(result?.actions.map(option => option.action)).toEqual(['confirm', 'edit', 'cancel']);
  });

  it('never offers it on another kind of card', () => {
    const result = normalizeHitlPayload({
      message_id: 'hitl_tool',
      action_requests: [
        {
          type: 'tool_confirmation',
          tool_name: 'some_tool',
          available_actions: [
            { action: 'confirm', label: 'confirm', style: 'primary' },
            { action: 'confirm_always', label: 'confirm_always', style: 'secondary' },
            { action: 'cancel', label: 'cancel', style: 'destructive' },
          ],
          standing_offer: OFFER,
        },
      ],
    });

    expect(result?.actions.map(option => option.action)).toEqual(['confirm', 'cancel']);
  });
});
