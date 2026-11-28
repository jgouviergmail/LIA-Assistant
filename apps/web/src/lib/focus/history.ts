import type {
  FocusContent,
  FocusEraseItem,
  FocusInterval,
  FocusOutcome,
  FocusPreparationSeed,
  FocusSession,
  FocusWorkspace,
} from '@/types/focus';
import { stillReadable } from '@/lib/retention';

export interface FocusHistoryEntry {
  id: string;
  date: string;
  session: FocusSession;
  content: FocusContent;
  interval?: FocusInterval;
  outcome?: FocusOutcome;
}

/** Project the server's combined page once; a saved recap remains after its source expires. */
export function historyEntries(data: FocusWorkspace, now: number): FocusHistoryEntry[] {
  const intervals = data.intervals.filter(row => row.content && stillReadable(row.expires_at, now));
  const copies = new Map(data.outcomes.map(row => [row.interval_id, row]));
  const entries: FocusHistoryEntry[] = intervals.map(interval => {
    const outcome = copies.get(interval.id);
    return {
      id: outcome?.id ?? interval.id,
      date: outcome?.created_at ?? interval.created_at,
      session: outcome?.session ?? interval.session,
      content: outcome?.content ?? interval.content!,
      interval,
      outcome,
    };
  });
  const shown = new Set(intervals.map(row => row.id));
  for (const outcome of data.outcomes) {
    if (!outcome.interval_id || !shown.has(outcome.interval_id))
      entries.push({
        id: outcome.id,
        date: outcome.created_at,
        session: outcome.session,
        content: outcome.content,
        outcome,
      });
  }
  return entries.sort(
    (a, b) => Date.parse(b.date) - Date.parse(a.date) || b.id.localeCompare(a.id)
  );
}

/** What deleting one history entry asks of the server: a session with its kept recap, or the recap. */
export function eraseItem(entry: FocusHistoryEntry): FocusEraseItem[] {
  if (entry.interval)
    return [{ kind: 'interval', id: entry.interval.id, revision: entry.interval.revision }];
  return entry.outcome ? [{ kind: 'outcome', id: entry.outcome.id }] : [];
}

/** Equal titles do not confer identity; only the server's explicit continuation does. */
export function sessionGroups(entries: readonly FocusHistoryEntry[]) {
  const groups = new Map<string, { session: FocusSession; entries: FocusHistoryEntry[] }>();
  for (const entry of entries) {
    const group = groups.get(entry.session.id);
    if (group) group.entries.push(entry);
    else groups.set(entry.session.id, { session: entry.session, entries: [entry] });
  }
  return [...groups.values()];
}

type DurationBounds = Pick<
  FocusWorkspace['bounds'],
  'duration_min' | 'duration_max' | 'duration_default'
>;

/**
 * A NEW, independent session prepared with the settings of a finished one: its
 * title, planned time and ticket, and no lineage (the server reads an absent
 * `resume_from` as a brand-new session). The planned time is settled on whole
 * minutes inside the published bounds: a late shared start leaves seconds the
 * form cannot show, and the bounds may have moved since.
 */
export function duplicateSeed(
  intention: string,
  plannedSeconds: number | null | undefined,
  ticketId: string | null,
  bounds: DurationBounds
): FocusPreparationSeed {
  const wanted = Math.round((plannedSeconds ?? bounds.duration_default) / 60) * 60;
  return {
    intention,
    duration_seconds: Math.min(bounds.duration_max, Math.max(bounds.duration_min, wanted)),
    ticket_id: ticketId,
  };
}

/** The duplicate of a history entry: its own title, never the next step it proposed. */
export function duplicateFrom(
  entry: FocusHistoryEntry,
  bounds: DurationBounds
): FocusPreparationSeed {
  const source = entry.outcome ?? entry.interval!;
  return duplicateSeed(
    entry.content.intention,
    entry.interval?.duration_seconds ?? entry.outcome?.duration?.planned_seconds,
    source.ticket_id,
    bounds
  );
}

export function preparationFrom(
  entry: FocusHistoryEntry,
  defaultDuration: number
): FocusPreparationSeed {
  const source = entry.outcome ?? entry.interval!;
  return {
    intention: entry.content.next_step || entry.content.intention,
    session_title: entry.session.title,
    resume_from: {
      kind: entry.outcome ? 'outcome' : 'interval',
      id: source.id,
      revision: source.revision,
    },
    duration_seconds: entry.interval?.duration_seconds ?? defaultDuration,
    ticket_id: source.ticket_id,
  };
}
