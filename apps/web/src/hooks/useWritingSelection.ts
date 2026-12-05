'use client';

import { useCallback, useRef, useState } from 'react';
import { sameWritingSelection } from '@/lib/writing/selection';
import type { WritingSelection } from '@/types/writing';

interface Told {
  selection: WritingSelection | null;
  /** The editor shows a range it could not hand over: said beside « Passage », never silent. */
  refused: boolean;
}

/**
 * The passage the editor shows selected, as the workspace knows it. Editors tell their selection
 * whenever they read it (every keystroke, every caret move): the same passage told again sets
 * nothing, so it renders nothing — setting a state to the value it holds still renders the
 * workspace once (measured 2026-12-04, a second render of the whole workspace per keystroke).
 */
export function useWritingSelection() {
  const [told, setTold] = useState<Told>({ selection: null, refused: false });
  const last = useRef(told);
  const select = useCallback((selection: WritingSelection | null, refused = false) => {
    const current = last.current;
    const same = sameWritingSelection(current.selection, selection);
    if (same && current.refused === refused) return;
    // The same passage keeps its object: what reads it does not see a new one.
    const next = { selection: same ? current.selection : selection, refused };
    last.current = next;
    setTold(next);
  }, []);
  return { selection: told.selection, refused: told.refused, select };
}
