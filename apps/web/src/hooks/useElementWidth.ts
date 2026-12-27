/**
 * The rendered width of an element, in CSS pixels, kept current as it resizes.
 *
 * For a drawing whose units must stay pixels — a chart's labels at their reading
 * size, whatever the width it is given — rather than a fixed viewBox stretched by
 * the layout, and for a frame that is drawn differently under a width (the guided
 * tour's one column).
 *
 * The width is read as the element arrives, before the first paint: an observer
 * answers a frame later, and a caller showed one frame of its default there (the
 * tour drew its wide header on a phone). `null` where nothing is laid out (a test
 * environment, a hidden element): the caller keeps its own default then.
 */
import { useCallback, useEffect, useState } from 'react';

/**
 * @param element - An element of the page.
 * @returns The width of its content box, rounded: what a `ResizeObserver` reports for it.
 */
function contentWidth(element: HTMLElement): number {
  const style = getComputedStyle(element);
  const padding = (parseFloat(style.paddingLeft) || 0) + (parseFloat(style.paddingRight) || 0);
  return Math.round(element.clientWidth - padding);
}

export function useElementWidth<T extends HTMLElement>() {
  const [element, setElement] = useState<T | null>(null);
  const [width, setWidth] = useState<number | null>(null);

  // A ref callback runs in the commit: what it sets is drawn in the very first paint.
  const attach = useCallback((node: T | null) => {
    setElement(node);
    const measured = node ? contentWidth(node) : 0;
    if (measured > 0) setWidth(measured);
  }, []);

  useEffect(() => {
    if (!element || typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(([entry]) => {
      if (entry) setWidth(Math.round(entry.contentRect.width));
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, [element]);

  return [attach, width] as const;
}
