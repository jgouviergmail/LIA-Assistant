/**
 * A history row reads on ONE left edge (owner rule 2026-11-18): the title, its
 * metadata, its measurements and its next lines all start where the title
 * starts; only the row's actions sit on the right edge. Measured on the PAINT —
 * the boxes of the text and of the icons drawn — never on class names or on
 * block boxes, which stretch under the actions.
 */
import { expect, type Page } from '@playwright/test';

interface RowEdges {
  /** Where each line of data starts to be painted, in row order. */
  starts: number[];
  /** The right edge of the row's content and of its rightmost visible action. */
  contentRight: number;
  actionsRight: number;
  /** The leftmost visible action, and the rightmost datum painted beside it. */
  actionsLeft: number;
  dataRight: number;
}

async function rowEdges(page: Page, checkboxName: string): Promise<RowEdges> {
  const box = page.getByRole('checkbox', { name: checkboxName, exact: true });
  return box.evaluate(input => {
    const row = input.closest('li');
    if (!row) throw new Error('the selection box is not in a row');
    // The selection box has its own gutter; everything after it is the row's content.
    const content = row.children[1] as HTMLElement;
    const header = content.children[0] as HTMLElement;
    const data = header.children[0] as HTMLElement;
    const actions = header.children[header.children.length - 1] as HTMLElement;
    /** The boxes of what is drawn: each visible text run and each icon. */
    const painted = (root: Element): DOMRect[] => {
      const rects: DOMRect[] = [];
      const walker = document.createTreeWalker(
        root,
        NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT
      );
      for (let node = walker.nextNode(); node; node = walker.nextNode()) {
        if (node.nodeType === Node.TEXT_NODE) {
          if (!node.textContent?.trim() || node.parentElement?.closest('svg, .sr-only')) continue;
          const range = document.createRange();
          range.selectNodeContents(node);
          rects.push(range.getBoundingClientRect());
        } else if ((node as Element).tagName.toLowerCase() === 'svg') {
          rects.push((node as Element).getBoundingClientRect());
        }
      }
      return rects.filter(rect => rect.width > 0 && rect.height > 0);
    };
    const lines = [...Array.from(data.children), ...Array.from(content.children).slice(1)];
    const shown = Array.from(actions.querySelectorAll('button'))
      .map(button => button.getBoundingClientRect())
      .filter(rect => rect.width > 0);
    return {
      starts: lines
        .map(line => painted(line))
        .filter(rects => rects.length > 0)
        .map(rects => Math.min(...rects.map(rect => rect.left))),
      contentRight: content.getBoundingClientRect().right,
      actionsRight: Math.max(...shown.map(rect => rect.right)),
      actionsLeft: Math.min(...shown.map(rect => rect.left)),
      // Only the header's band shares a height with the actions: the lines below may
      // run under them.
      dataRight: Math.max(...painted(data).map(rect => rect.right)),
    };
  });
}

/** Every line of the row starts on the title's edge; the actions end on the row's right edge. */
export async function expectOneLeftEdge(page: Page, checkboxName: string): Promise<void> {
  const edges = await rowEdges(page, checkboxName);
  expect(edges.starts.length).toBeGreaterThan(1);
  for (const start of edges.starts) {
    expect(Math.abs(start - edges.starts[0])).toBeLessThanOrEqual(1);
  }
  expect(Math.abs(edges.actionsRight - edges.contentRight)).toBeLessThanOrEqual(1);
  expect(edges.actionsLeft).toBeGreaterThanOrEqual(edges.dataRight);
}

interface TitleRule {
  /** The rule's painted thickness, and its band from left to right. */
  width: number;
  left: number;
  right: number;
  top: number;
  /** The title's paint, the actions' right edge, and where the lines below start to paint. */
  titleBottom: number;
  titleLeft: number;
  actionsRight: number;
  belowTops: number[];
}

/**
 * A rule closes the title's band (owner rule 2026-11-18): it is painted, it runs
 * from the title's edge to the actions' right edge, the title sits above it and
 * every other line of the row below it.
 */
