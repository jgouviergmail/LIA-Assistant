/**
 * Card motion (owner request 2026-11-23): a card arrives ONCE, a fold fades in,
 * and at rest nothing runs.
 *
 * The suite runs under reduced motion, where none of this plays; these
 * journeys ask for motion and hold what makes it cheap: three keyframes that
 * move opacity, translate and scale only, one arrival per card, no replay when
 * a fold opens, and no animation left running once the cards have landed.
 */
import { readFileSync } from 'node:fs';
import path from 'node:path';
import type { Page } from '@playwright/test';
import { test, expect, waitForHydration } from '../fixtures';
import type { MockRoute } from '../fixtures';
import { loadedChatRoutes } from '../fixtures/chat';
import { awaitStyledPage } from './overflow-report';

interface Reference {
  id: string;
  language: string;
  html: string;
}

interface Started {
  name: string;
  target: string;
}

declare global {
  interface Window {
    liaCardMotion?: Started[];
  }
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

/** Four families in one answer of cards alone, so they stand unfolded. */
const answer = references.find(item => item.id === 'mixed' && item.language === 'fr');

function history(content: string): MockRoute {
  return {
    url: '**/api/v1/conversations/me/messages*',
    json: {
      messages: [
        {
          id: '00000000-0000-4000-8000-00000000ca21',
          role: 'assistant',
          content,
          created_at: '2026-11-07T12:00:00Z',
          metadata: null,
        },
      ],
      conversation_id: '00000000-0000-4000-8000-00000000ca22',
      total_count: 1,
      has_more: false,
      next_cursor: null,
    },
  };
}

/** Every card animation that starts, from the first frame of the document. */
async function recordCardMotion(page: Page): Promise<void> {
  await page.addInitScript(() => {
    window.liaCardMotion = [];
    document.addEventListener(
      'animationstart',
      event => {
        if (!event.animationName.startsWith('lia-card-')) return;
        const target = event.target instanceof Element ? event.target.className.toString() : '';
        window.liaCardMotion?.push({ name: event.animationName, target });
      },
      true
    );
  });
}

const started = (page: Page): Promise<Started[]> => page.evaluate(() => window.liaCardMotion ?? []);

/** The animations still alive on a card or on anything inside one. */
const running = (page: Page): Promise<number> =>
  page.evaluate(
    () =>
      document.getAnimations().filter(animation => {
        const target = animation.effect instanceof KeyframeEffect ? animation.effect.target : null;
        return !!target?.closest('.lia-response-wrapper, .lia-card, .lia-card-collection');
      }).length
  );

test('a card arrives once, a fold fades in, and nothing runs at rest', async ({
  page,
  authenticate,
  mockApi,
}) => {
  if (!answer) throw new Error('Missing the mixed reference answer');
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await recordCardMotion(page);
  await authenticate({ language: 'fr', response_display_mode: 'html_cards' });
  await mockApi([...loadedChatRoutes(), history(answer.html)]);
  await page.goto('/fr/dashboard/chat', { waitUntil: 'domcontentloaded' });
  await waitForHydration(page);
  await awaitStyledPage(page, 'card motion');

  const wrappers = page.locator('.lia-response-wrapper[data-card-version="2"]');
  await expect(wrappers).toHaveCount(4);

  // What may move is written once: three keyframes, and nothing in them that
  // costs a layout or a paint per frame.
  const moved = await page.evaluate(() => {
    const properties = new Map<string, Set<string>>();
    const collect = (rules: CSSRuleList): void => {
      for (const rule of rules) {
        if (rule instanceof CSSKeyframesRule && rule.name.startsWith('lia-card-')) {
          const names = properties.get(rule.name) ?? new Set<string>();
          for (const frame of rule.cssRules) {
            if (frame instanceof CSSKeyframeRule) for (const name of frame.style) names.add(name);
          }
          properties.set(rule.name, names);
        } else if (rule instanceof CSSGroupingRule) {
          collect(rule.cssRules);
        }
      }
    };
    for (const sheet of document.styleSheets) collect(sheet.cssRules);
    return [...properties.entries()].map(([name, names]) => ({ name, names: [...names].sort() }));
  });
  expect(moved.map(frame => frame.name).sort()).toEqual([
    'lia-card-arrive',
    'lia-card-settle',
    'lia-card-unfold',
  ]);
  for (const frame of moved) {
    expect(
      frame.names.filter(name => !['opacity', 'translate', 'scale'].includes(name)),
      frame.name
    ).toEqual([]);
  }

  // Each card arrived, exactly once, and its vignette settled after it.
  await expect.poll(() => running(page)).toBe(0);
  const landed = await started(page);
  expect(landed.filter(start => start.name === 'lia-card-arrive')).toHaveLength(4);
  expect(landed.filter(start => start.name === 'lia-card-settle').length).toBeGreaterThan(0);
  expect(landed.filter(start => start.name === 'lia-card-unfold')).toHaveLength(0);

  // Landed means standing as written: fully opaque, moved nowhere.
  const resting = await wrappers.evaluateAll(nodes =>
    nodes.map(node => {
      const style = getComputedStyle(node);
      return { opacity: style.opacity, translate: style.translate };
    })
  );
  expect(new Set(resting.map(state => JSON.stringify(state)))).toEqual(
    new Set([JSON.stringify({ opacity: '1', translate: 'none' })])
  );

  // A fold answers the hand: its content fades in, the card is not dealt again.
  const fold = page.locator('.lia-email .lia-collapsible__trigger').first();
  await fold.focus();
  await page.keyboard.press('Enter');
  await expect
    .poll(async () => (await started(page)).filter(start => start.name === 'lia-card-unfold'))
    .toHaveLength(1);
  await expect.poll(() => running(page)).toBe(0);
  const afterFold = await started(page);
  expect(afterFold.filter(start => start.name === 'lia-card-arrive')).toHaveLength(4);
  await expect(fold).toBeFocused();
});

test('a reader who asks for less motion gets the finished cards at once', async ({
  page,
  authenticate,
  mockApi,
}) => {
  if (!answer) throw new Error('Missing the mixed reference answer');
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await recordCardMotion(page);
  await authenticate({ language: 'fr', response_display_mode: 'html_cards' });
  await mockApi([...loadedChatRoutes(), history(answer.html)]);
  await page.goto('/fr/dashboard/chat', { waitUntil: 'domcontentloaded' });
  await waitForHydration(page);
  await awaitStyledPage(page, 'card motion, reduced');

  const wrappers = page.locator('.lia-response-wrapper[data-card-version="2"]');
  await expect(wrappers).toHaveCount(4);
  await expect(page.locator('.lia-card').first()).toBeVisible();
  const fold = page.locator('.lia-email .lia-collapsible__trigger').first();
  await fold.focus();
  await page.keyboard.press('Enter');
  await expect(page.locator('.lia-email .lia-collapsible[open]').first()).toBeVisible();

  expect(await running(page)).toBe(0);
  expect(await started(page)).toEqual([]);
  expect(await wrappers.first().evaluate(node => getComputedStyle(node).opacity)).toBe('1');
});
