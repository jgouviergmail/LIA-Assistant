/**
 * A finger sliding across an element, as the browser reports it: pointer events of a touch, from
 * one point to another through the middle, then lifted there. ONE helper for every test of a
 * slide (`ui/swipe-row`, the mail rows, the inbox analysis cards).
 */
import { fireEvent } from '@testing-library/react';

/** Where a slide starts on a row the tests measure `ROW_WIDTH` wide. */
export const SLIDE_START = { x: 150, y: 40 };
/** The width a test gives the rows it slides (a third of it arms the act). */
export const ROW_WIDTH = 300;

function at(x: number, y: number, pointerType: string) {
  return { pointerId: 1, isPrimary: true, pointerType, clientX: x, clientY: y };
}

/**
 * Slides from `SLIDE_START` to `x` (and `y`), through the middle.
 *
 * @param element - What the finger lands on.
 * @param x - Where it is lifted, horizontally.
 * @param options - Another pointer than a finger, another height to end at.
 */
export function slideFinger(
  element: Element,
  x: number,
  { pointerType = 'touch', y = SLIDE_START.y }: { pointerType?: string; y?: number } = {}
): void {
  fireEvent.pointerDown(element, at(SLIDE_START.x, SLIDE_START.y, pointerType));
  fireEvent.pointerMove(element, at((SLIDE_START.x + x) / 2, (SLIDE_START.y + y) / 2, pointerType));
  fireEvent.pointerMove(element, at(x, y, pointerType));
  fireEvent.pointerUp(element, at(x, y, pointerType));
}

/** A finger landing and lifting where it landed: a tap. */
export function tapFinger(element: Element): void {
  fireEvent.pointerDown(element, at(SLIDE_START.x, SLIDE_START.y, 'touch'));
  fireEvent.pointerUp(element, at(SLIDE_START.x, SLIDE_START.y, 'touch'));
}

/** The first of the pointer events a finger sends, for a test that moves it step by step. */
export function fingerAt(x: number, y: number) {
  return at(x, y, 'touch');
}
