/**
 * What every public capture must hold before it is saved: its flagship elements on screen, a
 * screen actually filled with what the page shows, and a companion that covers none of it.
 *
 * The capture campaigns run serialized in the official Playwright container (`playwright-cli
 * run-code`): this function is passed to them by its source, so it imports nothing at runtime and
 * calls no helper declared outside its own body.
 */
import type { Page } from '@playwright/test';

/** An element a shot exists to show; it must be visible inside the viewport. */
export interface ShotTarget {
  /** Visible text, matched as a substring unless `exact`. */
  text?: string;
  /** An ARIA role, with its accessible name. */
  role?: Parameters<Page['getByRole']>[0];
  name?: string;
  /** A CSS selector, for what has neither a role nor a text. */
  selector?: string;
  exact?: boolean;
}

/** What a shot is: its frame, its theme and what it must prove. */
export interface ShotSpec {
  width: number;
  height: number;
  theme: 'light' | 'dark';
  /** The least share of the screen below the header that content must cover (0 to 1). */
  minFill: number;
  /** The flagship elements the shot exists to show. */
  mustShow: ShotTarget[];
  /**
   * The companion's size preset: XL on a computer; a phone's narrow screen has no free ground
   * for it, so a phone shot shows the medium one.
   */
  companion: 'sm' | 'md' | 'lg' | 'xl';
}

