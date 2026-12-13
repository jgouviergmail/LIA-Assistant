/** Geometry oracle for every real producer family, all locales and long labels. */
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { test, expect, waitForHydration } from '../fixtures';
import { loadedChatRoutes } from '../fixtures/chat';
import { prepareTheme, awaitStyledPage, expectNoOverflow } from './overflow-report';

interface Reference {
  id: string;
  language: string;
  html: string;
}
const references: Reference[] = JSON.parse(
  readFileSync(
    path.join(
      __dirname,
      '../../../api/tests/unit/domains/agents/display/card_reference_corpus.json'
    ),
    'utf8'
  )
);
const samples = [
  { language: 'fr', width: 1280, theme: 'light' },
  { language: 'fr', width: 390, theme: 'light' },
  { language: 'en', width: 390, theme: 'dark' },
  { language: 'de', width: 320, theme: 'oled' },
  { language: 'es', width: 320, theme: 'light' },
  { language: 'it', width: 1280, theme: 'dark' },
  { language: 'zh-CN', width: 390, theme: 'oled' },
  { language: 'fr', width: 320, theme: 'light', scale: 2 },
  { language: 'fr', width: 1280, theme: 'dark', scale: 2 },
];

for (const sample of samples) {
  test(`card alignment ${sample.language} ${sample.width} ${sample.theme} scale ${sample.scale ?? 1}`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const html = references
      .filter(value => value.language === sample.language)
      .map(value => value.html)
      .join('\n');
    expect(html.length).toBeGreaterThan(0);
    await page.setViewportSize({ width: sample.width, height: 1400 });
    await prepareTheme(page, sample.theme);
    await authenticate({
      language: sample.language === 'zh-CN' ? 'zh' : sample.language,
      theme: sample.theme as 'light' | 'dark' | 'oled',
      response_display_mode: 'html_cards',
    });
    await mockApi([
      ...loadedChatRoutes(),
      {
        url: '**/api/v1/conversations/me/messages*',
        json: {
          messages: [
            {
              id: '00000000-0000-4000-8000-00000000ca11',
              role: 'assistant',
              content: html,
              created_at: '2026-10-03T10:00:00Z',
              metadata: null,
            },
          ],
          conversation_id: '00000000-0000-4000-8000-000000000011',
          total_count: 1,
          has_more: false,
          next_cursor: null,
        },
      },
    ]);
    await page.goto(`/${sample.language === 'zh-CN' ? 'zh' : sample.language}/dashboard/chat`, {
      waitUntil: 'domcontentloaded',
    });
    await waitForHydration(page);
    await awaitStyledPage(page, 'all producer card alignment');
    await page.evaluate(scale => {
      document.documentElement.style.setProperty('--lia-text-scale', String(scale));
    }, sample.scale ?? 1);
    // Shell hydration precedes the asynchronous history render. Require the
    // corpus before opening disclosures or measuring its painted geometry.
    await expect(page.locator('[data-card-version="2"] > .lia-card').first()).toBeVisible();
    for (const summary of await page.locator('.lia-card-collection > summary').all()) {
      await summary.focus();
      await summary.press('Enter');
    }
    await page.evaluate(() => {
      document.querySelectorAll<HTMLDetailsElement>('.lia-card details').forEach(value => {
        value.open = true;
      });
    });
    const geometry = await page.evaluate(() => {
      const issues: string[] = [];
      let measured = 0;
      let stacked = 0;
      const selector =
        '.lia-card-top, .lia-chip, .lia-pill, .lia-tbadge, .lia-d-item, .lia-d-row, .lia-route__endpoint, .lia-route-step > summary, .lia-action-btn';
      for (const row of document.querySelectorAll<HTMLElement>(
        `.lia-response-wrapper[data-card-version="2"] :is(${selector})`
      )) {
        const symbol = row.querySelector<HTMLElement>(
          ':scope > .material-symbols-outlined, :scope > .lia-illus'
        );
        if (!symbol || !symbol.getClientRects().length || !row.getClientRects().length) continue;
        const rect = row.getBoundingClientRect();
        const style = getComputedStyle(row);
        const top = parseFloat(style.borderTopWidth) + parseFloat(style.paddingTop);
        const bottom = parseFloat(style.borderBottomWidth) + parseFloat(style.paddingBottom);
        // A row laid as a grid of several lines (an e-mail's envelope beside
        // when it came, its sender below): the icon stands on the first line.
        const tracks =
          style.display === 'grid' ? style.gridTemplateRows.split(' ').filter(Boolean) : [];
        const center =
          tracks.length > 1
            ? rect.top + top + parseFloat(tracks[0]) / 2
            : rect.top + top + (rect.height - top - bottom) / 2;
        const iconRect = symbol.getBoundingClientRect();
        // A book cover or narrow contact stacks its illustration above the
        // title. Check its declared horizontal alignment instead of applying
        // a horizontal row's vertical-centering rule to a column.
        const isStack =
          (style.display.includes('flex') && style.flexDirection.startsWith('column')) ||
          (style.display === 'grid' && style.gridTemplateColumns.split(' ').length === 1);
        // An illustration declared at the row's start (an e-mail's envelope,
        // which stands by a long subject's first line) is held to the top of
        // the row, its own margin included, rather than to its middle.
        const symbolStyle = getComputedStyle(symbol);
        const startAligned = /^(flex-)?start$/.test(symbolStyle.alignSelf);
        let delta = startAligned
          ? Math.abs(iconRect.top - (rect.top + top + parseFloat(symbolStyle.marginTop)))
          : Math.abs(iconRect.top + iconRect.height / 2 - center);
        if (isStack) {
          stacked++;
          const left =
            rect.left + parseFloat(style.borderLeftWidth) + parseFloat(style.paddingLeft);
          const right =
            rect.right - parseFloat(style.borderRightWidth) - parseFloat(style.paddingRight);
          const alignment = style.display === 'grid' ? style.justifyItems : style.alignItems;
          delta =
            alignment === 'center'
              ? Math.abs(iconRect.left + iconRect.width / 2 - (left + right) / 2)
              : alignment.endsWith('end')
                ? Math.abs(iconRect.right - right)
                : Math.abs(iconRect.left - left);
        }
        measured++;
        if (delta > 1)
          issues.push(
            `${row.className}: ${symbol.textContent?.trim()} delta=${delta.toFixed(2)} text=${row.textContent?.trim().slice(0, 70)}`
          );
      }
      return { measured, stacked, issues };
    });
    expect(geometry.measured).toBeGreaterThan(100);
    expect(geometry.stacked).toBeGreaterThan(0);
    expect(geometry.issues).toEqual([]);

    // ONE shell (owner rule 2026-11-23): whatever a family composes inside,
    // its card wears the same line on four sides, the same corners and the
    // same paper, and nothing is drawn on the card itself. Measured on
    // 2026-11-23 before the rule: 12 sets of corners, 11 families with a
    // thick side. The texture and the pictures a family lays OVER that one
    // paper (ADR-332 amendment of 2026-12-12) are its material, measured by
    // chat-card-material.spec.ts: the background image is not the shell.
    const shells = await page.evaluate(() => {
      interface Shell {
        edge: string[];
        corners: string[];
        line: string[];
        paper: string;
        shadow: string;
        drawn: string[];
      }
      const found = new Map<string, { shell: Shell; families: Set<string> }>();
      for (const card of document.querySelectorAll<HTMLElement>(
        '.lia-response-wrapper[data-card-version="2"] .lia-card'
      )) {
        if (!card.getClientRects().length) continue;
        const style = getComputedStyle(card);
        const shell: Shell = {
          edge: [
            style.borderTopWidth,
            style.borderRightWidth,
            style.borderBottomWidth,
            style.borderLeftWidth,
          ],
          corners: [
            style.borderTopLeftRadius,
            style.borderTopRightRadius,
            style.borderBottomRightRadius,
            style.borderBottomLeftRadius,
          ],
          line: [
            style.borderTopColor,
            style.borderRightColor,
            style.borderBottomColor,
            style.borderLeftColor,
          ],
          paper: style.backgroundColor,
          shadow: style.boxShadow,
          drawn: [
            getComputedStyle(card, '::before').content,
            getComputedStyle(card, '::after').content,
          ],
        };
        const key = JSON.stringify(shell);
        const entry = found.get(key) ?? { shell, families: new Set<string>() };
        entry.families.add(
          [...card.classList].find(name => name !== 'lia-card' && !name.includes('--')) ??
            'lia-card'
        );
        found.set(key, entry);
      }
      return [...found.values()].map(entry => ({
        shell: entry.shell,
        families: [...entry.families].sort(),
      }));
    });
    expect(shells, `every family wears one shell\n${JSON.stringify(shells, null, 2)}`).toHaveLength(
      1
    );
    const [{ shell, families }] = shells;
    expect(families.length).toBeGreaterThanOrEqual(15);
    expect(shell.edge).toEqual(['1px', '1px', '1px', '1px']);
    expect(new Set(shell.corners).size).toBe(1);
    expect(parseFloat(shell.corners[0])).toBeGreaterThanOrEqual(12);
    expect(new Set(shell.line).size).toBe(1);
    expect(shell.shadow).toBe('none');
    expect(shell.drawn).toEqual(['none', 'none']);

    // ONE inset (owner rule 2026-11-23): in every family the content starts
    // and ends at the shell's inset, whether the card pads itself or lays bands
    // against its edge. A box flush with the edge is a band, read through; a
    // flush photo or map is media, not content that starts; a glyph is drawn
    // inside its vignette, whose box is what stands on the edge. Measured
    // before the rule: 14, 16, 22.4 and 24px.
    const insets = await page.evaluate(() => {
      const MEDIA = '.lia-place__photo, .lia-location-map, .lia-route__map, .lia-route-map__stage';
      const GLYPH = '.material-symbols-outlined, svg';
      const cards = [
        ...document.querySelectorAll<HTMLElement>(
          '.lia-response-wrapper[data-card-version="2"] .lia-card'
        ),
      ].filter(card => card.getClientRects().length > 0);
      const padded = cards.find(card => parseFloat(getComputedStyle(card).paddingLeft) > 0);
      const inset = padded ? parseFloat(getComputedStyle(padded).paddingLeft) : 0;
      const issues: string[] = [];
      let regions = 0;
      for (const card of cards) {
        const family =
          [...card.classList].find(name => name !== 'lia-card' && !name.includes('--')) ??
          'lia-card';
        const bounds = card.getBoundingClientRect();
        const edge = parseFloat(getComputedStyle(card).borderLeftWidth);
        const whole = { root: card, left: bounds.left + edge, right: bounds.right - edge };
        const parts = [...card.children]
          .filter(child => child.getClientRects().length > 0)
          .map(part => ({ root: part, box: part.getBoundingClientRect() }))
          .map(({ root, box }) => ({ root, left: box.left, right: box.right }));
        // Beside or under flush media, each other part is a column of its own.
        // Otherwise the card is one column, and so is each band it lays against
        // its left edge: one band inset further than its neighbours is refused,
        // not hidden behind them.
        const columns = parts.some(part => part.root.matches(MEDIA))
          ? parts.filter(part => !part.root.matches(MEDIA))
          : [whole, ...parts.filter(part => Math.abs(part.left - whole.left) <= 1)];
        for (const column of columns) {
          let start = Infinity;
          let end = Infinity;
          const walker = document.createTreeWalker(
            column.root,
            NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT
          );
          for (let node = walker.nextNode(); node; node = walker.nextNode()) {
            if (node.nodeType === Node.TEXT_NODE) {
              const holder = node.parentElement;
              if (!node.textContent?.trim() || holder?.closest(MEDIA) || holder?.closest(GLYPH))
                continue;
              const range = document.createRange();
              range.selectNodeContents(node);
              // Where a line starts; where it ends is its box's affair (a
              // preserved trailing space hangs past the edge it wraps at).
              for (const line of range.getClientRects()) {
                if (line.width > 0) start = Math.min(start, line.left - column.left);
              }
              continue;
            }
            const element = node as Element;
            if (element.closest(MEDIA) || element.closest(GLYPH)) continue;
            const box = element.getBoundingClientRect();
            if (box.width === 0 || box.height === 0) continue;
            if (box.left - column.left > 1) start = Math.min(start, box.left - column.left);
            if (column.right - box.right > 1) end = Math.min(end, column.right - box.right);
          }
          if (start === Infinity) continue;
          regions++;
          if (Math.abs(start - inset) > 0.75)
            issues.push(`${family}: starts at ${start.toFixed(1)}`);
          if (end < inset - 0.75) issues.push(`${family}: ends ${end.toFixed(1)} from the edge`);
        }
      }
      return { inset, regions, issues: [...new Set(issues)] };
    });
    expect(insets.inset).toBeGreaterThan(0);
    expect(insets.regions).toBeGreaterThanOrEqual(15);
    expect(insets.issues, `one inset of ${insets.inset}px`).toEqual([]);

    // A description is a panel of received text, never a quotation with a
    // side rule (every disclosure was opened above, so each block is painted).
    const ruled = await page.evaluate(() =>
      [
        ...document.querySelectorAll<HTMLElement>(
          '.lia-response-wrapper[data-card-version="2"] .lia-desc-block'
        ),
      ]
        .filter(block => block.getClientRects().length > 0)
        .map(block => getComputedStyle(block).borderLeftWidth)
    );
    expect(ruled.length).toBeGreaterThan(0);
    expect([...new Set(ruled)]).toEqual(['0px']);

    // ONE title size (owner rule 2026-11-24): every family's title, a
    // reminder's words and a weather card's place, a step smaller on a phone's
    // card. An e-mail's or an SMS's sender is not a headline. Measured before
    // the rule: 14, 18, 20.8, 22.4, 24, 25.6, 28 and 40 px.
    const scale = sample.scale ?? 1;
    const titles = await page.evaluate(() => {
      const bySize: Record<string, string[]> = {};
      for (const title of document.querySelectorAll<HTMLElement>(
        '.lia-response-wrapper[data-card-version="2"] :is(.lia-card-top__title, .lia-reminder__label, .lia-weather__city)'
      )) {
        if (!title.getClientRects().length || title.closest('.lia-email, .lia-sms')) continue;
        const family =
          [...(title.closest('.lia-card')?.classList ?? [])].find(
            name => name !== 'lia-card' && !name.includes('--')
          ) ?? 'lia-card';
        (bySize[getComputedStyle(title).fontSize] ??= []).push(family);
      }
      return bySize;
    });
    const sizes = Object.keys(titles);
    expect(sizes, JSON.stringify(titles, null, 2)).toHaveLength(1);
    expect(new Set(Object.values(titles).flat()).size).toBeGreaterThanOrEqual(12);
    expect(parseFloat(sizes[0])).toBeCloseTo((sample.width > 700 ? 20 : 18) * scale, 1);

    // A date stays a leaf of a calendar at every width: its month, day and
    // year one above the other, inside the leaf (owner request 2026-11-24:
    // laid in a row it read « novembre 25 2026 » across a phone's card).
    const leaves = await page.evaluate(() =>
      [
        ...document.querySelectorAll<HTMLElement>(
          '.lia-response-wrapper[data-card-version="2"] .lia-event__date-sheet'
        ),
      ]
        .filter(leaf => leaf.getClientRects().length > 0)
        .map(leaf => {
          const bounds = leaf.getBoundingClientRect();
          const parts = [...leaf.children].map(part => part.getBoundingClientRect());
          return {
            stacked: parts.every(
              (part, index) => !index || part.top >= parts[index - 1].bottom - 1
            ),
            inside: parts.every(
              part => part.left >= bounds.left - 0.5 && part.right <= bounds.right + 0.5
            ),
          };
        })
    );
    expect(leaves.length).toBeGreaterThan(0);
    expect(leaves).toEqual(leaves.map(() => ({ stacked: true, inside: true })));
    // The longest month of the six languages stays one word on one line in its
    // leaf: measured at 125% text, a fixed column broke « septembre » in two.
    const longMonth = await page.evaluate(() => {
      const leaf = document.querySelector<HTMLElement>(
        '.lia-response-wrapper[data-card-version="2"] .lia-event__date-sheet'
      )!;
      const month = leaf.querySelector<HTMLElement>(':scope > span')!;
      const received = month.textContent;
      month.textContent = 'septiembre';
      const range = document.createRange();
      range.selectNodeContents(month);
      const bounds = leaf.getBoundingClientRect();
      const text = range.getBoundingClientRect();
      const lines = new Set([...range.getClientRects()].map(rect => Math.round(rect.top))).size;
      month.textContent = received;
      return { lines, inside: text.left >= bounds.left && text.right <= bounds.right };
    });
    expect(longMonth).toEqual({ lines: 1, inside: true });

    // An e-mail opens on its envelope; beside it, as an event beside its leaf,
    // what it is and where it stands, the subject (the card's title), then the
    // date; the sender, its address and the excerpt start on the card's own
    // edge, below it (owner requests 2026-11-24). The envelope stands as tall
    // as a line of marks, two of subject and the date, never stretched: its
    // proportions are the drawing's. It stands centred on those lines whatever
    // their height, and every head has its line of marks, « Normal » when the
    // mail carries none (owner request 2026-11-25).
    const mails = await page.evaluate(() =>
      [
        ...document.querySelectorAll<HTMLElement>(
          '.lia-response-wrapper[data-card-version="2"] .lia-email__overview'
        ),
      ]
        .filter(overview => overview.getClientRects().length > 0)
        .map(overview => {
          const card = overview.closest('.lia-card')!;
          const style = getComputedStyle(card);
          const edge =
            card.getBoundingClientRect().left +
            parseFloat(style.borderLeftWidth) +
            parseFloat(style.paddingLeft);
          const envelopeNode = overview.querySelector<HTMLElement>('.lia-illus')!;
          const envelope = envelopeNode.getBoundingClientRect();
          const head = overview.querySelector<HTMLElement>('.lia-email__head');
          const info = head?.querySelector(':scope > .lia-card-top__info')?.getBoundingClientRect();
          const subjectNode = head?.querySelector<HTMLElement>('.lia-email__subject');
          const subject = subjectNode?.getBoundingClientRect();
          const marks = head?.querySelector('.lia-card-top__overline')?.getBoundingClientRect();
          const signals = head?.querySelector('.lia-email__signals')?.getBoundingClientRect();
          const date = head?.querySelector('.lia-card-top__subtitle')?.getBoundingClientRect();
          const subjectLine = subjectNode
            ? parseFloat(getComputedStyle(subjectNode).lineHeight)
            : 0;
          const rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
          // One line of each, wrapped or not: a mark's line is its text's line
          // with its padding and edge, never less than 1.5rem; the date's line
          // height is one line of date.
          const markNode = head?.querySelector<HTMLElement>(
            '.lia-card-top__overline :is(.lia-chip, .content-classification-badge)'
          );
          const mark = markNode
            ? Math.max(
                1.5 * rem,
                parseFloat(getComputedStyle(markNode).fontSize) * 1.4 + 0.3 * rem + 2
              )
            : 0;
          const dateNode = head?.querySelector<HTMLElement>('.lia-card-top__subtitle');
          const dateLine = dateNode ? parseFloat(getComputedStyle(dateNode).lineHeight) : 0;
          const lines = [
            '.lia-email__sender',
            '.lia-email__address',
            '.lia-attachments',
            '.lia-email__snippet',
          ]
            .map(selector => overview.querySelector(selector)?.getBoundingClientRect())
            .filter((line): line is DOMRect => line !== undefined && line.width > 0);
          return {
            subject:
              subject && info
                ? {
                    beside: subject.left >= envelope.right,
                    centred: Math.abs(
                      envelope.top + envelope.height / 2 - (info.top + info.height / 2)
                    ),
                  }
                : null,
            marks:
              marks && subject
                ? {
                    above: marks.bottom <= subject.top + 0.5,
                    column: Math.abs(marks.left - subject.left),
                  }
                : null,
            // The envelope is as tall as one row of marks, two lines of subject
            // and the date, with the gaps between them, measured on the page.
            height:
              mark && dateLine && subjectLine
                ? envelope.height - (mark + 0.45 * rem + 2 * subjectLine + 0.3 * rem + dateLine)
                : null,
            // Unread, important and the conversation's size stand at the head's
            // top right corner, above the subject (owner request 2026-11-24).
            signals:
              signals && info && subject && marks
                ? {
                    right: Math.abs(signals.right - info.right),
                    top: Math.abs(signals.top - info.top),
                    above: signals.bottom <= subject.top + 0.5,
                    overlaps: [
                      ...(head?.querySelectorAll(
                        '.lia-email__marks :is(.lia-chip, .content-classification-badge)'
                      ) ?? []),
                    ]
                      .map(node => node.getBoundingClientRect())
                      .filter(
                        box =>
                          box.left < signals.right - 0.5 &&
                          box.right > signals.left + 0.5 &&
                          box.top < signals.bottom - 0.5 &&
                          box.bottom > signals.top + 0.5
                      ).length,
                  }
                : null,
            ratio: envelope.width / envelope.height,
            // « 0.82 / 1 » as the browser serialises it, as a number.
            declared: (([width, height = '1']) => Number(width) / Number(height))(
              getComputedStyle(envelopeNode).aspectRatio.split('/')
            ),
            stray: overview.querySelectorAll(
              ':scope > .lia-classification, :scope > .lia-chip-row .lia-chip--indigo'
            ).length,
            date:
              date && subject
                ? {
                    under: date.top >= subject.bottom - 0.5,
                    column: Math.abs(date.left - subject.left),
                  }
                : null,
            lines: lines.length,
            offsets: lines.map(line => Math.abs(line.left - edge)),
            below: lines.every(line => line.top >= envelope.bottom),
          };
        })
    );
    expect(mails.length).toBeGreaterThan(0);
    expect(mails.some(mail => mail.signals)).toBe(true);
    expect(mails.some(mail => mail.height !== null)).toBe(true);
    for (const mail of mails) {
      expect(mail.subject?.beside).toBe(true);
      expect(mail.subject?.centred).toBeLessThanOrEqual(1);
      expect(mail.marks, 'every head has its line of marks').not.toBeNull();
      if (mail.marks) {
        expect(mail.marks.above).toBe(true);
        expect(mail.marks.column).toBeLessThanOrEqual(0.75);
      }
      if (mail.height !== null) expect(Math.abs(mail.height)).toBeLessThanOrEqual(2);
      // Never stretched: the ratio it declares, the drawing's 0.82 or, on a
      // narrow card, 0.62, is the ratio it is painted at.
      expect([0.82, 0.62]).toContain(mail.declared);
      expect(
        Math.abs(mail.ratio - mail.declared),
        `envelope ratio ${mail.ratio.toFixed(3)} for ${mail.declared}`
      ).toBeLessThanOrEqual(0.01);
      expect(mail.stray).toBe(0);
      if (mail.signals) {
        expect(mail.signals.right).toBeLessThanOrEqual(1);
        expect(mail.signals.above).toBe(true);
        expect(mail.signals.overlaps).toBe(0);
        // At the top, unless even one mark cannot stand beside them (the text
        // doubled on a 320px screen): then below, still never over a mark.
        if ((sample.scale ?? 1) === 1) expect(mail.signals.top).toBeLessThanOrEqual(1);
      }
      if (mail.date) {
        expect(mail.date.under).toBe(true);
        expect(mail.date.column).toBeLessThanOrEqual(0.75);
      }
      expect(mail.lines).toBeGreaterThanOrEqual(2);
      expect(mail.below).toBe(true);
      for (const offset of mail.offsets) expect(offset).toBeLessThanOrEqual(0.75);
    }

    // What an event or a mail is and where it stands (its category, the
    // person's answer, its status) is read above its title, in the title's
    // column beside the leaf, never in the time band, every mark in one shape
    // (owner requests 2026-11-24).
    const overlines = await page.evaluate(() =>
      [
        ...document.querySelectorAll<HTMLElement>(
          '.lia-response-wrapper[data-card-version="2"] :is(.lia-event, .lia-email) .lia-card-top__overline'
        ),
      ]
        .filter(overline => overline.getClientRects().length > 0)
        .map(overline => {
          const box = overline.getBoundingClientRect();
          const info = overline.closest('.lia-card-top__info')!;
          const title = info.querySelector('.lia-card-top__title')!.getBoundingClientRect();
          const leaf = overline
            .closest('.lia-event__invitation')
            ?.querySelector('.lia-event__date-sheet')
            ?.getBoundingClientRect();
          const marks = [...overline.querySelectorAll<HTMLElement>(':scope *')].filter(
            element =>
              element.matches('.lia-chip, .lia-badge, .content-classification-badge') &&
              element.getClientRects().length > 0
          );
          return {
            above: box.bottom <= title.top + 0.5,
            column: Math.abs(box.left - title.left),
            besideLeaf: leaf ? box.left >= leaf.right : true,
            inside: marks.every(mark => {
              const m = mark.getBoundingClientRect();
              return m.left >= box.left - 0.5 && m.right <= box.right + 0.5;
            }),
            // One shape: every mark on a single line is as tall as the others.
            heights: marks
              .filter(mark => mark.getClientRects().length === 1)
              .map(mark => mark.getBoundingClientRect().height),
            inBand: (
              overline.closest('.lia-event') ?? document.createElement('div')
            ).querySelectorAll(
              '.lia-event__schedule :is(.lia-classification, .lia-chip--green, .lia-chip--amber, .lia-chip--red, .lia-badge)'
            ).length,
          };
        })
    );
    expect(overlines.length).toBeGreaterThan(0);
    for (const overline of overlines) {
      expect(overline.above).toBe(true);
      expect(overline.column).toBeLessThanOrEqual(0.75);
      expect(overline.besideLeaf).toBe(true);
      expect(overline.inside).toBe(true);
      expect(overline.inBand).toBe(0);
      if (overline.heights.length > 1)
        expect(Math.max(...overline.heights) - Math.min(...overline.heights)).toBeLessThanOrEqual(
          1
        );
    }

    // A card's actions stand centred under it: on each line of the row, as
    // much room before the first button as after the last (owner request
    // 2026-11-24).
    const centring = await page.evaluate(() =>
      [
        ...document.querySelectorAll<HTMLElement>(
          '.lia-response-wrapper[data-card-version="2"] .lia-suggested-actions'
        ),
      ]
        .filter(row => row.getClientRects().length > 0)
        .flatMap(row => {
          const style = getComputedStyle(row);
          const box = row.getBoundingClientRect();
          const left = box.left + parseFloat(style.paddingLeft);
          const right = box.right - parseFloat(style.paddingRight);
          const lines = new Map<number, DOMRect[]>();
          for (const button of row.children) {
            const rect = button.getBoundingClientRect();
            if (rect.width === 0) continue;
            const key = Math.round(rect.top);
            lines.set(key, [...(lines.get(key) ?? []), rect]);
          }
          return [...lines.values()].map(line => {
            const first = Math.min(...line.map(rect => rect.left));
            const last = Math.max(...line.map(rect => rect.right));
            return Math.abs(first - left - (right - last));
          });
        })
    );
    expect(centring.length).toBeGreaterThan(0);
    for (const imbalance of centring) expect(imbalance).toBeLessThanOrEqual(1);

    // A phone's place card has no gutter: its illustration on the card's
    // content edge, the title on its right on the same line (owner request
    // 2026-11-25), and the lines below back on that edge.
    if (sample.width < 700) {
      const places = await page.evaluate(() =>
        [
          ...document.querySelectorAll<HTMLElement>(
            '.lia-response-wrapper[data-card-version="2"] .lia-place__sheet'
          ),
        ]
          .filter(sheet => sheet.getClientRects().length > 0)
          .map(sheet => {
            const style = getComputedStyle(sheet);
            const edge = sheet.getBoundingClientRect().left + parseFloat(style.paddingLeft);
            const top = sheet.querySelector(':scope > .lia-card-top')!;
            const title = top.querySelector('.lia-card-top__title')!.getBoundingClientRect();
            const illustration = top.querySelector('.lia-illus')!.getBoundingClientRect();
            const below = [
              ...sheet.querySelectorAll<HTMLElement>(
                ':scope > :is(.lia-chip-row, .lia-place__address, .lia-place__summary)'
              ),
            ]
              .map(line => line.getBoundingClientRect())
              .filter(line => line.width > 0 && line.height > 0);
            return {
              inset: parseFloat(style.paddingLeft),
              illustration: Math.abs(illustration.left - edge),
              beside: title.left >= illustration.right,
              level: Math.abs(
                illustration.top + illustration.height / 2 - (title.top + title.height / 2)
              ),
              lines: below.length,
              offset: Math.max(0, ...below.map(line => Math.abs(line.left - edge))),
            };
          })
      );
      expect(places.length).toBeGreaterThan(0);
      for (const place of places) {
        expect(place.inset).toBeCloseTo(insets.inset, 0);
        expect(place.illustration).toBeLessThanOrEqual(0.75);
        expect(place.beside).toBe(true);
        expect(place.level).toBeLessThanOrEqual(1.5);
        expect(place.lines).toBeGreaterThan(0);
        expect(place.offset).toBeLessThanOrEqual(0.75);
      }

      // A phone reads the weather from top to bottom: when, where, the sky
      // now, its readings, then the air (owner request 2026-11-24).
      const weathers = await page.evaluate(() =>
        [
          ...document.querySelectorAll<HTMLElement>(
            '.lia-response-wrapper[data-card-version="2"] .lia-card.lia-weather'
          ),
        ]
          .filter(card => card.getClientRects().length > 0)
          .filter(card => card.querySelector(':scope > .lia-weather__layout'))
          .map(card =>
            [
              '.lia-weather__date',
              '.lia-weather__city',
              '.lia-weather__temp',
              ':scope > .lia-weather__stats',
              '.lia-weather__environment',
            ]
              .map(selector => card.querySelector(selector)?.getBoundingClientRect().top)
              .filter((top): top is number => top !== undefined)
          )
      );
      expect(weathers.length).toBeGreaterThan(0);
      expect(weathers.some(tops => tops.length === 5)).toBe(true);
      for (const tops of weathers)
        for (let index = 1; index < tops.length; index++)
          expect(tops[index]).toBeGreaterThan(tops[index - 1]);
    }

    // Order and lines (owner request 2026-11-24): folds that follow one another
    // are ONE list (each joined to the next, no gap), no card names two folds
    // alike, a list of steps or people is parted by space and not by rules, a
    // date leaf needs no second calendar, an open forecast slot does not say
    // its date twice.
    const order = await page.evaluate(() => {
      const scope = '.lia-response-wrapper[data-card-version="2"]';
      const visible = (element: Element) => element.getClientRects().length > 0;
      const gaps = [
        ...document.querySelectorAll<HTMLElement>(
          `${scope} .lia-card .lia-collapsible-wrapper + .lia-collapsible-wrapper`
        ),
      ]
        .filter(visible)
        .map(
          follower =>
            follower.getBoundingClientRect().top -
            follower.previousElementSibling!.getBoundingClientRect().bottom
        );
      // An event's folds side by side in one place (the card itself, or one
      // open fold) are named for what they hold. (A list of search results
      // still repeats one « See more » per result: not named here, said to the
      // owner on 2026-11-24.)
      const places = new Map<Element, string[]>();
      for (const name of document.querySelectorAll<HTMLElement>(
        `${scope} .lia-event summary.lia-collapsible__trigger > span:first-child`
      )) {
        if (!visible(name)) continue;
        const place = name.closest('details')?.parentElement?.closest('details, .lia-card');
        if (!place) continue;
        const family =
          [...(name.closest('.lia-card')?.classList ?? [])].find(
            token => token !== 'lia-card' && !token.includes('--')
          ) ?? 'lia-card';
        const words = name.textContent?.replace(/\s*\(\+?\d+\)$/, '').trim() ?? '';
        places.set(place, [...(places.get(place) ?? []), `${family}: ${words}`]);
      }
      const sameNames = [...places.values()].flatMap(names =>
        names.filter((name, index) => names.indexOf(name) !== index)
      );
      const ruled = [
        ...document.querySelectorAll<HTMLElement>(
          `${scope} :is(.lia-task__subtasks-list > li, .lia-event__participants-list > li)`
        ),
      ]
        .filter(visible)
        .filter(row => parseFloat(getComputedStyle(row).borderBottomWidth) > 0).length;
      const secondCalendars = [
        ...document.querySelectorAll<HTMLElement>(
          `${scope} .lia-event__invitation:has(> .lia-event__date-sheet) > .lia-card-top > .lia-illus`
        ),
      ].filter(visible).length;
      const slotDates = [
        ...document.querySelectorAll<HTMLElement>(`${scope} .lia-weather-slot .lia-weather__date`),
      ].filter(visible).length;
      // An open slot's header keeps its time: the reading below says the rest.
      const slotRepeats = [
        ...document.querySelectorAll<HTMLElement>(
          `${scope} .lia-weather-slot[open] > summary > :is(.lia-weather-slot__icon, .lia-weather-slot__temp, .lia-weather-slot__description)`
        ),
      ].filter(visible).length;
      // An e-mail's excerpt reads whole on its card: nothing clamped away.
      const clamped = [...document.querySelectorAll<HTMLElement>(`${scope} .lia-email__snippet`)]
        .filter(visible)
        .filter(snippet => snippet.scrollHeight > snippet.clientHeight + 1).length;
      return { gaps, sameNames, ruled, secondCalendars, slotDates, slotRepeats, clamped };
    });
    expect(order.gaps.length).toBeGreaterThan(0);
    for (const gap of order.gaps) expect(gap).toBeLessThanOrEqual(0);
    expect(order.sameNames).toEqual([]);
    expect(order.ruled).toBe(0);
    expect(order.secondCalendars).toBe(0);
    expect(order.slotDates).toBe(0);
    expect(order.slotRepeats).toBe(0);
    expect(order.clamped).toBe(0);

    // A phone's actions stand on one line (owner request 2026-11-24): an
    // e-mail's always; any row wraps only when its buttons cannot stand
    // together, and every button keeps its 44px target.
    const rows = await page.evaluate(() =>
      [
        ...document.querySelectorAll<HTMLElement>(
          '.lia-response-wrapper[data-card-version="2"] .lia-suggested-actions'
        ),
      ]
        .map(row => {
          const style = getComputedStyle(row);
          const buttons = [...row.querySelectorAll<HTMLElement>('.lia-action-btn')].filter(
            button => button.getClientRects().length > 0
          );
          const needed =
            buttons.reduce((sum, button) => sum + button.getBoundingClientRect().width, 0) +
            parseFloat(style.columnGap) * Math.max(0, buttons.length - 1);
          const available =
            row.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
          const labels = buttons.map(button => button.textContent?.trim() ?? '').join(' | ');
          return {
            labels: `${labels} (${needed.toFixed(1)}px for ${available.toFixed(1)}px)`,
            mail: buttons.some(button => button.matches('.lia-action-btn--email')),
            lines: new Set(buttons.map(button => Math.round(button.getBoundingClientRect().top)))
              .size,
            fits: buttons.length > 0 && needed <= available,
            short: buttons.filter(button => button.getBoundingClientRect().height < 44).length,
          };
        })
        .filter(row => !row.labels.startsWith(' ('))
    );
    expect(rows.length).toBeGreaterThan(0);
    for (const row of rows) {
      expect(row.short, row.labels).toBe(0);
      if (row.fits) expect(row.lines, row.labels).toBe(1);
      if (sample.width === 390 && scale === 1 && row.mail) expect(row.lines, row.labels).toBe(1);
    }
    await expectNoOverflow(page, `all producer alignment ${sample.language}`);
  });
}
