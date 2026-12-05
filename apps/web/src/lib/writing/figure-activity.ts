/**
 * A figure of a document settled: what the document's usage history re-reads on.
 *
 * The editor asks for a figure and the assistant's panel shows what every request cost; the two
 * stand in different panes of the workspace. A figure that finishes (or fails) bumps its
 * document's counter here, and the usage history, which reads that counter, re-reads its page
 * in place.
 */
import { useSyncExternalStore } from 'react';

const counts = new Map<string, number>();
const listeners = new Set<() => void>();

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** Say a figure of this document moved: admitted, finished or failed. */
export function noteFigureActivity(documentId: string): void {
  counts.set(documentId, (counts.get(documentId) ?? 0) + 1);
  for (const listener of [...listeners]) listener();
}

/** How many times a figure of this document moved since the page opened. */
export function useFigureActivity(documentId: string): number {
  return useSyncExternalStore(
    subscribe,
    () => counts.get(documentId) ?? 0,
    () => 0
  );
}
