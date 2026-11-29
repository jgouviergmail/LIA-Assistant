/** CLI capture program: real frontend routes, controlled fictional API payloads. */
import type { Page } from '@playwright/test';
import {
  type ComposedAnswers,
  landingProofRoutes,
  PENDING_APPROVAL,
  geographicMessages,
  type GeographicCardHtml,
  MEETING_ID,
  proofMessages,
  PROOF_NAMES,
  PROOF_TIME,
  RADIO_ID,
  skillMessages,
  SPACE_ID,
} from './landing-proof-data';
import { assessShot, placeCompanion, type ShotSpec } from './shot-quality';
import { SHOT_SPECS } from './shot-specs';

interface CaptureInput {
  baseUrl: string;
  output: string;
  time: string;
  routes: ReturnType<typeof landingProofRoutes>;
  messages: ReturnType<typeof proofMessages>;
  approvalMessages: ReturnType<typeof proofMessages>;
  skillMessages: ReturnType<typeof skillMessages>;
  pending: typeof PENDING_APPROVAL;
  spaceId: string;
  meetingId: string;
  radioId: string;
  silentAudioPath: string;
  geographicMessages: ReturnType<typeof geographicMessages>;
  locationMapPath: string;
  routeMapPath: string;
  /** What each shot must hold (`shot-specs.ts`). */
  specs: Record<string, ShotSpec>;
  /** A calibration run: what misses its spec is recorded, never published. */
  measureOnly: boolean;
}

