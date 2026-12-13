/**
 * The cards of an answer as the browser PAINTS them (ADR-332 amendment of
 * 2026-12-12, the material of each family): the helpers behind
 * `smoke/chat-card-material.spec.ts`, kept apart as `organ-paint.ts` keeps the
 * companion's.
 *
 * - `contrastFindings`: every line of words read on the ground painted under it,
 *   the words made transparent and the thread photographed frame by frame;
 * - `decorationFindings`, `artPictureFindings`: the pictures of the material (on
 *   pseudo-elements, in background layers) stay off the words and the blocks;
 * - `cutFindings`: the words keep out of the band a card's holes are cut in;
 * - `bareFamilies`: every family the material sheet dresses wears its material,
 *   read from the sheet itself;
 * - `materialLeft`, `preferenceFindings`: forced colours and more contrast take
 *   it off.
 *
 * Sheets are built by script (`adoptedStyleSheets`): the page's content policy
 * has no say over them. Nothing here restates a value of the sheet.
 */
import type { Page } from '@playwright/test';

/** Every card of the page, the confirmations included (they stand outside the wrapper). */
export const CARDS = '.lia-response-wrapper[data-card-version="2"] .lia-card, .lia-card.lia-draft';

/**
 * Nothing moves while it is measured: the thread scrolls smoothly (`scroll-smooth`
 * animates even a `scrollTop` set), and a photograph taken mid-glide reads the
 * ground of other words.
 */
export const STILL =
  '*,*::before,*::after{scroll-behavior:auto!important;transition:none!important;animation:none!important}';

/**
 * Words off and the companion away, for the ground under the words to be
 * photographed. A drop cap goes with its paragraph (the fill is inherited): a
 * rule on `::first-letter` would give every first letter a box of its own and
 * move the lines being read.
 */
const WORDS_OFF =
  '.lia-card,.lia-card *,.lia-card *::before,.lia-card *::after,' +
  '.lia-card ::marker{-webkit-text-fill-color:transparent!important;' +
  'text-decoration-color:transparent!important;text-shadow:none!important}' +
  '.lia-eyes-widget{visibility:hidden!important}';

/** One picture of the material alone, white on black: what it paints, wherever its box runs. */
const pictureAlone = (id: string, side: string): string =>
  'html,body{background:#000!important}*,*::before,*::after{visibility:hidden!important}' +
  `[data-material-probe="${id}"]${side}{visibility:visible!important;filter:brightness(0) invert(1)!important}`;

/** The query the whole material sheet sits under (lia-cards-material.css). */
export const MATERIAL_QUERY = '(forced-colors: none) and (prefers-contrast: no-preference)';

/** A line is read only this far from the thread's edges, clear of what floats there. */
const MARGIN = 96;

interface PaintProbe {
  card: Element;
  node: Text;
  line: number;
  lines: number;
  colour: number[];
  floor: number;
  label: string;
  ratio?: number;
  reason?: string;
  tried?: boolean;
}

interface Box {
  left: number;
  top: number;
  right: number;
  bottom: number;
}

declare global {
  interface Window {
    liaCardPaint?: { scroller: Element; probes: PaintProbe[] };
    liaCardPicture?: (host: Element, side: '::before' | '::after') => Box | null;
    liaMaterialRules?: { rule: CSSMediaRule; media: string }[];
  }
}

interface Clip {
  x: number;
  y: number;
  width: number;
  height: number;
}

interface Frame {
  clip: Clip;
  top: number;
  max: number;
  /** Lines not yet read that lie in the frame's middle: none, and it is not photographed. */
  waiting: number;
}

interface Candidate {
  id: string;
  side: '::before' | '::after';
  name: string;
}

/** A sheet a script builds (the page's content policy has no say over it); off in reverse order. */
export async function adoptSheet(page: Page, css: string): Promise<() => Promise<void>> {
  await page.evaluate(text => {
    const sheet = new CSSStyleSheet();
    sheet.replaceSync(text);
    document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet];
  }, css);
  return () =>
    page.evaluate(() => {
      document.adoptedStyleSheets = document.adoptedStyleSheets.slice(0, -1);
    });
}

/**
 * The material switched off or back by its own query, in every sheet: the page
 * without its material whatever the engine can emulate. A rule goes off with a
 * media list nothing matches and comes back with its own; nothing is re-parsed.
 */
