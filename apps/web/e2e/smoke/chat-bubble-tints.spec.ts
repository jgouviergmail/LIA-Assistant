/**
 * The tint of what LIA says first (owner requests 2026-08-05 and 2026-12-03).
 *
 * In a real engine and the shipped stylesheet: an interest LIA found for the person wears a light
 * green — news they asked to follow is no alarm —, an incident of the heartbeat and a reminder
 * that rang keep the light red, and an ordinary answer keeps the card's glass. Measured on the
 * painted background, in light, dark and OLED.
 */
import type { Locator } from '@playwright/test';

import { test, expect, type MockRoute } from '../fixtures';
import { loadedChatRoutes } from '../fixtures/chat';
import { keepShot } from '../fixtures/evidence';
import { prepareTheme } from './overflow-report';

const CONVERSATION_ID = '00000000-0000-4000-8000-00000000c0a1';

function bubble(id: string, content: string, type: string | null) {
  return {
    id: `00000000-0000-4000-8000-0000000b0b0${id}`,
    role: 'assistant',
    content,
    created_at: `2026-12-03T09:0${id}:00Z`,
    ...(type ? { message_metadata: { type } } : {}),
  };
}

const THREAD: MockRoute = {
  url: '**/api/v1/conversations/me/messages*',
  json: {
    messages: [
      bubble('1', '<p>Une réponse ordinaire.</p>', null),
      bubble(
        '2',
        '<p>Du nouveau sur tes centres d’intérêt : la mission lunaire.</p>',
        'proactive_interest'
      ),
      bubble('3', '<p>Ton agenda de demain a changé.</p>', 'proactive_heartbeat'),
      bubble('4', '<p>🔔 C’est l’heure d’arroser les plantes.</p>', 'reminder_notification'),
    ],
    conversation_id: CONVERSATION_ID,
    total_count: 4,
    has_more: false,
    next_cursor: null,
  },
};

/** The painted background of the bubble holding `text`, as RGB channels. */
async function paint(locator: Locator): Promise<[number, number, number]> {
  return locator.evaluate(node => {
    let element: HTMLElement | null = node as HTMLElement;
    while (element) {
      const colour = getComputedStyle(element).backgroundColor;
      if (colour && colour !== 'rgba(0, 0, 0, 0)' && colour !== 'transparent') {
        const canvas = document.createElement('canvas').getContext('2d');
        if (!canvas) throw new Error('No canvas');
        canvas.fillStyle = colour;
        canvas.fillRect(0, 0, 1, 1);
        const [r, g, b] = canvas.getImageData(0, 0, 1, 1).data;
        return [r, g, b] as [number, number, number];
      }
      element = element.parentElement;
    }
    throw new Error('No painted ancestor');
  });
}

for (const theme of ['light', 'dark', 'oled'] as const) {
  test(`an interest is green, an incident and a reminder red (${theme})`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    await prepareTheme(page, theme);
    await authenticate({ language: 'fr' });
    await mockApi([...loadedChatRoutes(), THREAD]);
    await page.goto('/fr/dashboard/chat');

    const text = (words: string) => page.getByText(words, { exact: false }).first();
    await expect(text('la mission lunaire')).toBeVisible();
    const [ordinary, interest, incident, reminder] = await Promise.all([
      paint(text('Une réponse ordinaire.')),
      paint(text('la mission lunaire')),
      paint(text('Ton agenda de demain a changé.')),
      paint(text('arroser les plantes')),
    ]);
    await keepShot(page, `chat-bubble-tints-${theme}.png`);

    // Green leads in the interest's tint, red in the incident's and the reminder's.
    expect(interest[1]).toBeGreaterThan(interest[0]);
    for (const alarm of [incident, reminder]) expect(alarm[0]).toBeGreaterThan(alarm[1]);
    // The two red bubbles wear the same tint, and none is an ordinary answer's.
    expect(reminder).toEqual(incident);
    expect(interest).not.toEqual(ordinary);
    expect(incident).not.toEqual(ordinary);
  });
}
