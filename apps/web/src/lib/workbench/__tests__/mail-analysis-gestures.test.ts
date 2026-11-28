/**
 * What a proposal of the inbox analysis opens (`lib/workbench/mail-analysis-gestures`).
 *
 * Measured 2026-11-24 on a dev account: « they invite us on 05/12, remember to buy them
 * flowers » offered nothing to click. What must hold now: each thing the mail brings opens the
 * Tools' own form, prefilled with what the analysis read — the appointment on its day (its time
 * left to the form's default when the mail gives none, so the form marks it to review), the
 * task due on its day, the reminder once on its day —, a way back to the mail in each; a person
 * the appointment is at is named so that their address may fill an empty place; a change to a
 * listed record opens that record where it lives; nothing is written by the click.
 *
 * Owner, 2026-11-25: an appointment made from a mail invites who wrote it — the sender's address
 * is the form's first guest, the person free to remove it before saving. Never the reader
 * themselves, nor a mailbox that says it reads no answer: an invitation would go nowhere.
 */
import { describe, expect, it } from 'vitest';

import { mailAnalysisRowFixture } from '@/__tests__/fixtures/mail-analysis';
import {
  placeOfAddresses,
  proposalGesture,
  type GestureFrame,
} from '@/lib/workbench/mail-analysis-gestures';
import type { MailItem, MailProposal } from '@/types/mail-analysis';

const FRAME: GestureFrame = { lng: 'fr' };
/** The mail the fixture's row is: the source of whatever its proposals make or change. */
const SOURCE = { message_id: 'm-1' };

const DINNER: MailItem = {
  kind: 'event',
  title: 'Dîner chez Paul Martin',
  day: '2026-12-05',
  at: null,
  place: '',
  person: 'Paul Martin',
};
const FLOWERS: MailItem = {
  kind: 'task',
  title: 'Acheter des fleurs',
  day: '2026-12-05',
  at: null,
  place: '',
  person: '',
};

function proposal(kind: MailProposal['kind'], extra: Partial<MailProposal> = {}): MailProposal {
  return { kind, record: null, item: null, ...extra };
}

const ROW = mailAnalysisRowFixture({ subject: 'Soirée chez les Martin', items: [DINNER, FLOWERS] });

describe('a creation opens its form prefilled with what the mail brings', () => {
  it('an appointment of a day leaves its time to the form, which marks it to review', () => {
    const gesture = proposalGesture(proposal('event_create', { item: DINNER }), ROW, FRAME);

    expect(gesture).toEqual({
      kind: 'create',
      person: 'Paul Martin',
      handoff: {
        kind: 'event',
        summary: 'Dîner chez Paul Martin',
        // Owner, 2026-11-25: what to remember of the mail, never a link — the mail is the
        // event's source, kept once the form is saved.
        description: ROW.summary,
        source: SOURCE,
        proposal: {
          summary: 'Dîner chez Paul Martin',
          start_date: '2026-12-05',
          start_time: null,
          end_date: null,
          end_time: null,
          all_day: false,
          location: '',
          description: ROW.summary,
          attendees: ['claire@example.com'],
          repeat: 'none',
          conference: false,
        },
      },
    });
    expect(JSON.stringify(gesture)).not.toContain('http');
  });

  it('an appointment invites who wrote the mail, by their address', () => {
    const row = mailAnalysisRowFixture({
      sender_name: 'Inès Moreau',
      sender_address: '  Ines.Moreau@Example.org ',
      sender_kind: 'unknown',
    });

    const gesture = proposalGesture(proposal('event_create', { item: DINNER }), row, FRAME);

    expect(gesture?.kind === 'create' && gesture.handoff).toMatchObject({
      proposal: { attendees: ['Ines.Moreau@Example.org'] },
    });
  });

  it.each([
    ['the reader themselves', { sender_kind: 'reader' as const }],
    ['a sender with no address', { sender_address: '' }],
    ['a mailbox that reads no answer', { sender_address: 'no-reply@booking.example' }],
    ['a mailbox that reads no answer, in one word', { sender_address: 'NoReply@shop.example' }],
    ['a do-not-reply mailbox', { sender_address: 'do_not_reply@bank.example' }],
    ['a French one', { sender_address: 'ne-pas-repondre@mairie.example' }],
    ['a German one', { sender_address: 'nicht.antworten@amt.example' }],
    ['a Spanish one', { sender_address: 'no-responder@tienda.example' }],
    ['an Italian one', { sender_address: 'non-rispondere@comune.example' }],
  ])('an appointment invites nobody when the mail comes from %s', (_who, sender) => {
    const row = mailAnalysisRowFixture(sender);

    const gesture = proposalGesture(proposal('event_create', { item: DINNER }), row, FRAME);

    expect(gesture?.kind === 'create' && gesture.handoff).toMatchObject({
      proposal: { attendees: [] },
    });
  });

  it.each(['bruno.reply@example.org', 'reply.norbert@example.org', 'nono@example.org'])(
    'a person whose name only looks like such a mailbox is still invited (%s)',
    address => {
      // Whole words of the address decide: « bruno.reply » holds « noreply » only once joined.
      const row = mailAnalysisRowFixture({ sender_address: address });

      const gesture = proposalGesture(proposal('event_create', { item: DINNER }), row, FRAME);

      expect(gesture?.kind === 'create' && gesture.handoff).toMatchObject({
        proposal: { attendees: [address] },
      });
    }
  );

  it('an appointment at a time and a place carries both, and looks no address up', () => {
    const timed = { ...DINNER, at: '19:30:00', place: '12 rue des Lilas, Lyon' };

    const gesture = proposalGesture(proposal('event_create', { item: timed }), ROW, FRAME);

    expect(gesture?.kind === 'create' && gesture.person).toBeNull();
    expect(gesture?.kind === 'create' && gesture.handoff).toMatchObject({
      proposal: {
        start_date: '2026-12-05',
        start_time: '19:30',
        location: '12 rue des Lilas, Lyon',
      },
    });
  });

  it('a creation the analysis did not describe opens on the mail and its appointment', () => {
    const row = mailAnalysisRowFixture({
      subject: 'Point budget',
      event_start: '2026-11-26T14:00:00',
      event_on: '2026-11-26',
    });

    const gesture = proposalGesture(proposal('event_create'), row, FRAME);

    expect(gesture?.kind === 'create' && gesture.handoff).toMatchObject({
      kind: 'event',
      summary: 'Point budget',
      proposal: { start_date: '2026-11-26', start_time: '14:00' },
    });
  });

  it('a task is due on its day, its mail kept as its source', () => {
    expect(proposalGesture(proposal('task_create', { item: FLOWERS }), ROW, FRAME)).toEqual({
      kind: 'create',
      person: null,
      handoff: {
        kind: 'task',
        title: 'Acheter des fleurs',
        notes: ROW.summary,
        due: '2026-12-05',
        source: SOURCE,
      },
    });
  });

  it('a reminder rings once, on its day, at its time when the mail gives one', () => {
    const call: MailItem = {
      kind: 'reminder',
      title: 'Appeler le notaire',
      day: '2026-11-30',
      at: '09:15:00',
      place: '',
      person: '',
    };

    const gesture = proposalGesture(proposal('reminder_create', { item: call }), ROW, FRAME);

    expect(gesture?.kind === 'create' && gesture.handoff).toMatchObject({
      kind: 'reminder',
      source: SOURCE,
      reminder: {
        content: 'Appeler le notaire',
        recurrence: {
          freq: 'once',
          anchor_date: '2026-11-30',
          times: { mode: 'at', at: [{ hour: 9, minute: 15 }] },
        },
      },
    });
  });

  it('a reminder with no day is left to its form', () => {
    const vague: MailItem = { ...FLOWERS, kind: 'reminder', day: null };

    const gesture = proposalGesture(proposal('reminder_create', { item: vague }), ROW, FRAME);

    expect(gesture?.kind === 'create' && gesture.handoff).toEqual({
      kind: 'reminder',
      reminder: { content: 'Acheter des fleurs', recurrence: null },
      source: SOURCE,
    });
  });

  it('an answer opens the composer on the mail', () => {
    expect(proposalGesture(proposal('reply'), ROW, FRAME)).toEqual({ kind: 'reply' });
  });
});