export async function setMaterial(page: Page, on: boolean): Promise<number> {
  const switched = await page.evaluate(
    ({ on, query }) => {
      const store = (window.liaMaterialRules ??= []);
      if (on) {
        for (const { rule, media } of store) rule.media.mediaText = media;
        const restored = store.length;
        store.length = 0;
        return restored;
      }
      const wanted = query.replace(/\s+/g, '');
      const walk = (rules: CSSRuleList) => {
        for (const rule of rules) {
          if (rule instanceof CSSMediaRule && rule.media.mediaText.replace(/\s+/g, '') === wanted) {
            store.push({ rule, media: rule.media.mediaText });
            rule.media.mediaText = 'not all';
          } else if (rule instanceof CSSGroupingRule) walk(rule.cssRules);
        }
      };
      for (const sheet of [...document.styleSheets, ...document.adoptedStyleSheets]) {
        const rules = (() => {
          try {
            return sheet.cssRules;
          } catch {
            return null; // a sheet of another origin, which holds no material
          }
        })();
        if (rules) walk(rules);
      }
      return store.length;
    },
    { on, query: MATERIAL_QUERY }
  );
  await twoFrames(page);
  return switched;
}

/**
 * Whether this engine applies an emulated preference to the CSS, asked of the
 * cascade itself: a rule under the preference applies, and the material's own
 * query no longer does. `matchMedia` alone is not enough: Firefox answered it
 * while its stylesheets kept the material (measured 2026-12-12).
 */
export async function emulates(
  page: Page,
  media: Parameters<Page['emulateMedia']>[0],
  query: string
): Promise<boolean> {
  await page.emulateMedia(media);
  return page.evaluate(
    ({ query, material }) => {
      const sheet = new CSSStyleSheet();
      sheet.replaceSync(
        `@media ${query}{[data-media-probe]{order:7}}` +
          `@media ${material}{[data-media-probe]{z-index:9}}`
      );
      document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet];
      const probe = document.createElement('div');
      probe.dataset.mediaProbe = '';
      document.body.append(probe);
      const style = getComputedStyle(probe);
      const applied = style.order === '7' && style.zIndex !== '9';
      probe.remove();
      document.adoptedStyleSheets = document.adoptedStyleSheets.filter(other => other !== sheet);
      return applied;
    },
    { query, material: MATERIAL_QUERY }
  );
}

/** Two frames, so a scroll or a sheet just set is painted. */
async function twoFrames(page: Page): Promise<void> {
  await page.evaluate(
    () => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))
  );
}

/** Every picture of the cards loaded and decoded, so the layout no longer moves. */
async function settlePictures(page: Page): Promise<void> {
  await page.evaluate(async selector => {
    const pictures = [...document.querySelectorAll<HTMLImageElement>(`:is(${selector}) img`)];
    for (const picture of pictures) picture.loading = 'eager';
    await Promise.race([
      Promise.all(pictures.map(picture => picture.decode().catch(() => undefined))),
      new Promise(resolve => setTimeout(resolve, 5_000)),
    ]);
  }, CARDS);
  await twoFrames(page);
}

/** Each line of words of the cards in scope, with the colour it is written in and its floor. */
async function collectWords(page: Page, scope: string): Promise<number> {
  return page.evaluate(selector => {
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = 1;
    const context = canvas.getContext('2d', { willReadFrequently: true });
    if (!context) throw new Error('No 2D context to read colours with');
    const rgba = (value: string): number[] => {
      context.fillStyle = 'rgba(1, 2, 3, 0.5)';
      const sentinel = context.fillStyle;
      context.fillStyle = value;
      if (context.fillStyle === sentinel) throw new Error(`Unreadable colour: ${value}`);
      context.clearRect(0, 0, 1, 1);
      context.fillRect(0, 0, 1, 1);
      return [...context.getImageData(0, 0, 1, 1).data].map(channel => channel / 255);
    };
    const cards = [...document.querySelectorAll(selector)].filter(
      card => card.getClientRects().length
    );
    if (!cards.length) throw new Error('No card painted');
    let scroller: Element | null = cards[0].parentElement;
    while (scroller) {
      const { overflowY } = getComputedStyle(scroller);
      if (/auto|scroll/.test(overflowY) && scroller.scrollHeight > scroller.clientHeight + 1) break;
      scroller = scroller.parentElement;
    }
    const probes: PaintProbe[] = [];
    const range = document.createRange();
    for (const card of cards) {
      const walker = document.createTreeWalker(card, NodeFilter.SHOW_TEXT);
      for (let node = walker.nextNode(); node; node = walker.nextNode()) {
        const holder = node.parentElement;
        if (!(node instanceof Text) || !holder || !node.data.trim()) continue;
        // Decoration (a hidden separator), an inactive control and a drawing are not read.
        if (holder.closest('svg, [aria-hidden="true"], [disabled], [aria-disabled="true"]'))
          continue;
        if (!holder.checkVisibility({ opacityProperty: true, visibilityProperty: true })) continue;
        const style = getComputedStyle(holder);
        if (/Material Symbols/i.test(style.fontFamily)) continue;
        let opacity = 1;
        for (
          let element: Element | null = holder;
          element && element !== card.parentElement;
          element = element.parentElement
        )
          opacity *= Number(getComputedStyle(element).opacity);
        const written = rgba(style.color);
        const size = parseFloat(style.fontSize);
        const large = size >= 24 || (size >= 18.66 && Number(style.fontWeight) >= 700);
        range.selectNodeContents(node);
        const lines = [...range.getClientRects()];
        lines.forEach((line, index) => {
          if (line.width < 2 || line.height < 4) return;
          probes.push({
            card,
            node,
            line: index,
            lines: lines.length,
            colour: [...written.slice(0, 3), written[3] * opacity],
            floor: large ? 3 : 4.5,
            label: `${card.className.trim()}: « ${node.data.trim().slice(0, 40)} »`,
          });
        });
      }
    }
    window.liaCardPaint = { scroller: scroller ?? document.documentElement, probes };
    return probes.length;
  }, scope);
}

