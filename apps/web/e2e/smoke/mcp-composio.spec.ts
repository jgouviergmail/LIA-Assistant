/**
 * Composio in the MCP settings (ADR-413), against the hermetic API.
 *
 * « + MCP Composio » stands first, left of « + Known MCPs », while the person's
 * platform is usable. Its catalogue says, for every app, how it connects and where the
 * person stands with it, with the acts that state allows; connecting one that needs an
 * account leaves for the vendor's page through the one OAuth door; a server's tools are
 * chosen in a picker. Measured at a desktop and two phone widths, light and dark: no
 * horizontal overflow, no axe violation, the keyboard reaches every step. The vendor's
 * logo and Connect Link hosts are served by the test: nothing leaves.
 */
import AxeBuilder from '@axe-core/playwright';
import type { Locator, Page, Route } from '@playwright/test';

import { test, expect } from '../fixtures';
import { appConfig } from '../fixtures/dashboard-shell';
import { keepShot } from '../fixtures/evidence';
import { awaitStyledPage, expectNoOverflow, prepareTheme } from './overflow-report';
import type { UserMCPServer } from '../../src/hooks/useUserMCPServers';
import type { ComposioCataloguePage, ComposioToolkit } from '../../src/lib/composio';

const stamp = '2026-12-09T10:00:00Z';
const gmailServer: UserMCPServer = {
  id: '22222222-2222-4222-8222-2222222222aa',
  name: 'Gmail',
  url: 'https://backend.composio.dev/tool_router/trs_1/mcp',
  plugin_id: null,
  auth_type: 'managed',
  status: 'active',
  is_enabled: true,
  domain_description: 'Send and read mail.',
  timeout_seconds: 30,
  hitl_required: null,
  iterative_mode: false,
  react_expand_iterative: null,
  suspended_tool_choices: 0,
  header_name: null,
  has_credentials: false,
  has_oauth_credentials: false,
  oauth_scopes: null,
  tool_count: 2,
  tools: [],
  last_connected_at: stamp,
  last_error: null,
  created_at: stamp,
  updated_at: stamp,
  managed_by: 'composio',
  managed_item: 'gmail',
  platform_available: true,
  platform_logo: 'https://logos.composio.dev/api/gmail',
};

function kit(over: Partial<ComposioToolkit>): ComposioToolkit {
  return {
    slug: 'app',
    name: 'App',
    description: 'Does things for the person, in the vendor words.',
    logo: null,
    tools_count: 12,
    categories: ['productivity'],
    connection: 'managed',
    state: 'available',
    server_id: null,
    ...over,
  };
}

const KITS: ComposioToolkit[] = [
  kit({
    slug: 'gmail',
    name: 'Gmail',
    description: 'Send, read and organise mail.',
    logo: 'https://logos.composio.dev/api/gmail',
    tools_count: 61,
    categories: ['communication'],
    state: 'connected',
    server_id: gmailServer.id,
  }),
  kit({
    slug: 'slack',
    name: 'Slack',
    logo: 'https://logos.composio.dev/api/slack',
    categories: ['communication'],
  }),
  kit({
    slug: 'hackernews',
    name: 'Hacker News',
    connection: 'none',
    logo: 'https://logos.composio.dev/api/hackernews',
  }),
  kit({ slug: 'spotify', name: 'Spotify', connection: 'setup' }),
  kit({
    slug: 'notion',
    name: 'Notion',
    connection: 'oauth',
    state: 'pending',
    server_id: '33333333-3333-4333-8333-3333333333aa',
  }),
  kit({
    slug: 'dynamics',
    name: 'Microsoft Dynamics 365 Business Central Enterprise Resource Planning',
    connection: 'credentials',
    state: 'disabled',
    server_id: '44444444-4444-4444-8444-4444444444aa',
    description:
      'A very long vendor description that keeps going to prove the tile wraps it within three lines whatever the width of the screen it is read on.',
  }),
];

function page(url: URL): ComposioCataloguePage {
  const state = url.searchParams.get('state');
  const q = (url.searchParams.get('q') ?? '').toLowerCase();
  const kept = KITS.filter(
    item => (!state || item.state === state) && (!q || item.name.toLowerCase().includes(q))
  );
  return {
    items: kept,
    total: kept.length,
    offset: 0,
    limit: 48,
    categories: [
      { name: 'communication', count: 2 },
      { name: 'productivity', count: 4 },
    ],
  };
}

