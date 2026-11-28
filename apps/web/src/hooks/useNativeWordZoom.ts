'use client';

import { useEffect, type RefObject } from 'react';
import type { NativeWordSession } from '@/lib/writing/native-editor';

/** Paper zoom is local view state: a plain wheel and a single finger keep scrolling. */
export function useNativeWordZoom(
  root: RefObject<HTMLElement | null>,
  session: Pick<NativeWordSession, 'getZoom' | 'zoomAt'> | null
) {
  useEffect(() => {
    const element = root.current;
    if (!element || !session) return;
    let frame = 0;
    let gesture: { distance: number; zoom: number } | null = null;
    let pending: { value: number; x: number; y: number } | null = null;
    const schedule = (value: number, x: number, y: number) => {
      pending = { value, x, y };
      if (!frame)
        frame = requestAnimationFrame(() => {
          frame = 0;
          if (pending) session.zoomAt(pending.value, pending.x, pending.y, element);
          pending = null;
        });
    };
    const wheel = (event: WheelEvent) => {
      if (!event.ctrlKey) return;
      event.preventDefault();
      const current = pending?.value ?? session.getZoom();
      schedule(current * Math.exp(-event.deltaY * 0.002), event.clientX, event.clientY);
    };
    const distance = (touches: TouchList) =>
      Math.hypot(touches[0].clientX - touches[1].clientX, touches[0].clientY - touches[1].clientY);
    const start = (event: TouchEvent) => {
      if (event.touches.length !== 2) return;
      event.preventDefault();
      gesture = { distance: distance(event.touches), zoom: session.getZoom() };
    };
    const move = (event: TouchEvent) => {
      if (!gesture || event.touches.length !== 2 || !gesture.distance) return;
      event.preventDefault();
      const [a, b] = [event.touches[0], event.touches[1]];
      schedule(
        (gesture.zoom * distance(event.touches)) / gesture.distance,
        (a.clientX + b.clientX) / 2,
        (a.clientY + b.clientY) / 2
      );
    };
    const end = () => {
      gesture = null;
    };
    element.addEventListener('wheel', wheel, { passive: false });
    element.addEventListener('touchstart', start, { passive: false });
    element.addEventListener('touchmove', move, { passive: false });
    element.addEventListener('touchend', end);
    element.addEventListener('touchcancel', end);
    return () => {
      cancelAnimationFrame(frame);
      element.removeEventListener('wheel', wheel);
      element.removeEventListener('touchstart', start);
      element.removeEventListener('touchmove', move);
      element.removeEventListener('touchend', end);
      element.removeEventListener('touchcancel', end);
    };
  }, [root, session]);
}
