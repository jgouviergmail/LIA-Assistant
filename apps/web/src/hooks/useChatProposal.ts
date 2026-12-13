'use client';

/**
 * The habit proposal the chat shows under its latest answer (ADR-375).
 *
 * One hook for the chat page: which proposal the latest answer carries (none
 * while the surface is busy, none once decided here) and the decisions on it,
 * through the inbox's own door (`useProposalDecisions`). Decided here, the
 * card leaves at once and the focus it held returns to the composer.
 */

import { useAnswerPart } from '@/hooks/useAnswerPart';
import {
  habitProposalSchema,
  useProposalDecisions,
  type HabitProposal,
  type ProposalDecisions,
} from '@/hooks/useHabitProposals';
import { CONVERSATION_MESSAGES } from '@/lib/answer-origins';
import type { Message } from '@/types/chat';

/** The proposal the latest answer carries, unread (pure, exported for tests). */
export function carriedProposal(messages: Message[]): unknown {
  const last = messages[messages.length - 1];
  return last?.role === 'assistant' ? last.metadata?.habit_proposal : undefined;
}

/**
 * Visibility rule (pure, exported for tests): the proposal read from the latest
 * answer, unless the surface is busy or the person already decided it here.
 */
export function visibleProposal(
  proposal: HabitProposal | null,
  blocked: boolean,
  decided: ReadonlySet<string>
): HabitProposal | null {
  return proposal && !blocked && !decided.has(proposal.id) ? proposal : null;
}

export interface ChatProposal {
  /** The proposal to show, already filtered — or null. */
  proposal: HabitProposal | null;
  decisions: ProposalDecisions;
}

/** Hand the focus back to the composer once the card it rested on is gone. */
function focusComposer(restoreFocus: boolean): void {
  if (restoreFocus) document.querySelector<HTMLElement>('[data-chat-composer]')?.focus();
}

export function useChatProposal(messages: Message[], busy: boolean, lng: string): ChatProposal {
  const decisions = useProposalDecisions({ lng, onDecided: focusComposer });
  // The metadata is untyped JSON: a proposal the page cannot read is said, never shown.
  const read = useAnswerPart(habitProposalSchema, carriedProposal(messages), {
    ...CONVERSATION_MESSAGES,
    part: 'habit_proposal',
  });
  return { proposal: visibleProposal(read, busy, decisions.decided), decisions };
}