/** The thread scrolled to a position, and the part of it on screen. */
async function frameAt(page: Page, position: number): Promise<Frame> {
  await page.evaluate(position => {
    const state = window.liaCardPaint;
    if (!state) throw new Error('Collect the words first');
    state.scroller.scrollTop = position;
  }, position);
  await twoFrames(page);
  return page.evaluate(margin => {
    const state = window.liaCardPaint;
    if (!state) throw new Error('Collect the words first');
    const { scroller } = state;
    const root = document.documentElement;
    const whole = scroller === root || scroller === document.body;
    const outer = scroller.getBoundingClientRect();
    const box = whole
      ? new DOMRect(0, 0, root.clientWidth, root.clientHeight)
      : new DOMRect(
          outer.left + scroller.clientLeft,
          outer.top + scroller.clientTop,
          scroller.clientWidth,
          scroller.clientHeight
        );
    const left = Math.max(0, Math.ceil(box.left));
    const top = Math.max(0, Math.ceil(box.top));
    const right = Math.min(root.clientWidth, Math.floor(box.right));
    const bottom = Math.min(root.clientHeight, Math.floor(box.bottom));
    const range = document.createRange();
    let waiting = 0;
    for (const probe of state.probes) {
      if (probe.ratio !== undefined) continue;
      range.selectNodeContents(probe.node);
      const line = range.getClientRects()[probe.line];
      if (line && line.top >= top + margin && line.bottom <= bottom - margin) waiting++;
    }
    return {
      clip: { x: left, y: top, width: right - left, height: bottom - top },
      top: scroller.scrollTop,
      max: scroller.scrollHeight - scroller.clientHeight,
      waiting,
    };
  }, MARGIN);
}

/** Photographs the part of the thread on screen and reads the ground under each line fully in it. */
async function measureFrame(page: Page, frame: Frame): Promise<void> {
  const shot = await page.screenshot({ clip: frame.clip, scale: 'css', animations: 'disabled' });
  await page.evaluate(
    async ({ encoded, clip, top: scrolled, margin }) => {
      const state = window.liaCardPaint;
      if (!state) throw new Error('Collect the words first');
      // The photograph and the lines must be read at one position, or not at all.
      if (Math.abs(state.scroller.scrollTop - scrolled) > 0.5) return;
      const bytes = Uint8Array.from(atob(encoded), character => character.charCodeAt(0));
      const bitmap = await createImageBitmap(new Blob([bytes], { type: 'image/png' }));
      const canvas = document.createElement('canvas');
      canvas.width = bitmap.width;
      canvas.height = bitmap.height;
      const context = canvas.getContext('2d', { willReadFrequently: true });
      if (!context) throw new Error('No 2D context to read the picture with');
      context.drawImage(bitmap, 0, 0);
      const { data, width } = context.getImageData(0, 0, bitmap.width, bitmap.height);
      const scale = bitmap.width / clip.width;
      const over = (above: number[], below: number[]): number[] =>
        [0, 1, 2].map(i => above[i] * above[3] + below[i] * (1 - above[3])).concat(1);
      const linear = (c: number): number =>
        c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
      const luminance = (c: number[]): number =>
        0.2126 * linear(c[0]) + 0.7152 * linear(c[1]) + 0.0722 * linear(c[2]);
      const range = document.createRange();
      for (const probe of state.probes) {
        if (probe.ratio !== undefined) continue;
        range.selectNodeContents(probe.node);
        const lines = range.getClientRects();
        if (lines.length !== probe.lines) {
          probe.reason = `its words reflowed (${probe.lines} lines, now ${lines.length})`;
          continue;
        }
        const line = lines[probe.line];
        // What of the line shows: cut by every ancestor up to its card that clips.
        let left = line.left;
        let top = line.top;
        let right = line.right;
        let bottom = line.bottom;
        for (let element = probe.node.parentElement; element; element = element.parentElement) {
          const style = getComputedStyle(element);
          if (style.overflowX !== 'visible' || style.overflowY !== 'visible') {
            const box = element.getBoundingClientRect();
            left = Math.max(left, box.left);
            top = Math.max(top, box.top);
            right = Math.min(right, box.right);
            bottom = Math.min(bottom, box.bottom);
          }
          if (element === probe.card) break;
        }
        if (right - left < 2 || bottom - top < 4) {
          probe.ratio = Infinity;
          continue;
        }
        if (top < clip.y + margin || bottom > clip.y + clip.height - margin) {
          probe.reason = `off the frame's middle (${Math.round(top)}-${Math.round(bottom)})`;
          continue;
        }
        if (left < clip.x || right > clip.x + clip.width) {
          probe.reason = `beyond the thread's width (${Math.round(left)}-${Math.round(right)})`;
          continue;
        }
        const hit = document.elementFromPoint((left + right) / 2, (top + bottom) / 2);
        if (!hit || !probe.card.contains(hit)) {
          probe.reason = `under ${hit ? String(hit.className) || hit.tagName : 'nothing'}`;
          continue;
        }
        const x0 = Math.ceil((left - clip.x) * scale);
        const x1 = Math.floor((right - clip.x) * scale);
        const y0 = Math.ceil((top - clip.y) * scale);
        const y1 = Math.floor((bottom - clip.y) * scale);
        const sum = [0, 0, 0];
        let count = 0;
        for (let y = y0; y < y1; y++)
          for (let x = x0; x < x1; x++) {
            const i = (y * width + x) * 4;
            sum[0] += data[i];
            sum[1] += data[i + 1];
            sum[2] += data[i + 2];
            count++;
          }
        if (!count) continue;
        const ground = [sum[0] / count / 255, sum[1] / count / 255, sum[2] / count / 255, 1];
        const ink = over(probe.colour, ground);
        const [high, low] = [luminance(ink), luminance(ground)].sort((a, b) => b - a);
        probe.ratio = (high + 0.05) / (low + 0.05);
      }
    },
    { encoded: shot.toString('base64'), clip: frame.clip, top: frame.top, margin: MARGIN }
  );
}

