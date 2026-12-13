/**
 * Which of LIA's answers the person selected: one at a time, for the whole page.
 *
 * An answer's icon actions show on hover, on keyboard focus and on selection (owner
 * request 2026-12-12); the selection is what a touch screen, which has no hover, is
 * given. A click on an answer selects it, a second click lets it go, a click anywhere
 * else or Escape ends it. A control, a link or a field the click lands on acts and
 * selects nothing, nor does a click that ends a text selection or picks a word.
 *
 * The page's clicks are read by ONE pair of document listeners, attached while an
 * answer is on screen and removed with the last one, the selection forgotten with them:
 * a bubble carries no handler of its own, so it stays a static element for assistive
 * technologies, whose users reach the same actions with the keyboard.
 */

import { useSyncExternalStore } from 'react';

/** The attribute that names a selectable answer by its message. */
export const SELECTABLE_BUBBLE = 'data-bubble-id';

/**
 * What a click acts on without selecting the answer around it — and the toolbar itself,
 * which a finger missing one of its small icons must not fold away under it.
 */
const ACTING =
  'a[href], button, input, select, textarea, summary, label, iframe, video, audio, ' +
  '[role="button"], [role="link"], [role="menuitem"], [role="checkbox"], ' +
  '[role="switch"], [role="tab"], [contenteditable="true"], [data-bubble-toolbar]';

let selected: string | null = null;
const listeners = new Set<() => void>();

function publish(next: string | null): void {
  if (next === selected) return;
  selected = next;
  for (const listener of listeners) listener();
}

function onClick(event: MouseEvent): void {
  const target = event.target instanceof Element ? event.target : null;
  const bubble = target?.closest(`[${SELECTABLE_BUBBLE}]`);
  if (!target || !bubble) {
    publish(null);
    return;
  }
  if (target.closest(ACTING) || event.detail > 1) return;
  if (!(window.getSelection()?.isCollapsed ?? true)) return;
  const id = bubble.getAttribute(SELECTABLE_BUBBLE);
  publish(id === selected ? null : id);
}

function onKeyDown(event: KeyboardEvent): void {
  if (event.key === 'Escape') publish(null);
}

function subscribe(listener: () => void): () => void {
  if (listeners.size === 0) {
    document.addEventListener('click', onClick);
    document.addEventListener('keydown', onKeyDown);
  }
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
    if (listeners.size > 0) return;
    document.removeEventListener('click', onClick);
    document.removeEventListener('keydown', onKeyDown);
    selected = null;
  };
}

/**
 * The attributes a selectable answer bubble wears: its message, and whether it is selected.
 *
 * @param messageId - The message the bubble shows.
 * @param isSelected - What {@link useBubbleSelected} answers for it.
 * @returns The props to spread on the bubble.
 */
export function selectableBubbleProps(
  messageId: string,
  isSelected: boolean
): Record<string, string | undefined> {
  return { [SELECTABLE_BUBBLE]: messageId, 'data-selected': isSelected ? '' : undefined };
}

/**
 * Whether the answer of this message is the one selected.
 *
 * @param messageId - The message the bubble shows.
 * @returns True while it is selected; false on the server, where nothing is.
 */
export function useBubbleSelected(messageId: string): boolean {
  return useSyncExternalStore(
    subscribe,
    () => selected === messageId,
    () => false
  );
}