const LOGO = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><circle cx="12" cy="12" r="10" fill="#d93025"/></svg>`;

async function serveVendorHosts(page: Page) {
  await page.route('https://logos.composio.dev/**', (route: Route) =>
    route.fulfill({ contentType: 'image/svg+xml', body: LOGO })
  );
  await page.route('https://connect.composio.dev/**', (route: Route) =>
    route.fulfill({ contentType: 'text/html', body: '<title>Composio Connect</title>' })
  );
}

// The personal MCP servers and Composio mounted: the door every Composio caller reads.
const config = {
  url: '**/api/v1/config',
  json: {
    ...appConfig,
    features: {
      ...appConfig.features,
      mcp_enabled: true,
      mcp_user_enabled: true,
      composio_enabled: true,
    },
  },
};
const noBroadcast = { url: '**/api/v1/notifications/broadcasts/unread', json: { broadcasts: [] } };
const defaults = {
  confirmation_instance: true,
  confirmation_account: null,
  confirmation_effective: true,
  react_direct_tools_default: true,
  dedicated_agents_available: true,
};
const servers = {
  url: '**/api/v1/mcp/servers',
  method: 'GET' as const,
  json: {
    servers: [gmailServer],
    total: 1,
    defaults,
    platforms: [{ platform: 'composio', label: 'Composio', available: true }],
  },
};
const known = {
  url: '**/api/v1/mcp/servers/known',
  json: {
    servers: [
      {
        key: 'exa',
        name: 'Exa',
        url: 'https://mcp.exa.ai/mcp',
        auth_type: 'none',
        domain_description: 'Web search.',
      },
    ],
    oauth_redirect_uri: null,
  },
};
const catalogue = {
  // `*` stops at a slash: the catalogue and its query, never a toolkit's own routes.
  url: '**/api/v1/mcp/composio/toolkits*',
  method: 'GET' as const,
  handler: async (route: Route) => route.fulfill({ json: page(new URL(route.request().url())) }),
};

async function expectAccessible(page: Page, selector: string) {
  const { violations } = await new AxeBuilder({ page })
    .include(selector)
    .withTags(['wcag2a', 'wcag2aa'])
    .analyze();
  expect(violations).toEqual([]);
}

for (const width of [1280, 360, 320]) {
  for (const theme of ['light', 'dark'] as const) {
    test(`the Composio catalogue reads whole at ${width}px (${theme})`, async ({
      page,
      authenticate,
      mockApi,
    }) => {
      await page.setViewportSize({ width, height: 900 });
      await prepareTheme(page, theme);
      await authenticate({ language: 'en' });
      const errors: string[] = [];
      page.on('pageerror', error => errors.push(error.message));
      await serveVendorHosts(page);
      await mockApi([config, noBroadcast, servers, known, catalogue]);
      await page.goto('/en/dashboard/settings?section=mcp-servers');
      await awaitStyledPage(page, 'mcp composio');

      // « MCP Composio » first, left of « Known MCPs ».
      const composio = page.getByRole('button', { name: 'MCP Composio' });
      const knownButton = page.getByRole('button', { name: /Known MCP/ });
      await expect(composio).toBeVisible();
      const [left, right] = await Promise.all([composio.boundingBox(), knownButton.boundingBox()]);
      if (left && right && Math.abs(left.y - right.y) < 4) expect(left.x).toBeLessThan(right.x);
      // The Composio server in LIA's list: badged.
      await expect(page.getByText('Composio', { exact: true }).first()).toBeVisible();
      await keepShot(page, `composio-list-${width}-${theme}.png`);

      await composio.click();
      const dialog = page.getByRole('dialog', { name: 'Composio MCP servers' });
      await expect(dialog).toBeVisible();
      await expect(dialog.getByRole('listitem')).toHaveCount(KITS.length);
      await expect(dialog.getByText("Your project's auth config")).toBeVisible();
      await expectNoOverflow(page, `catalogue at ${width}px ${theme}`);
      await expectAccessible(page, '[role="dialog"]');
      await keepShot(page, `composio-catalogue-${width}-${theme}.png`);
      expect(errors).toEqual([]);
    });
  }
}

test('an app is connected from the keyboard, through the vendor page', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await authenticate({ language: 'en' });
  await serveVendorHosts(page);
  const connects: string[] = [];
  await mockApi([
    config,
    noBroadcast,
    servers,
    known,
    catalogue,
    {
      url: '**/api/v1/mcp/composio/toolkits/*/connect',
      method: 'POST',
      handler: async route => {
        connects.push(new URL(route.request().url()).pathname);
        await route.fulfill({
          json: {
            server_id: '55555555-5555-4555-8555-5555555555aa',
            status: 'authorize',
            redirect_url: 'https://connect.composio.dev/link/lk_1',
          },
        });
      },
    },
  ]);
  await page.goto('/en/dashboard/settings?section=mcp-servers');
  await awaitStyledPage(page, 'mcp composio keyboard');

  await page.getByRole('button', { name: 'MCP Composio' }).focus();
  await page.keyboard.press('Enter');
  const dialog = page.getByRole('dialog', { name: 'Composio MCP servers' });
  const search = dialog.getByRole('searchbox', { name: 'Search an app' });
  await search.fill('slack');
  await expect(dialog.getByRole('listitem')).toHaveCount(1);
  // Exact: the « Connected » state chip is a button too.
  const connect = dialog.getByRole('button', { name: 'Connect', exact: true });
  await connect.focus();
  await page.keyboard.press('Enter');

  await page.waitForURL('https://connect.composio.dev/link/lk_1');
  expect(connects).toEqual(['/api/v1/mcp/composio/toolkits/slack/connect']);
});

// What Composio describes of Spotify's auth config: the address to register, the two
// values it requires, its scopes with Composio's default.
const SPOTIFY_REDIRECT = 'https://backend.composio.dev/api/v1/auth-apps/add';
const SPOTIFY_SETUP = {
  slug: 'spotify',
  name: 'Spotify',
  configured: false,
  schemes: [
    {
      mode: 'OAUTH2',
      redirect_uri: SPOTIFY_REDIRECT,
      fields: [
        {
          name: 'client_id',
          label: 'Client id',
          description: 'Client id of the app',
          required: true,
          secret: false,
          default: null,
        },
        {
          name: 'client_secret',
          label: 'Client secret',
          description: 'Client secret of the app',
          required: true,
          secret: true,
          default: null,
        },
        {
          name: 'scopes',
          label: 'Scopes',
          description: 'Scopes to request, comma separated',
          required: false,
          secret: false,
          default: 'user-read-private,user-read-email',
        },
      ],
    },
  ],
};

for (const [width, theme] of [
  [1280, 'light'],
  [360, 'dark'],
] as const) {
  test(`an app needing the person's own auth config is set up, then connected, at ${width}px (${theme})`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await prepareTheme(page, theme);
    await authenticate({ language: 'en' });
    const errors: string[] = [];
    page.on('pageerror', error => errors.push(error.message));
    await serveVendorHosts(page);
    let configured = false;
    const created: unknown[] = [];
    let connects = 0;
    await mockApi([
      config,
      noBroadcast,
      servers,
      known,
      catalogue,
      { url: '**/api/v1/mcp/composio/toolkits/spotify/setup', method: 'GET', json: SPOTIFY_SETUP },
      {
        url: '**/api/v1/mcp/composio/toolkits/spotify/setup',
        method: 'POST',
        handler: async route => {
          created.push(route.request().postDataJSON());
          configured = true;
          await route.fulfill({ json: { configured: true } });
        },
      },
      {
        url: '**/api/v1/mcp/composio/toolkits/spotify/connect',
        method: 'POST',
        handler: async route => {
          connects += 1;
          if (!configured) {
            await route.fulfill({
              status: 409,
              json: { detail: { error_code: 'COMPOSIO_SETUP_REQUIRED' } },
            });
            return;
          }
          await route.fulfill({
            json: {
              server_id: '66666666-6666-4666-8666-6666666666aa',
              status: 'authorize',
              redirect_url: 'https://connect.composio.dev/link/lk_2',
            },
          });
        },
      },
    ]);
    await page.goto('/en/dashboard/settings?section=mcp-servers');
    await awaitStyledPage(page, `composio setup ${width}`);

    await page.getByRole('button', { name: 'MCP Composio' }).click();
    const catalogueDialog = page.getByRole('dialog', { name: 'Composio MCP servers' });
    await catalogueDialog.getByRole('searchbox', { name: 'Search an app' }).fill('spotify');
    await expect(catalogueDialog.getByRole('listitem')).toHaveCount(1);
    await catalogueDialog.getByRole('button', { name: 'Connect', exact: true }).click();

    // The refusal opens the form: what to create at Spotify, the address to register.
    const form = page.getByRole('dialog', { name: 'Set up Spotify in your Composio project' });
    await expect(form).toBeVisible();
    await expect(form.getByText(SPOTIFY_REDIRECT)).toBeVisible();
    await expect(form.getByLabel('Client secret')).toHaveAttribute('type', 'password');
    await expectNoOverflow(page, `setup form at ${width}px ${theme}`);
    await expectAccessible(page, '[role="dialog"]');
    await keepShot(page, `composio-setup-${width}-${theme}.png`);

    // A required value left empty is said here; nothing leaves.
    await form.getByRole('button', { name: 'Save and connect' }).click();
    await expect(form.getByLabel('Client secret')).toHaveAttribute('aria-invalid', 'true');
    expect(created).toEqual([]);

    await form.getByLabel('Client ID').fill('my-client-id');
    await form.getByLabel('Client secret').fill('my-client-secret');
    // A native fold: its summary is the control.
    await form.locator('details').filter({ hasText: 'More options' }).locator('> summary').click();
    await expect(form.getByLabel('Scopes')).toHaveAttribute(
      'placeholder',
      'user-read-private,user-read-email'
    );
    await keepShot(page, `composio-setup-filled-${width}-${theme}.png`);

    await form.getByRole('button', { name: 'Save and connect' }).click();
    await page.waitForURL('https://connect.composio.dev/link/lk_2');
    // Sent once, the optional value left to Composio's default; the connection resumed.
    expect(created).toEqual([
      { mode: 'OAUTH2', values: { client_id: 'my-client-id', client_secret: 'my-client-secret' } },
    ]);
    expect(connects).toBe(2);
    expect(errors).toEqual([]);
  });
}

