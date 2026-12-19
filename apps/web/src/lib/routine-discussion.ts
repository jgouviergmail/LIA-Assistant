/**
 * The discussion a routine runs in, as the studio holds it (ADR-378 amendment
 * 2026-12-18).
 *
 * The API serves where a routine runs (`target_discussion`) and reads what it
 * is told to run in as a PAIR — a side discussion by identity, or a name — that
 * an edit replaces whole. The studio's choice is one of four: Main, a side
 * discussion that exists, a new name (created at the routine's first run, or
 * the discussion already bearing exactly that name), or — for an edited routine
 * whose discussion was deleted — that discussion kept as it is, recreated under
 * its name at the next run.
 */

import type {
  RoutineDiscussion,
  ScheduledActionCreate,
  ScheduledActionUpdate,
} from '@/hooks/useScheduledActions';
import type { TextTranslator } from '@/i18n/types';
import {
  discussionTitleError,
  trimDiscussionTitle,
  type DiscussionTitleRules,
} from '@/lib/discussion-title';
import type { ConversationSummary } from '@/types/conversation';

/**
 * What the form holds for where a routine runs. An existing discussion read from
 * a routine keeps the name it was served under, which the list shows when its
 * own page does not hold it (beyond its bound, or not read).
 */
export type DiscussionChoice =
  | { kind: 'main' }
  | { kind: 'existing'; id: string; name?: string }
  | { kind: 'new'; name: string }
  | { kind: 'recreate'; id: string; name: string };

/** The default: Main, which every routine ran in before it could name another. */
export const MAIN_DISCUSSION: DiscussionChoice = { kind: 'main' };

type DiscussionFields = Pick<
  ScheduledActionUpdate,
  'target_conversation_id' | 'target_conversation_title'
>;

/**
 * The choice a routine being edited, or duplicated, starts from.
 *
 * @param discussion - What the API serves; absent (an older payload) reads as Main.
 */
export function discussionChoiceOf(discussion: RoutineDiscussion | undefined): DiscussionChoice {
  switch (discussion?.state) {
    case 'live':
      return discussion.id
        ? { kind: 'existing', id: discussion.id, name: discussion.title ?? undefined }
        : MAIN_DISCUSSION;
    case 'to_create':
      return { kind: 'new', name: discussion.title ?? '' };
    case 'to_recreate':
      return discussion.id
        ? { kind: 'recreate', id: discussion.id, name: discussion.title ?? '' }
        : { kind: 'new', name: discussion.title ?? '' };
    default:
      return MAIN_DISCUSSION;
  }
}

/** What a creation sends: nothing for Main. */
export function discussionCreateFields(
  choice: DiscussionChoice
): Pick<ScheduledActionCreate, 'target_conversation_id' | 'target_conversation_title'> {
  switch (choice.kind) {
    case 'existing':
      return { target_conversation_id: choice.id };
    case 'new':
    case 'recreate':
      // A copy of a routine whose discussion was deleted waits for that name.
      return { target_conversation_title: trimDiscussionTitle(choice.name) };
    case 'main':
      return {};
  }
}

/** A choice as a comparable key: a name as it will be stored. */
function choiceKey(choice: DiscussionChoice): string {
  switch (choice.kind) {
    case 'main':
      return 'main';
    case 'existing':
      return `existing:${choice.id}`;
    case 'recreate':
      return `recreate:${choice.id}`;
    case 'new':
      return `new:${trimDiscussionTitle(choice.name)}`;
  }
}

/**
 * What an edit sends: the WHOLE pair when the discussion changed, else nothing.
 *
 * @param choice - The form's choice.
 * @param stored - Where the routine runs now, as the API served it.
 */
export function discussionUpdateFields(
  choice: DiscussionChoice,
  stored: RoutineDiscussion | undefined
): DiscussionFields {
  if (choiceKey(choice) === choiceKey(discussionChoiceOf(stored))) return {};
  switch (choice.kind) {
    case 'main':
      return { target_conversation_id: null, target_conversation_title: null };
    case 'existing':
      return { target_conversation_id: choice.id, target_conversation_title: null };
    case 'new':
      return {
        target_conversation_id: null,
        target_conversation_title: trimDiscussionTitle(choice.name),
      };
    case 'recreate':
      // Only the stored discussion is offered this way: keeping it changes nothing.
      return {};
  }
}

/** The side discussions bearing exactly this name, as it will be stored (never Main). */
function bearers(name: string, discussions: readonly ConversationSummary[]): ConversationSummary[] {
  const wanted = trimDiscussionTitle(name);
  return discussions.filter(row => row.kind === 'secondary' && row.title === wanted);
}

/**
 * The one side discussion already bearing a typed name, which the routine will
 * run in instead of a twin; null when none or several bear it.
 */
export function namedDiscussion(
  name: string,
  discussions: readonly ConversationSummary[]
): ConversationSummary | null {
  const found = bearers(name, discussions);
  return found.length === 1 ? found[0] : null;
}

/**
 * Why the choice cannot be saved, as a translation key; null when it can.
 *
 * The server's own refusals, said before the request: a name the discussion
 * title grammar refuses, or one several side discussions bear.
 *
 * @param choice - The form's choice.
 * @param rules - The server's title bounds; undefined while `/config` loads.
 * @param discussions - The listed side discussions; undefined while they load.
 */
export function discussionChoiceProblem(
  choice: DiscussionChoice,
  rules: DiscussionTitleRules | undefined,
  discussions: readonly ConversationSummary[] | undefined
): string | null {
  if (choice.kind !== 'new') return null;
  const name = trimDiscussionTitle(choice.name);
  const invalid = rules
    ? discussionTitleError(name, rules, false)
    : discussionTitleError(name, { title_max_length: Infinity, title_pattern: '' }, false);
  if (invalid) return invalid;
  if (discussions && bearers(name, discussions).length > 1) {
    return 'scheduled_actions.discussion.error_ambiguous';
  }
  return null;
}

/**
 * What a routine's card says of where it runs; null for Main, the default.
 *
 * @param discussion - What the API serves.
 * @param t - The reader's translator.
 */
export function routineDiscussionLabel(
  discussion: RoutineDiscussion | undefined,
  t: TextTranslator
): string | null {
  switch (discussion?.state) {
    case 'live':
      return discussion.title;
    case 'to_create':
      return t('scheduled_actions.discussion.card_to_create', { title: discussion.title });
    case 'to_recreate':
      return t('scheduled_actions.discussion.card_to_recreate', { title: discussion.title });
    default:
      return null;
  }
}
