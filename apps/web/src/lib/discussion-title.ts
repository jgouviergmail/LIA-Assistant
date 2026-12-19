/**
 * The grammar of a discussion's title, as the API holds it — ONE rule for every
 * field where a person names a discussion: creating or renaming one, and naming
 * the one a routine runs in (ADR-378 amendment 2026-12-18), which is created as
 * typed at the routine's first run.
 *
 * The server publishes its bounds (`/config` → `conversations`): the length in
 * characters and the pattern a title must match. The trim set mirrors Python's
 * (`conversations/titles.trimmed_title`), including the four C0 separators that
 * `String.trim()` does not remove; joiners and marks inside meaningful text stay.
 */

import type { ConversationCatalogueConfig } from '@/types/conversation';

/** The bounds of a title, as the server publishes them. */
export type DiscussionTitleRules = Pick<
  ConversationCatalogueConfig,
  'title_max_length' | 'title_pattern'
>;

const TITLE_EDGES = /^[\p{White_Space}\u001c-\u001f]+|[\p{White_Space}\u001c-\u001f]+$/gu;
const VISIBLE_TITLE_CHARACTER = /[^\p{White_Space}\p{Cc}\p{Cf}\p{Mn}\p{Me}]/u;

/** A typed title as the server will store it: trimmed of the published edge set. */
export function trimDiscussionTitle(value: string): string {
  return value.replace(TITLE_EDGES, '');
}

/**
 * Why a TRIMMED title cannot be sent, as a translation key; undefined when it can.
 *
 * @param title - The title, already trimmed.
 * @param rules - The server's published bounds.
 * @param optional - Whether nothing typed is an answer (a discussion created
 *   without a title takes its first message's): an unreadable title is still refused.
 */
export function discussionTitleError(
  title: string,
  rules: DiscussionTitleRules,
  optional: boolean
): string | undefined {
  if (optional && title === '') return undefined;
  if (!VISIBLE_TITLE_CHARACTER.test(title))
    return optional ? 'chat.discussions.title_invalid' : 'chat.discussions.title_required';
  if (Array.from(title).length > rules.title_max_length) return 'chat.discussions.title_limit';
  if (!new RegExp(rules.title_pattern, 'u').test(title)) return 'chat.discussions.title_invalid';
  return undefined;
}
