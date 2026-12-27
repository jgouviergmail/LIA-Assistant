'use client';

/**
 * What replaces a control the person pressed takes the keyboard — inside a dialogue.
 *
 * On a page, a control that leaves holding the focus drops it on `<body>`, and
 * the application's own helpers pick it up there (`useHandOnLeave`,
 * `useArrivalFocus`). Inside a Radix dialogue it never reaches `<body>`: the
 * dialogue's focus scope catches it and gives it to its own frame, so those
 * helpers see nothing lost, and the next Tab starts again from the top of the
 * tour (measured in the browser on the demonstration's draft).
 *
 * Here what arrives takes the focus when it is on the page or on a dialogue's
 * frame, at its arrival only; a focus the person put somewhere is theirs.
 */
import { useEffect, type RefObject } from 'react';

/**
 * @param target - What is drawn in place of the control that left; it can take the focus.
 * @param arrived - It has arrived (by default, as soon as it is drawn).
 */
export function useDialogArrivalFocus(
  target: RefObject<HTMLElement | null>,
  arrived: boolean = true
): void {
  useEffect(() => {
    if (!arrived) return;
    const active = document.activeElement;
    const adrift = !active || active === document.body || active.getAttribute('role') === 'dialog';
    if (adrift) target.current?.focus({ preventScroll: true });
  }, [target, arrived]);
}
