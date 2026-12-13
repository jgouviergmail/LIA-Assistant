'use client';

import { useEffect, useRef, useState, type RefObject } from 'react';

/**
 * Whether an element has been on screen once — and stays true from then on.
 *
 * For a read worth doing only for what the reader actually sees (a relationship card's face,
 * owner request 2026-12-05): a long list asks only for the cards it shows, and a card scrolled
 * away and back is not asked again. Where the browser cannot tell (an engine without the
 * observer), the element is taken as seen: a read that cannot be deferred still happens.
 *
 * @returns The ref to attach to the element, and whether it has been seen.
 */
export function useSeenOnce<T extends Element>(): [RefObject<T | null>, boolean] {
  const node = useRef<T>(null);
  const [seen, setSeen] = useState(() => typeof IntersectionObserver === 'undefined');
  useEffect(() => {
    const element = node.current;
    if (seen || !element) return;
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) {
        setSeen(true);
        observer.disconnect();
      }
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, [seen]);
  return [node, seen];
}
