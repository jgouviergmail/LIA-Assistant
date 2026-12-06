/** Real local Grafana + provisioned LIA dashboards. Never production/provider access. */
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { execFile, execFileSync } from 'node:child_process';
import { promisify } from 'node:util';
import { fileURLToPath } from 'node:url';

const [mode, repoArg, outputArg, baseUrl = 'http://lia-grafana-dev:3000'] = process.argv.slice(2);
if (!['capture', 'publish'].includes(mode) || !repoArg || !outputArg)
  throw new Error(
    'Usage: node run-landing-grafana.mjs capture|publish REPO OUTPUT [LOCAL_GRAFANA_URL]'
  );
const repo = path.resolve(repoArg);
const output = path.resolve(outputArg);
const packageRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const execute = promisify(execFile);
const hash = value => crypto.createHash('sha256').update(value).digest('hex');
const definitions = [
  {
    name: 'grafana-overview',
    source: 'infrastructure/observability/grafana/dashboards/03-infra-resources.json',
    row: 'Container Resources',
  },
  {
    name: 'grafana-costs',
    source: 'infrastructure/observability/grafana/dashboards/05-llm-tokens-cost.json',
    row: 'Cost Breakdown',
  },
  {
    name: 'grafana-activity',
    source: 'infrastructure/observability/grafana/dashboards/17-user-analytics-geo.json',
    row: 'Activity Patterns',
    collapse: 'Geographic Overview',
  },
].map(definition => {
  const source = fs.readFileSync(path.join(repo, definition.source));
  const dashboard = JSON.parse(source);
  return {
    ...definition,
    uid: dashboard.uid,
    title: dashboard.title,
    sourceSha256: hash(source),
    dashboard,
  };
});
fs.mkdirSync(output, { recursive: true });

