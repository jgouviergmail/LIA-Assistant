/**
 * The chat header's microphone — what a finger, a mouse and a keyboard do to it,
 * in a real browser (owner, 2026-12-06).
 *
 * A TAP speaks: it opens a recording that ends at the first silence; a tap
 * while it records cancels it and sends nothing (a press by mistake). A LONG
 * PRESS turns the wake word on or off where a phrase exists (French, « Dis
 * LIA »); elsewhere it does nothing more than a tap would.
 *
 * On a phone the badge used to answer no tap at all: its long press cancelled
 * the `touchend`, which cancels the click that follows (measured in a touch
 * Chromium, 2026-12-06). The wake word's transitions are announced through a
 * polite status beside the badge, never a toast: the toaster stacks over the
 * header's centre group and once swallowed the very next click (2026-10-01).
 *
 * The speech-to-text is hermetic: the ticket and the audio socket are mocked,
 * the microphone is Chromium's fake device.
 */
import type { Locator, Page } from '@playwright/test';
import { test, expect, loadedChatRoutes } from '../fixtures';
import en from '../../locales/en/translation.json';
import fr from '../../locales/fr/translation.json';

test.use({
  launchOptions: {
    args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'],
  },
});

// The fake microphone is a Chromium launch flag: WebKit refuses to start with it,
// and Playwright grants Firefox no microphone permission (both measured in the
// browser matrix).
test.skip(({ browserName }) => browserName !== 'chromium', 'the fake microphone is Chromium-only');

/** One audio socket the mocked speech-to-text accepted. */
interface Socket {
  chunks: number;
  ended: boolean;
  closed: boolean;
}

/**
 * What the mocked speech-to-text saw. The composer's push-to-talk keeps a
 * socket of its own warm: the badge's recording is the one that receives audio.
 */
interface Speech {
  sockets: Socket[];
  sent: number;
  preferenceWrites: number;
}

/** The socket of the recording: the latest to have received audio. */
function recordingSocket(speech: Speech): Socket | undefined {
  return speech.sockets.filter(socket => socket.chunks > 0).at(-1);
}

/** Opens the chat with a hermetic speech-to-text, the wake-word preference echoed back. */
async function openChat(
  page: Page,
  mockApi: (routes: ReturnType<typeof loadedChatRoutes>) => Promise<void>,
  language: 'fr' | 'en'
): Promise<{ badge: Locator; speech: Speech }> {
  const speech: Speech = { sockets: [], sent: 0, preferenceWrites: 0 };
  let ticket = 0;
  await mockApi(loadedChatRoutes());
  await page.route('**/api/v1/auth/me/voice-mode-preference', async route => {
    speech.preferenceWrites++;
    const body = route.request().postDataJSON() as { voice_mode_enabled: boolean };
    await route.fulfill({
      json: {
        voice_mode_enabled: body.voice_mode_enabled,
        voice_stt_mode: 'local',
        stt_remote_available: false,
      },
    });
  });
  await page.route('**/api/v1/voice/ticket', route =>
    route.fulfill({ json: { ticket: `hermetic-badge-${++ticket}`, ttl_seconds: 30 } })
  );
  await page.routeWebSocket('**/api/v1/voice/ws/audio?ticket=hermetic-badge-*', socket => {
    const seen: Socket = { chunks: 0, ended: false, closed: false };
    speech.sockets.push(seen);
    socket.onClose(() => {
      seen.closed = true;
    });
    socket.onMessage(message => {
      if (typeof message !== 'string') seen.chunks++;
      if (message === 'PING') socket.send(JSON.stringify({ type: 'pong' }));
      if (message === 'END') {
        seen.ended = true;
        socket.send(
          JSON.stringify({ type: 'transcription', text: 'Bonjour', duration_seconds: 1 })
        );
      }
    });
  });
  await page.route('**/api/v1/agents/chat/stream', async route => {
    speech.sent++;
    await route.abort();
  });
  await page.goto(`/${language}/dashboard/chat`);
  await page.locator('textarea').first().waitFor({ state: 'visible' });
  // Located by its place, the first control of the header's centre group: its
  // name follows what a tap does, and that is what these journeys change.
  return { badge: page.locator('[data-eyes-anchor-end] > button').first(), speech };
}