export async function expectTitleRuled(page: Page, checkboxName: string): Promise<void> {
  const box = page.getByRole('checkbox', { name: checkboxName, exact: true });
  const rule = await box.evaluate((input): TitleRule => {
    const row = input.closest('li');
    if (!row) throw new Error('the selection box is not in a row');
    const content = row.children[1] as HTMLElement;
    const header = content.children[0] as HTMLElement;
    const style = getComputedStyle(header);
    const band = header.getBoundingClientRect();
    const paintTop = (root: Element): number => {
      const range = document.createRange();
      range.selectNodeContents(root);
      return range.getBoundingClientRect().top;
    };
    const title = header.querySelector('h4');
    if (!title) throw new Error('the title band has no title');
    const titleRange = document.createRange();
    titleRange.selectNodeContents(title);
    const titleBox = titleRange.getBoundingClientRect();
    const buttons = Array.from(header.querySelectorAll('button'))
      .map(button => button.getBoundingClientRect())
      .filter(rect => rect.width > 0);
    const visible =
      style.borderBottomStyle !== 'none' && style.borderBottomColor !== 'rgba(0, 0, 0, 0)';
    return {
      width: visible ? parseFloat(style.borderBottomWidth) : 0,
      left: band.left,
      right: band.right,
      top: band.bottom - parseFloat(style.borderBottomWidth),
      titleBottom: titleBox.bottom,
      titleLeft: titleBox.left,
      actionsRight: Math.max(...buttons.map(rect => rect.right)),
      belowTops: Array.from(content.children).slice(1).map(paintTop),
    };
  });
  expect(rule.width).toBeGreaterThanOrEqual(1);
  expect(rule.left).toBeLessThanOrEqual(rule.titleLeft + 1);
  expect(rule.right).toBeGreaterThanOrEqual(rule.actionsRight - 1);
  expect(rule.titleBottom).toBeLessThanOrEqual(rule.top);
  expect(rule.belowTops.length).toBeGreaterThan(0);
  for (const top of rule.belowTops) expect(top).toBeGreaterThan(rule.top + rule.width);
}

/**
 * A term and its value read on ONE baseline when they share a line (owner rule
 * 2026-11-18). A smaller term centred on a larger value floats above it, and a
 * flex term whose icon lends it its bottom edge as a baseline floats higher still.
 *
 * The baseline is measured, not inferred: a zero-size inline-block set at the
 * start of each text sits on its line's baseline, and is removed at once.
 */
export async function expectTermsOnTheirValuesBaseline(
  page: Page,
  checkboxName: string,
  pairsOnOneLine: number
): Promise<void> {
  const box = page.getByRole('checkbox', { name: checkboxName, exact: true });
  const gaps = await box.evaluate(input => {
    const row = input.closest('li');
    if (!row) throw new Error('the selection box is not in a row');
    /** The baseline of the first line of text under `root`, read on a probe. */
    const baseline = (root: Element): { y: number; top: number; bottom: number } => {
      const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
      let text: Text | null = null;
      for (let node = walker.nextNode(); node; node = walker.nextNode()) {
        if (node.textContent?.trim() && !node.parentElement?.closest('svg, .sr-only')) {
          text = node as Text;
          break;
        }
      }
      if (!text) throw new Error('nothing is written there');
      // A text run directly in a flex container is an anonymous item: a span of
      // its own takes the same box, and holds the probe on its line.
      const holder = document.createElement('span');
      const probe = document.createElement('span');
      probe.style.cssText = 'display:inline-block;width:0;height:0;vertical-align:baseline';
      text.replaceWith(holder);
      holder.append(probe, text);
      const range = document.createRange();
      range.selectNodeContents(text);
      const line = range.getBoundingClientRect();
      const y = probe.getBoundingClientRect().bottom;
      holder.replaceWith(text);
      return { y, top: line.top, bottom: line.bottom };
    };
    return Array.from(row.querySelectorAll('dt'))
      .map(term => {
        const value = term.nextElementSibling;
        if (!value || value.tagName.toLowerCase() !== 'dd') throw new Error('a term without value');
        const t = baseline(term);
        const v = baseline(value);
        // Stacked (the value on the line below its term): no shared baseline to keep.
        const oneLine = v.top < t.bottom && t.top < v.bottom;
        return oneLine ? Math.abs(t.y - v.y) : null;
      })
      .filter((gap): gap is number => gap !== null);
  });
  expect(gaps).toHaveLength(pairsOnOneLine);
  for (const gap of gaps) expect(gap).toBeLessThanOrEqual(0.5);
}
