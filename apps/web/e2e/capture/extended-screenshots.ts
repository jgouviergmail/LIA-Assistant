/** Extended campaign: existing routes and controls, fictional data, no business operation. */
import type { Page } from '@playwright/test';
import {
  extendedScreenshotRoutes,
  EXTENDED_NAMES,
  TICKET_ID,
  type ExtendedName,
} from './extended-screenshot-data';
import { MEETING_ID, PROOF_TIME } from './landing-proof-data';
import { MAIL_ANALYSIS_CLASSIFIED_SENDER } from './mail-analysis-screenshot-data';
import { assessShot, placeCompanion, type ShotSpec } from './shot-quality';
import { SHOT_SPECS } from './shot-specs';
import {
  FOCUS_INTENTION,
  MEDIA_FILM_TITLE,
  MEDIA_CINEMA_TITLE,
  THEATRE_TITLE,
  WRITING_DOCUMENT_ID,
  WRITING_PROPOSAL_NOTE,
  WRITING_TITLE,
} from './spaces-screenshot-data';

interface CaptureInput {
  baseUrl: string;
  output: string;
  time: string;
  routes: ReturnType<typeof extendedScreenshotRoutes>;
  copy: Record<string, string>;
  ticketId: string;
  meetingId: string;
  /** The v6.0.0 spaces' names on screen: the capture body runs serialized, without imports. */
  spaces: {
    writingId: string;
    writingTitle: string;
    proposalNote: string;
    mediaFilmTitle: string;
    mediaCinemaTitle: string;
    /** Base64 PNG stills the Media pictures are answered with. */
    mediaPictures: string[];
    theatreTitle: string;
    focusIntention: string;
  };
  /** The inbox analysis' sender whose rule the classify capture shows. */
  mailAnalysis: { classifiedSender: string };
  /** What each shot must hold (`shot-specs.ts`), checked before it is saved. */
  specs: Record<string, ShotSpec>;
  /** A calibration run: a shot that misses its spec is recorded, never published. */
  measureOnly: boolean;
  onlyNames?: ExtendedName[];
}

