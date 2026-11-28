'use client';

/**
 * LeavingButton — a button its own act takes off the screen: a Remove with the row it removed, a
 * Save with the form it closed, « Verify by call » when the code form replaces it. React takes the
 * node out and the browser would leave the keyboard on `<body>`; this one hands it to what replaced
 * it (`useHandOnLeave`, ADR-206 amendment 2026-11-26), never to a field, never past its region.
 */
import { useRef } from 'react';

import { useHandOnLeave } from '@/hooks/useHandOnLeave';

import { Button, type ButtonProps } from './button';

export type LeavingButtonProps = Omit<ButtonProps, 'asChild'>;

export function LeavingButton(props: LeavingButtonProps) {
  const button = useRef<HTMLButtonElement>(null);
  useHandOnLeave(button);
  return <Button ref={button} {...props} />;
}
