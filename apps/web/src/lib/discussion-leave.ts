/**
 * Leaving the discussion on screen: when it is allowed, and where the history
 * search may lead (lot 12).
 *
 * ONE rule for every way out of a discussion — the switcher, and a history
 * search result found in another discussion: a turn keeps running in the
 * background only where the deployment runs it there; elsewhere, leaving
 * mid-turn is held. Unknown rules (an API that publishes none) hold too.
 */

import type { DiscussionSearchResult } from '@/hooks/useConversation';
import type {
  ConversationCatalogueConfig,
  ConversationCataloguePage,
  ConversationSummary,
} from '@/types/conversation';

export function leavingCancelsTurn(
  typing: boolean,
  rules: ConversationCatalogueConfig | undefined
): boolean {
  return typing && rules?.background_runs_enabled !== true;
}

export interface DiscussionReach {
  /** The discussion on screen; `null` for Main before its first message. */
  currentId: string | null;
  /** Opens the discussion holding a result; absent while leaving would cancel a turn. */
  openResult?: (row: DiscussionSearchResult) => void;
  /**
   * Opens a discussion a notification named, by its id (Main's own id, or
   * `null`, opens Main); absent while leaving would cancel a turn.
   */
  openById?: (id: string | null) => void;
}

/**
 * Where the history search may lead beyond the discussion on screen.
 *
 * The search itself always reaches the whole account (every discussion, and what
 * the exchange history kept of one since reset or deleted, ADR-417); what this
 * decides is whether a result found in ANOTHER discussion may open it — through
 * the switcher's own door, `open`.
 */
export function discussionReach(args: {
  switcher: { rules: ConversationCatalogueConfig; page?: ConversationCataloguePage } | undefined;
  current: ConversationSummary | null;
  typing: boolean;
  open: (id: string | null) => void;
}): DiscussionReach {
  const { switcher, current, typing, open } = args;
  const currentId = current?.id ?? null;
  if (!switcher || leavingCancelsTurn(typing, switcher.rules)) return { currentId };
  return {
    currentId,
    openResult: row => open(row.conversation_kind === 'secondary' ? row.conversation_id : null),
    // Main is opened as Main (no coordinates), never as a selection of its id.
    openById: id =>
      open(
        id === null || switcher.page?.items.find(row => row.id === id)?.kind === 'main' ? null : id
      ),
  };
}