test('a server exposes the tools the person chooses', async ({ page, authenticate, mockApi }) => {
  await page.setViewportSize({ width: 360, height: 900 });
  await authenticate({ language: 'en' });
  await serveVendorHosts(page);
  const choices: unknown[] = [];
  await mockApi([
    config,
    noBroadcast,
    servers,
    known,
    catalogue,
    {
      url: `**/api/v1/mcp/composio/servers/${gmailServer.id}/tools`,
      method: 'GET',
      json: {
        cap: 20,
        tools: [
          {
            slug: 'GMAIL_SEND_EMAIL',
            name: 'Send email',
            description: 'Send an email.',
            read_only: false,
            exposed: true,
          },
          {
            slug: 'GMAIL_FETCH_EMAILS',
            name: 'Fetch emails',
            description: 'List the inbox.',
            read_only: true,
            exposed: true,
          },
        ],
      },
    },
    {
      url: `**/api/v1/mcp/composio/servers/${gmailServer.id}/tools`,
      method: 'PUT',
      handler: async route => {
        choices.push(route.request().postDataJSON());
        await route.fulfill({ json: gmailServer });
      },
    },
  ]);
  await page.goto('/en/dashboard/settings?section=mcp-servers');
  await awaitStyledPage(page, 'mcp composio tools');

  await page.getByRole('button', { name: 'MCP Composio' }).click();
  const catalogueDialog = page.getByRole('dialog', { name: 'Composio MCP servers' });
  await catalogueDialog.getByRole('button', { name: 'Tools' }).click();
  const picker = page.getByRole('dialog', { name: 'Tools of Gmail' });
  await expect(picker.getByText('Reads only')).toBeVisible();
  await picker.getByRole('checkbox', { name: 'Send email' }).uncheck();
  await expectNoOverflow(page, 'tools picker at 360px');
  await expectAccessible(page, '[role="dialog"]');
  await keepShot(page, 'composio-tools-360.png');
  await picker.getByRole('button', { name: 'Save' }).click();

  await expect.poll(() => choices).toEqual([{ tools: ['GMAIL_FETCH_EMAILS'] }]);
  await expect(page.getByText('The tools of Gmail are saved.')).toBeVisible();
});

