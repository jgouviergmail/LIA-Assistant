'use client';

import { useEffect, type RefObject } from 'react';
import type { NativeWordSession } from '@/lib/writing/native-editor';

const LONG_PRESS_MS = 450;
/** Below the travel at which a browser starts to pan: a moving finger never becomes a press. */
const SLOP_PX = 6;
const EDGE_PX = 72;
const EDGE_STEP_PX = 12;
const INPUT_EVENTS = ['keydown', 'beforeinput', 'compositionstart'] as const;

type Session = Pick<NativeWordSession, 'touchDown' | 'touchUp' | 'restore' | 'pressAt' | 'drawTo'>;

/**
 * A finger selects in the Word pages as it does anywhere on a phone. A long press takes the
 * word under it; moving without lifting then draws the range from that word to the finger,
 * and the page no longer pans; lifting widens both ends to whole words. The session finds
 * the text under the finger itself: the editor places no caret under a finger that has not
 * lifted, and follows no touch that draws. A finger that scrolls or zooms selects nothing:
 * the selection it found is the selection it leaves.
 */
export function useNativeWordTouchSelection(
  root: RefObject<HTMLElement | null>,
  session: Session | null
) {
  useEffect(() => {
    const element = root.current;
    if (!element || !session) return;
    let timer = 0;
    let frame = 0;
    let press: { id: number; x: number; y: number } | null = null;
    /** This touch was held long enough to select: it stays so until the next touch begins. */
    let held = false;
    let prior: ReturnType<Session['touchDown']> = null;

    const edge = () => {
      frame = 0;
      if (!press || !held) return;
      const header =
        Number.parseFloat(getComputedStyle(element).getPropertyValue('--writing-header-bottom')) ||
        0;
      const above = press.y < header + EDGE_PX;
      if (!above && press.y <= window.innerHeight - EDGE_PX) return;
      window.scrollBy({ top: above ? -EDGE_STEP_PX : EDGE_STEP_PX, behavior: 'instant' });
      // The text moved under the finger that stays: the range follows it.
      session.drawTo(press.x, press.y);
      frame = requestAnimationFrame(edge);
    };
    const stop = () => {
      window.clearTimeout(timer);
      cancelAnimationFrame(frame);
      timer = frame = 0;
      press = null;
    };
    const down = (event: PointerEvent) => {
      // Any new pointer ends what the last touch still asked of the editor.
      const found = session.touchDown();
      if (event.pointerType !== 'touch' || !event.isPrimary) return;
      // Read before the editor reports the caret it places for this touch.
      prior = found;
      // A touch is captured by the element it lands on, a run of text the editor repaints as
      // soon as the selection changes: a capture lost with it would end the gesture mid-way.
      const target = event.target;
      if (target instanceof Element && target.hasPointerCapture(event.pointerId))
        target.releasePointerCapture(event.pointerId);
    };
    const taken = (event: PointerEvent) => {
      if (event.pointerType !== 'touch') return;
      stop();
      // The browser took this touch. For a pan or a zoom, the editor had begun to select with
      // it and that is undone; after a long press, what was drawn is kept as it stands.
      if (held) session.touchUp();
      else session.restore(prior);
    };
    const start = (event: TouchEvent) => {
      stop();
      held = false;
      if (event.touches.length !== 1) return;
      const { identifier: id, clientX: x, clientY: y } = event.touches[0];
      press = { id, x, y };
      timer = window.setTimeout(() => {
        timer = 0;
        if (!press) return;
        held = true;
        void session.pressAt(press.x, press.y);
      }, LONG_PRESS_MS);
    };
    const move = (event: TouchEvent) => {
      const id = press?.id;
      const touch = Array.from(event.touches).find(item => item.identifier === id);
      if (!press || !touch) return;
      if (!held) {
        if (Math.hypot(touch.clientX - press.x, touch.clientY - press.y) > SLOP_PX) stop();
        return;
      }
      // The finger now draws a selection: the page must not pan under it.
      event.preventDefault();
      press = { id: press.id, x: touch.clientX, y: touch.clientY };
      session.drawTo(press.x, press.y);
      if (!frame) frame = requestAnimationFrame(edge);
    };
    const end = (event: TouchEvent) => {
      if (held) {
        // The selection is the whole result of this gesture: no click follows it.
        if (event.cancelable) event.preventDefault();
        session.touchUp();
      }
      stop();
    };
    const cancelled = () => {
      if (held) session.touchUp();
      stop();
    };
    const menu = (event: Event) => {
      // A long press belongs to the selection, not to the browser's own menu.
      if (press) event.preventDefault();
    };
    const typed = () => void session.touchDown();
    element.addEventListener('pointerdown', down, true);
    // A keyboard on glass does not always send its keys: what it writes ends the touch too.
    for (const type of INPUT_EVENTS) element.addEventListener(type, typed, true);
    element.addEventListener('pointercancel', taken, true);
    element.addEventListener('contextmenu', menu, true);
    element.addEventListener('touchstart', start, { passive: true });
    element.addEventListener('touchmove', move, { passive: false });
    element.addEventListener('touchend', end, { passive: false });
    element.addEventListener('touchcancel', cancelled);
    return () => {
      stop();
      element.removeEventListener('pointerdown', down, true);
      for (const type of INPUT_EVENTS) element.removeEventListener(type, typed, true);
      element.removeEventListener('pointercancel', taken, true);
      element.removeEventListener('contextmenu', menu, true);
      element.removeEventListener('touchstart', start);
      element.removeEventListener('touchmove', move);
      element.removeEventListener('touchend', end);
      element.removeEventListener('touchcancel', cancelled);
    };
  }, [root, session]);
}