/** A rectangle in viewport pixels. */
export interface ShotBox {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface ShotAssessment {
  /** Share of the screen below the header covered by text, pictures, charts or fields. */
  fill: number;
  /** Content the companion covers, by its first words. */
  covered: string[];
  /** Flagship elements not visible in the viewport. */
  missing: string[];
  /** The companion's figure now, when one is shown. */
  companion: ShotBox | null;
  /** Its drag frame, the box a pointer moves. */
  frame: ShotBox | null;
  /**
   * Where the figure would cover the least content (its top-left corner), and how many 8-px
   * cells of content it would still cover there; null without a companion.
   */
  spot: { x: number; y: number; cells: number } | null;
  /** The backdrops set aside as ground, never content, by tag and size. */
  ground: string[];
  /** The companion stands under a layer that blurs it. */
  veiled: boolean;
}

/**
 * Measures a shot as it stands: fill, companion overlap, the companion's best free spot and the
 * flagship elements.
 *
 * Content is what a reader reads or looks at: text, pictures, charts, icons and fields. A panel's
 * background or border is ground, never content. The companion's figure is its `.lia-head` box:
 * the BIP character paints its whole body there.
 *
 * @param page - The page about to be captured.
 * @param spec - What the shot must hold.
 * @returns The measurements; the caller decides what fails and where the companion goes.
 */
export async function assessShot(page: Page, spec: ShotSpec): Promise<ShotAssessment> {
  const measured = await page.evaluate(() => {
    const width = innerWidth;
    const height = innerHeight;
    const widget = document.querySelector('.lia-eyes-widget');
    const head = document.querySelector('.lia-eyes-widget .lia-head');
    const figure = head ? head.getBoundingClientRect() : null;
    const frame = widget ? widget.getBoundingClientRect() : null;
    const top = Math.max(0, document.querySelector('header')?.getBoundingClientRect().bottom ?? 0);
    const seen = (element: Element): boolean => {
      const style = getComputedStyle(element);
      return (
        style.visibility !== 'hidden' &&
        style.display !== 'none' &&
        Number(style.opacity) > 0.05 &&
        element.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true })
      );
    };
    const boxes: { x: number; y: number; w: number; h: number; label: string }[] = [];
    const ground: string[] = [];
    // A box is what shows of it: cut by every ancestor that clips its overflow (a scrolled
    // list, a screen-reader-only label of one pixel), dropped when nothing is left.
    const clips = new Map<Element, DOMRect[]>();
    const clipsOf = (element: Element): DOMRect[] => {
      const known = clips.get(element);
      if (known) return known;
      const found: DOMRect[] = [];
      for (
        let node = element.parentElement;
        node && node !== document.body;
        node = node.parentElement
      ) {
        const style = getComputedStyle(node);
        if (style.overflowX !== 'visible' || style.overflowY !== 'visible' || style.clip !== 'auto')
          found.push(node.getBoundingClientRect());
      }
      clips.set(element, found);
      return found;
    };
    const push = (rect: DOMRect, owner: Element, label: string) => {
      let left = rect.left;
      let upper = rect.top;
      let right = rect.right;
      let lower = rect.bottom;
      for (const clip of [owner.getBoundingClientRect(), ...clipsOf(owner)].slice(
        owner instanceof HTMLElement &&
          getComputedStyle(owner).overflowX === 'visible' &&
          getComputedStyle(owner).overflowY === 'visible'
          ? 1
          : 0
      )) {
        left = Math.max(left, clip.left);
        upper = Math.max(upper, clip.top);
        right = Math.min(right, clip.right);
        lower = Math.min(lower, clip.bottom);
      }
      if (right - left >= 2 && lower - upper >= 2)
        boxes.push({ x: left, y: upper, w: right - left, h: lower - upper, label });
    };
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const text = (node.textContent ?? '').trim();
      const parent = node.parentElement;
      if (!text || !parent || (widget && widget.contains(parent)) || !seen(parent)) continue;
      const range = document.createRange();
      range.selectNodeContents(node);
      for (const rect of range.getClientRects())
        if (rect.width > 0 && rect.height > 0) push(rect, parent, text.slice(0, 48));
    }
    for (const element of document.querySelectorAll(
      'img, svg, canvas, video, iframe, input, textarea, select, [role="img"]'
    )) {
      if ((widget && widget.contains(element)) || !seen(element)) continue;
      if (element.tagName.toLowerCase() === 'svg' && element.parentElement?.closest('svg'))
        continue;
      const rect = element.getBoundingClientRect();
      if (rect.width < 10 || rect.height < 10) continue;
      // A backdrop is ground: a picture spread under a large part of the screen that no
      // pointer reaches (the dashboard's drifting network, an ambient sky).
      if (
        rect.width * rect.height > width * height * 0.25 &&
        getComputedStyle(element).pointerEvents === 'none'
      ) {
        ground.push(
          `<${element.tagName.toLowerCase()}> ${Math.round(rect.width)}x${Math.round(rect.height)}`
        );
        continue;
      }
      push(rect, element, `<${element.tagName.toLowerCase()}>`);
    }
    // A layer that blurs what lies under it (a composer's fading band, a frosted card): the
    // companion under it would come out blurred, so it is no ground for it — measured, never
    // guessed (`backdrop-filter`), and never content either.
    const veils: { x: number; y: number; w: number; h: number; element: Element }[] = [];
    for (const element of document.querySelectorAll('body *')) {
      if (widget && (widget === element || widget.contains(element))) continue;
      const style = getComputedStyle(element);
      const filter = style.backdropFilter || style.getPropertyValue('-webkit-backdrop-filter');
      if (!filter || filter === 'none' || !seen(element)) continue;
      const rect = element.getBoundingClientRect();
      if (rect.width < 10 || rect.height < 10) continue;
      // A dialog's full-screen backdrop veils the whole page alike: it chooses no place.
      if (rect.width * rect.height > width * height * 0.6) continue;
      veils.push({ x: rect.x, y: rect.y, w: rect.width, h: rect.height, element });
    }
    // A layer under the companion (a frosted answer bubble) blurs nothing of it: keep only the
    // veils a probe stacked as the widget is (its sibling, its position and z-index) finds
    // above itself at the veil's centre, the veil made hit-testable for the instant.
    if (widget?.parentElement) {
      const stacking = getComputedStyle(widget);
      const probe = document.createElement('div');
      probe.style.position = stacking.position === 'static' ? 'fixed' : stacking.position;
      probe.style.zIndex = stacking.zIndex;
      probe.style.width = probe.style.height = '4px';
      probe.style.pointerEvents = 'auto';
      widget.parentElement.insertBefore(probe, widget.nextSibling);
      for (let index = veils.length - 1; index >= 0; index--) {
        const veil = veils[index];
        const element = veil.element as HTMLElement;
        const x = Math.min(width - 3, Math.max(2, veil.x + veil.w / 2));
        const y = Math.min(height - 3, Math.max(2, veil.y + veil.h / 2));
        probe.style.left = `${x - 2}px`;
        probe.style.top = `${y - 2}px`;
        const previous = element.style.pointerEvents;
        element.style.pointerEvents = 'auto';
        const stack = document.elementsFromPoint(x, y);
        element.style.pointerEvents = previous;
        const veilAt = stack.findIndex(node => node === element || element.contains(node));
        const probeAt = stack.indexOf(probe);
        if (!(veilAt !== -1 && (probeAt === -1 || veilAt < probeAt))) veils.splice(index, 1);
      }
      probe.remove();
    }
    // The share of the screen below the header that content covers, on a 24-px grid.
    const cell = 24;
    const columns = Math.ceil(width / cell);
    const rows = Math.max(1, Math.ceil((height - top) / cell));
    const filled = new Uint8Array(columns * rows);
    for (const box of boxes) {
      const left = Math.max(0, box.x);
      const right = Math.min(width, box.x + box.w);
      const upper = Math.max(top, box.y);
      const lower = Math.min(height, box.y + box.h);
      if (right <= left || lower <= upper) continue;
      for (
        let row = Math.floor((upper - top) / cell);
        row <= Math.floor((lower - top - 1) / cell);
        row++
      )
        for (
          let column = Math.floor(left / cell);
          column <= Math.floor((right - 1) / cell);
          column++
        )
          filled[row * columns + column] = 1;
    }
    let count = 0;
    for (const value of filled) count += value;
    // Under a modal dialog the page is dimmed backdrop: only the dialog is in front, and
    // only what is in front can be covered or keeps the companion away.
    const dialogs = [...document.querySelectorAll('[role="dialog"], [role="alertdialog"]')]
      .filter(element => seen(element))
      .map(element => element.getBoundingClientRect())
      .filter(rect => rect.width < width || rect.height < height);
    const front = dialogs.length
      ? boxes.filter(box =>
          dialogs.some(
            rect =>
              box.x < rect.right &&
              box.x + box.w > rect.left &&
              box.y < rect.bottom &&
              box.y + box.h > rect.top
          )
        )
      : boxes;
    const overlapping = (rect: { left: number; top: number; right: number; bottom: number }) =>
      front.filter(box => {
        const overlapX = Math.min(box.x + box.w, rect.right) - Math.max(box.x, rect.left);
        const overlapY = Math.min(box.y + box.h, rect.bottom) - Math.max(box.y, rect.top);
        return overlapX > 4 && overlapY > 4 && overlapX * overlapY > 60;
      });
    // The figure is a picture with a transparent rim: what it covers is what lies under its
    // body, the same inset the spot search below allows (one 8-px cell, and a pixel to spare).
    const rim = 10;
    const covered = figure
      ? overlapping({
          left: figure.left + rim,
          top: figure.top + rim,
          right: figure.right - rim,
          bottom: figure.bottom - rim,
        }).map(box => box.label)
      : [];
    // The companion's best spot: an 8-px occupancy grid over the whole viewport, its prefix
    // sums, then every position of the figure scored by the content cells it would cover.
    let spot: { x: number; y: number; cells: number } | null = null;
    if (figure) {
      const step = 8;
      const gridColumns = Math.ceil(width / step);
      const gridRows = Math.ceil(height / step);
      const occupied = new Uint8Array(gridColumns * gridRows);
      for (const box of [...front, ...veils]) {
        const left = Math.max(0, Math.floor(box.x / step));
        const right = Math.min(gridColumns, Math.ceil((box.x + box.w) / step));
        const upper = Math.max(0, Math.floor(box.y / step));
        const lower = Math.min(gridRows, Math.ceil((box.y + box.h) / step));
        for (let row = upper; row < lower; row++)
          for (let column = left; column < right; column++)
            occupied[row * gridColumns + column] = 1;
      }
      const sums = new Uint32Array((gridColumns + 1) * (gridRows + 1));
      for (let row = 0; row < gridRows; row++)
        for (let column = 0; column < gridColumns; column++)
          sums[(row + 1) * (gridColumns + 1) + column + 1] =
            occupied[row * gridColumns + column] +
            sums[row * (gridColumns + 1) + column + 1] +
            sums[(row + 1) * (gridColumns + 1) + column] -
            sums[row * (gridColumns + 1) + column];
      // The figure's transparent rim may touch a line's edge: a cell of slack on each side.
      const spanColumns = Math.max(1, Math.ceil(figure.width / step) - 2);
      const spanRows = Math.max(1, Math.ceil(figure.height / step) - 2);
      const margin = 2;
      // Home is the lower right corner, under the header; any free place beats it.
      const homeX = width - figure.width - 24;
      const homeY = height - figure.height - 24;
      let best = Number.POSITIVE_INFINITY;
      for (let row = margin; row + spanRows + 1 + margin <= gridRows; row++) {
        for (let column = margin; column + spanColumns + 1 + margin <= gridColumns; column++) {
          const first = row + 1;
          const left = column + 1;
          const cells =
            sums[(first + spanRows) * (gridColumns + 1) + left + spanColumns] -
            sums[first * (gridColumns + 1) + left + spanColumns] -
            sums[(first + spanRows) * (gridColumns + 1) + left] +
            sums[first * (gridColumns + 1) + left];
          const x = column * step;
          const y = row * step;
          const distance = Math.hypot(x - homeX, y - homeY);
          const score = cells * 100000 + (y < top ? 5000 : 0) + distance;
          if (score < best) {
            best = score;
            spot = { x, y, cells };
          }
        }
      }
    }
    const asBox = (rect: DOMRect | null) =>
      rect ? { x: rect.x, y: rect.y, width: rect.width, height: rect.height } : null;
    return {
      fill: count / filled.length,
      covered: [...new Set(covered)].slice(0, 6),
      companion: asBox(figure),
      frame: asBox(frame),
      spot,
      ground,
      // A veil blurs the companion only from above it: hit-test the middle of their overlap
      // (the veil made hit-testable for the instant, a fading band being pointer-transparent)
      // and see which of the two the browser stacks first.
      veiled:
        !!figure &&
        veils.some(veil => {
          const left = Math.max(veil.x, figure.left + rim);
          const right = Math.min(veil.x + veil.w, figure.right - rim);
          const upper = Math.max(veil.y, figure.top + rim);
          const lower = Math.min(veil.y + veil.h, figure.bottom - rim);
          if (right <= left || lower <= upper) return false;
          const element = veil.element as HTMLElement;
          const previous = element.style.pointerEvents;
          element.style.pointerEvents = 'auto';
          const stack = document.elementsFromPoint((left + right) / 2, (upper + lower) / 2);
          element.style.pointerEvents = previous;
          const veilAt = stack.findIndex(node => node === element || element.contains(node));
          const companionAt = stack.findIndex(
            node => !!widget && (node === widget || widget.contains(node))
          );
          return veilAt !== -1 && (companionAt === -1 || veilAt < companionAt);
        }),
    };
  });
  const viewport = page.viewportSize();
  const missing: string[] = [];
  for (const target of spec.mustShow) {
    const label =
      target.selector ?? target.text ?? `${String(target.role)} « ${target.name ?? ''} »`;
    const locator = target.selector
      ? page.locator(target.selector)
      : target.role
        ? page.getByRole(
            target.role,
            target.name ? { name: target.name, exact: target.exact ?? true } : {}
          )
        : page.getByText(target.text ?? '', { exact: target.exact ?? false });
    const box = await locator
      .filter({ visible: true })
      .first()
      .boundingBox({ timeout: 1500 })
      .catch(() => null);
    const inside =
      box &&
      viewport &&
      box.x < viewport.width &&
      box.y < viewport.height &&
      box.x + box.width > 0 &&
      box.y + box.height > 0;
    if (!inside) missing.push(label);
  }
  return {
    fill: Math.round(measured.fill * 1000) / 1000,
    covered: measured.covered,
    missing,
    companion: measured.companion,
    frame: measured.frame,
    spot: measured.spot,
    ground: measured.ground,
    veiled: measured.veiled,
  };
}