// The page as the owner asked it (2026-12-09): no count line, each state chip counted, the search
// on the line of the ways to add a server, the order and the chips on one line, and a server's
// tools switched off from « Tools », each switch saying what it decides.
const notesId = '33333333-3333-4333-8333-3333333333aa';
const notesServer: UserMCPServer = {
  ...gmailServer,
  id: notesId,
  name: 'Notes',
  url: 'https://notes.example.test/mcp',
  auth_type: 'none',
  managed_by: null,
  managed_item: null,
  platform_available: true,
  platform_logo: null,
};
const bankServer: UserMCPServer = {
  ...notesServer,
  id: '44444444-4444-4444-8444-4444444444aa',
  name: 'Bank',
  url: 'https://bank.example.test/mcp',
  status: 'inactive',
  is_enabled: false,
};
const threeServers = {
  ...servers,
  json: { ...servers.json, servers: [gmailServer, notesServer, bankServer], total: 3 },
};

function toolBehavior(tool_name: string, title: string | null, description: string) {
  return {
    tool_name,
    title,
    description,
    asks: true,
    reason: 'instance_always',
    choice: null,
    suspended: false,
    default_asks: true,
    enabled: true,
  };
}
const notesBehavior = {
  url: `**/api/v1/mcp/servers/${notesId}/behavior`,
  method: 'GET' as const,
  json: {
    confirmation: { always: true, source: 'instance' },
    pipeline: { driver: 'direct', before_task: false, per_call: 'card_after_task' },
    react: { driver: 'direct', before_task: false, per_call: 'in_loop' },
    tools: [
      toolBehavior('delete_note', 'Delete a note', 'Deletes a note forever'),
      toolBehavior('read_note', null, 'Reads a note'),
    ],
    unattended_refused: ['delete_note', 'read_note'],
    notes: [],
  },
};