async function capture(page, input) {
  const origin = new URL(input.baseUrl).origin;
  const blocked = [];
  const queryModes = [];
  await page.setViewportSize({ width: 1600, height: 1200 });
  await page.route('**/*', async route => {
    const url = new URL(route.request().url());
    if (url.origin !== origin) {
      blocked.push(url.origin);
      await route.abort();
    } else await route.continue();
  });
  await page.context().addCookies(input.cookies);

  const reply = body => {
    const results = {};
    for (const query of body.queries ?? []) {
      if (!query.refId) continue;
      const expression = (query.expr ?? '').toLowerCase();
      let base = 3.2;
      if (/availability/.test(expression)) base = 99.96;
      else if (/burn/.test(expression)) base = 0.23;
      else if (/budget/.test(expression)) base = 92;
      else if (/error|status_code.*5|status.*5/.test(expression)) base = 0.002;
      else if (/user_active|active_users|dau|wau/.test(expression))
        base = /7d|week/.test(expression) ? 72 : 18;
      else if (/cost|eur|usd/.test(expression))
        base = /conversation/.test(expression)
          ? 5.64 / 38
          : /rate\(/.test(expression)
            ? 5.64 / 86400
            : /1h/.test(expression)
              ? 0.04
              : /7d/.test(expression)
                ? 27.9
                : /lifetime/.test(expression)
                  ? 184.5
                  : 5.64;
      else if (/conversation/.test(expression)) base = 38;
      else if (/tokens/.test(expression))
        base = /rate\(/.test(expression) ? 340 : /lifetime/.test(expression) ? 8400000 : 420000;
      else if (/duration|latency|quantile/.test(expression)) base = 0.86;
      else if (/success|hit_ratio/.test(expression)) base = 0.987;
      if (/node_cpu/.test(expression)) base = 14;
      else if (/node_memory_memtotal/.test(expression))
        base = /memavailable/.test(expression) ? 4.6 * 1024 ** 3 : 8 * 1024 ** 3;
      else if (/node_memory_swap/.test(expression)) base = 128 * 1024 ** 2;
      else if (/node_filesystem/.test(expression)) base = 45;
      else if (/node_disk/.test(expression)) base = /written/.test(expression) ? 380000 : 1250000;
      else if (/node_network/.test(expression)) base = /receive/.test(expression) ? 640000 : 280000;
      else if (/node_load/.test(expression))
        base = /load15/.test(expression) ? 0.52 : /load5/.test(expression) ? 0.68 : 0.81;
      else if (/container_memory/.test(expression)) base = 2.4 * 1024 ** 3;
      else if (/container_cpu/.test(expression)) base = 18;
      else if (/user_logins/.test(expression)) base = /rate\(/.test(expression) ? 0.006 : 28;
      else if (/messages_archived_last/.test(expression)) base = 246;
      else if (/users_registered_last/.test(expression)) base = 3;
      else if (/conversation_message_archived_total/.test(expression)) base = 0.025;
      else if (/conversation_created_total/.test(expression)) base = 0.006;
      else if (/user_return_rate/.test(expression)) base = 0.008;
      else if (/user_daily_conversations/.test(expression)) base = /0.95/.test(expression) ? 8 : 3;
      const now = Number(body.to) || Date.now();
      const from = Number(body.from) || now - 6 * 3600000;
      const instant = query.instant === true;
      const count = instant ? 1 : 36;
      const times = Array.from({ length: count }, (_, index) =>
        instant ? now : from + (index * (now - from)) / (count - 1)
      );
      const timeSeries = /rate\(|duration|latency|quantile|conversation:cost/.test(expression);
      const values = Array.from({ length: count }, (_, index) =>
        instant || !timeSeries ? base : base * (0.96 + 0.04 * Math.sin(index / 3))
      );
      const grouped = /by\s*\(|by_model|by_node/.test(expression);
      const byModel = /by_model|by\s*\(model\)/.test(expression);
      const variants = /by\s*\(cpu\)/.test(expression)
        ? ['0', '1', '2', '3']
        : /by\s*\(provider\)/.test(expression)
          ? ['password', 'google', 'microsoft']
          : /by\s*\(time_window\)/.test(expression)
            ? ['1d', '7d', '30d']
            : /container_/.test(expression)
              ? ['lia-api', 'lia-web', 'lia-postgres']
              : grouped
                ? byModel
                  ? ['gpt-4.1-mini', 'claude-sonnet-4-6', 'gpt-4.1']
                  : ['query_analyzer', 'planner', 'response']
                : [''];
      results[query.refId] = {
        status: 200,
        frames: variants.map((label, index) => ({
          schema: {
            name: label,
            refId: query.refId,
            meta: { type: 'timeseries-multi', typeVersion: [0, 1] },
            fields: [
              { name: 'Time', type: 'time' },
              {
                name: 'Value',
                type: 'number',
                labels: {
                  cpu: label,
                  device: 'eth0',
                  name: label,
                  time_window: label,
                  llm_type: label,
                  node_name: label,
                  model: label,
                  provider: label,
                },
                config: {
                  displayNameFromDS: (query.legendFormat || label || query.refId)
                    .replace(/\{\{device\}\}/g, 'eth0')
                    .replace(/\{\{[^}]+\}\}/g, label),
                },
              },
            ],
          },
          data: {
            values: [
              times,
              values.map(value => value * (grouped ? [0.5, 0.3, 0.2, 0.4][index] : 1)),
            ],
          },
        })),
      };
    }
    return { results };
  };
  await page.route('**/api/ds/query*', route =>
    route.fulfill({ json: reply(route.request().postDataJSON()) })
  );
  await page.route('**/api/datasources/uid/*/resources/api/v1/**', route =>
    route.fulfill({ json: { status: 'success', data: ['dev'] } })
  );
  const captures = [];
  for (const definition of input.definitions) {
    // The light theme, asked of Grafana itself: the account's own preference is not the
    // landing's (the captures of 2026-11-28 came out dark under a « Grafana light » label).
    const dashboardUrl = `${input.baseUrl}/d/${definition.uid}/${definition.uid}?orgId=1&from=now-6h&to=now&timezone=utc&refresh=&theme=light`;
    await page.goto(dashboardUrl, { waitUntil: 'domcontentloaded' });
    const closeMenu = page.getByRole('button', { name: /Close menu|Close navigation/ }).first();
    if (await closeMenu.isVisible()) await closeMenu.click();
    await page.getByText(definition.title, { exact: false }).first().waitFor({ timeout: 60000 });
    const row = page.getByText(definition.row, { exact: true }).first();
    await row.waitFor({ state: 'visible' });
    if (definition.dashboard.panels.find(panel => panel.title === definition.row)?.collapsed)
      await row.click();
    if (definition.collapse)
      await page.getByText(definition.collapse, { exact: true }).first().click();
    await page.evaluate(() => document.fonts.ready);
    await page.waitForTimeout(4000);
    // A white ground (owner, 2026-12-05): the light theme's grey canvas, wherever it is painted,
    // turns white; the panels keep their own white and their edge.
    const painted = await page.evaluate(() => {
      const canvas = getComputedStyle(document.body).backgroundColor;
      let count = 0;
      for (const node of [document.body, ...document.body.querySelectorAll('*')]) {
        if (getComputedStyle(node).backgroundColor !== canvas) continue;
        node.style.setProperty('background-color', '#ffffff', 'important');
        count += 1;
      }
      return { canvas, count };
    });
    if (!painted.count) throw new Error('Grafana canvas not found');
    await page.waitForTimeout(500);
    const empty = await page
      .getByText('No data', { exact: true })
      .filter({ visible: true })
      .count();
    const noData = await page
      .getByText('No data', { exact: true })
      .filter({ visible: true })
      .count();
    if (noData)
      throw new Error(`Dashboard ${definition.uid} still has ${noData} empty visible panels`);
    if (await page.getByText('An unexpected error happened', { exact: false }).count())
      throw new Error('Grafana rendering failed');
    await page.mouse.move(0, 0);
    await page.screenshot({
      path: `${input.output}/${definition.name}.png`,
      animations: 'disabled',
      caret: 'hide',
    });
    const data =
      'Fictional demonstration metrics injected into the real provisioned Grafana query contract';
    queryModes.push({ name: definition.name, data, initiallyEmptyVisiblePanels: empty });
    captures.push({
      name: definition.name,
      uid: definition.uid,
      route: new URL(page.url()).pathname,
      source: definition.source,
      sourceSha256: definition.sourceSha256,
      data,
      exercised: [
        'real Grafana dashboard route and row expansion',
        'real Grafana panels rendering controlled query frames',
      ],
      illustrated: ['all metric values, volumes and performance are fictional'],
    });
  }
  return {
    captures,
    queryModes,
    blocked,
    locale: 'en',
    theme: 'Grafana light, white ground',
    viewport: { width: 1600, height: 1200 },
  };
}

function inspectImage(name) {
  const buffer = fs.readFileSync(path.join(output, `${name}.png`));
  if (!buffer.subarray(0, 8).equals(Buffer.from([137, 80, 78, 71, 13, 10, 26, 10])))
    throw new Error(`Invalid PNG ${name}`);
  const image = {
    file: `${name}.png`,
    sha256: hash(buffer),
    width: buffer.readUInt32BE(16),
    height: buffer.readUInt32BE(20),
  };
  if (image.width !== 1600 || image.height !== 1200)
    throw new Error(`Wrong Grafana viewport ${name}`);
  return image;
}
if (mode === 'capture') {
  if (process.env.LANDING_GRAFANA_DEMO !== '1')
    throw new Error('Set LANDING_GRAFANA_DEMO=1; only fictional metric frames are permitted');
  const url = new URL(baseUrl);
  if (
    !['127.0.0.1', 'localhost', 'lia-grafana-dev'].includes(url.hostname) ||
    url.protocol !== 'http:'
  )
    throw new Error('Only local Grafana is authorized');
  // Authenticate outside the CLI sandbox. Password values never enter a
  // generated program or CLI output; its temporary session cookie is removed
  // with the program after capture and is never included in a report.
  const user = process.env.LANDING_GRAFANA_USER;
  const password = process.env.LANDING_GRAFANA_PASSWORD;
  const anonymous =
    process.env.LANDING_GRAFANA_ANONYMOUS === '1' &&
    ['127.0.0.1', 'localhost'].includes(url.hostname);
  if (!anonymous && (!user || !password))
    throw new Error('Supply local Grafana credentials through LANDING_GRAFANA_USER/PASSWORD');
  const login = anonymous
    ? null
    : await fetch(`${baseUrl}/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ user, password }),
      });
  if (login && !login.ok) throw new Error(`Local Grafana login failed (${login.status})`);
  const cookies = (login?.headers.getSetCookie() ?? [])
    .filter(cookie => cookie.startsWith('grafana_session='))
    .map(cookie => {
      const pair = cookie.split(';')[0];
      return {
        name: pair.slice(0, pair.indexOf('=')),
        value: pair.slice(pair.indexOf('=') + 1),
        domain: url.hostname,
        path: '/',
        httpOnly: true,
        sameSite: 'Lax',
      };
    });
  if (!anonymous && !cookies.length) throw new Error('Grafana did not issue its session cookie');
  const secrets = [user, password, ...cookies.map(cookie => cookie.value)].filter(Boolean);
  const browserDir = fs.readdirSync('/ms-playwright').find(name => /^chromium-\d+$/.test(name));
  if (!browserDir) throw new Error('Official Playwright image required');
  const config = path.join(output, 'grafana-cli-config.json');
  fs.writeFileSync(
    config,
    JSON.stringify(
      {
        browser: {
          browserName: 'chromium',
          isolated: true,
          launchOptions: { executablePath: `/ms-playwright/${browserDir}/chrome-linux64/chrome` },
          contextOptions: { reducedMotion: 'reduce', timezoneId: 'UTC', locale: 'en-US' },
        },
        outputDir: output,
      },
      null,
      2
    )
  );
  const program = path.join(output, 'grafana-capture-program.js');
  fs.writeFileSync(
    program,
    `async (page) => (${capture.toString()})(page, ${JSON.stringify({ baseUrl, output, definitions, cookies })})`
  );
  const cli = async args => {
    try {
      const { stdout } = await execute(
        'npx',
        [
          '--offline',
          '--yes',
          '--package',
          '@playwright/cli@0.1.22',
          'playwright-cli',
          '--session',
          'landing-grafana',
          ...args,
        ],
        { cwd: packageRoot, encoding: 'utf8', maxBuffer: 8 * 1024 * 1024 }
      );
      if (stdout.includes('### Error')) throw new Error(stdout);
      return stdout;
    } catch (error) {
      let detail = error.stdout ?? error.message ?? 'Grafana capture failed';
      for (const secret of secrets) detail = detail.split(secret).join('[redacted]');
      throw new Error(detail);
    }
  };
  try {
    await cli(['open', 'about:blank', `--config=${config}`]);
    const result = await cli(['run-code', `--filename=${program}`]);
    const match = result.match(/### Result\r?\n([\s\S]*?)\r?\n###/);
    if (!match) throw new Error('Missing Grafana report');
    const report = JSON.parse(match[1]);
    report.images = definitions.map(definition => inspectImage(definition.name));
    report.capturedAt = new Date().toISOString();
    report.sourceCommit = execFileSync('git', ['-C', repo, 'rev-parse', 'HEAD'], {
      encoding: 'utf8',
    }).trim();
    report.sourceIncludesLocalChanges = true;
    fs.writeFileSync(
      path.join(output, 'grafana-report.json'),
      JSON.stringify(report, null, 2) + '\n'
    );
    console.log(
      'Captured real provisioned Grafana dashboards; inspect images and metric provenance before publish.'
    );
  } finally {
    fs.unlinkSync(program);
    await cli(['close']);
  }
} else {
  const report = JSON.parse(fs.readFileSync(path.join(output, 'grafana-report.json'), 'utf8'));
  const images = definitions.map(definition => inspectImage(definition.name));
  if (
    report.blocked.some(origin => !/^https:\/\/.*(?:cartocdn|carto)\.com$/.test(origin)) ||
    images.some(
      image =>
        !report.images.some(saved => saved.file === image.file && saved.sha256 === image.sha256)
    )
  )
    throw new Error('Unsafe or modified Grafana captures');
  const destination = path.join(repo, 'apps/web/public/screenshots/proof');
  fs.mkdirSync(destination, { recursive: true });
  for (const definition of definitions)
    fs.copyFileSync(
      path.join(output, `${definition.name}.png`),
      path.join(destination, `${definition.name}.png`)
    );
  const revision = hash(Buffer.from(images.map(image => image.sha256).join('\n'))).slice(0, 16);
  fs.writeFileSync(
    path.join(destination, 'grafana-manifest.json'),
    JSON.stringify(
      {
        revision,
        capturedAt: report.capturedAt,
        locale: report.locale,
        theme: report.theme,
        viewport: report.viewport,
        sourceCommit: report.sourceCommit,
        sourceIncludesLocalChanges: report.sourceIncludesLocalChanges,
        images,
        scenes: report.captures,
      },
      null,
      2
    ) + '\n'
  );
  console.log(`Published ${images.length} Grafana proofs. Revision: ${revision}`);
}