async function capture(
  page: Page,
  input: CaptureInput,
  assess: typeof assessShot,
  place: typeof placeCompanion
) {
  const unexpected: string[] = [];
  const errors: string[] = [];
  const reads: string[] = [];
  const origin = new URL(input.baseUrl).origin;
  page.setDefaultTimeout(20000);
  page.setDefaultNavigationTimeout(30000);
  page.on('pageerror', error => errors.push(error.message));
  page.on('console', message => {
    if (message.type() === 'error') errors.push(message.text());
  });
  await page.setViewportSize({ width: 1600, height: 1100 });
  // Cursor gaze is a production interaction and requires motion to be allowed.
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await page.route('**/*', async route => {
    const url = new URL(route.request().url());
    if (url.origin !== origin || url.pathname.startsWith('/api/')) {
      unexpected.push(
        `${route.request().method()} ${url.origin === origin ? url.pathname : url.origin}`
      );
      await route.abort();
    } else await route.continue();
  });
  // A data route is JSON: Playwright types `json` only when it is truthy, so `null` would arrive as text.
  for (const fixture of input.routes) {
    const url = typeof fixture.url === 'string' ? fixture.url : new RegExp(fixture.url.regex);
    await page.route(url, route => {
      reads.push(`${route.request().method()} ${new URL(route.request().url()).pathname}`);
      return route.fulfill(
        fixture.status === 204
          ? { status: 204, body: '' }
          : { status: fixture.status ?? 200, contentType: 'application/json', json: fixture.json }
      );
    });
  }
  await page.route('**/api/v1/notifications/stream', () => undefined);
  for (const [url, path] of [
    ['**/api/v1/connectors/google-location/static-map*', input.locationMapPath],
    ['**/api/v1/connectors/google-routes/static-map*', input.routeMapPath],
  ]) {
    await page.route(url, route => {
      reads.push(`GET ${new URL(route.request().url()).pathname}`);
      return route.fulfill({ contentType: 'image/png', path });
    });
  }
  await page.route(`**/api/v1/radio/sessions/${input.radioId}/segments/*/audio`, route =>
    route.fulfill({ contentType: 'audio/wav', path: input.silentAudioPath })
  );
  await page.route(`**/api/v1/radio/sessions/${input.radioId}/stop`, route =>
    route.fulfill({ status: 204, body: '' })
  );
  await page.routeWebSocket('**/*', socket => socket.close());
  await page.routeWebSocket('**/api/v1/voice/ws/audio?ticket=*', socket => {
    socket.onMessage(message => {
      if (message === 'PING') socket.send(JSON.stringify({ type: 'pong' }));
    });
  });
  await page.context().addCookies([
    {
      name: 'lia_session',
      value: 'fictional-landing-proof',
      domain: new URL(input.baseUrl).hostname,
      path: '/',
    },
    { name: 'lia_gender', value: 'male', domain: new URL(input.baseUrl).hostname, path: '/' },
  ]);
  await page.addInitScript(
    ({ time }) => {
      if (window !== window.top) return;
      if (navigator.serviceWorker)
        navigator.serviceWorker.register = async () => {
          throw new DOMException('Disabled for proof capture', 'NotAllowedError');
        };
      const now = new Date(time).getTime();
      Object.defineProperty(window, 'Date', {
        value: new Proxy(Date, {
          construct(target, args) {
            return Reflect.construct(target, args.length ? args : [now]);
          },
          get(target, key, receiver) {
            return key === 'now' ? () => now : Reflect.get(target, key, receiver);
          },
        }),
      });
      localStorage.setItem('theme', 'light');
      // The real XL widget starts at the left edge; a scene that opens with the eyes hidden
      // (a pending decision lifts the chat panel above the companion) keeps its restore dot
      // at the right edge, in the gutter beside the panel.
      const visible = sessionStorage.getItem('capture-companion-hidden') !== '1';
      const position = {
        xPct: visible ? 1 : 100,
        yPct: innerWidth <= 1100 ? (innerHeight > 2000 ? 12 : 30) : 56,
      };
      localStorage.setItem(
        'lia_eyes_widget_prefs',
        JSON.stringify({
          state: { visible, style: 'bip', size: 'xl', position, landingPosition: null },
          version: 0,
        })
      );
    },
    { time: input.time }
  );

  const captures: {
    name: string;
    route: string;
    viewport: { width: number; height: number } | null;
    exercised: string[];
    illustrated: string[];
    emails: string[];
    avatarDomBoundsInViewport: number;
    floatingCompanionMinimized: boolean;
    avatarPresentation: {
      visible: boolean;
      bounds: { x: number; y: number; width: number; height: number };
    }[];
    quality: Awaited<ReturnType<typeof assessShot>>;
  }[] = [];
  const placements: Record<string, unknown> = {};
  const qualityIssues: { name: string; quality: Awaited<ReturnType<typeof assessShot>> }[] = [];
  const ready = async (path: string, text: string) => {
    await page.goto(`${input.baseUrl}${path}`, { waitUntil: 'domcontentloaded' });
    await page
      .getByText(text, { exact: false })
      .filter({ visible: true })
      .first()
      .waitFor({ timeout: 60000 });
    await page.evaluate(() => document.fonts.ready);
    await page.waitForFunction(
      () =>
        document.documentElement.lang === 'en' &&
        document.documentElement.classList.contains('light'),
      undefined,
      { timeout: 20000 }
    );
    await page.waitForFunction(
      () => getComputedStyle(document.body).fontFamily.includes('sans'),
      undefined,
      { timeout: 20000 }
    );
    await page.waitForFunction(
      () => !matchMedia('(prefers-reduced-motion: reduce)').matches,
      undefined,
      { timeout: 20000 }
    );
    if (await page.evaluate(() => sessionStorage.getItem('capture-companion-hidden') === '1'))
      await page.getByRole('button', { name: 'Show the eyes', exact: true }).waitFor();
    else
      await page
        .locator(
          '.lia-eyes-widget [data-character="bip"][data-spirit-companion="male"][data-renderer="hybrid"] .lia-eyes--xl'
        )
        .waitFor({ state: 'visible' });
  };
  const save = async (name: string, exercised: string[], illustrated: string[]) => {
    // A pending decision lifts the chat's frosted panel above the floating companion (the
    // product's own stacking, so a decision is never covered): there, as on the pages whose
    // width leaves it no free room, the person has hidden the eyes.
    const floatingCompanionMinimized = [
      'approval',
      'knowledge',
      'relations',
      'meetings',
      'administration',
      'radio',
    ].includes(name);
    const hiddenAtLoad = await page.evaluate(
      () => sessionStorage.getItem('capture-companion-hidden') === '1'
    );
    if (hiddenAtLoad) {
      const dot = await page
        .getByRole('button', { name: 'Show the eyes', exact: true })
        .boundingBox();
      if (!dot || dot.x < 1500) throw new Error('The restore dot is not in the gutter');
      if (await page.locator('.lia-eyes-widget [data-character]').count())
        throw new Error('The companion was not hidden');
    } else if (floatingCompanionMinimized) {
      await page.locator('.lia-eyes-widget').hover();
      await page.getByRole('button', { name: 'Hide the eyes', exact: true }).click();
      if (await page.locator('.lia-eyes-widget [data-character]').count())
        throw new Error('The companion was not minimized');
      // The restore dot stays where the companion was placed, which can sit on this
      // view's text: carry it, as a person would, into the free right-hand gutter.
      const dot = page.getByRole('button', { name: 'Show the eyes', exact: true });
      const from = await dot.boundingBox();
      if (!from) throw new Error('The restore dot is not drawn');
      await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2);
      await page.mouse.down();
      await page.mouse.move(1590, 720, { steps: 16 });
      await page.mouse.up();
      const to = await dot.boundingBox();
      if (!to || to.x < 1500) throw new Error('The restore dot did not move to the gutter');
      if (await page.locator('.lia-eyes-widget [data-character]').count())
        throw new Error('Moving the restore dot showed the companion again');
    }
    await page.mouse.move(800, 440);
    await page.evaluate(() => {
      for (const image of document.images) image.loading = 'eager';
    });
    await page.waitForFunction(
      () =>
        [...document.images]
          .filter(image => image.getBoundingClientRect().height > 0)
          .every(image => image.complete && image.naturalWidth > 0),
      undefined,
      { timeout: 20000 }
    );
    await page.evaluate(async () => {
      await Promise.all(
        [...document.images].filter(image => image.naturalWidth > 0).map(image => image.decode())
      );
    });
    await page.waitForTimeout(500);
    // A real pointer movement renews the bounded native parallax and paints
    // the body immediately before capture; no DOM or renderer is substituted.
    await page.mouse.move(804, 442, { steps: 3 });
    await page.waitForTimeout(180);
    const text = await page.locator('body').innerText();
    const emails = text.match(/[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}/g) ?? [];
    if (emails.some(email => !/@example\.(test|com|org|net)$/.test(email)))
      throw new Error(`Non-demo email in ${name}`);
    if (/\bsk-[\w-]{16,}|\bAIza[\w-]{20,}/.test(text))
      throw new Error(`Credential-like text in ${name}`);
    if (
      /Something went wrong(?:\.|$| while)|Error in (?:chat|dashboard)|Failed to load|\bNaN\b|\b(?:settings|capabilities)\.[\w.]+/m.test(
        text
      )
    )
      throw new Error(`Broken capture ${name}`);
    const avatar = await page.evaluate(() => {
      const preferences = JSON.parse(localStorage.getItem('lia_eyes_widget_prefs') ?? 'null');
      const maleCookie = document.cookie
        .split(';')
        .some(cookie => cookie.trim() === 'lia_gender=male');
      const visible = [...document.querySelectorAll<HTMLElement>('[data-style]')].filter(
        element => {
          // A hybrid's native facial rig is nested inside the selected character.
          // Count and validate the character once, rather than its internal skin.
          if (element.parentElement?.closest('[data-character]')) return false;
          const rect = element.getBoundingClientRect();
          const style = getComputedStyle(element);
          return (
            rect.width > 0 &&
            rect.height > 0 &&
            rect.bottom > 0 &&
            rect.top < innerHeight &&
            rect.right > 0 &&
            rect.left < innerWidth &&
            style.visibility !== 'hidden' &&
            style.display !== 'none'
          );
        }
      );
      return {
        preference: preferences?.state?.style,
        size: preferences?.state?.size,
        maleCookie,
        visible: visible.map(element => {
          const head = element.querySelector<HTMLElement>('.lia-head') ?? element;
          const bounds = head.getBoundingClientRect();
          return {
            style: element.dataset.style,
            character: element.dataset.character,
            variant: element.dataset.spiritCompanion,
            renderer: element.dataset.renderer,
            rigVariant:
              element.querySelector<HTMLElement>('[data-avatar-variant]')?.dataset.avatarVariant,
            bodyAsset: element.style.getPropertyValue('--spirit-body-url'),
            presentation: {
              visible:
                bounds.width > 1 &&
                bounds.height > 1 &&
                bounds.bottom > 0 &&
                bounds.top < innerHeight &&
                bounds.right > 0 &&
                bounds.left < innerWidth &&
                head.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true }),
              bounds: { x: bounds.x, y: bounds.y, width: bounds.width, height: bounds.height },
            },
          };
        }),
      };
    });
    if (
      !floatingCompanionMinimized &&
      (avatar.preference !== 'bip' ||
        avatar.size !== 'xl' ||
        !avatar.maleCookie ||
        !avatar.visible.some(item => item.presentation.visible) ||
        avatar.visible.some(
          item =>
            item.style !== 'bip' ||
            item.character !== 'bip' ||
            item.variant !== 'male' ||
            item.renderer !== 'hybrid' ||
            item.rigVariant !== 'male' ||
            !item.bodyAsset.includes('/avatars/bip/v1/male/body.webp')
        ))
    )
      throw new Error(`Wrong avatar in ${name}: ${JSON.stringify(avatar)}`);
    if (unexpected.length || errors.length)
      throw new Error(JSON.stringify({ name, unexpected, errors }));
    // The shared measure: the companion on free ground, the flagship elements on screen, the
    // screen filled (`shot-quality.ts`).
    const spec = input.specs[name];
    if (!spec) throw new Error(`No shot spec for ${name}`);
    if (!floatingCompanionMinimized)
      placements[name] = await place(page, spec, assess, { measureOnly: input.measureOnly });
    await page.mouse.move(2, 2);
    // A click outside releases a hovered control's tooltip, but would close an open dialog,
    // which is what such a shot exists to show (the memory's edit form).
    if (!(await page.getByRole('dialog').filter({ visible: true }).count()))
      await page.mouse.click(2, 74);
    await page.waitForTimeout(400);
    await page.getByRole('tooltip').waitFor({ state: 'hidden' });
    const quality = await assess(page, spec);
    if (
      quality.covered.length ||
      quality.veiled ||
      quality.missing.length ||
      quality.fill < spec.minFill
    ) {
      if (!input.measureOnly)
        throw new Error(`Shot quality failed for ${name}: ${JSON.stringify(quality)}`);
      qualityIssues.push({ name, quality });
    }
    await page.screenshot({
      path: `${input.output}/${name}.png`,
      animations: 'disabled',
      caret: 'hide',
      timeout: 20000,
    });
    // DOM visibility does not certify a painted body in the PNG. Human image
    // review remains required; keep this measurement explicitly named as such.
    captures.push({
      name,
      floatingCompanionMinimized,
      route: new URL(page.url()).pathname + new URL(page.url()).search,
      viewport: page.viewportSize(),
      exercised,
      illustrated,
      emails,
      avatarDomBoundsInViewport: avatar.visible.filter(item => item.presentation.visible).length,
      avatarPresentation: avatar.visible.map(item => item.presentation),
      quality,
    });
  };
  const setMessages = async (body: ReturnType<typeof proofMessages>) => {
    await page.route('**/api/v1/conversations/me/messages*', route =>
      route.fulfill({ json: body })
    );
  };

  await setMessages(input.messages);
  await page.setViewportSize({ width: 1600, height: 1600 });
  await ready('/en/dashboard/chat', 'Atlas launch review · today at 10:00');
  await page.mouse.move(400, 500);
  await page.mouse.wheel(0, -2400);
  await page.locator('.lia-card.lia-file').waitFor({ state: 'visible' });
  await page.locator('.lia-card.lia-email').waitFor({ state: 'visible' });
  await save(
    'dossier',
    [
      'real chat route, native HtmlRenderer.render_multi output for one FileItem and one EmailCard; compact synthesis and active-space indicator',
    ],
    [
      'fictional cross-source comparison and complete source payloads; calendar is synthesis context, its native EventCards are illustrated in the public agenda campaign; no inference, document fetch, email lookup or calendar query performed',
    ]
  );

  await page.setViewportSize({ width: 1600, height: 1100 });

  await setMessages(input.approvalMessages);
  // The person hid the eyes before the decision arrived: once shown, the decision lifts the
  // chat's frosted panel above the companion, which no gesture can then reach.
  await page.evaluate(() => sessionStorage.setItem('capture-companion-hidden', '1'));
  await page.route('**/api/v1/agents/hitl/pending', route =>
    route.fulfill({ json: input.pending })
  );
  await ready('/en/dashboard/chat', 'Draft · to Studio North');
  await page.getByRole('button', { name: 'Confirm', exact: true }).waitFor({ state: 'visible' });
  await save(
    'approval',
    ['pending interrupt rehydration and real HITL draft preview, confirm/edit/cancel controls'],
    ['draft contents; no decision submitted, no email sent']
  );
  await page.route('**/api/v1/agents/hitl/pending', route => route.fulfill({ json: null }));
  await page.evaluate(() => sessionStorage.removeItem('capture-companion-hidden'));

  await ready(`/en/dashboard/spaces/${input.spaceId}`, 'Project Atlas');
  await page.getByText('Launch plan.pdf', { exact: true }).waitFor({ state: 'visible' });
  await save(
    'knowledge',
    ['real space detail, source lists and indexed-document rows'],
    ['document contents, completed synchronization and embedding costs; no indexing performed']
  );

  await setMessages(input.skillMessages);
  await ready('/en/dashboard/chat', 'Weekend in Lyon · 2 travellers, 2 nights');
  await page.waitForTimeout(700);
  // A real scroll cancels chat follow-to-bottom; iframe click auto-scrolling
  // can otherwise place its category controls beneath the sticky chat header.
  await page.mouse.move(220, 400);
  await page.mouse.wheel(0, -2400);
  await page.waitForTimeout(300);
  const skill = page.frameLocator('iframe.lia-skill-app-widget__iframe');
  await skill
    .getByRole('heading', { name: 'A weekend in Lyon', exact: true })
    .waitFor({ state: 'visible' });
  const budget = skill.locator('#budget');
  if ((await budget.inputValue()) !== '760')
    throw new Error('The real skill script must start at its declared budget');
  for (let index = 0; index < 7; index++) await budget.press('ArrowRight');
  await skill.locator('#margin').getByText('€316', { exact: true }).waitFor({ state: 'visible' });
  await page.mouse.move(220, 400);
  await page.mouse.wheel(0, -2400);
  await page.waitForTimeout(300);
  await page
    .getByText(
      'Create a visual budget studio for a weekend in Lyon: two travellers, two nights, and a budget I can adjust.',
      { exact: true }
    )
    .waitFor({ state: 'visible' });
  await save(
    'skill',
    [
      'real user-skill SkillAppWidget iframe; locally executed Python generator and its emitted title/HTML/aspect ratio; seven native range-key increments from €760 to €900; €584 total and €316 remaining; chat scrolled to the request',
    ],
    [
      'assistant introduction and estimated travel costs are fictional; no installed system skill, booking lookup, model or provider call',
    ]
  );

  await ready('/en/dashboard/settings?section=memories', 'Long-term Memory');
  const preferences = page.getByRole('button', { name: /Preferences \(/ });
  if (await preferences.count()) await preferences.first().click();
  await page.getByRole('button', { name: 'Edit', exact: true }).first().click();
  const edit = page.getByRole('dialog', { name: 'Edit memory' });
  await edit.waitFor({ state: 'visible' });
  await edit
    .getByLabel('Content', { exact: true })
    .fill('I prefer concise answers, with sources and a practical next step.');
  await save(
    'memory',
    ['real memory list, opening its edit dialog and editing the content field'],
    ['existing remembered preferences and metadata; changes not saved']
  );
  await page.keyboard.press('Escape');

  await ready('/en/dashboard/settings?section=admin-usage-limits', 'Limits');
  await page.getByText('morgan@example.test', { exact: true }).waitFor({ state: 'visible' });
  await save(
    'administration',
    ['real administration section, instance ceiling and three users’ quota gauges'],
    ['all usage, account and budget values are fictional; no quota saved']
  );

  await page.setViewportSize({ width: 1600, height: 1700 });
  await ready('/en/dashboard/relations', 'Morgan Demo');
  await page
    .getByRole('button', { name: /Morgan Demo/ })
    .filter({ hasText: 'Morgan Demo' })
    .first()
    .click();
  await page
    .getByText('Monday’s review has one unresolved point: the supplier date.', { exact: true })
    .waitFor({ state: 'visible' });
  await page.getByRole('button', { name: /^Commitments/ }).click();
  await page.getByRole('button', { name: /^Emails/ }).click();
  await page
    .getByText('Confirm the supplier delivery date', { exact: false })
    .waitFor({ state: 'visible' });
  // Keep the whole dated debrief and both commitments together. Native
  // scrollIntoView centers a row and loses the debrief above it.
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }));
  const lastCommitment = await page
    .getByText('Morgan will send the launch checklist', { exact: false })
    .first()
    .boundingBox();
  if (!lastCommitment || lastCommitment.y < 64 || lastCommitment.y + lastCommitment.height > 1700)
    throw new Error('Relations commitments must be readable in the capture');
  await save(
    'relations',
    [
      'real Relations overview and person detail; opening commitments and exchanged-email sections; real debrief, scope and contact/peer affordances',
    ],
    [
      'all identity, relationship context, commitments, messages and debrief are fictional; no connector lookup, inference, call or relay',
    ]
  );

  await page.setViewportSize({ width: 1600, height: 1100 });
  await ready(
    `/en/dashboard/meetings/${input.meetingId}`,
    'Atlas launch review · decisions and next steps'
  );
  await page
    .getByText('Actions · owner and due date', { exact: true })
    .waitFor({ state: 'visible' });
  await save(
    'meetings',
    [
      'real ready-meeting route, participants, structured decisions/actions, edit/export/reformat affordances',
    ],
    [
      'report, transcript availability, local engine, indexing and cost metadata are fictional; no audio recording, transcription, synthesis, export or email',
    ]
  );

  await ready('/en/dashboard/radio', 'Your day and the world');
  await page.getByRole('button', { name: 'Start the radio', exact: true }).last().click();
  await page
    .getByRole('heading', { name: 'Your morning, with the sources beside you', exact: true })
    .waitFor({ state: 'visible' });
  await page.getByRole('button', { name: 'Pause', exact: true }).click();
  await page
    .getByText('Demo Daily · Repairing everyday devices', { exact: false })
    .first()
    .waitFor({ state: 'visible' });
  await save(
    'radio',
    [
      'real radio start and pause controls, programme player, transcript, per-line sources, next programme and cited-article list; only a local silent WAV was decoded',
    ],
    [
      'programme, sources, articles and cost estimates are fictional; no news verification, voice generation, personal-data fetch or provider access',
    ]
  );
  await page.getByRole('button', { name: 'Stop the radio', exact: true }).first().click();

  await page.setViewportSize({ width: 1600, height: 1400 });
  await setMessages(input.geographicMessages.places);
  await ready('/en/dashboard/chat', 'Near Place Bellecour');
  await page.locator('.lia-card.lia-place').getByText('Opening hours', { exact: true }).click();
  await page.locator('.lia-card.lia-place').getByText('Accessibility', { exact: true }).click();
  await page.locator('.lia-card.lia-place').getByText('Payment', { exact: true }).click();
  await page.mouse.move(400, 500);
  await page.mouse.wheel(0, -2400);
  await page
    .locator('.lia-card.lia-place')
    .first()
    .getByText('Café des Rives · demo', { exact: true })
    .waitFor({ state: 'visible' });
  await save(
    'places',
    [
      'real chat HTML-and-cards renderer; one complete PlaceCard output with type, rating, price, address, opening status; native opening-hours disclosure expanded, plus populated accessibility and payment sections',
    ],
    [
      'one fictional venue name, rating, schedule and services; no second hidden venue, Google Places query, call or booking',
    ]
  );

  // At this real desktop width the native map hero keeps the complete
  // recorded 1280x600 image below its 400px cap, including Google's attribution.
  await page.setViewportSize({ width: 1100, height: 1100 });
  await setMessages(input.geographicMessages.maps);
  await ready('/en/dashboard/chat', 'Let’s meet at');
  await page.mouse.move(400, 500);
  await page.mouse.wheel(0, -2400);
  await page.locator('.lia-route__map-image').waitFor({ state: 'visible' });
  await save(
    'maps',
    [
      'real LocationCard output in the chat; native Google static-map proxy fulfilled from the recorded, unmodified local Google PNG; address, city, country and coordinates',
    ],
    [
      'public landmark rather than current device location; no account GPS, geocoding or Google request during browser capture',
    ]
  );

  await page.setViewportSize({ width: 1100, height: 1300 });
  await setMessages(input.geographicMessages.routes);
  await ready('/en/dashboard/chat', 'On foot · Bellecour to Part-Dieu');
  await page.mouse.move(400, 500);
  await page.mouse.wheel(0, -2400);
  await page.locator('.lia-card.lia-route .lia-collapsible').first().waitFor({ state: 'visible' });
  await save(
    'routes',
    [
      'real RouteCard output, local unmodified Google map, received 2.685 km / 38 min walking route, endpoints and native Open in Maps action; 17 received steps remain natively folded for a compact readable preview',
    ],
    [
      'public Bellecour-to-Part-Dieu geographical fixture recorded separately; complete steps remain in the fixture; no live navigation, current travel condition claim or Google request during browser capture',
    ]
  );

  return {
    fixtureTime: input.time,
    locale: 'en',
    theme: 'light',
    viewport: { width: 1600, height: 1100 },
    avatar: {
      style: 'bip',
      size: 'xl',
      variant: 'male',
      bodyAsset: '/avatars/bip/v1/male/body.webp',
      reducedMotion: false,
      preferences:
        'Real maximum XL preference through isolated browser localStorage and male cookie. Real mouse moves toward the screen centre renew native cursor gaze. Character, size, hybrid renderer and body asset checked before every capture; each PNG still requires pixel review.',
    },
    captures,
    unexpected,
    errors,
    mockedRequests: [...new Set(reads)],
    placements,
    qualityMode: input.measureOnly ? 'measure' : 'strict',
    qualityIssues,
    names: [
      'dossier',
      'approval',
      'knowledge',
      'skill',
      'memory',
      'administration',
      'relations',
      'meetings',
      'radio',
      'places',
      'maps',
      'routes',
    ],
  };
}