/** Where to scroll for the next line not yet read, centred; none when every line was tried. */
async function nextUnread(page: Page): Promise<number | null> {
  return page.evaluate(() => {
    const state = window.liaCardPaint;
    if (!state) throw new Error('Collect the words first');
    const probe = state.probes.find(candidate => candidate.ratio === undefined && !candidate.tried);
    if (!probe) return null;
    probe.tried = true;
    const range = document.createRange();
    range.selectNodeContents(probe.node);
    const line = range.getClientRects()[probe.line];
    const { scroller } = state;
    const view = scroller.getBoundingClientRect();
    const middle = view.top + Math.min(view.height, document.documentElement.clientHeight) / 2;
    return scroller.scrollTop + (line ? line.top + line.height / 2 - middle : 0);
  });
}

/** Text that reads under its floor on the ground painted under it, and lines that could not be read. */
export async function contrastFindings(
  page: Page,
  scope = CARDS
): Promise<{
  total: number;
  measured: number;
  lowest: string;
  findings: string[];
  unread: string[];
}> {
  await settlePictures(page);
  const total = await collectWords(page, scope);
  const wordsBack = await adoptSheet(page, WORDS_OFF);
  try {
    let frame = await frameAt(page, 0);
    for (let pass = 0; pass < 400; pass++) {
      if (frame.waiting) await measureFrame(page, frame);
      if (frame.top >= frame.max - 1) break;
      frame = await frameAt(page, frame.top + Math.max(80, frame.clip.height - 2 * MARGIN - 120));
    }
    for (
      let position = await nextUnread(page);
      position !== null;
      position = await nextUnread(page)
    )
      await measureFrame(page, await frameAt(page, position));
  } finally {
    await wordsBack();
  }
  const outcome = await page.evaluate(() => {
    const probes = window.liaCardPaint?.probes ?? [];
    const read = probes.filter(probe => probe.ratio !== undefined && Number.isFinite(probe.ratio));
    const lowest = read.reduce<PaintProbe | null>(
      (worst, probe) => (!worst || (probe.ratio ?? 0) < (worst.ratio ?? 0) ? probe : worst),
      null
    );
    return {
      measured: read.length,
      lowest: lowest ? `${lowest.label} ${lowest.ratio?.toFixed(2)}` : 'none',
      findings: read
        .filter(probe => (probe.ratio ?? 0) < probe.floor)
        .map(probe => `${probe.label} ${probe.ratio?.toFixed(2)} < ${probe.floor}`),
      unread: probes
        .filter(probe => probe.ratio === undefined)
        .map(probe => `${probe.label}: ${probe.reason ?? 'never on screen'}`),
    };
  });
  return { total, ...outcome };
}

/** Each element's pseudo-elements, under a probe id the next reading finds again. */
async function pseudoContents(page: Page): Promise<Record<string, [string, string]>> {
  return page.evaluate(selector => {
    const found: Record<string, [string, string]> = {};
    let next = 0;
    for (const card of document.querySelectorAll<HTMLElement>(selector))
      for (const element of [card, ...card.querySelectorAll<HTMLElement>('*')]) {
        element.dataset.materialProbe ??= String(next++);
        found[element.dataset.materialProbe] = [
          getComputedStyle(element, '::before').content,
          getComputedStyle(element, '::after').content,
        ];
      }
    return found;
  }, CARDS);
}

