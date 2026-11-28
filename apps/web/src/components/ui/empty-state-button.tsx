'use client';

/**
 * An empty state's action that acts in place — a Retry, « clear the search ». What it brings
 * replaces the empty state, the button with it: the keyboard it held goes to the first control
 * of what is still on screen around it, never to the page (`useHandOnLeave`, owner rule
 * 2026-11-26). A client component of its own, so `EmptyState` stays renderable on the server.
 */
import { useRef, type ReactNode } from 'react';

import { useHandOnLeave } from '@/hooks/useHandOnLeave';

import { Button } from './button';

export function EmptyStateButton({
  onClick,
  busy = false,
  children,
}: {
  onClick?: () => void;
  /** Its act is on its way (a Retry reading again): it says so and refuses another press. */
  busy?: boolean;
  children: ReactNode;
}) {
  const button = useRef<HTMLButtonElement>(null);
  useHandOnLeave(button);
  return (
    <Button ref={button} className="mt-2" onClick={onClick} isLoading={busy}>
      {children}
    </Button>
  );
}