describe('a change opens the listed record where it lives, its mail offered as its source', () => {
  // In a language the addresses carry (French, the default one, carries none).
  const english: GestureFrame = { ...FRAME, lng: 'en' };

  it('an event opens on its day in its calendar', () => {
    const record = {
      kind: 'event' as const,
      target: 'evt-1',
      container: 'cal-main',
      title: 'Réunion budget',
      when: '2026-11-26 14:00–15:00',
    };

    const gesture = proposalGesture(proposal('event_update', { record }), ROW, english);

    expect(gesture).toEqual({
      kind: 'open',
      href: '/en/dashboard/tools/calendar?day=2026-11-26&cal=cal-main&event=evt-1',
      record: { kind: 'event', container: 'cal-main', id: 'evt-1' },
      source: SOURCE,
    });
  });

  it('a task opens in its list, a reminder among the reminders', () => {
    const task = {
      kind: 'task' as const,
      target: 't-1',
      container: 'list-1',
      title: 'Envoyer',
      when: 'due 2026-11-25',
    };
    const reminder = { ...task, kind: 'reminder' as const, target: 'r-1', container: '' };

    expect(proposalGesture(proposal('task_delete', { record: task }), ROW, english)).toEqual({
      kind: 'open',
      href: '/en/dashboard/tools/tasks?list=list-1&task=t-1',
      record: { kind: 'task', container: 'list-1', id: 't-1' },
      source: SOURCE,
    });
    expect(
      proposalGesture(proposal('reminder_update', { record: reminder }), ROW, english)
    ).toEqual({
      kind: 'open',
      href: expect.stringMatching(/^\/en\/.*reminders/),
      record: { kind: 'reminder', container: '', id: 'r-1' },
      source: SOURCE,
    });
  });

  it('a change naming no record offers nothing', () => {
    expect(proposalGesture(proposal('event_delete'), ROW, FRAME)).toBeNull();
  });
});

describe('the place an address fills', () => {
  it('is the first address, its lines on one line', () => {
    expect(
      placeOfAddresses([
        { formatted: '12 rue des Lilas\n69003 Lyon', type: 'home' },
        { formatted: '1 place Bellecour', type: 'work' },
      ])
    ).toBe('12 rue des Lilas, 69003 Lyon');
  });

  it('is nothing for a contact with no address', () => {
    expect(placeOfAddresses([])).toBeNull();
    expect(placeOfAddresses([{ formatted: '  \n ', type: null }])).toBeNull();
  });
});