async function sameRow(first: Locator, second: Locator, label: string) {
  const [a, b] = await Promise.all([first.boundingBox(), second.boundingBox()]);
  expect(a && b, label).toBeTruthy();
  const centre = (box: { y: number; height: number }) => box.y + box.height / 2;
  expect(Math.abs(centre(a!) - centre(b!)), label).toBeLessThan(12);
}

for (const width of [1280, 360]) {
  test(`the MCP page reads as the owner asked it at ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await prepareTheme(page, 'light');
    await authenticate({ language: 'en' });
    const errors: string[] = [];
    page.on('pageerror', error => errors.push(error.message));
    const states: unknown[] = [];
    await serveVendorHosts(page);
    await mockApi([
      config,
      noBroadcast,
      threeServers,
      known,
      catalogue,
      notesBehavior,
      {
        url: `**/api/v1/mcp/servers/${notesId}/tool-states`,
        method: 'PUT' as const,
        handler: async (route: Route) => {
          states.push(route.request().postDataJSON());
          // The API answers the server's synthesis, the tool now switched off.
          const [deleted, ...rest] = notesBehavior.json.tools;
          await route.fulfill({
            json: { ...notesBehavior.json, tools: [{ ...deleted, enabled: false }, ...rest] },
          });
        },
      },
    ]);
    await page.goto('/en/dashboard/settings?section=mcp-servers');
    await awaitStyledPage(page, 'mcp page');

    // No count line of its own: each state filter says how many servers it keeps.
    await expect(page.getByText(/^\d+ server/)).toHaveCount(0);
    if (width >= 640) {
      await expect(page.getByRole('button', { name: 'Active (2)' })).toBeVisible();
      await expect(page.getByRole('button', { name: 'Inactive (1)' })).toBeVisible();
      // The search on the line of the ways to add a server; the order beside the chips.
      await sameRow(
        page.getByRole('searchbox', { name: 'Search a server by name' }),
        page.getByRole('button', { name: 'Add MCP Server' }),
        'search row'
      );
      await sameRow(
        page.getByLabel('Sort by'),
        page.getByRole('button', { name: 'Active (2)' }),
        'filters row'
      );
    }
    await expectNoOverflow(page, `mcp page at ${width}px`);
    await keepShot(page, `mcp-page-${width}.png`);

    // « Tools » on a server: one switch per tool, saying what it decides.
    const notes = page.getByRole('listitem').filter({ hasText: 'notes.example.test' });
    if (width >= 640) {
      await notes.getByRole('button', { name: 'Tools', exact: true }).click();
    } else {
      await notes.getByRole('button', { name: /Actions/ }).click();
      await page.getByRole('menuitem', { name: 'Tools', exact: true }).click();
    }
    const dialog = page.getByRole('dialog', { name: 'Tools of Notes' });
    await expect(dialog).toBeVisible();
    await expect(dialog.getByText('LIA uses it')).toHaveCount(2);
    await dialog.getByRole('switch', { name: /Delete a note/ }).click();
    await expect.poll(() => states).toEqual([{ tool_name: 'delete_note', enabled: false }]);
    await expectNoOverflow(page, `tools dialog at ${width}px`);
    await expectAccessible(page, '[role="dialog"]');
    await keepShot(page, `mcp-tools-${width}.png`);
    expect(errors).toEqual([]);
  });
}