/** Where a picture is painted: its box on the page, turned as it is turned; null if not placed. */
async function installPictureBox(page: Page): Promise<void> {
  await page.evaluate(() => {
    window.liaCardPicture = (host, side) => {
      const style = getComputedStyle(host, side);
      if (style.position !== 'absolute') return null;
      let holder: Element | null = host;
      while (holder && getComputedStyle(holder).position === 'static')
        holder = holder.parentElement;
      if (!holder) return null;
      const frame = holder.getBoundingClientRect();
      const edges = getComputedStyle(holder);
      const left = frame.left + parseFloat(edges.borderLeftWidth);
      const top = frame.top + parseFloat(edges.borderTopWidth);
      const right = frame.right - parseFloat(edges.borderRightWidth);
      const bottom = frame.bottom - parseFloat(edges.borderBottomWidth);
      const width = parseFloat(style.width);
      const height = parseFloat(style.height);
      const x =
        style.left !== 'auto'
          ? left + parseFloat(style.left)
          : right - parseFloat(style.right) - width;
      const y =
        style.top !== 'auto'
          ? top + parseFloat(style.top)
          : bottom - parseFloat(style.bottom) - height;
      const [ox, oy] = style.transformOrigin.split(' ').map(parseFloat);
      const matrix = new DOMMatrix(style.transform === 'none' ? undefined : style.transform);
      const corners = [
        [0, 0],
        [width, 0],
        [0, height],
        [width, height],
      ].map(([cx, cy]) => matrix.transformPoint(new DOMPoint(cx - ox, cy - oy)));
      const xs = corners.map(point => x + ox + point.x);
      const ys = corners.map(point => y + oy + point.y);
      return {
        left: Math.min(...xs),
        right: Math.max(...xs),
        top: Math.min(...ys),
        bottom: Math.max(...ys),
      };
    };
  });
}

/** Words a picture paints over, read on the picture photographed alone. */
async function paintedOverWords(page: Page, candidate: Candidate): Promise<string[]> {
  await page.evaluate(({ id }) => {
    document.querySelector(`[data-material-probe="${id}"]`)?.scrollIntoView({ block: 'center' });
  }, candidate);
  await twoFrames(page);
  const clip = await page.evaluate(({ id, side }) => {
    const host = document.querySelector(`[data-material-probe="${id}"]`);
    const box = host && window.liaCardPicture?.(host, side);
    if (!box) return null;
    const root = document.documentElement;
    const left = Math.max(0, Math.floor(box.left));
    const top = Math.max(0, Math.floor(box.top));
    const right = Math.min(root.clientWidth, Math.ceil(box.right));
    const bottom = Math.min(root.clientHeight, Math.ceil(box.bottom));
    return right > left && bottom > top
      ? { x: left, y: top, width: right - left, height: bottom - top }
      : null;
  }, candidate);
  if (!clip) return [`${candidate.name} cannot be photographed`];
  const alone = await adoptSheet(page, pictureAlone(candidate.id, candidate.side));
  await twoFrames(page);
  const shot = await page.screenshot({ clip, scale: 'css', animations: 'disabled' });
  await alone();
  return page.evaluate(
    async ({ encoded, clip, id, name }) => {
      const host = document.querySelector(`[data-material-probe="${id}"]`);
      const card = host?.closest('.lia-card');
      if (!host || !card) return [`${name} lost its card`];
      const bytes = Uint8Array.from(atob(encoded), character => character.charCodeAt(0));
      const bitmap = await createImageBitmap(new Blob([bytes], { type: 'image/png' }));
      const canvas = document.createElement('canvas');
      canvas.width = bitmap.width;
      canvas.height = bitmap.height;
      const context = canvas.getContext('2d', { willReadFrequently: true });
      if (!context) throw new Error('No 2D context to read the picture with');
      context.drawImage(bitmap, 0, 0);
      const { data, width } = context.getImageData(0, 0, bitmap.width, bitmap.height);
      const scale = bitmap.width / clip.width;
      const words: string[] = [];
      const range = document.createRange();
      const walker = document.createTreeWalker(card, NodeFilter.SHOW_TEXT);
      for (let node = walker.nextNode(); node; node = walker.nextNode()) {
        const holder = node.parentElement;
        if (!node.textContent?.trim() || !holder?.checkVisibility()) continue;
        if (/Material Symbols/i.test(getComputedStyle(holder).fontFamily)) continue;
        range.selectNodeContents(node);
        for (const line of range.getClientRects()) {
          const x0 = Math.max(0, Math.ceil((line.left - clip.x) * scale));
          const x1 = Math.min(bitmap.width, Math.floor((line.right - clip.x) * scale));
          const y0 = Math.max(0, Math.ceil((line.top - clip.y) * scale));
          const y1 = Math.min(bitmap.height, Math.floor((line.bottom - clip.y) * scale));
          let painted = 0;
          for (let y = y0; y < y1; y++)
            for (let x = x0; x < x1; x++) if (data[(y * width + x) * 4] >= 48) painted++;
          if (painted)
            words.push(`${name} paints over « ${node.textContent.trim().slice(0, 30)} »`);
        }
      }
      return words;
    },
    { encoded: shot.toString('base64'), clip, id: candidate.id, name: candidate.name }
  );
}

