/**
 * What a rehearsal's controls read before they act: whether a paid run is under way, and whether
 * a stopped exchange may be replayed or restated. One reading for the Theatre and the Language
 * Quarter, so a button cannot be offered on one screen and withheld on the other.
 */

/** The part of a training workspace controller these predicates read. */
export interface RunView {
  sequenceBusy: boolean;
  canWrite: boolean;
  run: { status: string };
  workspace: { data?: { unfinished_run?: unknown; unfinished_live?: unknown } | null };
}

/**
 * Whether a paid run is under way for the person: a sequence being written, a request out, or
 * one the server still holds (another tab's).
 *
 * @param theatre - The workspace controller.
 * @returns True while any of the three holds.
 */
export function trainingRunBusy(theatre: RunView): boolean {
  return (
    theatre.sequenceBusy ||
    theatre.run.status === 'busy' ||
    Boolean(theatre.workspace.data?.unfinished_run)
  );
}

/**
 * Whether a stopped exchange may be acted on (replayed from a passage, a caption restated): the
 * session is paused, under review or closed, no run is under way, no voice connection is still
 * closing, and the session may be written.
 *
 * @param theatre - The workspace controller.
 * @param attempt - The session's phase.
 * @returns True when the exchange is settled.
 */
export function exchangeSettled(theatre: RunView, attempt: { phase: string }): boolean {
  return (
    ['paused', 'review', 'closed'].includes(attempt.phase) &&
    !trainingRunBusy(theatre) &&
    !theatre.workspace.data?.unfinished_live &&
    theatre.canWrite
  );
}
