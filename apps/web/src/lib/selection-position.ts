/**
 * Free rectangles around selected text, in layout-viewport coordinates, and the two
 * frames of the visible viewport (fixed positions, client rectangles).
 */
export interface SelectionRect {
  top: number;
  left: number;
  width: number;
  bottom: number;
}

export interface SelectionViewport {
  top: number;
  left: number;
  width: number;
  height: number;
}

const MARGIN = 8;
const GAP = 8;
const MIN_CONTROL_HEIGHT = 44;
const OVERLAY_VIEWPORT_SHARE = 1 / 3;

const clamp = (value: number, min: number, max: number) => Math.max(min, Math.min(value, max));

/**
 * The visible viewport in the frame of CSS fixed positions (the layout viewport). A
 * client rectangle is compared with `clientViewport`, never with this.
 */
export function selectionViewport(): SelectionViewport {
  const viewport = window.visualViewport;
  return {
    top: viewport?.offsetTop ?? 0,
    left: viewport?.offsetLeft ?? 0,
    width: viewport?.width ?? window.innerWidth,
    height: viewport?.height ?? window.innerHeight,
  };
}

/**
 * The translation from client coordinates to the fixed-position frame, read on an
 * element positioned `fixed` by its inline `left`/`top`. WebKit's client rectangles
 * follow the visual viewport during a keyboard pan while fixed positions still describe
 * the layout viewport; other engines keep both layout-relative. Measured, never inferred
 * from the engine.
 */
export function fixedFrameOffset(
  fixed: HTMLElement,
  rect: DOMRect = fixed.getBoundingClientRect()
): { dx: number; dy: number } {
  return {
    dx: (Number.parseFloat(fixed.style.left) || 0) - rect.left,
    dy: (Number.parseFloat(fixed.style.top) || 0) - rect.top,
  };
}

/** The visible viewport in the frame of `getBoundingClientRect()`, measured on `probe`. */
export function clientViewport(probe: HTMLElement): SelectionViewport {
  const viewport = selectionViewport();
  const { dx, dy } = fixedFrameOffset(probe);
  return { ...viewport, top: viewport.top - dy, left: viewport.left - dx };
}

/** A fixed, empty and invisible marker at the layout origin; its owner removes it. */
export function createViewportProbe(owner: Document): HTMLElement {
  const probe = owner.createElement('span');
  probe.setAttribute('aria-hidden', 'true');
  probe.setAttribute('data-viewport-probe', '');
  Object.assign(probe.style, {
    position: 'fixed',
    left: '0px',
    top: '0px',
    width: '0px',
    height: '0px',
    visibility: 'hidden',
    pointerEvents: 'none',
  });
  owner.body.append(probe);
  return probe;
}

/** Prefer above/below; constrain and scroll the menu when no full-size slot fits. */
export function selectionMenuSpace(
  anchor: SelectionRect,
  size: { width: number; height: number },
  viewport: SelectionViewport
) {
  const left = viewport.left + MARGIN;
  const top = viewport.top + MARGIN;
  const right = viewport.left + viewport.width - MARGIN;
  const bottom = viewport.top + viewport.height - MARGIN;
  const anchorRight = anchor.left + anchor.width;
  if (anchor.bottom < top || anchor.top > bottom || anchorRight < left || anchor.left > right)
    return null;

  const spaces = [
    { side: 'above', left, top, right, bottom: Math.min(bottom, anchor.top - GAP) },
    { side: 'below', left, top: Math.max(top, anchor.bottom + GAP), right, bottom },
    { side: 'right', left: Math.max(left, anchorRight + GAP), top, right, bottom },
    { side: 'left', left, top, right: Math.min(right, anchor.left - GAP), bottom },
  ].map(space => ({
    ...space,
    width: Math.max(0, space.right - space.left),
    height: Math.max(0, space.bottom - space.top),
  }));
  const full = spaces.find(space => space.width >= size.width && space.height >= size.height);
  // Avoid unusable slivers: the smallest interactive control needs a free slot.
  const usable = spaces.filter(
    space => space.width >= MIN_CONTROL_HEIGHT && space.height >= MIN_CONTROL_HEIGHT
  );
  const overlayHeight = Math.max(
    0,
    Math.min(
      bottom - top,
      size.height,
      Math.max(MIN_CONTROL_HEIGHT, viewport.height * OVERLAY_VIEWPORT_SHARE)
    )
  );
  return (
    full ??
    usable.sort(
      (a, b) =>
        Math.min(b.width, size.width) * Math.min(b.height, size.height) -
        Math.min(a.width, size.width) * Math.min(a.height, size.height)
    )[0] ??
      // A full-viewport selection/editor leaves no free rectangle. Keep one bounded,
      // scrollable edge panel available; the native selection endpoints remain untouched.
      {
        side: 'overlay',
        left,
        right,
        top: bottom - overlayHeight,
        bottom,
        width: Math.max(0, right - left),
        height: overlayHeight,
      }
  );
}

export function placeSelectionMenu(
  anchor: SelectionRect,
  size: { width: number; height: number },
  space: NonNullable<ReturnType<typeof selectionMenuSpace>>
) {
  const left =
    space.side === 'left'
      ? space.right - size.width
      : space.side === 'right'
        ? space.left
        : clamp(anchor.left, space.left, space.right - size.width);
  const top =
    space.side === 'above'
      ? space.bottom - size.height
      : space.side === 'below'
        ? space.top
        : clamp(anchor.top, space.top, space.bottom - size.height);
  return { left, top };
}
