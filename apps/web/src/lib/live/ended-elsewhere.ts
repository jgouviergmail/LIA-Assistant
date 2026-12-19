/**
 * A Live session whose books closed elsewhere: the page holding its provider
 * connection cuts it at once (one voice session at a time, owner rule 2026-12-16).
 *
 * The API publishes `live_session_ended` on the person's channel after every
 * end — the person's « end this session » from another tab or device included.
 * Several vendors bill by the minute: a page that learnt it only at its next
 * request would keep a connection open for nothing.
 */

/** The channel signal's type (`ChannelSignal.LIVE_SESSION_ENDED` on the server). */
export const LIVE_SESSION_ENDED = 'live_session_ended';

type Listener = (sessionId: string) => void;

const listeners = new Set<Listener>();

/** Hear which session ended; returns the unsubscribe. */
export function onLiveSessionEnded(listener: Listener): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** Route one channel signal to the listeners; a signal naming no session is dropped. */
export function receiveLiveSessionEnded(data: { session_id?: unknown }): void {
  const sessionId = data.session_id;
  if (typeof sessionId !== 'string' || !sessionId) return;
  for (const listener of listeners) listener(sessionId);
}
