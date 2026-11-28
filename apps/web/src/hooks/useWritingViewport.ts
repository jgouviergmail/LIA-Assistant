'use client';

import { useEffect, type RefObject } from 'react';
import { createViewportProbe, fixedFrameOffset } from '@/lib/selection-position';

/**
 * Keep editor chrome below the measured header and above the visible keyboard. The three
 * values are written in the frame of fixed and sticky positions (the layout viewport).
 */
export function useWritingViewport(root: RefObject<HTMLElement | null>) {
  useEffect(() => {
    const element = root.current;
    if (!element) return;
    const header = document.querySelector('.lia-dashboard-header');
    const viewport = window.visualViewport;
    const probe = createViewportProbe(document);
    const measure = () => {
      // While a keyboard pans the page, WebKit's client rectangles follow the visual viewport
      // and fixed positions do not: the probe measures the translation between the two. The
      // header may then have left the screen, so nothing starts above what is visible.
      const { dy } = fixedFrameOffset(probe);
      const visibleTop = viewport?.offsetTop ?? 0;
      const visibleHeight = viewport?.height ?? window.innerHeight;
      const headerBottom = (header?.getBoundingClientRect().bottom ?? 0) + dy;
      element.style.setProperty(
        '--writing-header-bottom',
        `${Math.max(0, visibleTop, headerBottom)}px`
      );
      element.style.setProperty('--writing-visible-bottom', `${visibleTop + visibleHeight}px`);
      element.style.setProperty(
        '--writing-keyboard-inset',
        `${Math.max(0, window.innerHeight - visibleHeight - visibleTop)}px`
      );
    };
    const observer = typeof ResizeObserver === 'function' ? new ResizeObserver(measure) : null;
    if (header) observer?.observe(header);
    measure();
    window.addEventListener('resize', measure);
    viewport?.addEventListener('resize', measure);
    viewport?.addEventListener('scroll', measure);
    return () => {
      observer?.disconnect();
      probe.remove();
      window.removeEventListener('resize', measure);
      viewport?.removeEventListener('resize', measure);
      viewport?.removeEventListener('scroll', measure);
    };
  }, [root]);
}
