'use client';

import * as React from 'react';
import * as SwitchPrimitives from '@radix-ui/react-switch';
import { cn } from '@/lib/utils';

import { silencedWhileHeld, useHeldDisabled } from './held-disabled';

type SwitchProps = React.ComponentPropsWithoutRef<typeof SwitchPrimitives.Root> & {
  /**
   * A save this switch's change started, or its section's, is on its way. The switch stays
   * focusable and says so (`aria-busy`, `aria-disabled`) and ignores a toggle. Never
   * `disabled` for this: disabling the control that holds the focus throws the keyboard
   * to `<body>` (measured 2026-11-13); `disabled` stays for what cannot be switched at all.
   */
  busy?: boolean;
};

const Switch = React.forwardRef<React.ElementRef<typeof SwitchPrimitives.Root>, SwitchProps>(
  ({ className, busy = false, disabled, onFocus, onBlur, onClick, ...props }, ref) => {
    // Disabled while it holds the keyboard, it keeps it, refusing its toggle, until the focus
    // moves on.
    const held = useHeldDisabled<HTMLButtonElement>(disabled, onFocus, onBlur);
    const refusing = busy || held.holding;
    return (
      <SwitchPrimitives.Root
        className={cn(
          'peer inline-flex h-5 w-9 shrink-0 cursor-pointer items-center rounded-full border-2 border-transparent shadow-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background disabled:cursor-not-allowed disabled:opacity-50 aria-disabled:not-aria-busy:cursor-not-allowed aria-disabled:not-aria-busy:opacity-50 aria-busy:cursor-wait data-[state=checked]:bg-primary data-[state=unchecked]:bg-input',
          className
        )}
        {...props}
        {...silencedWhileHeld(held.holding)}
        disabled={held.holding ? false : disabled}
        onFocus={held.onFocus}
        onBlur={held.onBlur}
        onClick={event => {
          if (!held.holding) onClick?.(event);
          // Radix toggles only when the click's default still holds: a refusing switch refuses.
          if (refusing) event.preventDefault();
        }}
        aria-busy={busy || undefined}
        aria-disabled={refusing || props['aria-disabled']}
        ref={ref}
      >
        <SwitchPrimitives.Thumb
          className={cn(
            'pointer-events-none block h-4 w-4 rounded-full bg-background shadow-lg ring-0 transition-transform data-[state=checked]:translate-x-4 data-[state=unchecked]:translate-x-0'
          )}
        />
      </SwitchPrimitives.Root>
    );
  }
);
Switch.displayName = SwitchPrimitives.Root.displayName;

export { Switch };