export function createLandingProofCode(
  baseUrl: string,
  output: string,
  skillFrame: Parameters<typeof skillMessages>[0],
  silentAudioPath: string,
  geography: { html: GeographicCardHtml; locationMapPath: string; routeMapPath: string },
  dossierCards: string,
  answers: ComposedAnswers,
  measureOnly = false
): string {
  if (PROOF_NAMES.length !== 12) throw new Error('Twelve app proofs are required');
  const input: CaptureInput = {
    baseUrl,
    output,
    time: PROOF_TIME,
    routes: landingProofRoutes(),
    messages: proofMessages(
      answers['launch-review'] + dossierCards,
      'Prepare this morning’s launch review from my project brief, the supplier’s mail and Friday’s minutes.'
    ),
    approvalMessages: proofMessages(
      answers.approval,
      'Draft a message to Studio North to settle the delivery date. Ask me before sending it.'
    ),
    skillMessages: skillMessages(skillFrame, answers.skill),
    pending: PENDING_APPROVAL,
    spaceId: SPACE_ID,
    meetingId: MEETING_ID,
    radioId: RADIO_ID,
    silentAudioPath,
    geographicMessages: geographicMessages(geography.html, answers),
    locationMapPath: geography.locationMapPath,
    routeMapPath: geography.routeMapPath,
    specs: Object.fromEntries(
      PROOF_NAMES.map(name => {
        const spec = SHOT_SPECS[name];
        if (!spec) throw new Error(`No shot spec for ${name}`);
        return [name, spec];
      })
    ),
    measureOnly,
  };
  return `async (page) => (${capture.toString()})(page, ${JSON.stringify(input)}, ${assessShot.toString()}, ${placeCompanion.toString()})`;
}