/** Pictures the material hung on a taken pseudo-element, across another block, or over a word. */
export async function decorationFindings(
  page: Page
): Promise<{ count: number; findings: string[] }> {
  if (!(await setMaterial(page, false))) throw new Error(`No rule under ${MATERIAL_QUERY}`);
  const without = await pseudoContents(page);
  await setMaterial(page, true);
  await twoFrames(page);
  await installPictureBox(page);
  const structure = await page.evaluate(
    ({ selector, without }) => {
      const findings: string[] = [];
      const candidates: Candidate[] = [];
      let count = 0;
      const crosses = (a: Box, b: DOMRect) =>
        a.left < b.right - 0.5 &&
        a.right > b.left + 0.5 &&
        a.top < b.bottom - 0.5 &&
        a.bottom > b.top + 0.5;
      for (const card of document.querySelectorAll<HTMLElement>(selector)) {
        if (!card.getClientRects().length) continue;
        const elements = [card, ...card.querySelectorAll<HTMLElement>('*')];
        for (const host of elements) {
          const id = host.dataset.materialProbe ?? '';
          const before = without[id];
          if (!before) continue;
          (['::before', '::after'] as const).forEach((side, index) => {
            const content = getComputedStyle(host, side).content;
            if (content === before[index]) return;
            count++;
            const name = `${String(host.className) || host.tagName.toLowerCase()}${side}`;
            if (before[index] !== 'none') {
              findings.push(`${name} replaces the application's own pseudo-element`);
              return;
            }
            const painted = window.liaCardPicture?.(host, side);
            if (!painted) {
              findings.push(`${name} is not placed on its host`);
              return;
            }
            for (const other of elements) {
              if (other === host || other.contains(host) || host.contains(other)) continue;
              const rect = other.getBoundingClientRect();
              if (rect.width > 0 && rect.height > 0 && crosses(painted, rect))
                findings.push(
                  `${name} crosses ${String(other.className) || other.tagName.toLowerCase()}`
                );
            }
            // A word under its box: the photograph says whether a pixel lands on it.
            const range = document.createRange();
            const walker = document.createTreeWalker(card, NodeFilter.SHOW_TEXT);
            for (let node = walker.nextNode(); node; node = walker.nextNode()) {
              if (!node.textContent?.trim() || !node.parentElement?.checkVisibility()) continue;
              range.selectNodeContents(node);
              if (
                [...range.getClientRects()].some(line => line.width > 0 && crosses(painted, line))
              ) {
                candidates.push({ id, side, name });
                return;
              }
            }
          });
        }
      }
      return { count, findings, candidates };
    },
    { selector: CARDS, without }
  );
  const findings = [...structure.findings];
  for (const candidate of structure.candidates)
    findings.push(...(await paintedOverWords(page, candidate)));
  return { count: structure.count, findings: [...new Set(findings)] };
}

/**
 * Pictures a family lays in its card's background (`--lia-card-art`: a strip of
 * tape, a pin, a clip, a barcode) and the words under them. A picture is a single
 * layer (`no-repeat`) smaller than the card both ways: a texture repeats and a wash
 * spans the card, so neither is one. Its box is read from the computed layers.
 */