async function capture(
  page: Page,
  input: CaptureInput,
  assess: typeof assessShot,
  place: typeof placeCompanion
) {
  const errors: string[] = [];
  const unexpected: string[] = [];
  const requests: string[] = [];
  const origin = new URL(input.baseUrl).origin;
  const captures: {
    name: string;
    route: string;
    exercised: string[];
    illustrated: string[];
    emails: string[];
    avatarDomBoundsInViewport: number;
    quality: Awaited<ReturnType<typeof assessShot>>;
    avatar: unknown;
  }[] = [];
  const qualityIssues: (Awaited<ReturnType<typeof assessShot>> & {
    name: string;
    minFill: number;
  })[] = [];
  /** Where the companion stood before each shot, where it went, and why. */
  const placements: Record<string, unknown> = {};
  page.setDefaultTimeout(20000);
  try {
    page.setDefaultNavigationTimeout(30000);
    page.on('pageerror', error => errors.push(error.stack ?? error.message));
    page.on('console', message => {
      if (message.type() === 'error') errors.push(message.text());
    });
    await page.setViewportSize({ width: 1440, height: 1100 });
    await page.emulateMedia({ reducedMotion: 'no-preference', colorScheme: 'light' });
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
      const pattern = typeof fixture.url === 'string' ? fixture.url : new RegExp(fixture.url.regex);
      await page.route(pattern, route => {
        requests.push(`${route.request().method()} ${new URL(route.request().url()).pathname}`);
        return route.fulfill(
          fixture.status === 204
            ? { status: 204, body: '' }
            : { status: fixture.status ?? 200, contentType: 'application/json', json: fixture.json }
        );
      });
    }
    await page.route('**/api/v1/notifications/stream', () => undefined);
    await page.route('**/api/v1/workbench/contacts/photo?*', route =>
      route.fulfill({
        contentType: 'image/svg+xml',
        body: '<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="0 0 128 128"><rect width="128" height="128" rx="64" fill="#e2e8f0"/><text x="64" y="80" text-anchor="middle" font-family="sans-serif" font-size="44" fill="#334155">MD</text></svg>',
      })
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
        value: 'fictional-extended-capture',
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
            throw new DOMException('Disabled for public capture', 'NotAllowedError');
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
        localStorage.setItem(
          'lia_eyes_widget_prefs',
          JSON.stringify({
            state: {
              visible: true,
              style: 'bip',
              // The size the next shot declares, chosen by `companionSize` before navigating.
              size: sessionStorage.getItem('capture-companion-size') ?? 'xl',
              position: { xPct: 86, yPct: 65 },
              landingPosition: null,
            },
            version: 0,
          })
        );
      },
      { time: input.time }
    );

    /** The companion size the next pages open with (its shot's spec checks it at save). */
    const companionSize = async (size: 'sm' | 'md' | 'lg' | 'xl') => {
      await page.evaluate(value => sessionStorage.setItem('capture-companion-size', value), size);
    };
    const ready = async (path: string, content: string) => {
      await page.goto(`${input.baseUrl}${path}`, { waitUntil: 'domcontentloaded' });
      await page
        .getByText(content, { exact: false })
        .filter({ visible: true })
        .first()
        .waitFor({ timeout: 60000 });
      await page.evaluate(() => document.fonts.ready);
      await page
        .locator(
          '.lia-eyes-widget [data-character="bip"][data-spirit-companion="male"][data-renderer="hybrid"]'
        )
        .waitFor({ state: 'visible' });
    };
    const openButton = async (name: string, exact = true) => {
      const section = page.locator('[id^="settings-section-"]');
      const scope = (await section.count()) ? section : page;
      const control = scope.getByRole('button', { name, exact }).filter({ visible: true }).first();
      await control.waitFor({ state: 'visible' });
      if ((await control.getAttribute('aria-expanded')) !== 'true') await control.click();
    };
    const openDetails = async (name: string) => {
      const summary = page.locator('summary').filter({ hasText: name }).first();
      await summary.waitFor({ state: 'visible' });
      if (!(await summary.locator('..').evaluate(node => (node as HTMLDetailsElement).open)))
        await summary.click();
    };
    /** Scrolls a title to the top of the frame, `offset` pixels under the window's edge. */
    const position = async (text: string, offset = 125) => {
      await page.waitForTimeout(350);
      const section = page.locator('[id^="settings-section-"]');
      const local = section.getByText(text, { exact: true }).filter({ visible: true });
      const target = (await local.count())
        ? local.first()
        : page.getByText(text, { exact: true }).filter({ visible: true }).first();
      await target.evaluate(
        (element, gap) =>
          window.scrollTo({
            top: Math.max(0, element.getBoundingClientRect().top + window.scrollY - gap),
            behavior: 'instant',
          }),
        offset
      );
    };
    const placeAvatar = async (name: ExtendedName, reopen?: () => Promise<void>) => {
      const spec = input.specs[name];
      if (!spec) throw new Error(`No shot spec for ${name}`);
      const placement = await place(page, spec, assess, {
        reopen,
        measureOnly: input.measureOnly,
      });
      placements[name] = placement;
      return placement;
    };
    const save = async (
      name: ExtendedName,
      exercised: string[],
      illustrated: string[] = [],
      /** Opens again the menu or dialog the shot shows, after the companion moved. */
      reopen?: () => Promise<void>
    ) => {
      // A targeted run replays every flow (a shot often starts from the state the previous one
      // left) and keeps only the shots it was asked for.
      if (input.onlyNames && !input.onlyNames.includes(name)) return;
      await page.evaluate(() => {
        for (const image of document.images) image.loading = 'eager';
      });
      // A picture is an image that asks for a source: CodeMirror's `img.cm-widgetBuffer`
      // spacers ask for none and can never load.
      await page
        .waitForFunction(() =>
          [...document.images]
            .filter(image => image.hasAttribute('src') || image.hasAttribute('srcset'))
            .filter(image => image.getBoundingClientRect().height > 0)
            .every(image => image.complete && image.naturalWidth > 0)
        )
        .catch(async (error: unknown) => {
          // Say which picture never arrived, rather than a bare timeout.
          const pending = await page.evaluate(() =>
            [...document.images]
              .filter(image => image.hasAttribute('src') || image.hasAttribute('srcset'))
              .filter(image => image.getBoundingClientRect().height > 0)
              .filter(image => !(image.complete && image.naturalWidth > 0))
              .map(image => image.currentSrc || image.src)
          );
          throw new Error(`Images never loaded in ${name}: ${JSON.stringify(pending)}`, {
            cause: error,
          });
        });
      await page.evaluate(async () => {
        await Promise.all(
          [...document.images].filter(image => image.naturalWidth > 0).map(image => image.decode())
        );
      });
      await page.waitForTimeout(500);
      const placement = await placeAvatar(name, reopen);
      const head = page.locator(
        '.lia-eyes-widget [data-character="bip"][data-spirit-companion="male"] .lia-head'
      );
      const headBox = await head.boundingBox();
      const viewport = page.viewportSize();
      if (!headBox || !viewport) throw new Error(`Missing XL BIP in ${name}`);
      // A companion centred under the page looks ahead: the screen's centre is above it.
      // A companion standing under the screen's centre looks ahead: the centre is above it.
      const nearCentre =
        Math.abs(headBox.x + headBox.width / 2 - viewport.width / 2) < viewport.width * 0.15;
      const towardCentre = !nearCentre;
      const pointer = towardCentre
        ? { x: viewport.width * 0.5, y: viewport.height * 0.46 }
        : { x: headBox.x + headBox.width / 2, y: Math.max(90, headBox.y - 70) };
      // A layer the shot opened again around the companion's move keeps the pointer where its
      // own step left it, as part of the scene (a menu's first choice): steering the gaze from
      // there would hover whatever lies under that point, a row's hover card included (menus
      // are non-modal).
      if (!placement.reopened) {
        await page.mouse.move(pointer.x - 50, pointer.y + 20, { steps: 6 });
        await page.mouse.move(pointer.x, pointer.y, { steps: 12 });
      }
      await page.waitForTimeout(650);
      const text = await page.locator('body').innerText();
      const emails = text.match(/[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}/g) ?? [];
      if (emails.some(email => !/@example\.(test|com|org|net)$/.test(email)))
        throw new Error(`Non-demo email in ${name}`);
      if (/\bsk-[\w-]{16,}|\bAIza[\w-]{20,}/.test(text))
        throw new Error(`Credential-like text in ${name}`);
      if (
        /Something went wrong(?:\.|$| while)|Error in (?:chat|dashboard)|Failed to load|No index yet|No evidence yet|\bNaN\b|\b(?:settings|capabilities|psyche)\.[\w.]+/m.test(
          text
        )
      )
        throw new Error(`Broken or untranslated capture ${name}`);
      const avatar = await page.evaluate(() => {
        const root = document.querySelector<HTMLElement>(
          '.lia-eyes-widget [data-character="bip"][data-spirit-companion="male"]'
        );
        const rig = root?.querySelector<HTMLElement>('.lia-eyes');
        const body = root?.querySelector<HTMLElement>('.lia-head');
        const rect = body?.getBoundingClientRect();
        const style = rig ? getComputedStyle(rig) : null;
        return {
          size: JSON.parse(localStorage.getItem('lia_eyes_widget_prefs') ?? 'null')?.state?.size,
          fontSize: style?.fontSize,
          gazeX: Number(style?.getPropertyValue('--rig-gaze-x') || 0),
          gazeY: Number(style?.getPropertyValue('--rig-gaze-y') || 0),
          asset: root?.style.getPropertyValue('--spirit-body-url'),
          visible: !!body?.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true }),
          bounds: rect
            ? {
                x: rect.x,
                y: rect.y,
                width: rect.width,
                height: rect.height,
                right: rect.right,
                bottom: rect.bottom,
              }
            : null,
        };
      });
      const declared = input.specs[name].companion;
      const fontSize = { sm: 20, md: 30, lg: 44, xl: 64 }[declared];
      if (
        avatar.size !== declared ||
        avatar.fontSize !== `${fontSize}px` ||
        !avatar.visible ||
        !avatar.bounds ||
        // The BIP figure is some 2.2 em on each side.
        avatar.bounds.width < fontSize * 1.5 ||
        avatar.bounds.height < fontSize * 1.5 ||
        avatar.bounds.x < 0 ||
        avatar.bounds.y < 0 ||
        avatar.bounds.right > viewport.width ||
        avatar.bounds.bottom > viewport.height ||
        !avatar.asset?.includes('/bip/v1/male/body.webp')
      )
        throw new Error(`Wrong or clipped BIP in ${name}: ${JSON.stringify(avatar)}`);
      if (
        towardCentre &&
        (Math.abs(avatar.gazeX) < 0.08 ||
          Math.sign(avatar.gazeX) !== Math.sign(pointer.x - headBox.x - headBox.width / 2))
      )
        throw new Error(
          `BIP did not follow the centre pointer in ${name}: ${JSON.stringify(avatar)}`
        );
      const theme = await page.evaluate(() => ({
        dark: document.documentElement.classList.contains('dark'),
        language: document.documentElement.lang,
        body: document.body.scrollWidth,
        viewport: innerWidth,
      }));
      const spec = input.specs[name];
      if (!spec) throw new Error(`No shot spec for ${name}`);
      const frame = page.viewportSize();
      if (!frame || frame.width !== spec.width || frame.height !== spec.height)
        throw new Error(`Wrong frame for ${name}: ${JSON.stringify(frame)}`);
      if (
        theme.dark !== (spec.theme === 'dark') ||
        !theme.language.startsWith('en') ||
        theme.body > theme.viewport + 1
      )
        throw new Error(`Wrong theme, language or overflow in ${name}: ${JSON.stringify(theme)}`);
      if (errors.length || unexpected.length)
        throw new Error(JSON.stringify({ name, errors, unexpected }));
      // Its flagship elements on screen, a screen filled with the page, a companion covering none.
      const quality = await assess(page, spec);
      if (
        quality.covered.length ||
        quality.veiled ||
        quality.missing.length ||
        quality.fill < spec.minFill
      ) {
        if (!input.measureOnly)
          throw new Error(`Shot quality failed for ${name}: ${JSON.stringify(quality)}`);
        qualityIssues.push({ name, ...quality, minFill: spec.minFill });
      }
      await page.screenshot({
        path: `${input.output}/${name}.png`,
        animations: 'allow',
        caret: 'hide',
        timeout: 20000,
      });
      captures.push({
        name,
        route: new URL(page.url()).pathname + new URL(page.url()).search,
        exercised,
        illustrated: [
          'All account, activity and content values are fictional examples; no model, connector or backend operation ran.',
          ...illustrated,
        ],
        emails,
        avatarDomBoundsInViewport: 1,
        quality,
        avatar: {
          ...avatar,
          requestedGaze: towardCentre ? 'toward-screen-centre' : 'forward',
          pointer,
        },
      });
    };

    {
      await page.setViewportSize({ width: 1440, height: 1100 });
      await ready(
        '/en/dashboard/tools/mail?id=capture-mail-0',
        'Atlas launch — decisions for Monday'
      );
      const reader = page.getByRole('article', { name: 'Atlas launch — decisions for Monday' });
      await reader.getByText('The prototype passed Friday', { exact: false }).waitFor();
      await save('tools', [
        'native mailbox, eight fictional messages, thread reader, labels and two attachments',
      ]);
      // One search across the tools (Ctrl+K): what the words find in each of them.
      const searchDialog = page.getByRole('dialog', {
        name: input.copy['workbench.search.title'],
        exact: true,
      });
      const searchTools = async () => {
        await page
          .getByRole('button', { name: input.copy['workbench.search.open'], exact: true })
          .click();
        await searchDialog.waitFor();
        const words = searchDialog.getByRole('searchbox', {
          name: input.copy['workbench.search.label'],
        });
        await words.fill('Atlas delivery');
        // Enter asks: the search has no button of its own (owner, 2026-12-05).
        await words.press('Enter');
        await searchDialog.getByText('Supplier proposal.pdf', { exact: true }).waitFor();
      };
      await searchTools();
      await save(
        'tools-search',
        ['native search across the tools: mail, calendar, contacts and files found at once'],
        ['every hit is fictional; no provider was searched'],
        searchTools
      );
      await page.keyboard.press('Escape');
      await searchDialog.waitFor({ state: 'hidden' });
      // Every tool shows its own « Ask LIA » list, opened through its real button: the yellow
      // stars a click offers on what is open (owner review 2026-11-28).
      const askLia = async () => {
        await page
          .getByRole('button', { name: input.copy['workbench.ask.label'], exact: true })
          .filter({ visible: true })
          .first()
          .click();
        await page.getByRole('menu').waitFor();
      };
      await askLia();
      await save(
        'tools-mail-ask',
        [
          'native « Ask LIA » list of the open message, opened through its real button; no action submitted',
        ],
        [],
        askLia
      );
      await page
        .getByRole('menuitem', { name: input.copy['workbench.assist.mail.summary'], exact: true })
        .click();
      await reader.getByRole('region', { name: 'Summary' }).waitFor();
      await save(
        'tools-mail-assist',
        ['native summary action and result panel, key points, proposed actions and cost'],
        ['summary response and cost are fictional; no model called']
      );
      // The inbox analysis (ADR-399): its folded bar opened, then its whole table.
      await ready('/en/dashboard/tools/mail', 'Atlas launch — decisions for Monday');
      // Its folded bar is named « LIA, inbox analysis: <counts> »; the names are the locale's.
      await page
        .getByRole('button', { name: `${input.copy['workbench.mail.analysis.heading_name']}:` })
        .click();
      await page
        .getByRole('button', { name: input.copy['workbench.mail.analysis.expand'], exact: true })
        .click();
      await page.getByText('Northwind Energy', { exact: true }).first().waitFor();
      await save(
        'tools-mail-analysis',
        [
          'native inbox analysis panel: six categories with their counts, what to look at first, a deadline, an answer given, a calendar conflict, proposals, the billing table and the unneeded mails',
        ],
        ['every analysed mail, figure and cost is fictional; no model or mailbox was read']
      );
      const sender = input.mailAnalysis.classifiedSender;
      const classify = page.getByRole('dialog', {
        name: input.copy['workbench.mail.analysis.correct.title'],
        exact: true,
      });
      const classifySender = async () => {
        await page
          .getByRole('button', {
            name: input.copy['workbench.mail.analysis.classify_name'].replace('{{sender}}', sender),
            exact: true,
          })
          .first()
          .click();
        await classify.waitFor();
        const unneeded = classify.getByRole('button', {
          name: input.copy['workbench.mail.analysis.categories.noise'],
        });
        if ((await unneeded.getAttribute('aria-current')) === null) await unneeded.click();
        const always = classify.getByRole('switch', {
          name: input.copy['workbench.mail.analysis.correct.remember'].replace(
            '{{sender}}',
            sender
          ),
        });
        if ((await always.getAttribute('aria-checked')) !== 'true') await always.click();
      };
      await classifySender();
      await save(
        'tools-mail-analysis-classify',
        [
          'native classification dialog: the six categories and the rule for every mail of a sender',
        ],
        ['no category was saved'],
        classifySender
      );
      await page.keyboard.press('Escape');
      await classify.waitFor({ state: 'hidden' });
      await page.setViewportSize({ width: 390, height: 844 });
      await companionSize('md');
      await ready('/en/dashboard/tools/mail', 'Studio North');
      await save(
        'tools-mail-analysis-phone',
        ['native inbox analysis on a phone: categories, cards and proposals'],
        ['every analysed mail is fictional; no model or mailbox was read']
      );
      await page.setViewportSize({ width: 1440, height: 1100 });
      await companionSize('xl');
      await ready('/en/dashboard/tools/calendar?cal=atlas&event=capture-event-0', 'Project Atlas');
      await page.getByText('Design review', { exact: true }).first().waitFor();
      await askLia();
      await save(
        'tools-calendar',
        [
          'native weekly calendar, two calendars, eleven appointments, an open appointment and its « Ask LIA » list',
        ],
        [],
        askLia
      );
      await page.keyboard.press('Escape');
      await ready(
        '/en/dashboard/tools/tasks?list=atlas&task=capture-task-0',
        'Confirm the supplier delivery date'
      );
      await askLia();
      await save(
        'tools-tasks',
        ['native task lists, eight dated tasks, an open task and its « Ask LIA » list'],
        [],
        askLia
      );
      await page.keyboard.press('Escape');
      await ready('/en/dashboard/tools/contacts', 'Morgan Demo');
      await page.getByText('Morgan Demo', { exact: true }).first().click();
      await page.getByText('Project coordinator', { exact: false }).waitFor();
      await askLia();
      await save(
        'tools-contacts',
        [
          'native contacts, seven fictional people, two groups, an open card and its « Ask LIA » list',
        ],
        [],
        askLia
      );
      await page.keyboard.press('Escape');
      await ready('/en/dashboard/tools/files', 'Launch checklist.pdf');
      await page.getByText('Launch budget.xlsx', { exact: true }).click();
      await page.getByText('Contingency', { exact: true }).waitFor();
      await askLia();
      await save(
        'tools-files',
        [
          'native Drive browser, two folders, six documents, a spreadsheet preview and its « Ask LIA » list',
        ],
        [],
        askLia
      );
      await page.keyboard.press('Escape');
      await ready('/en/dashboard/tools/lights?room=living', 'TV backlight');
      await askLia();
      await save(
        'tools-lights',
        [
          'native Hue controls, two rooms, four lamps, three scenes and the « Ask LIA » list; no device command',
        ],
        [],
        askLia
      );
      await page.keyboard.press('Escape');
      await ready('/en/dashboard', 'Design review');
      // The quick-access row above the dashboard passes under the header whole.
      await position('My dashboard', 92);
      const eventRow = page
        .locator('li')
        .filter({ has: page.getByText('Design review', { exact: true }) })
        .first();
      const eventMenu = async () => {
        await eventRow
          .getByRole('button', { name: input.copy['dashboard.briefing.actions.more'], exact: true })
          .click();
        await page.getByRole('menu').waitFor();
        // The pointer rests on the first choice, as a person about to pick it.
        await page.getByRole('menuitem').first().hover();
      };
      await eventMenu();
      await save(
        'dashboard-actions',
        [
          'native appointment menu, directions, reminder and preparation actions; no action submitted',
        ],
        [],
        eventMenu
      );
      await page.keyboard.press('Escape');

      // The Weather page (ADR-397): the place's conditions, its next hours, ten days and the
      // official warning in force.
      await page.setViewportSize({ width: 1440, height: 1250 });
      await ready('/en/dashboard/weather', 'Thunderstorm warning');
      await save(
        'weather-page',
        [
          'native Weather page: conditions, twelve measures, the hour-by-hour chart, ten days and an official warning',
        ],
        ['every value and the warning are fictional; no provider was read']
      );
      await page.setViewportSize({ width: 1440, height: 1100 });
      // The Health page: thirty days of steps and heart rate sent by a phone shortcut.
      await ready('/en/dashboard/health', input.copy['healthMetrics.title']);
      await save(
        'health',
        ['native Health page: the daily steps and heart rate charts over thirty days'],
        ['every measure is fictional; nothing was sent by a device']
      );

      await ready(`/en/dashboard/writing/${input.spaces.writingId}`, input.spaces.writingTitle);
      await page
        .getByText(input.copy['writing.proposalHistory'], { exact: true })
        .filter({ visible: true })
        .first()
        .click();
      await page.getByText(input.spaces.proposalNote, { exact: true }).first().waitFor();
      await page.getByRole('region', { name: input.copy['writing.review.region'] }).waitFor();
      await save(
        'writing',
        [
          'native Markdown editor, a pending proposal opened from its history in the reader',
          'removed words struck and added words marked as tracked changes; nothing accepted',
        ],
        ['the proposal and its note are fictional; no model called']
      );
      // A Media picture is one the server composes: answered with the generated still or
      // poster the manifest places at that position.
      await page.route(/\/api\/v1\/media\/images\/demo-\d+(\?.*)?$/, route => {
        const reference = new URL(route.request().url()).pathname.split('demo-').pop();
        const picture = input.spaces.mediaPictures[Number(reference)];
        if (!picture) throw new Error(`No Media picture ${reference}`);
        return route.fulfill({ contentType: 'image/jpeg', body: Buffer.from(picture, 'base64') });
      });
      await ready('/en/dashboard/media', input.spaces.mediaFilmTitle);
      await save(
        'media',
        [
          'native Media page, the evening guide of six channels with their stills',
          'a film of the list marked; the guide source credited',
        ],
        ['programmes are fictional, their stills generated pictures; no guide or TMDB request made']
      );
      await ready('/en/dashboard/media?tab=cinema', input.spaces.mediaCinemaTitle);
      await save(
        'media-cinema',
        [
          'native Media page, the cinema tab: the week’s films with their posters, ratings and genres',
          'a film of the list marked',
        ],
        ['films are fictional, their posters generated pictures; no TMDB request made']
      );
      await ready('/en/dashboard/theatre', input.copy['theatre.review']);
      await page.getByText(input.spaces.theatreTitle, { exact: true }).first().waitFor();
      await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }));
      await save(
        'theatre',
        ['native Theatre page, a finished written rehearsal and its feedback quoting each line'],
        ['the rehearsal, its counterpart and its feedback are fictional; no model called']
      );
      await ready('/en/dashboard/language', input.copy['languageQuarter.catalogue.title']);
      await save(
        'language-quarter',
        ['native Language Quarter, an Italian learner, the venues and three notebook words due'],
        ['the profile and the notebook are fictional; no model called']
      );
      await ready('/en/dashboard/focus', input.spaces.focusIntention);
      await save(
        'focus',
        ['native Focus page, a session under way with twenty minutes left'],
        ['the session is fictional; the clock is the campaign’s fixed instant']
      );
    }

    {
      await ready('/en/dashboard/settings?section=psyche', 'LIA is calm, curious');
      await position(input.copy['psyche.presentation.point']);
      await save('psyche', [
        'real Psyche section, existing summary, mood orbits and PAD instrument',
        'fictional non-empty emotions and relationship state',
      ]);
      await openButton(input.copy['psyche.presentation.evolution']);
      // Tall enough for the chart AND a free corner below it for the companion; the panel
      // above passes under the header whole.
      await page.setViewportSize({ width: 1440, height: 950 });
      await position(input.copy['psyche.presentation.evolution'], 100);
      for (const label of [
        input.copy['psyche.history.chartPad'],
        input.copy['psyche.history.chartEmotions'],
        input.copy['psyche.history.chartRelationship'],
        input.copy['psyche.history.chartDrives'],
        input.copy['psyche.history.chartPad'],
      ]) {
        await page.getByRole('button', { name: label, exact: true }).click();
        await page
          .locator('#settings-section-psyche [role="region"] .recharts-curve')
          .first()
          .waitFor({ state: 'visible' });
      }
      await save('psyche-evolution', [
        'real 7-day evolution controls and populated native SVG history chart; all four chart tabs exercised',
        '24 timestamped snapshots across six days',
      ]);
      await page.setViewportSize({ width: 1440, height: 1100 });

      await ready('/en/dashboard/settings?section=memories', 'Memory');
      // The rules, then the facts under the part their lifetime says: each folds closed.
      await openDetails(input.copy['memories.categories.procedural']);
      await openDetails(input.copy['memories.parts.lasting_title']);
      await openDetails(input.copy['memories.lifetimes.title']);
      await openButton(input.copy['memories.categories.preference'], false);
      await page
        .getByText('Ask for my approval before sending messages or sharing project documents.', {
          exact: true,
        })
        .waitFor({ state: 'visible' });
      await position('Memory');
      await save('memory-library', [
        'real category disclosures, pinned standing instructions and remembered preferences',
        'edit, pin and delete affordances; no memory saved',
      ]);

      // How LIA sees Alex, and the journal it writes it from: the observations unfolded under
      // the portrait, so one picture holds the synthesis and its evidence.
      await page.setViewportSize({ width: 1440, height: 1180 });
      await ready(
        '/en/dashboard/settings?section=journals',
        'Alex prepares decisions before meetings'
      );
      await openButton(input.copy['journals.themes.user_observations'], false);
      await position(input.copy['journals.portraitTitle'], 100);
      await save('portrait', [
        'real compiled-portrait card, full/brief controls and provenance counts',
        'the journal groups beneath it, the observations unfolded with their abstraction levels',
        'correction and consolidation affordances; no model invoked',
      ]);
      await page.setViewportSize({ width: 1440, height: 1100 });

      await ready(
        '/en/dashboard/settings?section=scheduled-actions',
        'Morning sources and priorities'
      );
      await openDetails(input.copy['scheduled_actions.timeline.title']);
      await position(input.copy['scheduled_actions.timeline.title']);
      await save('routine-week', [
        'real weekly schedule with populated weekday chips, run outcomes and condition-routine list',
      ]);
      await page.setViewportSize({ width: 1440, height: 1440 });
      const routineDialog = page.getByRole('dialog');
      const openRoutineStudio = async () => {
        await page
          .getByRole('button', { name: input.copy['scheduled_actions.create'], exact: true })
          .click();
        await routineDialog.locator('#sa-title').fill('Watch Atlas delivery updates');
        await routineDialog
          .locator('#sa-prompt')
          .fill(
            'When a supplier email changes the delivery date, compare it with the project brief and prepare a clarification. Ask me before acting.'
          );
        await routineDialog.locator('#sa-trigger-kind').click();
        await page
          .getByRole('option', {
            name: input.copy['scheduled_actions.studio.kind_condition'],
            exact: true,
          })
          .click();
        await routineDialog.locator('#sa-condition-type').click();
        await page
          .getByRole('option', {
            name: input.copy['scheduled_actions.studio.condition.mail_match'],
            exact: true,
          })
          .click();
        await routineDialog
          .getByLabel(input.copy['scheduled_actions.studio.query_label.mail_match'], {
            exact: true,
          })
          .fill('Atlas delivery');
        await routineDialog.locator('#sa-condition-until').fill('2026-10-23');
        if ((await routineDialog.locator('#sa-approval').getAttribute('aria-checked')) !== 'true')
          await routineDialog.locator('#sa-approval').click();
        await routineDialog.evaluate(element => element.scrollTo({ top: 0 }));
      };
      await openRoutineStudio();
      await save(
        'routine-studio',
        [
          'real routine editor with mail condition, source cadence and approval choice',
          'fields edited locally; routine not saved',
        ],
        [],
        openRoutineStudio
      );
      await page.keyboard.press('Escape');
      await page.setViewportSize({ width: 1440, height: 1100 });

      // The learned habits (ADR-214): the day's rhythm, the streak, the requests LIA learned.
      await page.setViewportSize({ width: 1440, height: 1350 });
      await ready(
        '/en/dashboard/settings?section=habits',
        input.copy['settings.habits.rhythm_title']
      );
      // The hour-by-hour rhythm is the panel's picture: unfolded under the learned requests.
      await openDetails(input.copy['settings.habits.rhythm_title']);
      // The page's own heading passes under the header whole, never cut through a line.
      await position(input.copy['settings.habits.title'], 108);
      await save(
        'habits',
        [
          'native habits panel: hourly rhythm on weekdays and weekends, a streak, four learned requests and two under observation',
        ],
        ['every observation is fictional; nothing was learned from a real account']
      );
      await page.setViewportSize({ width: 1440, height: 1100 });

      // The notifications hub: every family's count, LIA's own initiatives opened.
      await ready(
        '/en/dashboard/notifications',
        input.copy['notifications_hub.sections.proactive.title']
      );
      await openDetails(input.copy['notifications_hub.sections.proactive.title']);
      await page.getByText('Studio North moved the delivery', { exact: false }).waitFor();
      await openDetails(input.copy['notifications_hub.sections.reminders.title']);
      await page.getByText('Charge the camera battery', { exact: false }).waitFor();
      await save(
        'notifications',
        [
          'native notifications hub: each family counted, LIA’s proactive notifications opened with their sources, trigger and the person’s feedback',
        ],
        ['every notification is fictional; nothing was sent']
      );

      // The transparency registers (ADR-263): every act of LIA, its outcome and its origin.
      await ready('/en/dashboard/actions', 'Supplier delivery — updated schedule');
      await save(
        'registers',
        [
          'native action register: two days of acts, each with its outcome, its origin and its approval, and the integrity seal',
        ],
        ['every act is fictional; nothing was done']
      );

      // The circle: the people Alex is connected with, what each side shares, a request.
      await ready(
        '/en/dashboard/settings?section=peer-connections',
        input.copy['settings.peers.title']
      );
      await openDetails(input.copy['settings.peers.requests.title']);
      await page.getByText('Camille Demo', { exact: true }).first().waitFor();
      // One connection opened: what Alex shares with Sam, and what Sam shares back.
      await openButton('Sam Demo', false);
      await page
        .getByText(input.copy['settings.peers.shares.my_title'], { exact: true })
        .first()
        .waitFor();
      // From the request waiting for an answer down to the connections and their shares; the
      // search panel above passes under the header whole.
      await position(input.copy['settings.peers.requests.title'], 100);
      await save(
        'peers',
        [
          'native connections section: a request with its message, three connections and what each side shares',
        ],
        ['every person and share is fictional; nothing was shared']
      );

      // The SMS (ADR-394): two days received on the iPhone, and what LIA handed back to it.
      await ready('/en/dashboard/sms', 'Running ten minutes late for the review');
      await page.getByText(input.copy['sms.state.emailed'], { exact: false }).first().waitFor();
      await save(
        'sms',
        [
          'native SMS archive by day: received messages, a reply written by Alex and a birthday message LIA handed to the iPhone',
        ],
        ['every SMS, number and sender is fictional; nothing was sent']
      );

      // The person's own weather alerts: rules on their places, the authorities' level, and
      // what was notified (today's thunderstorm warning, the one the Weather page shows).
      await page.setViewportSize({ width: 1440, height: 1450 });
      await ready(
        '/en/dashboard/settings?section=weather-alerts',
        input.copy['settings.weather_alerts.rules_title']
      );
      await openDetails(input.copy['settings.weather_alerts.history.title']);
      await page.getByText('Thunderstorm warning: hail', { exact: false }).first().waitFor();
      await position(input.copy['settings.weather_alerts.title'], 108);
      await save(
        'weather-alerts',
        [
          'native weather alerts settings: five rules on the person’s places, the official level, quiet hours and the history of what was notified',
        ],
        ['every rule and notification is fictional; nothing was sent']
      );
      await page.setViewportSize({ width: 1440, height: 1100 });

      await ready('/en/dashboard/workboard', 'Confirm Atlas delivery date');
      await page.setViewportSize({ width: 1440, height: 900 });
      await page.getByTestId('ticket-card').first().waitFor({ state: 'visible' });
      await save('workboard', [
        'real six visible workboard columns with priorities, owners, deadlines and execution states',
      ]);
      await page.setViewportSize({ width: 1440, height: 1100 });
      const dossier = page.getByRole('dialog');
      const openDossier = async () => {
        await ready(`/en/dashboard/workboard/${input.ticketId}`, 'Confirm Atlas delivery date');
        await dossier.waitFor({ state: 'visible' });
        await dossier.evaluate(element => element.scrollTo({ top: 0 }));
      };
      await openDossier();
      await save(
        'workboard-dossier',
        [
          'real ticket detail, three explicit steps, handover controls and spend metadata',
          'no ticket state or comment submitted',
        ],
        [],
        openDossier
      );

      await ready('/en/dashboard/spaces', 'Photography notebook');
      await page.setViewportSize({ width: 1440, height: 820 });
      await save('knowledge-library', [
        'real knowledge-space library, active selection and indexed-document counts',
        'six fictional spaces; no upload or indexing',
      ]);
      await page.setViewportSize({ width: 1440, height: 1100 });

      await ready(`/en/dashboard/meetings/${input.meetingId}`, 'Atlas launch review');
      await page
        .getByRole('button', { name: input.copy['meetings.detail.transcript_show'], exact: true })
        .click();
      await page
        .getByText('The launch scope is agreed. Before Monday’s review', { exact: false })
        .waitFor({ state: 'visible' });
      await position(input.copy['meetings.detail.transcript_title']);
      await save('meeting-transcript', [
        'real transcript toggle and diarized lines with timestamps',
        'transcript data is fictional; no audio recorded or transcribed',
      ]);
      await ready('/en/dashboard/meetings/templates', input.copy['meetings.templates.title']);
      await openButton(input.copy['meetings.templates.category.custom'], false);
      await openButton(input.copy['meetings.templates.category.meeting'], false);
      await openButton(input.copy['meetings.templates.category.transcript'], false);
      await openButton(input.copy['meetings.templates.category.analysis'], false);
      await page.getByText('Atlas decision review', { exact: true }).waitFor({ state: 'visible' });
      // Opening the categories scrolled the page: the shot starts from the page's title.
      await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }));
      await save('meeting-templates', [
        'real template library with custom and built-in formats, categories and section counts',
        'no template generated or duplicated',
      ]);

      await ready(
        '/en/dashboard/settings?section=connectors',
        input.copy['settings.connectors.my_connectors']
      );
      await openButton(input.copy['settings.connectors.connected_google'], false);
      await page
        .locator('#settings-section-connectors')
        .getByText('Google Calendar', { exact: true })
        .first()
        .waitFor({ state: 'visible' });
      await save('connections', [
        'real connected-service group with five Google services and account ownership',
        'fictional OAuth rows; no consent or provider access',
      ]);
      await ready('/en/dashboard/settings?section=skills', input.copy['settings.skills.title']);
      await openDetails(input.copy['settings.skills.admin_section_title']);
      await openDetails(input.copy['settings.skills.user_section_title']);
      await page.getByText('unit-converter', { exact: true }).waitFor({ state: 'visible' });
      await save('skills-library', [
        'real installed-skill gallery, per-skill switches and scripts/dialogue badges',
        'six actual system skills and two fictional user-authored examples; no skill or script invoked',
      ]);

      await ready('/en/dashboard/settings?section=admin-llm-config', 'gpt-4.1-mini');
      await position(input.copy['settings.admin.llmConfig.title']);
      await save('model-routing', [
        'real per-agent configuration rows and provider routing, stored reasoning intent and slot context',
        'fictional configuration, not the instance’s deployed model selection',
      ]);

      // The dashboard's last two sections, from their first title: a frame no taller than they are.
      await page.setViewportSize({ width: 1440, height: 820 });
      await ready('/en/dashboard', 'Design review');
      // Right under the header: the section above leaves no edge in the frame.
      await position(input.copy['dashboard.results.title'], 84);
      await page
        .getByRole('table', {
          name: input.copy['dashboard.statistics.consumption_title'],
          exact: true,
        })
        .waitFor({ state: 'visible' });
      await save('consumption', [
        'real results tiles and consumption table with period/lifetime tokens, cache, API requests and EUR costs',
        'fictional measured amounts, no billing claim about real usage',
      ]);
      await page.setViewportSize({ width: 1440, height: 1100 });
    }

    {
      await page.setViewportSize({ width: 1440, height: 1300 });
      await ready(
        '/en/dashboard/settings?section=eyes-style',
        input.copy['settings.eyes_style.groups.models.title']
      );
      await position(input.copy['settings.eyes_style.title']);
      const avatarGallery = page.locator('#settings-section-eyes-style');
      await avatarGallery
        .getByRole('button', { name: input.copy['eyes.styles.bip.name'], exact: true })
        .waitFor({ state: 'visible' });
      if (
        (await avatarGallery.locator('button[aria-current="true"]').count()) !== 1 ||
        (await avatarGallery
          .getByRole('button', { name: input.copy['eyes.styles.bip.name'], exact: true })
          .getAttribute('aria-current')) !== 'true'
      )
        throw new Error('The real avatar catalogue must show BIP selected');
      const choices = avatarGallery.locator('button[aria-describedby]');
      for (const group of ['models', 'drawn']) {
        const region = avatarGallery.getByRole('region', {
          name: input.copy[`settings.eyes_style.groups.${group}.title`],
          exact: true,
        });
        const count = await region.locator('button[aria-describedby]').count();
        await region
          .getByText(
            input.copy['settings.eyes_style.catalogue_count_other'].replace(
              '{{count}}',
              String(count)
            ),
            { exact: true }
          )
          .waitFor({ state: 'visible' });
      }
      let completeVisibleChoices = 0;
      for (const choice of await choices.all()) {
        const preview = choice.locator('.lia-eyes, [data-renderer="hybrid"]').first();
        await preview.waitFor({ state: 'visible' });
        const bounds = await choice.boundingBox();
        if (bounds && bounds.y >= 65 && bounds.y + bounds.height <= 1300) completeVisibleChoices++;
      }
      if (completeVisibleChoices < 8)
        throw new Error('At least eight complete native style previews must be visible');
      await save('avatar-picker', [
        'real avatar-style catalogue, matching its published count, with at least eight complete native preview cards in view',
        'selected BIP choice, feminine and masculine hybrid variants, current-style panel and maximum XL floating male BIP',
        'appearance read from isolated device-local preferences; no account setting or provider operation changed',
      ]);
    }

    {
      await page.setViewportSize({ width: 1440, height: 1300 });
      await ready('/en/dashboard/meetings', 'Atlas launch review · decisions and next steps');
      await page
        .getByRole('link', { name: 'Atlas checklist · owners and handover', exact: true })
        .waitFor({ state: 'visible' });
      const finalMeeting = await page
        .getByRole('link', { name: 'Atlas checklist · owners and handover', exact: true })
        .locator('xpath=ancestor::li[1]')
        .boundingBox();
      if (!finalMeeting || finalMeeting.y + finalMeeting.height > 1230)
        throw new Error('The final meeting row must be completely visible in the list capture');
      await save('meetings-list', [
        'real chronological meeting list with three complete recordings across two days, native time groups, durations, participant and action counts',
        'ready indexed minutes and one synthesizing job, using current MeetingSummary and MeetingListResponse contracts',
        'record, template and row-selection controls displayed; no recording, synthesis, deletion or provider operation performed',
      ]);
    }
  } catch (error) {
    // The shots taken so far, and where the companion went: what a failure needs to be read.
    throw new Error(
      `${error instanceof Error ? error.message : String(error)}\n### Partial capture\n${JSON.stringify(
        {
          saved: captures.map(capture => ({ name: capture.name, quality: capture.quality })),
          placements,
        }
      )}`
    );
  }

  return {
    fixtureTime: input.time,
    locale: 'en',
    theme: 'light',
    viewport: { width: 1440, height: 1100 },
    avatar: {
      style: 'bip',
      variant: 'male',
      size: 'xl',
      reducedMotion: false,
      direction:
        'Real pointer movement, alternating centre-directed and near-forward views; no rig channel was injected.',
    },
    captures,
    errors,
    unexpected,
    mockedRequests: [...new Set(requests)],
    specs: input.specs,
    placements,
    qualityMode: input.measureOnly ? 'measure' : 'strict',
    qualityIssues,
  };
}

