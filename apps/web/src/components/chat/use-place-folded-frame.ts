'use client';

import { useLayoutEffect, type RefObject } from 'react';

/** The custom property a wide place card's photo reads as its least height. */
export const PLACE_FOLDED_FRAME = '--lia-place-folded';

/** What an open fold's frame adds around its summary: borders and padding. */
function frameOf(fold: HTMLElement): number {
  const style = getComputedStyle(fold);
  return (
    (parseFloat(style.borderTopWidth) || 0) +
    (parseFloat(style.borderBottomWidth) || 0) +
    (parseFloat(style.paddingTop) || 0) +
    (parseFloat(style.paddingBottom) || 0)
  );
}

/**
 * The height a place sheet has with every fold closed: its own height, less
 * what each open fold reveals below its summary. A fold inside another open
 * fold is counted by the outer one; folds around the sheet are not its own.
 */
export function foldedSheetHeight(sheet: HTMLElement): number {
  let revealed = 0;
  for (const fold of sheet.querySelectorAll<HTMLDetailsElement>('details[open]')) {
    const outer = fold.parentElement?.closest('details[open]');
    if (outer && sheet.contains(outer)) continue;
    const summary = fold.querySelector(':scope > summary');
    const shown = summary ? summary.getBoundingClientRect().height : 0;
    revealed += Math.max(0, fold.getBoundingClientRect().height - shown - frameOf(fold));
  }
  return sheet.getBoundingClientRect().height - revealed;
}

/**
 * Holds a place card's photo to the height of its sheet with every fold closed
 * (owner request 2026-11-26): the photo fills its place beside the sheet, and
 * opening the hours or the reviews never lengthens it, which would crop it.
 * The stylesheet reads the height only where the photo stands beside the sheet.
 *
 * @param photoRef - The photo frame, whose next sibling is the place's sheet.
 */
export function usePlaceFoldedFrame(photoRef: RefObject<HTMLElement | null>): void {
  useLayoutEffect(() => {
    const photo = photoRef.current;
    const sheet = photo?.nextElementSibling;
    if (!photo || !(sheet instanceof HTMLElement) || !sheet.classList.contains('lia-place__sheet'))
      return undefined;
    const hold = () => {
      photo.style.setProperty(PLACE_FOLDED_FRAME, `${foldedSheetHeight(sheet)}px`);
    };
    hold();
    if (typeof ResizeObserver === 'undefined') return undefined;
    const observer = new ResizeObserver(hold);
    observer.observe(sheet);
    return () => observer.disconnect();
  }, [photoRef]);
}