export async function artPictureFindings(
  page: Page
): Promise<{ count: number; findings: string[] }> {
  return page.evaluate(selector => {
    const split = (value: string): string[] => {
      const parts: string[] = [];
      let depth = 0;
      let start = 0;
      for (let index = 0; index < value.length; index++) {
        const character = value[index];
        if (character === '(') depth++;
        else if (character === ')') depth--;
        else if (character === ',' && depth === 0) {
          parts.push(value.slice(start, index).trim());
          start = index + 1;
        }
      }
      parts.push(value.slice(start).trim());
      return parts;
    };
    const length = (value: string, whole: number): number => {
      const match = /^(-?[\d.]+)(px|%)$/.exec(value);
      if (!match) return NaN;
      return match[2] === '%' ? (whole * Number(match[1])) / 100 : Number(match[1]);
    };
    // A background position, against the room the picture leaves in the card.
    const offset = (value: string, room: number): number => {
      const keyword: Record<string, number> = {
        left: 0,
        top: 0,
        center: 50,
        right: 100,
        bottom: 100,
      };
      if (value in keyword) return (room * keyword[value]) / 100;
      const plain = length(value, room);
      if (!Number.isNaN(plain)) return plain;
      let match = /^calc\((-?[\d.]+)% ([+-]) ([\d.]+)px\)$/.exec(value);
      if (match)
        return (room * Number(match[1])) / 100 + (match[2] === '-' ? -1 : 1) * Number(match[3]);
      match = /^(left|top|right|bottom) (-?[\d.]+(?:px|%))$/.exec(value);
      if (match) {
        const amount = length(match[2], room);
        return match[1] === 'left' || match[1] === 'top' ? amount : room - amount;
      }
      throw new Error(`Unread background position: ${value}`);
    };
    const findings: string[] = [];
    let count = 0;
    const range = document.createRange();
    for (const card of document.querySelectorAll<HTMLElement>(selector)) {
      if (!card.getClientRects().length) continue;
      const style = getComputedStyle(card);
      const layers = {
        image: split(style.backgroundImage),
        size: split(style.backgroundSize),
        x: split(style.backgroundPositionX),
        y: split(style.backgroundPositionY),
        repeat: split(style.backgroundRepeat),
      };
      const frame = card.getBoundingClientRect();
      const width = card.clientWidth;
      const height = card.clientHeight;
      layers.image.forEach((image, index) => {
        const at = (list: string[]) => list[index % list.length];
        if (image === 'none' || !/^no-repeat( no-repeat)?$/.test(at(layers.repeat))) return;
        const [w, h] = at(layers.size)
          .split(' ')
          .map((token, axis) => length(token, axis ? height : width));
        if (!(w > 0 && h > 0 && w < width - 1 && h < height - 1)) return;
        count++;
        const left = frame.left + card.clientLeft + offset(at(layers.x), width - w);
        const top = frame.top + card.clientTop + offset(at(layers.y), height - h);
        const name = /cards\/v1\/([\w.-]+)/.exec(image)?.[1] ?? image.slice(0, 24);
        const walker = document.createTreeWalker(card, NodeFilter.SHOW_TEXT);
        for (let node = walker.nextNode(); node; node = walker.nextNode()) {
          const holder = node.parentElement;
          if (!node.textContent?.trim() || !holder?.checkVisibility()) continue;
          if (/Material Symbols/i.test(getComputedStyle(holder).fontFamily)) continue;
          range.selectNodeContents(node);
          for (const line of range.getClientRects())
            if (
              line.width > 0 &&
              left < line.right - 0.5 &&
              left + w > line.left + 0.5 &&
              top < line.bottom - 0.5 &&
              top + h > line.top + 0.5
            )
              findings.push(
                `${card.className.trim()}: ${name} lies over « ${node.textContent.trim().slice(0, 30)} »`
              );
        }
      });
    }
    return { count, findings: [...new Set(findings)] };
  }, CARDS);
}

