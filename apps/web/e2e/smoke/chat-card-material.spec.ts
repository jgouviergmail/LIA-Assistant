/**
 * The material of the cards (owner 2026-12-12, ADR-332 amendment): every family
 * lays its texture and its pictures over the ONE paper of the shell
 * (`lia-cards-material.css`). Measured on the cards of the answer's, the SMS and
 * the confirmation corpora, as the chat paints them:
 *
 * - every word reads on the ground PAINTED under it (4.5:1, 3:1 large): the words
 *   are made transparent, the thread photographed, and each line's ground read
 *   back, texture, wash and pictures included — nothing here restates a value of
 *   the sheet;
 * - a picture hangs only on a pseudo-element the application leaves free, crosses
 *   no other block of its card, and paints no pixel on a word (the picture
 *   photographed alone: a frame around a face may hold the face's initials);
 * - a card with holes keeps its words out of the band the holes are cut in;
 * - forced colours and a request for more contrast take the material off whole;
 * - each family the material sheet dresses (read from the sheet itself, no list)
 *   matches a card of the corpus and wears its material there.
 *
 * Each oracle is proven on a failing case (`the oracles see …`).
 */
import { readFileSync } from 'node:fs';
import path from 'node:path';

import type { Page } from '@playwright/test';

import { test, expect, waitForHydration, type MockRoute, type TestUser } from '../fixtures';
import { loadedChatRoutes } from '../fixtures/chat';
import {
  adoptSheet,
  artPictureFindings,
  bareFamilies,
  contrastFindings,
  cutFindings,
  decorationFindings,
  MATERIAL_QUERY,
  preferenceFindings,
  STILL,
} from '../fixtures/card-paint';
import { prepareTheme, awaitStyledPage } from './overflow-report';

interface CorpusCard {
  language?: string;
  html: string;
}

const corpus = (relative: string): CorpusCard[] =>
  JSON.parse(
    readFileSync(path.join(__dirname, '../../../api/tests/unit/domains/agents', relative), 'utf8')
  );
const answers = corpus('display/card_reference_corpus.json');
const confirmations = corpus('drafts/card_reference_corpus.json');
const messages = corpus('sms/card_reference_corpus.json');

interface Sample {
  language: string;
  width: number;
  theme: 'light' | 'dark' | 'oled';
  scale?: number;
}

const samples: Sample[] = [
  { language: 'fr', width: 390, theme: 'light' },
  { language: 'de', width: 320, theme: 'dark' },
  { language: 'zh-CN', width: 390, theme: 'oled' },
  { language: 'it', width: 1280, theme: 'light' },
  { language: 'fr', width: 1280, theme: 'dark', scale: 1.3 },
];

/**
 * The thread is photographed frame by frame. Chromium reads a sample in under a
 * minute; WebKit under its virtual display took 4.5 minutes for the widest one
 * with the text enlarged (measured 2026-12-12, three workers): eight leave room.
 */
const MATERIAL_TIMEOUT = 8 * 60_000;

