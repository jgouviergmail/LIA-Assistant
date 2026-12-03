'use client';

/**
 * The feed bar's place for an act that belongs to the articles shown.
 *
 * « Sum up » is asked of the page's own selection — its articles, its act, gone when the
 * selection changes — yet it stands on the bar's line, between the search and the filters
 * (owner, 2026-12-02). The bar publishes the place and the selection draws into it, as the
 * Tools' header does for a tool's actions (`WorkbenchActionsSlot`): the act keeps its owner,
 * only where it is drawn changes.
 */

import { createContext, useContext, type ReactNode } from 'react';
import { createPortal } from 'react-dom';

/** The bar's element an act is drawn into; none while the bar is not on the page. */
export const NewsBarSlot = createContext<HTMLElement | null>(null);

/** Drawn on the bar's line, in the bar's own order; nothing while the bar is not there. */
export function NewsBarAct({ children }: { children: ReactNode }) {
  const slot = useContext(NewsBarSlot);
  return slot ? createPortal(children, slot) : null;
}
