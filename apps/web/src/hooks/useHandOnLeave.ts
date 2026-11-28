'use client';

/**
 * useHandOnLeave — a button, or a bar of them, that leaves the screen holding the keyboard
 * hands it on.
 *
 * A Retry that worked is replaced by what it read; an empty state's action that cleared a
 * search, by the results; a selection bar goes with the selection its act settled. React takes
 * the node out and the browser leaves the focus on `<body>` (owner rule 2026-11-26: a refresh
 * never loses the focus): once the commit is over, what replaced it takes it — the first control
 * after what still precedes its place in the nearest region still on screen, else that region's
 * first control — never a field where typing begins, never past a named region; and nothing moves
 * when the focus was elsewhere or found a home meanwhile. A control that leaves with its whole
 * layer (a dialog closing) finds no region left and moves nothing: the layer gives the focus back
 * itself, later (Radix, in a timeout).
 *
 * For a button acting in place only: a link that navigates leaves its page to the router.
 */
import { useLayoutEffect, type RefObject } from 'react';

import { focusInto, focusIsLost } from './useFocusKeeper';

/** The named regions a hand-off never goes past. */
const BOUNDARY =
  'section[aria-label], section[aria-labelledby], [role="region"], [role="dialog"], [role="alertdialog"], form, main';

/**
 * The nearest region still on screen that holds a control, never past the named region it lived
 * in (a section, a dialog, a form): the keyboard stays where it was. Never a field: typing would
 * land there unasked, and a phone would raise its keyboard.
 *
 * @param ancestors - The regions around the control that left, nearest first.
 * @returns Whether a control took the keyboard.
 */
function handTo(ancestors: readonly HTMLElement[]): boolean {
  for (const region of ancestors) {
    if (!region.isConnected) continue;
    if (focusInto(region, { fields: false })) return true;
    if (region.matches(BOUNDARY)) return false;
  }
  return false;
}

/** One region around the control, and what preceded the control's branch in it. */
interface Step {
  region: HTMLElement;
  /** The branch's previous siblings, nearest first. */
  before: Element[];
}

/** The regions around a node, nearest first, each with what preceded the node's branch in it. */
function stepsUp(node: Element): Step[] {
  const steps: Step[] = [];
  let branch = node;
  for (let up = node.parentElement; up && up !== document.body; up = up.parentElement) {
    const before: Element[] = [];
    for (let sibling = branch.previousElementSibling; sibling; ) {
      before.push(sibling);
      sibling = sibling.previousElementSibling;
    }
    steps.push({ region: up, before });
    branch = up;
  }
  return steps;
}

/** @param control - The button, or the bar, that may leave holding the focus. */
export function useHandOnLeave(control: RefObject<HTMLElement | null>): void {
  useLayoutEffect(() => {
    const node = control.current;
    // A layout cleanup runs before React takes the node out: the focus is still on it then.
    return () => {
      if (!node || !node.contains(document.activeElement)) return;
      const steps = stepsUp(node);
      queueMicrotask(() => {
        if (!focusIsLost()) return;
        // The nearest region still on screen: the control's branch left it, often with the
        // failure it answered.
        const at = steps.findIndex(step => step.region.isConnected);
        if (at === -1) return;
        const regions = steps.slice(at).map(step => step.region);
        // What replaced the branch is drawn where it stood, in that region: after what still
        // precedes that place there. Nothing there, the region's own first control takes it (a
        // message's row), never one further down the page (the next message).
        const stood = steps[at].before.find(sibling => sibling.isConnected);
        if (stood && focusInto(regions[0], { fields: false, after: stood })) return;
        handTo(regions);
      });
    };
  }, [control]);
}
