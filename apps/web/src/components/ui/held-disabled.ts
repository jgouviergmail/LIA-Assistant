'use client';

/**
 * useHeldDisabled — a control disabled while it holds the keyboard keeps it, refusing, until the
 * person moves it on.
 *
 * The `disabled` attribute blurs the control holding the focus and throws the keyboard to
 * `<body>` (owner rule 2026-11-26: the focus is never lost). The act the person just made is
 * often what disables it — a form it emptied, a list it left empty, a permission the browser
 * refused, a save that reads every field — and no call site can be trusted to foresee it, so the
 * primitives do: while held, the control says it refuses (`aria-disabled`) and refuses in its own
 * way (a button its activation, a field its typing, a box its toggle); once the focus leaves, it
 * is plainly disabled, out of the tab order (ADR-206 amendment 2026-11-26).
 */
import * as React from 'react';

/** The keys a menu or a popover trigger opens on (Radix's own): a refusing trigger refuses them. */
export const OPENING_KEYS: ReadonlySet<string> = new Set(['Enter', ' ', 'ArrowDown']);

/**
 * The caller's handlers a disabled control never hears: the DOM's `disabled` dispatches none of
 * their events to it — a press-and-hold that starts a recording, an Enter that sends again. A
 * held control silences them as well; its focus and blur still reach the caller, and the browser
 * still moves the keyboard on with Tab.
 */
const SILENCED_WHILE_HELD = [
  'onClick',
  'onAuxClick',
  'onDoubleClick',
  'onContextMenu',
  'onMouseDown',
  'onMouseUp',
  'onPointerDown',
  'onPointerUp',
  'onTouchStart',
  'onTouchMove',
  'onTouchEnd',
  'onTouchCancel',
  'onKeyDown',
  'onKeyUp',
  'onKeyPress',
  'onCut',
  'onPaste',
  'onDrop',
  'onDragStart',
] as const;

export type SilencedWhileHeld = { [Handler in (typeof SILENCED_WHILE_HELD)[number]]?: undefined };

/**
 * Spread AFTER the caller's props: while held, their interaction handlers are gone. A primitive
 * that wraps one of them itself (a button's click, a box's change) still guards its wrapper.
 *
 * @param holding - The control is held.
 * @returns The handlers to clear, none when the control is not held.
 */
export function silencedWhileHeld(holding: boolean): SilencedWhileHeld {
  const silenced: SilencedWhileHeld = {};
  if (holding) for (const handler of SILENCED_WHILE_HELD) silenced[handler] = undefined;
  return silenced;
}

export interface HeldDisabled<E extends Element> {
  /** Disabled while it holds the keyboard: render it enabled, refusing, until the focus leaves. */
  holding: boolean;
  onFocus: React.FocusEventHandler<E>;
  onBlur: React.FocusEventHandler<E>;
}

/** What a pressable primitive puts on its element, AFTER the caller's props. */
export interface HeldPressableProps<E extends Element> extends Omit<
  SilencedWhileHeld,
  'onPointerDown' | 'onKeyDown'
> {
  disabled: boolean | undefined;
  onFocus: React.FocusEventHandler<E>;
  onBlur: React.FocusEventHandler<E>;
  onPointerDown: React.PointerEventHandler<E>;
  onKeyDown: React.KeyboardEventHandler<E>;
}

export interface HeldPressable<E extends Element> {
  /** Disabled under the focus: rendered enabled, refusing, deaf to the caller's handlers. */
  holding: boolean;
  /** It refuses a press: busy, or held. */
  refusing: boolean;
  props: HeldPressableProps<E>;
}

/**
 * The held focus of a pressable primitive (a button, a chip): disabled while it holds the
 * keyboard, it keeps it, refusing and silent, until the focus moves on; refusing, a trigger of a
 * menu or a popover (`aria-haspopup`) opens nothing by a press or by a key.
 *
 * @param options.disabled - The control cannot act now.
 * @param options.busy - Its act is on its way.
 * @param options.holds - Whether it may be held at all (a slotted child never is: it says
 *   `aria-disabled` itself).
 * @param options.opensLayer - It opens a menu or a popover.
 * @returns Whether it is held or refusing, and the props to spread after the caller's.
 */
export function useHeldPressable<E extends Element>({
  disabled,
  busy,
  holds = true,
  opensLayer,
  onFocus,
  onBlur,
  onPointerDown,
  onKeyDown,
}: {
  disabled: boolean | undefined;
  busy: boolean;
  holds?: boolean;
  opensLayer: boolean;
  onFocus?: React.FocusEventHandler<E>;
  onBlur?: React.FocusEventHandler<E>;
  onPointerDown?: React.PointerEventHandler<E>;
  onKeyDown?: React.KeyboardEventHandler<E>;
}): HeldPressable<E> {
  const held = useHeldDisabled<E>(disabled, onFocus, onBlur);
  const holding = held.holding && holds;
  const refusing = busy || holding;
  return {
    holding,
    refusing,
    props: {
      ...silencedWhileHeld(holding),
      disabled: holding ? false : disabled,
      onFocus: held.onFocus,
      onBlur: held.onBlur,
      onPointerDown: event => {
        if (refusing && opensLayer) {
          event.preventDefault();
          return;
        }
        if (!holding) onPointerDown?.(event);
      },
      onKeyDown: event => {
        if (refusing && opensLayer && OPENING_KEYS.has(event.key)) {
          event.preventDefault();
          return;
        }
        if (!holding) onKeyDown?.(event);
      },
    },
  };
}

/**
 * @param disabled - The control cannot act now.
 * @param onFocus - The caller's own focus handler, still called.
 * @param onBlur - The caller's own blur handler, still called.
 * @returns Whether it is held, and the handlers to put on the control.
 */
export function useHeldDisabled<E extends Element>(
  disabled: boolean | undefined,
  onFocus?: React.FocusEventHandler<E>,
  onBlur?: React.FocusEventHandler<E>
): HeldDisabled<E> {
  const [held, setHeld] = React.useState(false);
  return {
    holding: held && Boolean(disabled),
    onFocus: event => {
      setHeld(true);
      onFocus?.(event);
    },
    onBlur: event => {
      // The window lost the focus (another application, another tab): the control is still the
      // page's focused one and takes the keyboard back on return — still held, never disabled
      // under it meanwhile.
      const windowLeft =
        event.relatedTarget === null && document.activeElement === event.currentTarget;
      if (!windowLeft) setHeld(false);
      onBlur?.(event);
    },
  };
}