export function createExtendedCaptureCode(
  baseUrl: string,
  output: string,
  copy: Record<string, string>,
  onlyNames?: ExtendedName[],
  measureOnly = false,
  /** What `render_native_cards.py` read from the backend: the builtin minutes templates. */
  generated: {
    meetingTemplates: Parameters<typeof extendedScreenshotRoutes>[0];
    mediaPictures: string[];
  } = {
    meetingTemplates: [],
    mediaPictures: [],
  }
): string {
  if (!generated.meetingTemplates.length)
    throw new Error('Pass the builtin templates native-cards.json holds');
  if (!generated.mediaPictures.length)
    throw new Error('Pass the Media pictures media-stills/manifest.json lists');
  const input: CaptureInput = {
    baseUrl,
    output,
    time: PROOF_TIME,
    routes: extendedScreenshotRoutes(generated.meetingTemplates),
    copy,
    ticketId: TICKET_ID,
    meetingId: MEETING_ID,
    spaces: {
      writingId: WRITING_DOCUMENT_ID,
      writingTitle: WRITING_TITLE,
      proposalNote: WRITING_PROPOSAL_NOTE,
      mediaFilmTitle: MEDIA_FILM_TITLE,
      mediaCinemaTitle: MEDIA_CINEMA_TITLE,
      mediaPictures: generated.mediaPictures,
      theatreTitle: THEATRE_TITLE,
      focusIntention: FOCUS_INTENTION,
    },
    mailAnalysis: { classifiedSender: MAIL_ANALYSIS_CLASSIFIED_SENDER },
    measureOnly,
    specs: Object.fromEntries(
      EXTENDED_NAMES.map(name => {
        const spec = SHOT_SPECS[name];
        if (!spec) throw new Error(`No shot spec for ${name}`);
        return [name, spec];
      })
    ),
    onlyNames,
  };
  if (new Set(EXTENDED_NAMES).size !== EXTENDED_NAMES.length)
    throw new Error('Each extended application scene must have a unique name');
  return `async page => (${capture.toString()})(page, ${JSON.stringify(input)}, ${assessShot.toString()}, ${placeCompanion.toString()})`;
}
