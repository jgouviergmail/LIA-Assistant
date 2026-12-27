'use client';

import { createContext, useContext, useRef } from 'react';

export const DialogModalContext = createContext(true);

/** Something renders inside a modal dialog, whose focus trap everything in it answers to. */
export const InsideModalDialogContext = createContext(false);

/**
 * Who opened the dialog, then who outlives it. A menu's item goes with its menu, whose exit is
 * drawn under the dialog; the button that menu is named by (`aria-labelledby`, as Radix writes
 * it) stays, and so does the button of the menu a submenu belongs to.
 */
function openersFrom(active: Element | null): HTMLElement[] {
  const openers: HTMLElement[] = [];
  let next = active;
  while (next instanceof HTMLElement && next !== document.body && !openers.includes(next)) {
    openers.push(next);
    const named = next.closest('[role="menu"]')?.getAttribute('aria-labelledby');
    next = named ? document.getElementById(named) : null;
  }
  return openers;
}

/** Manual modal openers have no Radix Trigger; non-modal outside focus stays untouched. */
export function useDialogFocusReturn(
  onOpenAutoFocus?: (event: Event) => void,
  onCloseAutoFocus?: (event: Event) => void
) {
  const modal = useContext(DialogModalContext);
  const openers = useRef<HTMLElement[]>([]);
  return {
    onOpenAutoFocus(event: Event) {
      openers.current = openersFrom(document.activeElement);
      onOpenAutoFocus?.(event);
    },
    onCloseAutoFocus(event: Event) {
      onCloseAutoFocus?.(event);
      if (!modal || event.defaultPrevented) return;
      const active = document.activeElement;
      // Completed actions can deliberately focus the surviving panel before
      // closing. Preserve that destination rather than returning to its old row.
      if (
        active instanceof HTMLElement &&
        active !== document.body &&
        event.target instanceof Node &&
        !event.target.contains(active)
      ) {
        event.preventDefault();
        return;
      }
      const lasting = openers.current.find(opener => opener.isConnected);
      if (!lasting) return;
      event.preventDefault();
      lasting.focus({ preventScroll: true });
    },
  };
}