async function openCards(
  page: Page,
  authenticate: (overrides?: Partial<TestUser>) => Promise<TestUser>,
  mockApi: (routes: MockRoute[]) => Promise<void>,
  sample: Sample
): Promise<void> {
  const language = sample.language === 'zh-CN' ? 'zh' : sample.language;
  const own = answers.filter(card => card.language === sample.language);
  const asked = confirmations.filter(card => card.language === sample.language);
  expect(own.length, 'the answers of the language').toBeGreaterThan(0);
  expect(asked.length, 'the confirmations of the language').toBeGreaterThan(0);
  // The confirmations last: an answer ENDING on cards after them would fold those
  // cards under one disclosure (`lib/trailing-cards.ts`), and they would go unread.
  const html = [...messages, ...own, ...asked].map(card => card.html).join('\n');
  await page.setViewportSize({ width: sample.width, height: 1400 });
  await prepareTheme(page, sample.theme);
  await authenticate({ language, theme: sample.theme, response_display_mode: 'html_cards' });
  await mockApi([
    ...loadedChatRoutes(),
    {
      url: '**/api/v1/conversations/me/messages*',
      json: {
        messages: [
          {
            id: '00000000-0000-4000-8000-00000000ca12',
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
  await page.goto(`/${language}/dashboard/chat`, { waitUntil: 'domcontentloaded' });
  await waitForHydration(page);
  await awaitStyledPage(page, `card material ${sample.language}`);
  await page.evaluate(scale => {
    document.documentElement.style.setProperty('--lia-text-scale', String(scale));
  }, sample.scale ?? 1);
  await expect(page.locator('[data-card-version="2"] > .lia-card').first()).toBeVisible();
  await expect(page.locator('.lia-card.lia-draft').first()).toBeVisible();
  await expect(page.locator('.lia-card.lia-sms').first()).toBeVisible();
  // Every fold open: what a person can read is measured.
  for (const summary of await page.locator('.lia-card-collection > summary').all()) {
    await summary.focus();
    await summary.press('Enter');
  }
  await page.evaluate(() => {
    document.querySelectorAll<HTMLDetailsElement>('.lia-card details').forEach(fold => {
      fold.open = true;
    });
  });
  await adoptSheet(page, STILL);
}

/** An engine that cannot emulate a preference says so; Chromium, the PR's engine, must emulate both. */
function sayPreferences(browserName: string, notEmulated: string[]): void {
  if (browserName === 'chromium')
    expect(notEmulated, 'Chromium emulates the preferences').toEqual([]);
  for (const query of notEmulated)
    test.info().annotations.push({ type: 'not emulated', description: `${browserName}: ${query}` });
}

for (const sample of samples) {
  test(`card material ${sample.language} ${sample.width} ${sample.theme} scale ${sample.scale ?? 1}`, async ({
    page,
    authenticate,
    mockApi,
    browserName,
  }) => {
    test.setTimeout(MATERIAL_TIMEOUT);
    await openCards(page, authenticate, mockApi, sample);

    const contrast = await contrastFindings(page);
    test.info().annotations.push({
      type: 'contrast',
      description: `${contrast.measured} lines read, the lowest ${contrast.lowest}`,
    });
    expect(contrast.total, 'the cards carry words').toBeGreaterThan(50);
    expect(contrast.unread, 'every line of words is read').toEqual([]);
    expect(contrast.findings, 'every word reads on the ground painted under it').toEqual([]);

    const decorations = await decorationFindings(page);
    expect(decorations.count, 'the material draws its pictures').toBeGreaterThan(4);
    expect(decorations.findings, 'pictures stay off the words').toEqual([]);

    const art = await artPictureFindings(page);
    expect(art.count, 'the tape, the pin, the clip and the barcode are laid').toBeGreaterThan(2);
    expect(art.findings, 'the pictures in the background stay off the words').toEqual([]);

    const cuts = await cutFindings(page);
    expect(cuts.masked, 'the binding, the perforation and the notches are cut').toBeGreaterThan(2);
    expect(cuts.findings, 'no word in a cut band').toEqual([]);

    const families = await bareFamilies(page);
    expect(families.holders, 'the sheet dresses its families').toBeGreaterThanOrEqual(20);
    expect(families.findings, 'every family wears its material').toEqual([]);

    const preferences = await preferenceFindings(page);
    sayPreferences(browserName, preferences.notEmulated);
    expect(preferences.findings, 'the preferences take the material off').toEqual([]);
  });
}

test('the oracles see a word under a picture, a cut, a lost material and an unreadable text', async ({
  page,
  authenticate,
  mockApi,
  browserName,
}) => {
  test.setTimeout(MATERIAL_TIMEOUT);
  await openCards(page, authenticate, mockApi, { language: 'fr', width: 390, theme: 'light' });

  // A ribbon lowered onto the next block; the cover's elastic widened over the
  // cover's own words (inside its host: only the photograph can see it); a
  // picture taking the SMS bubble's own tail.
  const moved = await adoptSheet(
    page,
    '.lia-calendar__access::after{bottom:-2.6rem!important}' +
      '.lia-calendar__cover::after{width:auto!important;left:0!important}' +
      `@media ${MATERIAL_QUERY}{.lia-sms>.lia-card-content::before{content:'·'!important}}`
  );
  const decorations = (await decorationFindings(page)).findings.join('\n');
  await moved();
  expect(decorations).toContain('lia-calendar__access::after crosses');
  expect(decorations).toContain('lia-calendar__cover::after paints over');
  expect(decorations).toContain("replaces the application's own pseudo-element");

  // The reminder's tape laid on its first line of words, wherever that line is.
  const firstLine = await page.evaluate(() => {
    const card = document.querySelector<HTMLElement>('.lia-card.lia-reminder');
    if (!card) throw new Error('The corpus carries a reminder');
    const frame = card.getBoundingClientRect();
    const range = document.createRange();
    const walker = document.createTreeWalker(card, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const holder = node.parentElement;
      if (!node.textContent?.trim() || !holder?.checkVisibility()) continue;
      if (/Material Symbols/i.test(getComputedStyle(holder).fontFamily)) continue;
      range.selectNodeContents(node);
      const line = range.getClientRects()[0];
      if (line)
        return {
          x: Math.round(line.left - frame.left - card.clientLeft),
          y: Math.round(line.top - frame.top - card.clientTop),
        };
    }
    throw new Error('The reminder carries words');
  });
  const taped = await adoptSheet(
    page,
    `.lia-card.lia-reminder{--lia-card-art:url('/cards/v1/tape.svg') ${firstLine.x}px ${firstLine.y}px/5.8rem 1.7rem no-repeat!important}`
  );
  const art = (await artPictureFindings(page)).findings.join('\n');
  await taped();
  expect(art).toContain('tape.svg lies over');

  // Words brought into the band of the binding's holes.
  const crowded = await adoptSheet(page, '.lia-card.lia-event{padding-top:4px!important}');
  const cuts = (await cutFindings(page)).findings.join('\n');
  await crowded();
  expect(cuts).toContain('lia-event');

  // A family whose material is lost, and a texture kept for more contrast.
  const lost = await adoptSheet(
    page,
    '.lia-card.lia-task{--lia-card-art:none!important}' +
      "@media (prefers-contrast: more){.lia-card.lia-email{background-image:url('/cards/v1/grain.webp')!important}}"
  );
  const bare = (await bareFamilies(page)).findings.join('\n');
  const kept = await preferenceFindings(page);
  await lost();
  expect(bare).toContain('lia-card lia-task wears nothing');
  sayPreferences(browserName, kept.notEmulated);
  if (!kept.notEmulated.includes('(prefers-contrast: more)'))
    expect(kept.findings.join('\n')).toContain('more contrast: lia-card lia-email');

  // A secondary text drawn too pale for its paper, and a ground darkened under the words.
  const pale = await adoptSheet(
    page,
    '.lia-card.lia-email .lia-email__address{color:#c9c4bc!important}' +
      '.lia-card.lia-task{--lia-card-art:linear-gradient(rgb(0 0 0/.55),rgb(0 0 0/.55))!important}'
  );
  const spoiled = '.lia-card.lia-email, .lia-card.lia-task';
  const unreadable = (await contrastFindings(page, spoiled)).findings.join('\n');
  await pale();
  expect(unreadable).toContain('lia-email');
  expect(unreadable).toContain('lia-task');

  const clean = await contrastFindings(page, spoiled);
  expect(clean.unread).toEqual([]);
  expect(clean.findings).toEqual([]);
});
