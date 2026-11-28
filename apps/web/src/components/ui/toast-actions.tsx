import type { ReactNode } from 'react';

/**
 * A notice's own row of actions, handed to a toast as its `action` when the notice offers more
 * than Sonner's two native buttons. It takes the actions' row of the notification
 * (`styles/lia-overlays.css`): its buttons side by side, centred in the notice, wrapping
 * together where a screen is too narrow for the row. The buttons are the caller's `Button`s,
 * all at ONE size, so the row has one height. Sonner closes a notice on its own native button
 * alone: an action that ends the notice dismisses it itself.
 */
export function ToastActions({ children }: { children: ReactNode }) {
  return <div className="lia-notification-actions">{children}</div>;
}
