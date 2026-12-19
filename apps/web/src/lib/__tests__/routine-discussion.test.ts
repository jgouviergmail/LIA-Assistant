/**
 * The discussion a routine runs in, as the studio holds it (ADR-378 amendment
 * 2026-12-18): read from what the API serves, sent as the API reads it — a
 * PAIR an edit replaces whole, nothing when it did not change — and checked
 * before a save the server would refuse.
 */

import { describe, expect, it } from 'vitest';

import type { RoutineDiscussion } from '@/hooks/useScheduledActions';
import type { TextTranslationOptions, TextTranslator } from '@/i18n/types';
import {
  discussionChoiceOf,
  discussionChoiceProblem,
  discussionCreateFields,
  discussionUpdateFields,
  namedDiscussion,
  routineDiscussionLabel,
} from '@/lib/routine-discussion';
import type { ConversationSummary } from '@/types/conversation';

const RULES = { title_max_length: 10, title_pattern: '^[^\\u0000]*$' };

function annex(id: string, title: string): ConversationSummary {
  return {
    id,
    user_id: 'u',
    kind: 'secondary',
    revision: 0,
    title,
    message_count: 0,
    total_tokens: 0,
    created_at: '2026-12-18T10:00:00Z',
    updated_at: '2026-12-18T10:00:00Z',
  };
}

const DISCUSSIONS = [annex('d1', 'Veille'), annex('d2', 'Projet'), annex('d3', 'Projet')];

describe('discussionChoiceOf', () => {
  it.each<[RoutineDiscussion | undefined, ReturnType<typeof discussionChoiceOf>]>([
    [undefined, { kind: 'main' }],
    [{ state: 'main', id: null, title: null }, { kind: 'main' }],
    [
      { state: 'live', id: 'd1', title: 'Veille' },
      // The name it was served under: shown when the list's page does not hold it.
      { kind: 'existing', id: 'd1', name: 'Veille' },
    ],
    [
      { state: 'to_create', id: null, title: 'Lectures' },
      { kind: 'new', name: 'Lectures' },
    ],
    [
      { state: 'to_recreate', id: 'gone', title: 'Veille' },
      { kind: 'recreate', id: 'gone', name: 'Veille' },
    ],
  ])('reads %o as %o', (served, choice) => {
    expect(discussionChoiceOf(served)).toEqual(choice);
  });
});

describe('discussionCreateFields', () => {
  it('sends nothing for Main, the id of an existing one, the trimmed name of a new one', () => {
    expect(discussionCreateFields({ kind: 'main' })).toEqual({});
    expect(discussionCreateFields({ kind: 'existing', id: 'd1' })).toEqual({
      target_conversation_id: 'd1',
    });
    expect(discussionCreateFields({ kind: 'new', name: '  Lectures\n' })).toEqual({
      target_conversation_title: 'Lectures',
    });
  });

  it('copies a deleted discussion as the name it is recreated under', () => {
    // Duplicating a routine whose discussion was deleted: the copy waits for that name.
    expect(discussionCreateFields({ kind: 'recreate', id: 'gone', name: 'Veille' })).toEqual({
      target_conversation_title: 'Veille',
    });
  });
});

describe('discussionUpdateFields', () => {
  const live: RoutineDiscussion = { state: 'live', id: 'd1', title: 'Veille' };

  it('sends nothing when the routine keeps its discussion', () => {
    expect(discussionUpdateFields({ kind: 'existing', id: 'd1' }, live)).toEqual({});
    expect(
      discussionUpdateFields(
        { kind: 'new', name: ' Lectures ' },
        { state: 'to_create', id: null, title: 'Lectures' }
      )
    ).toEqual({});
    expect(
      discussionUpdateFields(
        { kind: 'recreate', id: 'gone', name: 'Veille' },
        { state: 'to_recreate', id: 'gone', title: 'Veille' }
      )
    ).toEqual({});
    expect(discussionUpdateFields({ kind: 'main' }, undefined)).toEqual({});
  });

  it('replaces the WHOLE pair when it changes', () => {
    expect(discussionUpdateFields({ kind: 'main' }, live)).toEqual({
      target_conversation_id: null,
      target_conversation_title: null,
    });
    expect(discussionUpdateFields({ kind: 'existing', id: 'd2' }, live)).toEqual({
      target_conversation_id: 'd2',
      target_conversation_title: null,
    });
    expect(discussionUpdateFields({ kind: 'new', name: 'Lectures ' }, live)).toEqual({
      target_conversation_id: null,
      target_conversation_title: 'Lectures',
    });
  });
});

describe('discussionChoiceProblem', () => {
  it('holds a new name to the discussion title grammar', () => {
    expect(discussionChoiceProblem({ kind: 'new', name: '   ' }, RULES, DISCUSSIONS)).toBe(
      'chat.discussions.title_required'
    );
    expect(discussionChoiceProblem({ kind: 'new', name: 'Bien trop long' }, RULES, [])).toBe(
      'chat.discussions.title_limit'
    );
  });

  it('refuses a name several discussions bear, as the server would', () => {
    expect(discussionChoiceProblem({ kind: 'new', name: 'Projet' }, RULES, DISCUSSIONS)).toBe(
      'scheduled_actions.discussion.error_ambiguous'
    );
  });

  it('accepts a name one discussion bears, a fresh name, and every other choice', () => {
    expect(discussionChoiceProblem({ kind: 'new', name: 'Veille' }, RULES, DISCUSSIONS)).toBeNull();
    expect(discussionChoiceProblem({ kind: 'new', name: 'Neuf' }, RULES, DISCUSSIONS)).toBeNull();
    expect(discussionChoiceProblem({ kind: 'main' }, RULES, DISCUSSIONS)).toBeNull();
    expect(discussionChoiceProblem({ kind: 'existing', id: 'd1' }, RULES, DISCUSSIONS)).toBeNull();
  });

  it('still refuses an unreadable name before the server rules are loaded', () => {
    expect(discussionChoiceProblem({ kind: 'new', name: '' }, undefined, undefined)).toBe(
      'chat.discussions.title_required'
    );
  });
});

describe('namedDiscussion', () => {
  it('finds the one discussion bearing exactly the trimmed name, never Main', () => {
    const main: ConversationSummary = { ...annex('m', 'Veille'), kind: 'main' };
    expect(namedDiscussion(' Veille ', [main, ...DISCUSSIONS])?.id).toBe('d1');
    expect(namedDiscussion('veille', DISCUSSIONS)).toBeNull();
    expect(namedDiscussion('Projet', DISCUSSIONS)).toBeNull();
  });
});

describe('routineDiscussionLabel', () => {
  const t: TextTranslator = (key: string, values?: TextTranslationOptions) =>
    `${key}${values ? JSON.stringify(values) : ''}`;

  it('says nothing for Main, the default', () => {
    expect(routineDiscussionLabel(undefined, t)).toBeNull();
    expect(routineDiscussionLabel({ state: 'main', id: null, title: null }, t)).toBeNull();
  });

  it('names a live discussion, and says when one is still to be made', () => {
    expect(routineDiscussionLabel({ state: 'live', id: 'd1', title: 'Veille IA' }, t)).toBe(
      'Veille IA'
    );
    expect(routineDiscussionLabel({ state: 'to_create', id: null, title: 'Veille' }, t)).toBe(
      'scheduled_actions.discussion.card_to_create{"title":"Veille"}'
    );
    expect(routineDiscussionLabel({ state: 'to_recreate', id: 'g', title: 'Veille' }, t)).toBe(
      'scheduled_actions.discussion.card_to_recreate{"title":"Veille"}'
    );
  });
});