/** Words inside the band a card's holes are cut in (its inset from the edge). */
export async function cutFindings(page: Page): Promise<{ masked: number; findings: string[] }> {
  return page.evaluate(selector => {
    const findings: string[] = [];
    let masked = 0;
    for (const card of document.querySelectorAll<HTMLElement>(selector)) {
      if (
        !card.getClientRects().length ||
        !/url\(|gradient\(/.test(getComputedStyle(card).maskImage)
      )
        continue;
      masked++;
      // The shell's inset, as this card resolves it.
      const ruler = document.createElement('div');
      ruler.style.cssText =
        'position:absolute;visibility:hidden;block-size:0;inline-size:var(--lia-craft-pad)';
      card.append(ruler);
      const inset = ruler.getBoundingClientRect().width;
      ruler.remove();
      const frame = card.getBoundingClientRect();
      const range = document.createRange();
      const walker = document.createTreeWalker(card, NodeFilter.SHOW_TEXT);
      for (let node = walker.nextNode(); node; node = walker.nextNode()) {
        if (!node.textContent?.trim() || !node.parentElement?.checkVisibility()) continue;
        range.selectNodeContents(node);
        for (const line of range.getClientRects()) {
          if (line.height === 0) continue;
          if (line.top < frame.top + inset - 0.5 || line.bottom > frame.bottom - inset + 0.5)
            findings.push(`${card.className.trim()}: « ${node.textContent.trim().slice(0, 30)} »`);
        }
      }
    }
    return { masked, findings };
  }, CARDS);
}

/** Cards and parts still carrying a picture or a hole once the material is off. */
export async function materialLeft(page: Page): Promise<string[]> {
  return page.evaluate(
    ({ selector, holders }) =>
      [...document.querySelectorAll<HTMLElement>(`${selector}, ${holders}`)]
        .filter(element => {
          const style = getComputedStyle(element);
          return /url\(|gradient\(/.test(`${style.backgroundImage} ${style.maskImage}`);
        })
        .map(element => element.className.trim()),
    { selector: CARDS, holders: '.lia-calendar__cover, .lia-draft__paper' }
  );
}

/**
 * Families the material sheet dresses that wear nothing on the page. The holders
 * are read from the sheet itself (its rules under the material query that lay
 * art, a picture or a gradient), so a family added there is held here with no list
 * to keep: each must match a card of the corpus, and each card it matches wears
 * it, unless one of the sheet's own conditional rules (a container query) takes
 * its art off where that card stands. A night value (`.dark &`, or `.dark :is(…)`
 * once a production build flattens the nesting) is a variant of the same holder, a
 * pseudo-element a decoration.
 */
export async function bareFamilies(page: Page): Promise<{ holders: number; findings: string[] }> {
  return page.evaluate(query => {
    const wanted = query.replace(/\s+/g, '');
    const drawn = /url\(|gradient\(/;
    const holders: { selector: string; art: boolean }[] = [];
    const lifted: string[] = [];
    // A selector list split at its top-level commas (`:not(a, b)` keeps its own).
    const split = (list: string): string[] => {
      const parts: string[] = [];
      let depth = 0;
      let start = 0;
      for (let index = 0; index < list.length; index++) {
        if (list[index] === '(') depth++;
        else if (list[index] === ')') depth--;
        else if (list[index] === ',' && depth === 0) {
          parts.push(list.slice(start, index).trim());
          start = index + 1;
        }
      }
      parts.push(list.slice(start).trim());
      return parts;
    };
    const walk = (rules: CSSRuleList, parent: string | null, conditional: boolean) => {
      for (const rule of rules) {
        if (rule instanceof CSSStyleRule) {
          // A night value restates its holder (`.dark &` nested, `.dark :is(…)` once a
          // production build has flattened the nesting, merged into one list with the
          // day's selector by its minifier); a pseudo-element is a decoration.
          const parts = split(rule.selectorText).filter(
            part => !part.includes('::') && part.indexOf('&') <= 0 && !/^\.dark\b/.test(part)
          );
          if (!parts.length) continue;
          const selector = parts
            .map(part =>
              !parent
                ? part
                : part.startsWith('&')
                  ? part.replaceAll('&', `:is(${parent})`)
                  : `:is(${parent}) ${part}`
            )
            .join(', ');
          const art = rule.style.getPropertyValue('--lia-card-art').trim();
          const ground = `${rule.style.backgroundImage} ${rule.style.getPropertyValue('background')}`;
          if (art === 'none' && conditional) lifted.push(selector);
          else if (art && art !== 'none') holders.push({ selector, art: true });
          else if (drawn.test(ground)) holders.push({ selector, art: false });
          walk(rule.cssRules, selector, conditional);
        } else if (rule instanceof CSSContainerRule) walk(rule.cssRules, parent, true);
        else if (rule instanceof CSSGroupingRule) walk(rule.cssRules, parent, conditional);
      }
    };
    // A container query may enclose the material's media rule as well as sit in it:
    // the condition is carried down either way.
    const find = (rules: CSSRuleList, conditional: boolean) => {
      for (const rule of rules) {
        if (rule instanceof CSSMediaRule && rule.media.mediaText.replace(/\s+/g, '') === wanted)
          walk(rule.cssRules, null, conditional);
        else if (rule instanceof CSSContainerRule) find(rule.cssRules, true);
        else if (rule instanceof CSSGroupingRule) find(rule.cssRules, conditional);
      }
    };
    for (const sheet of [...document.styleSheets, ...document.adoptedStyleSheets]) {
      const rules = (() => {
        try {
          return sheet.cssRules;
        } catch {
          return null; // a sheet of another origin, which holds no material
        }
      })();
      if (rules) find(rules, false);
    }
    const findings: string[] = [];
    for (const { selector, art } of holders) {
      const cards = [...document.querySelectorAll<HTMLElement>(selector)].filter(
        element => element.getClientRects().length
      );
      if (!cards.length) findings.push(`${selector}: no card of the corpus wears it`);
      for (const element of cards) {
        if (drawn.test(getComputedStyle(element).backgroundImage)) continue;
        if (art && lifted.some(other => element.matches(other))) continue;
        findings.push(`${selector}: ${String(element.className).trim()} wears nothing`);
      }
    }
    return { holders: holders.length, findings: [...new Set(findings)] };
  }, MATERIAL_QUERY);
}

/**
 * What a preference leaves of the material, asked only of an engine that applies
 * the emulated preference to its CSS; the preferences it cannot emulate are named
 * for the spec to require (Chromium) or to say (elsewhere).
 */
export async function preferenceFindings(
  page: Page
): Promise<{ findings: string[]; notEmulated: string[] }> {
  const findings: string[] = [];
  const notEmulated: string[] = [];
  for (const [media, query, label] of [
    [{ contrast: 'more' }, '(prefers-contrast: more)', 'more contrast'],
    [{ forcedColors: 'active' }, '(forced-colors: active)', 'forced colours'],
  ] as const) {
    if (await emulates(page, media, query))
      findings.push(...(await materialLeft(page)).map(card => `${label}: ${card}`));
    else notEmulated.push(query);
    await page.emulateMedia({ contrast: 'no-preference', forcedColors: 'none' });
  }
  return { findings, notEmulated };
}
