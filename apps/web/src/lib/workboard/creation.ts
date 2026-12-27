/**
 * What the creation form SENDS, from what it holds (ADR-276).
 *
 * Pure, so each rule of the body is a test rather than a branch of a component:
 *
 * - **No points, no contract.** Nothing is sent, and the choice to close a kept
 *   one goes with it.
 * - **The order travels with the creation**, never after it: the ticket is born
 *   held back.
 * - **A built-in lane names no holder.** The administration holds what is filed
 *   there, so the body carries the lane and neither `assignee` nor a peer — a
 *   holder beside it would be refused. Whoever files there is told what becomes
 *   of it: the follow flag is on, whatever the form holds — the switch is not
 *   even asked in such a lane.
 * - **A category is sent only while the reader still has it.** One deleted
 *   while the form was open is left out, and the ticket is created unfiled.
 */
import { dueAtFromInput } from '@/lib/workboard/dates';
import type { PeerName } from '@/lib/workboard/display';
import { isFeedbackLane } from '@/lib/workboard/lanes';
import type {
  CategoryOption,
  ExecutionMode,
  LinkedTicket,
  TicketCreateBody,
} from '@/types/workboard';

/** What the creation form holds when it is submitted. */
export interface CreationDraft {
  title: string;
  description: string;
  /** The contract « Terminé quand… », one point per line; empty for none. */
  doneWhen: string;
  closeWhenMet: boolean;
  /** The tickets it comes after. */
  after: readonly LinkedTicket[];
  priority: string;
  /** `me`, `lia` or a connected peer's id — unread for a built-in lane. */
  assignee: string;
  /** The key of the lane it is filed in (`lanes.laneKey`). */
  lane: string;
  /** The due DAY, as the date field holds it; empty for none. */
  dueAt: string;
  executionMode: ExecutionMode;
  follow: boolean;
}

/** Who holds the ticket, or the built-in lane that decides it. */
function holderFields(
  draft: CreationDraft,
  peers: readonly PeerName[]
): Pick<TicketCreateBody, 'assignee' | 'assignee_user_id' | 'feedback_lane'> {
  if (isFeedbackLane(draft.lane)) return { feedback_lane: draft.lane };
  const peer = peers.find(connection => connection.peer_id === draft.assignee);
  // `me` and `lia` are keywords; anything else is a connected peer's id.
  return peer ? { assignee_user_id: peer.peer_id } : { assignee: draft.assignee as 'me' | 'lia' };
}

/**
 * The body of the creation a form asks for.
 *
 * @param draft - What the form holds.
 * @param peers - Accepted connections: a holder that is none of them is a keyword.
 * @param categories - The reader's own categories, as the board carries them now.
 * @returns The fields to send.
 */
export function creationBody(
  draft: CreationDraft,
  peers: readonly PeerName[],
  categories: readonly CategoryOption[]
): TicketCreateBody {
  const contract = draft.doneWhen.trim();
  return {
    title: draft.title.trim(),
    description: draft.description.trim() || null,
    ...(contract ? { done_when: contract, close_when_met: draft.closeWhenMet } : {}),
    ...(draft.after.length > 0 ? { after: draft.after.map(ticket => ticket.id) } : {}),
    priority: draft.priority,
    ...holderFields(draft, peers),
    ...(categories.some(row => row.id === draft.lane) ? { category_id: draft.lane } : {}),
    due_at: dueAtFromInput(draft.dueAt),
    execution_mode: draft.executionMode,
    follow: draft.follow || isFeedbackLane(draft.lane),
  };
}
