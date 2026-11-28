'use client';

/**
 * RetryButton — the Retry of a read that failed.
 *
 * The read door keeps a failure said while its retry reads (ADR-206 amendment 2026-11-26), so
 * nothing on screen changes until the answer: the Retry says it is on its way (`busy`), refuses a
 * second press, and keeps the keyboard. Once the read lands, the failure leaves with its Retry,
 * and the keyboard the Retry held goes to what replaced it (`LeavingButton`), never to the page.
 */
import { type ButtonProps } from './button';
import { LeavingButton } from './leaving-button';

export interface RetryButtonProps extends Omit<
  ButtonProps,
  'onClick' | 'isLoading' | 'asChild' | 'aria-disabled'
> {
  /** Its read is on its way again. */
  busy: boolean;
  /** Another act holds the screen: the Retry refuses a press without saying it is on its way. */
  refused?: boolean;
  onRetry: () => void;
}

export function RetryButton({
  busy,
  refused = false,
  onRetry,
  variant = 'outline',
  ...props
}: RetryButtonProps) {
  return (
    <LeavingButton
      variant={variant}
      {...props}
      isLoading={busy}
      aria-disabled={refused || undefined}
      onClick={() => {
        if (!busy && !refused) onRetry();
      }}
    />
  );
}
