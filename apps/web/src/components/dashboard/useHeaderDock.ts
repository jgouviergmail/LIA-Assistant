'use client';

/**
 * The header row's wave, bound to the page (owner request, 2026-11-26).
 *
 * The engine (`lib/dock/dock-engine.ts`) decides what a frame looks like; this
 * hook is its surface: it reads the row's geometry, hears the pointer and the
 * keyboard, and is the ONLY writer of the icons' transforms and of the title's
 * place. Nothing here re-renders per frame: React hears one thing, which icon
 * the title names.
 *
 * What the row must provide: each icon carries `data-dock-item` and holds a
 * `data-dock-tile` and a `data-dock-glyph`. The icons' own boxes are never
 * transformed, so what stands under the pointer is what a click reaches.
 */

import { useCallback, useEffect, useRef, useState, type RefObject } from 'react';

import { createDockEngine, type DockEngine, type DockFrame } from '@/lib/dock/dock-engine';
import type { DockItemFrame } from '@/lib/dock/dock-wave';

/** What the row's component receives. */
export interface HeaderDock {
  /** The row: the element that holds the icons and the title. */
  rowRef: RefObject<HTMLElement | null>;
  /** The title: placed and faded by the wave. */
  labelRef: RefObject<HTMLSpanElement | null>;
  /** Index of the icon the title names, or null while the row rests. */
  active: number | null;
  /** A menu of the row opened or closed: the wave stands down while it is open. */
  setMenuOpen: (open: boolean) => void;
}

/** A drawn part of an icon, with the transform the wave last wrote on it. */
interface DrawnPart {
  element: HTMLElement | null;
  written: string;
}

/** The drawn parts of one icon. */
interface IconParts {
  glyph: DrawnPart;
  tile: DrawnPart;
}

const ITEM = '[data-dock-item]';
const REDUCED_MOTION = '(prefers-reduced-motion: reduce)';

/** An icon part's transform for a frame; empty hands it back to the stylesheet. */
function transformOf(frame: DockItemFrame, scale: number): string {
  if (scale === 1 && frame.shift === 0 && frame.drop === 0) return '';
  return `translate(${frame.shift.toFixed(2)}px, ${frame.drop.toFixed(2)}px) scale(${scale.toFixed(4)})`;
}

/**
 * Writes a part's transform when it changed. The comparison is with what the
 * wave last WROTE: a browser hands back its own spelling of a transform, so the
 * element itself can never say « unchanged », and an icon beyond the wave's
 * reach, which only holds its step aside, would be rewritten on every frame.
 */
function write(part: DrawnPart, transform: string): void {
  if (!part.element || part.written === transform) return;
  part.element.style.transform = transform;
  part.written = transform;
}

function partOf(item: HTMLElement, selector: string): DrawnPart {
  return { element: item.querySelector<HTMLElement>(selector), written: '' };
}

/**
 * Binds the wave to a row of icons.
 *
 * Args:
 *   rowKey: What the row draws, one identity per icon in order; a change (an icon
 *     the instance adds, removes or swaps) makes the wave read the row again.
 *
 * Returns:
 *   The refs the row attaches, the icon the title names, and the menu switch.
 */
export function useHeaderDock(rowKey: string): HeaderDock {
  const rowRef = useRef<HTMLElement | null>(null);
  const labelRef = useRef<HTMLSpanElement | null>(null);
  const engineRef = useRef<DockEngine | null>(null);
  const [active, setActive] = useState<number | null>(null);

  useEffect(() => {
    const row = rowRef.current;
    if (!row) return undefined;

    let parts: IconParts[] = [];
    const title = { place: '', opacity: '' };
    const release = (): void => {
      for (const { glyph, tile } of parts) {
        write(glyph, '');
        write(tile, '');
      }
    };
    const items = (): HTMLElement[] => Array.from(row.querySelectorAll<HTMLElement>(ITEM));

    const engine = createDockEngine(
      {
        measure: () => {
          // Icons the row no longer draws must not keep a transform of the wave.
          release();
          const found = items();
          parts = found.map(item => ({
            glyph: partOf(item, '[data-dock-glyph]'),
            tile: partOf(item, '[data-dock-tile]'),
          }));
          return {
            origin: row.getBoundingClientRect().left,
            centres: found.map(item => {
              const box = item.getBoundingClientRect();
              return box.left + box.width / 2;
            }),
          };
        },
        paint: (frame: DockFrame) => {
          frame.items.forEach((item, index) => {
            const drawn = parts[index];
            if (!drawn) return;
            write(drawn.glyph, transformOf(item, item.glyphScale));
            write(drawn.tile, transformOf(item, item.tileScale));
          });
          const label = labelRef.current;
          if (!label) return;
          const place = `translateX(${frame.labelX.toFixed(1)}px)`;
          const opacity = String(Number(frame.engagement.toFixed(3)));
          if (place !== title.place) label.style.transform = title.place = place;
          if (opacity !== title.opacity) label.style.opacity = title.opacity = opacity;
        },
        onActiveChange: setActive,
      },
      {
        request: callback => window.requestAnimationFrame(callback),
        cancel: handle => window.cancelAnimationFrame(handle),
      }
    );
    engineRef.current = engine;

    // A finger has no hover: only a mouse or a pen draws the wave.
    const onPointer = (event: PointerEvent): void => {
      if (event.pointerType !== 'touch') engine.pointAt(event.clientX);
    };
    const onPointerGone = (): void => engine.pointerGone();
    const onFocus = (event: FocusEvent): void => {
      const item = event.target instanceof Element ? event.target.closest<HTMLElement>(ITEM) : null;
      // The keyboard's focus only: a click focuses the icon the pointer already draws.
      if (!item || !item.matches(':focus-visible')) return;
      engine.focusOn(items().indexOf(item));
    };
    const onFocusGone = (): void => engine.focusGone();
    const onResize = (): void => engine.remeasure();

    const motion = window.matchMedia(REDUCED_MOTION);
    const onMotion = (): void => engine.setStill(motion.matches);
    onMotion();

    row.addEventListener('pointerenter', onPointer);
    row.addEventListener('pointermove', onPointer);
    row.addEventListener('pointerleave', onPointerGone);
    row.addEventListener('pointercancel', onPointerGone);
    row.addEventListener('focusin', onFocus);
    row.addEventListener('focusout', onFocusGone);
    window.addEventListener('resize', onResize);
    motion.addEventListener('change', onMotion);

    return () => {
      engine.dispose();
      engineRef.current = null;
      release();
      row.removeEventListener('pointerenter', onPointer);
      row.removeEventListener('pointermove', onPointer);
      row.removeEventListener('pointerleave', onPointerGone);
      row.removeEventListener('pointercancel', onPointerGone);
      row.removeEventListener('focusin', onFocus);
      row.removeEventListener('focusout', onFocusGone);
      window.removeEventListener('resize', onResize);
      motion.removeEventListener('change', onMotion);
    };
  }, []);

  // The instance's configuration may change the row after the first render.
  useEffect(() => {
    engineRef.current?.remeasure();
  }, [rowKey]);

  const setMenuOpen = useCallback((open: boolean): void => {
    engineRef.current?.setSuspended(open);
  }, []);

  return { rowRef, labelRef, active, setMenuOpen };
}
