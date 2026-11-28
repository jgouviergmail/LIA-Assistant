import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  clientViewport,
  createViewportProbe,
  fixedFrameOffset,
  placeSelectionMenu,
  selectionMenuSpace,
  selectionViewport,
} from '../selection-position';

describe('the two frames of the visible viewport', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    document.body.replaceChildren();
  });

  // WebKit's client rectangles follow the visual viewport during a keyboard pan; other
  // engines keep them layout-relative. Fixed positions are layout-relative in both.
  it.each([
    ['visual', new DOMRect(-12, -240, 0, 0), { left: 0, top: 0, width: 390, height: 464 }],
    ['layout', new DOMRect(0, 0, 0, 0), { left: 12, top: 240, width: 390, height: 464 }],
  ] as const)(
    'expresses a panned viewport in the frame of %s-relative client rectangles',
    (_origin, probeRect, expected) => {
      vi.stubGlobal(
        'visualViewport',
        Object.assign(new EventTarget(), {
          offsetLeft: 12,
          offsetTop: 240,
          width: 390,
          height: 464,
        })
      );
      const probe = createViewportProbe(document);
      vi.spyOn(probe, 'getBoundingClientRect').mockReturnValue(probeRect);
      expect(selectionViewport()).toEqual({ left: 12, top: 240, width: 390, height: 464 });
      expect(clientViewport(probe)).toEqual(expected);
    }
  );

  it('places one invisible, inert marker at the layout origin', () => {
    const probe = createViewportProbe(document);
    expect(probe.parentElement).toBe(document.body);
    expect(probe.getAttribute('aria-hidden')).toBe('true');
    expect(probe).toHaveStyle({
      position: 'fixed',
      left: '0px',
      top: '0px',
      width: '0px',
      height: '0px',
      visibility: 'hidden',
      pointerEvents: 'none',
    });
    probe.remove();
    expect(document.querySelector('[data-viewport-probe]')).toBeNull();
  });

  it('reads the translation of a fixed element from its own inline position', () => {
    const fixed = document.createElement('div');
    fixed.style.left = '30px';
    fixed.style.top = '400px';
    expect(fixedFrameOffset(fixed, new DOMRect(18, 160, 10, 10))).toEqual({ dx: 12, dy: 240 });
  });
});

const viewport = { top: 0, left: 0, width: 800, height: 600 };

describe('selection menu free space', () => {
  it('keeps actions reachable when a large editor covers every edge of the viewport', () => {
    const anchor = { top: -100, bottom: 900, left: 0, width: 320 };
    const small = { top: 100, left: 0, width: 320, height: 300 };
    const size = { width: 304, height: 250 };
    const space = selectionMenuSpace(anchor, size, small);
    expect(space).not.toBeNull();
    expect(space!.height).toBeGreaterThanOrEqual(44);
    expect(space!.height).toBeLessThan(size.height);
    const position = placeSelectionMenu(
      anchor,
      { width: space!.width, height: space!.height },
      space!
    );
    expect(position.top).toBeGreaterThanOrEqual(small.top);
    expect(position.top + space!.height).toBeLessThanOrEqual(small.top + small.height);
  });
  it('uses a side when selected text spans the viewport height', () => {
    const anchor = { top: -20, bottom: 620, left: 400, width: 200 };
    const size = { width: 200, height: 100 };
    const space = selectionMenuSpace(anchor, size, viewport);
    expect(space).not.toBeNull();
    expect(placeSelectionMenu(anchor, size, space!)).toEqual({ left: 192, top: 8 });
  });

  it('limits the menu to a scrollable free strip rather than covering a long passage', () => {
    const anchor = { top: 90, bottom: 510, left: 8, width: 784 };
    const space = selectionMenuSpace(anchor, { width: 720, height: 180 }, viewport);
    expect(space?.height).toBe(74);
    expect(placeSelectionMenu(anchor, { width: 720, height: 74 }, space!)).toEqual({
      left: 8,
      top: 8,
    });
  });

  it('does not display a detached menu when the selection is offscreen', () => {
    expect(
      selectionMenuSpace(
        { top: -100, bottom: -50, left: 40, width: 200 },
        { width: 300, height: 50 },
        viewport
      )
    ).toBeNull();
  });
});
