'use client';

/**
 * useArrivalFocus — what replaces the control the keyboard was on takes the focus.
 *
 * A Retry that worked is replaced by what it read; a form read again after a conflict is
 * drawn anew without the Reload that asked for it. The control the person pressed is gone and
 * the browser left the focus on `<body>` (owner rule 2026-11-26: a refresh never loses the
 * focus): the region that arrives takes it on its first control, once, at its arrival — and
 * only while the focus is lost, never from where the person put it meanwhile.
 */
import { useEffect, useState, type RefObject } from 'react';

import { focusInto, focusIsLost } from './useFocusKeeper';

/**
 * @param region - The region that arrives: its first control takes the focus.
 * @param arrived - It arrives in place of what the person pressed (read at its first render).
 */
export function useArrivalFocus(region: RefObject<HTMLElement | null>, arrived: boolean): void {
  const [take] = useState(arrived);
  useEffect(() => {
    const root = region.current;
    if (!take || !root || !focusIsLost()) return;
    focusInto(root);
  }, [take, region]);
}
