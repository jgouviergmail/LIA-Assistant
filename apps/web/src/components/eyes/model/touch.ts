/**
 * The person's hand on the companion, read on the page and told to the model in its own units.
 *
 * The page already moves the companion under the pointer (`useFloatingDrag`) and shows its
 * buttons; this only listens, beside it, and changes nothing of what a click or a drag does. A
 * mouse or a pen that passes strokes it; a press that does not travel pokes it; a press that
 * travels carries it. The keyboard pokes it too.
 */
import type { BodyBox } from '../body-motion-geometry';
import { DRAG_THRESHOLD_PX } from '@/hooks/useFloatingDrag';
import { EM_PER_UNIT, GROUND_EM } from './framing';
import type { Pointer } from './theatre/hand';

export interface Touch {
  /** Over its place, or away from it. */
  hover(at: Pointer | null): void;
  press(at: Pointer): void;
  release(): void;
  carry(speed: Pointer): void;
  drop(): void;
}

/** A point of the window, as the model counts: to the right of it, above its ground. */
export function inModel(box: BodyBox, x: number, y: number): Pointer {
  const em = box.fontSize * EM_PER_UNIT;
  return {
    x: (x - box.left - box.width / 2) / em,
    high: (GROUND_EM * box.fontSize - (y - box.top - box.height / 2)) / em,
  };
}

interface Press {
  readonly id: number;
  readonly x: number;
  readonly y: number;
  carried: boolean;
}

/** How much of the last speed of the hand is kept from one event to the next. */
const SMOOTH = 0.35;
const POKE_KEYS: ReadonlySet<string> = new Set(['Enter', ' ']);

/** Listens to the floating companion's own surface. Answers with what stops listening. */
export function bindTouch(
  host: HTMLElement,
  boxOf: () => BodyBox | null,
  touch: Touch
): () => void {
  let pressed: Press | null = null;
  let seen: { x: number; y: number; at: number } | null = null,
    speed: Pointer = { x: 0, high: 0 };

  /** A button of its toolbar is not the companion. */
  const ownsThis = (event: Event) =>
    event.target instanceof Element && event.target.closest('button, a, input') === null;

  const speedAt = (event: PointerEvent, em: number) => {
    const { clientX: x, clientY: y, timeStamp: at } = event;
    if (seen && at > seen.at) {
      const seconds = Math.max((at - seen.at) / 1000, 0.004);
      const now = { x: (x - seen.x) / em / seconds, high: (seen.y - y) / em / seconds };
      speed = {
        x: speed.x + (now.x - speed.x) * (1 - SMOOTH),
        high: speed.high + (now.high - speed.high) * (1 - SMOOTH),
      };
    }
    seen = { x, y, at };
    return speed;
  };

  const down = (event: PointerEvent) => {
    const box = boxOf();
    if (!box || event.button !== 0 || !ownsThis(event)) return;
    pressed = { id: event.pointerId, x: event.clientX, y: event.clientY, carried: false };
    seen = null;
    speed = { x: 0, high: 0 };
    touch.press(inModel(box, event.clientX, event.clientY));
  };
  const move = (event: PointerEvent) => {
    const box = boxOf();
    if (!box) return;
    if (pressed?.id === event.pointerId) {
      const far = Math.hypot(event.clientX - pressed.x, event.clientY - pressed.y);
      pressed.carried ||= far >= DRAG_THRESHOLD_PX;
      const its = speedAt(event, box.fontSize * EM_PER_UNIT);
      if (pressed.carried) touch.carry(its);
      return;
    }
    // a finger that moves is a finger that carries: only what hovers can stroke
    if (event.pointerType !== 'touch') touch.hover(inModel(box, event.clientX, event.clientY));
  };
  const up = (event: PointerEvent) => {
    if (pressed?.id !== event.pointerId) return;
    const { carried } = pressed;
    pressed = null;
    if (carried) touch.drop();
    else if (event.type === 'pointerup') touch.release();
  };
  const leave = () => {
    if (!pressed) touch.hover(null);
  };
  const key = (event: KeyboardEvent) => {
    if (event.target !== host || event.repeat || !POKE_KEYS.has(event.key)) return;
    // a space would scroll the page under the companion that has the focus
    event.preventDefault();
    touch.press({ x: 0.12, high: 1.3 });
    touch.release();
  };

  host.addEventListener('pointerdown', down, { passive: true });
  host.addEventListener('pointermove', move, { passive: true });
  host.addEventListener('pointerup', up, { passive: true });
  host.addEventListener('pointercancel', up, { passive: true });
  host.addEventListener('pointerleave', leave, { passive: true });
  host.addEventListener('keydown', key);
  return () => {
    host.removeEventListener('pointerdown', down);
    host.removeEventListener('pointermove', move);
    host.removeEventListener('pointerup', up);
    host.removeEventListener('pointercancel', up);
    host.removeEventListener('pointerleave', leave);
    host.removeEventListener('keydown', key);
  };
}
