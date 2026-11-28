/**
 * What a ticket's contract says on screen, decided once (lot 29b).
 *
 * The owner writes « Terminé quand… », one point per line; after a run LIA made
 * alone, a check reports what it found for each point and the SERVER decides
 * what follows (`domains/workboard/contract.py`). Nothing here re-decides it:
 * these functions only choose which sentence a decision reads as, and they are
 * conservative with what they do not know — a status or a decision the backend
 * added is read as « not kept » and « not verified », never as done.
 *
 * What counts as a POINT is the server's rule alone (the list markers, the
 * blank lines): no second parser of the owner's words lives here, so the screen
 * shows the points of a verdict, or the text as written.
 */
import { isClosed } from '@/lib/workboard/display';
import {
  CONTRACT_OUTCOMES,
  CRITERION_STATUSES,
  type ContractOutcome,
  type ContractVerdict,
  type CriterionStatus,
  type TicketRow,
} from '@/types/workboard';

/** Whether a ticket carries a contract at all. */
export function hasContract(ticket: Pick<TicketRow, 'done_when'>): boolean {
  return !!ticket.done_when?.trim();
}

/**
 * The status one point shows.
 *
 * @param status - What the API sent.
 * @returns The known status; `missing` for anything else — a point nobody
 *   proved is not kept.
 */
export function criterionStatus(status: string): CriterionStatus {
  return (CRITERION_STATUSES as readonly string[]).includes(status)
    ? (status as CriterionStatus)
    : 'missing';
}

/** How many points the last check found kept. */
export function metCount(verdict: Pick<ContractVerdict, 'criteria'>): number {
  return verdict.criteria.filter(point => criterionStatus(point.status) === 'met').length;
}

/** A sentence to translate, and the figures it names. */
export interface VerdictHeadline {
  key: string;
  values: { met: number; total: number; pass: number };
}

/**
 * Reasons the person can act on get their own sentence: a ceiling passes with
 * time, and a contract rewritten mid-run is checked by running the ticket
 * again. Every other reason is one fact for them — the check did not complete.
 */
const UNVERIFIED_KEYS: Record<string, string> = {
  quota: 'workboard.contract.unverified.quota',
  changed: 'workboard.contract.unverified.changed',
};

const UNVERIFIED_FALLBACK = 'workboard.contract.unverified.failed';

/**
 * What the panel says first about the last check.
 *
 * @param verdict - The stored verdict.
 * @returns The sentence's key and the figures it may name.
 */
export function verdictHeadline(verdict: ContractVerdict): VerdictHeadline {
  const values = {
    met: metCount(verdict),
    total: verdict.criteria.length,
    pass: verdict.passes,
  };
  const known = (CONTRACT_OUTCOMES as readonly string[]).includes(verdict.outcome);
  const outcome = known ? (verdict.outcome as ContractOutcome) : 'unverified';
  if (outcome === 'unverified') {
    const reason = known ? verdict.reason : null;
    return { key: (reason && UNVERIFIED_KEYS[reason]) || UNVERIFIED_FALLBACK, values };
  }
  return { key: `workboard.contract.verdict.${outcome}`, values };
}

/**
 * How many OPEN tickets a card waits on.
 *
 * The figure is the page's own exact aggregate (ADR-185); a closed ticket waits
 * for nothing, whatever the order still says.
 *
 * @param ticket - The card's ticket.
 * @param waitingOn - The page's aggregate, by ticket id.
 * @returns The count, 0 when it waits on nothing.
 */
export function waitsOn(
  ticket: Pick<TicketRow, 'id' | 'status'>,
  waitingOn: Readonly<Record<string, number>> | undefined
): number {
  if (isClosed(ticket.status)) return 0;
  return waitingOn?.[ticket.id] ?? 0;
}