/** A finger held on the element, through Chromium's touch input: a long press, not a tap. */
async function holdFinger(page: Page, target: Locator, ms: number): Promise<void> {
  const box = await target.boundingBox();
  if (box === null) throw new Error('the badge is not drawn');
  const x = box.x + box.width / 2;
  const y = box.y + box.height / 2;
  const cdp = await page.context().newCDPSession(page);
  try {
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x, y }] });
    await page.waitForTimeout(ms);
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
  } finally {
    await cdp.detach();
  }
}

/** A tap opens a recording that streams; the next tap cancels it, nothing sent. */
async function recordThenCancel(
  badge: Locator,
  speech: Speech,
  press: (target: Locator) => Promise<void>,
  words: { speak: string; cancel: string }
): Promise<void> {
  await expect(badge).toHaveAccessibleName(words.speak);
  await press(badge);
  await expect(badge).toHaveAttribute('aria-pressed', 'true');
  await expect(badge).toHaveAccessibleName(words.cancel);
  await expect.poll(() => recordingSocket(speech)?.chunks ?? 0).toBeGreaterThan(0);
  const recording = recordingSocket(speech)!;

  await press(badge);
  await expect(badge).toHaveAttribute('aria-pressed', 'false');
  await expect(badge).toHaveAccessibleName(words.speak);
  // Cancelled, never finalised: its socket closed without its END, no message left.
  await expect.poll(() => recording.closed).toBe(true);
  expect(recording.ended).toBe(false);
  expect(speech.sent).toBe(0);
}

test.describe('on a touch phone', () => {
  test.use({ hasTouch: true, isMobile: true, viewport: { width: 390, height: 800 } });

  test('French: a tap records, the next tap cancels; a long press turns « Dis LIA » on, then off', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate({ language: 'fr' });
    const { badge, speech } = await openChat(page, mockApi, 'fr');
    await recordThenCancel(badge, speech, target => target.tap(), {
      speak: fr.chat.voice_mode.click_to_speak,
      cancel: fr.chat.voice_mode.click_to_cancel,
    });

    await holdFinger(page, badge, 800);
    await expect(page.getByRole('status').filter({ hasText: 'activé' })).toBeAttached();
    await expect(badge).toHaveAttribute(
      'title',
      new RegExp(fr.chat.voice_mode.hold_to_disable_wake_word)
    );
    // The wake word listening, a tap still speaks now.
    await expect(badge).toHaveAccessibleName(fr.chat.voice_mode.click_to_speak);

    await holdFinger(page, badge, 800);
    await expect(page.getByRole('status').filter({ hasText: 'désactivé' })).toBeAttached();
    await expect(badge).toHaveAttribute(
      'title',
      new RegExp(fr.chat.voice_mode.hold_to_enable_wake_word)
    );
    expect(speech.sent).toBe(0);
  });

  test('English, with no phrase yet: a held finger is a tap, never a switch; a tap records and the next cancels', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate({ language: 'en' });
    const { badge, speech } = await openChat(page, mockApi, 'en');
    await expect(badge).toHaveAttribute('title', en.chat.voice_mode.click_to_speak);

    // No long press is armed here: the lifted finger is a tap, and it records.
    await holdFinger(page, badge, 800);
    await expect(badge).toHaveAttribute('aria-pressed', 'true');
    await expect.poll(() => recordingSocket(speech)?.chunks ?? 0).toBeGreaterThan(0);
    await badge.tap();
    await expect(badge).toHaveAttribute('aria-pressed', 'false');
    // No wake word turned on, no preference written.
    expect(speech.preferenceWrites).toBe(0);
    await expect(page.getByRole('status').filter({ hasText: /enabled/ })).toHaveCount(0);

    await recordThenCancel(badge, speech, target => target.tap(), {
      speak: en.chat.voice_mode.click_to_speak,
      cancel: en.chat.voice_mode.click_to_cancel,
    });
  });
});

test('with a mouse and a keyboard, French: a click records and cancels, a held Space turns « Dis LIA » on', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'fr' });
  const { badge, speech } = await openChat(page, mockApi, 'fr');
  await recordThenCancel(badge, speech, target => target.click(), {
    speak: fr.chat.voice_mode.click_to_speak,
    cancel: fr.chat.voice_mode.click_to_cancel,
  });

  await badge.focus();
  await page.keyboard.down(' ');
  await page.waitForTimeout(800);
  await page.keyboard.up(' ');
  await expect(page.getByRole('status').filter({ hasText: 'activé' })).toBeAttached();
  // The held Space's release was no tap: nothing records.
  await expect(badge).toHaveAttribute('aria-pressed', 'false');
});