/** Where the companion was before a shot, and where it went. */
export interface CompanionPlacement {
  /** A menu or a dialog was open when the shot was set. */
  layered: boolean;
  /**
   * The layer was closed around the move and opened again by the shot's own step: the pointer
   * rests where that step left it, as part of the scene.
   */
  reopened: boolean;
  /** What it covered before it moved. */
  covered: string[];
  from: ShotBox | null;
  spot: ShotAssessment['spot'];
  /** Where it stands after the drag; null when it did not have to move. */
  to: ShotBox | null;
}

/**
 * Sets the companion on the free ground nearest its lower-right home, by a real pointer drag
 * through the production control.
 *
 * A menu or a dialog is modal: a drag would close it. When the companion covers what such a
 * layer shows, the shot closes the layer, moves the companion, then opens it again the way it
 * opened it (`reopen`). Passed to the campaigns by its source, like {@link assessShot}: it
 * calls nothing declared outside its own body but its parameters.
 *
 * @param page - The page about to be captured.
 * @param spec - What the shot must hold.
 * @param assess - {@link assessShot}, by its source.
 * @param options - The step reopening the shot's layer, and whether this is a calibration run.
 * @returns Where the companion was and went.
 * @throws Error when it covers a layer's content and the shot gave no way to reopen it.
 */
