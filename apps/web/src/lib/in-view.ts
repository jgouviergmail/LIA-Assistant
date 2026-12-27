/**
 * What an `IntersectionObserver` says, read whole.
 *
 * A busy page is told several crossings at once, the oldest first: « not on screen » when it was
 * asked, then « on screen » after the reader jumped there. Reading only the first one leaves what
 * is in front of them hidden, or a film still, until something else moves (measured 2026-12-20 on
 * the presentation page: two visits in sixty that land in the middle of it).
 */

/** Whether the element is on screen now. */
export const isInView = (entries: readonly Pick<IntersectionObserverEntry, 'isIntersecting'>[]) =>
  entries.at(-1)?.isIntersecting ?? false;

/** Whether it has just been on screen, were it for an instant: what is shown once is shown. */
export const wasSeen = (entries: readonly Pick<IntersectionObserverEntry, 'isIntersecting'>[]) =>
  entries.some(entry => entry.isIntersecting);
