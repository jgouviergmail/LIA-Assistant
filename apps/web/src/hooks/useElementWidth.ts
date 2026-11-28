/**
 * The rendered width of an element, in CSS pixels, kept current as it resizes.
 *
 * For a drawing whose units must stay pixels — a chart's labels at their reading
 * size, whatever the width it is given — rather than a fixed viewBox stretched by
 * the layout. `null` until measured, and where no `ResizeObserver` exists (a test
 * environment, an old engine): the caller keeps its own default then.
 */
import { useEffect, useState } from 'react';

export function useElementWidth<T extends HTMLElement>() {
  const [element, setElement] = useState<T | null>(null);
  const [width, setWidth] = useState<number | null>(null);

  useEffect(() => {
    if (!element || typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(([entry]) => {
      if (entry) setWidth(Math.round(entry.contentRect.width));
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, [element]);

  return [setElement, width] as const;
}