export async function placeCompanion(
  page: Page,
  spec: ShotSpec,
  assess: typeof assessShot,
  options: {
    reopen?: () => Promise<void>;
    measureOnly?: boolean;
    /** Another floating layer a pointer elsewhere dismisses (the selection's toolbar). */
    layer?: 'toolbar';
  } = {}
): Promise<CompanionPlacement> {
  const before = await assess(page, spec);
  const viewport = page.viewportSize();
  if (!before.spot || !before.companion || !before.frame || !viewport)
    throw new Error('Missing companion drag frame');
  // Only a layer on screen counts: a closed dialog can stay mounted with its role.
  const shown = async (role: 'dialog' | 'menu' | 'toolbar') =>
    (await page.getByRole(role).filter({ visible: true }).count()) > 0;
  const layered =
    (await shown('dialog')) ||
    (await shown('menu')) ||
    (options.layer !== undefined && (await shown(options.layer)));
  const placement: CompanionPlacement = {
    layered,
    reopened: false,
    covered: before.covered,
    from: before.companion,
    spot: before.spot,
    to: null,
  };
  if (layered && !before.covered.length && !before.veiled) return placement;
  if (layered && !options.reopen) {
    if (options.measureOnly) return placement;
    throw new Error('The companion covers an open layer: give the shot a reopen step');
  }
  if (layered) {
    await page.keyboard.press('Escape');
    await page
      .getByRole('menu')
      .waitFor({ state: 'hidden' })
      .catch(() => undefined);
    await page
      .getByRole('dialog')
      .waitFor({ state: 'hidden' })
      .catch(() => undefined);
    // A modal layer holds the page's pointer events until it has left: a drag before that
    // would reach nothing.
    await page.waitForFunction(() => getComputedStyle(document.body).pointerEvents !== 'none');
  }
  const delta = { x: before.spot.x - before.companion.x, y: before.spot.y - before.companion.y };
  if (Math.abs(delta.x) > 2 || Math.abs(delta.y) > 2) {
    // The pointer must reach the companion itself: a layer above it (a composer's blurred
    // band) would take the press. The first point of its figure the pointer hits, if any.
    const grab = await page.evaluate(() => {
      const widget = document.querySelector('.lia-eyes-widget');
      const head = document.querySelector('.lia-eyes-widget .lia-head');
      if (!widget || !head) return null;
      const rect = head.getBoundingClientRect();
      for (const fy of [0.7, 0.5, 0.85, 0.3, 0.6, 0.4])
        for (const fx of [0.5, 0.35, 0.65, 0.2, 0.8]) {
          const x = rect.left + rect.width * fx;
          const y = rect.top + rect.height * fy;
          const hit = document.elementFromPoint(x, y);
          if (hit && widget.contains(hit) && !hit.closest('button')) return { x, y };
        }
      return null;
    });
    if (grab) {
      await page.mouse.move(grab.x, grab.y);
      await page.mouse.down();
      await page.mouse.move(grab.x + delta.x, grab.y + delta.y, { steps: 12 });
      await page.mouse.up();
      // A genuine click in the outer margin releases the drag frame's focus without
      // activating a product control or keeping its toolbar revealed.
      await page.mouse.click(viewport.width - 2, 74);
    } else {
      // Nothing of it under the pointer: the widget's own keys move it, 16 px a press
      // (`useFloatingDrag`), as a keyboard user moves it.
      // The widget's root is the focusable group that listens to them.
      const target = page.locator('.lia-eyes-widget').first();
      await target.focus();
      const step = 16;
      for (let index = 0; index < Math.round(Math.abs(delta.x) / step); index++)
        await page.keyboard.press(delta.x > 0 ? 'ArrowRight' : 'ArrowLeft');
      for (let index = 0; index < Math.round(Math.abs(delta.y) / step); index++)
        await page.keyboard.press(delta.y > 0 ? 'ArrowDown' : 'ArrowUp');
      await target.evaluate(element => (element as HTMLElement).blur());
    }
    await page.waitForTimeout(180);
    placement.to = await page.locator('.lia-eyes-widget .lia-head').boundingBox();
  }
  if (layered && options.reopen) {
    await options.reopen();
    placement.reopened = true;
  }
  return placement;
}
