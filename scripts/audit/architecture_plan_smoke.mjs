#!/usr/bin/env node
/**
 * Smoke test of the architecture plan page, under jsdom.
 *
 * The page is generated (scripts/audit/architecture_plan.py) and drawn by a
 * hand-written script (docs/maps/architecture/plan.js). This run opens the page
 * as a browser would and proves that it is ONE file, that every view renders what
 * the data holds, that every control answers, and that no script error is raised.
 *
 * Every expectation is derived from the page's own data: a new brick, plan,
 * decision or alias needs no change here. What IS pinned is the page's contract
 * with its script: the ids of the views plan.js draws by hand, the class names it
 * gives what it draws, and the accessible names of its controls.
 *
 * jsdom lays nothing out: boxes that touch and arrows through boxes are seen in a
 * real browser only (docs/maps/architecture/layout-audit.js).
 *
 * Usage (from the repository root):
 *   node scripts/audit/architecture_plan_smoke.mjs [page.html]
 */
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const PAGE = path.resolve(
  process.argv[2] ?? path.join(ROOT, 'apps/web/public/architecture-plan.html')
);
// jsdom is the web app's own test dependency: this tool installs nothing.
const require = createRequire(path.join(ROOT, 'apps/web/package.json'));
const { JSDOM, VirtualConsole } = require('jsdom');

// The only hosts the page may load from: the site's policy allows these two
// for a style sheet and its fonts, and nothing else (apps/web/src/lib/csp.ts).
const FONT_HOSTS = ['https://fonts.googleapis.com', 'https://fonts.gstatic.com'];
const NEXT_STEP = '[aria-label="Étape suivante"]';
const CLOSE_JOURNEY = '[aria-label="Fermer le parcours"]';
const NO_MATCH = 'zzzzqq';
const SHOWN = 40;

const failures = [];
const check = (ok, label) => {
  if (!ok) failures.push(label);
};
const tick = (ms = 20) => new Promise(resolve => setTimeout(resolve, ms));

function checkOneFile(html) {
  check(!/<script[^>]*\ssrc=/i.test(html), 'the page loads a script from another file');
  for (const [, href] of html.matchAll(/<link[^>]*\shref="([^"]*)"/gi)) {
    check(
      FONT_HOSTS.some(host => href.startsWith(host)),
      `the page links to ${href}, which is neither inside it nor a font host`
    );
  }
}

async function main() {
  const html = fs.readFileSync(PAGE, 'utf8');
  checkOneFile(html);

  const virtualConsole = new VirtualConsole();
  virtualConsole.on('jsdomError', e => failures.push(`script error: ${e.detail || e.message}`));
  virtualConsole.on('error', (...args) => failures.push(`console.error: ${args.join(' ')}`));
  const dom = new JSDOM(html, {
    runScripts: 'dangerously',
    pretendToBeVisual: true,
    virtualConsole,
    url: 'https://plan.test/architecture-plan.html',
  });
  const w = dom.window;
  await tick(150);
  const d = w.document;
  const $ = selector => d.querySelector(selector);
  const $$ = selector => Array.from(d.querySelectorAll(selector));
  const D = w.LIA_DATA;
  const P = w.LIA_PLANS;
  if (!D || !P) {
    failures.push('the page script did not start: its data is not exposed');
    return { plans: 0, views: 0 };
  }

  const go = async hash => {
    w.location.hash = hash;
    await tick(30);
  };
  // What the page no longer draws is a failure that names it, never a crash.
  const click = (el, what) => {
    if (el) el.dispatchEvent(new w.MouseEvent('click', { bubbles: true }));
    else failures.push(`${what} is not on the page`);
  };
  const type = (el, value, what) => {
    if (!el) return void failures.push(`${what} is not on the page`);
    el.value = value;
    el.dispatchEvent(new w.Event('input', { bubbles: true }));
  };
  const text = selector => $(selector)?.textContent ?? '';
  const pressed = el => el?.getAttribute('aria-pressed') === 'true';
  const title = () => text('.view-head h1');
  const titles = new Map([
    ...P.plans.map(p => [p.id, p.title]),
    ...P.staticViews.map(v => [v.id, v.title]),
    [P.doctrine.id, P.doctrine.title],
  ]);
  const slug = id => 'b-' + id.replace(/[._]/g, '-');

  // ---- landing: the global architecture
  const viewIds = P.nav.flatMap(group => group.items);
  check(
    $$('.rail-i').length === viewIds.length,
    `navigation: ${$$('.rail-i').length} entries for ${viewIds.length} views`
  );
  const master = P.plans.find(p => p.id === P.master);
  const whole = master.diagrams[0];
  check(title() === master.title, `the page opens on "${title()}", not on the global diagram`);
  check($$('.dn').length === whole.nodes.length, `global diagram: ${$$('.dn').length} boxes`);
  check($$('.zone').length === whole.zones.length, `global diagram: ${$$('.zone').length} zones`);
  check($('.app')?.classList.contains('wide') === master.wide, 'global diagram: wrong width mode');

  // ---- theme: light by default, the reader's choice wins, "auto" follows the viewer
  const root = d.documentElement;
  const theme = () => root.getAttribute('data-plan-theme');
  const look = id => $(`#looks [data-look="${id}"]`);
  check(theme() === 'light', `theme: opens ${theme()}, not light`);
  check($$('#looks .icon-btn').length === 3, 'theme: three choices expected');
  check(pressed(look('light')), 'theme: light is not shown as chosen');
  click(look('dark'), 'the dark theme button');
  check(theme() === 'dark' && pressed(look('dark')), 'theme: dark not applied');
  click(look('auto'), 'the automatic theme button');
  check(theme() === 'light', 'theme: automatic with no viewer theme is not light');
  root.setAttribute('data-theme', 'dark');
  await tick(20);
  check(theme() === 'dark', "theme: automatic does not follow the viewer's theme");
  click(look('light'), 'the light theme button');
  check(theme() === 'light', "theme: the reader's choice does not win over the viewer's");
  root.removeAttribute('data-theme');
  await tick(20);

  // ---- journeys on the global diagram, its tools, its detail
  const drawn = whole.journeys === 'f' ? D.fflows : D.flows;
  const journeys = whole.journeys ? drawn : [];
  const chips = $$('.scn .chipbtn');
  const expectedChips = 1 + whole.scenarios.length + journeys.length;
  check(
    chips.length === expectedChips,
    `global diagram: ${chips.length} journey chips for ${expectedChips}`
  );
  for (const flow of journeys) {
    click(
      chips.find(chip => chip.dataset.s === flow.id),
      `the chip of journey ${flow.id}`
    );
    await tick(2);
    check($('.player--inline') && !$('.player--inline').hidden, `journey ${flow.id}: no player`);
    const total = Number(text('.player--inline .player-n').split('/')[1]);
    check(
      total === flow.steps.length,
      `journey ${flow.id}: ${total} steps placed for ${flow.steps.length}`
    );
    for (let i = 0; i < flow.steps.length; i++) {
      check(
        $$('.dn.is-step').length === 1,
        `journey ${flow.id}, step ${i + 1}: not exactly one current box`
      );
      click($(`.player--inline ${NEXT_STEP}`), 'the next-step button of a journey');
      await tick(1);
    }
  }
  click(chips[0], 'the chip that shows the whole diagram');
  const tools = $$('.fig-tools button');
  check(tools.length >= 4, `diagram tools: ${tools.length} buttons`);
  check(
    tools.every(button => button.getAttribute('aria-label')),
    'diagram tools: a button has no accessible name'
  );
  for (const tool of tools) click(tool, 'a diagram tool');
  click($('.dn'), 'a box of the global diagram');
  await tick(5);
  check($('.app')?.classList.contains('insp-open'), 'a click on a box does not open its detail');

  // ---- the two brick maps
  const maps = [
    ['briques', D.bricks, D.layers, D.flows, 't'],
    ['fonctions', D.fbricks, D.groups, D.fflows, 'f'],
  ];
  for (const [view, bricks, bands, mapFlows, kind] of maps) {
    await go(view);
    const tiles = () => $$('#map-canvas .tile');
    check(
      tiles().length === bricks.length,
      `${view}: ${tiles().length} tiles for ${bricks.length}`
    );
    check($$('.band').length === bands.length, `${view}: ${$$('.band').length} bands`);
    const users = id => bricks.filter(b => b.deps.includes(id)).length;
    const hub = bricks.reduce((best, b) => (users(b.id) > users(best.id) ? b : best), bricks[0]);
    const shownUsers = () => $$('#map-canvas .tile.is-user').length;
    click($(`.tile[data-id="${hub.id}"]`), `the tile of ${hub.id}`);
    await tick(30);
    check(
      w.location.hash === '#' + slug(hub.id),
      `${view}: address after a click is ${w.location.hash}`
    );
    check(text('.insp h2') === hub.name, `${view}: the detail shows "${text('.insp h2')}"`);
    check(
      shownUsers() === users(hub.id),
      `${view}: ${shownUsers()} dependents shown for ${users(hub.id)}`
    );
    if (users(hub.id) + hub.deps.length > 0) {
      check($$('.map-ov path').length > 0, `${view}: no link drawn around ${hub.id}`);
    }
    click($(`.tile[data-id="${hub.id}"]`), `the tile of ${hub.id}`);
    await tick(30);
    check(
      w.location.hash === '#' + view,
      `${view}: address after deselecting is ${w.location.hash}`
    );
    const select = $('#journey-' + kind);
    check(!!select, `${view}: no journey selector`);
    for (const flow of select ? mapFlows : []) {
      select.value = flow.id;
      select.dispatchEvent(new w.Event('change', { bubbles: true }));
      await tick(3);
      for (let i = 0; i < flow.steps.length; i++) {
        check(
          text('.player-n') === `${i + 1} / ${flow.steps.length}`,
          `${view}, journey ${flow.id}: step counter`
        );
        check(
          $$('.tile.is-step').length === 1,
          `${view}, journey ${flow.id}, step ${i + 1}: not exactly one current tile`
        );
        click($(`.player ${NEXT_STEP}`), 'the next-step button of a journey');
        await tick(1);
      }
    }
    if (select && mapFlows.length) {
      click($(`.player ${CLOSE_JOURNEY}`), 'the button that closes a journey');
      await tick(3);
      check(!$('.player'), `${view}: the journey does not close`);
    }
  }

  // ---- every plan: what is drawn is what the data holds, and everything answers
  for (const plan of P.plans) {
    await go(plan.id);
    const count = key => plan.diagrams.reduce((n, diagram) => n + diagram[key].length, 0);
    const held = [
      ['.fig', plan.diagrams.length, 'figures'],
      ['.dn', count('nodes'), 'boxes'],
      ['.e', count('edges'), 'arrows'],
      ['.zone', count('zones'), 'zones'],
      ['.rule', plan.rules.length, 'rules'],
      ['.gen', plan.tables.length, 'tables'],
    ];
    check(title() === plan.title, `${plan.id}: opens "${title()}"`);
    for (const [selector, expected, what] of held) {
      check(
        $$(selector).length === expected,
        `${plan.id}: ${$$(selector).length} ${what} drawn for ${expected}`
      );
    }
    for (const box of $$('.dn')) {
      click(box, 'a box');
      await tick(1);
      check(pressed(box), `${plan.id}: box ${box.dataset.id} does not answer`);
      check(text('.insp h2').length > 0, `${plan.id}: box ${box.dataset.id} has no detail`);
    }
    for (const chip of $$('.scn .chipbtn')) {
      click(chip, 'a scenario chip');
      await tick(1);
      check(pressed(chip), `${plan.id}: scenario ${chip.dataset.s} does not answer`);
    }
    for (const tile of $$('.sec .tile')) {
      click(tile, 'a brick tile');
      await tick(1);
    }
    for (const chip of $$('.rule .adr')) {
      click(chip, 'a decision chip');
      await tick(1);
      check(
        text('.insp .insp-k').startsWith('ADR-'),
        `${plan.id}: a decision chip does not open its decision`
      );
    }
  }

  // ---- doctrine
  await go(P.doctrine.id);
  const principles = P.doctrine.principles.length;
  check(
    $$('.principle').length === principles,
    `principles: ${$$('.principle').length} drawn for ${principles}`
  );
  const doors = () => $$('#door-list .row[data-hay]');
  check(
    doors().length === P.doctrine.doors.length,
    `doors: ${doors().length} rows for ${P.doctrine.doors.length}`
  );
  type($('#f-door'), NO_MATCH, 'the filter of the doors');
  await tick(3);
  check(
    doors().every(row => row.hidden),
    'doors: the filter hides nothing'
  );
  type($('#f-door'), '', 'the filter of the doors');

  // ---- inventories: every row, a detail, an empty state, an export
  const inventories = [
    ['domaines', '#dom-list', D.domains],
    ['paquets', '#pkg-list', D.packages],
    ['modules', '#mod-list', D.infra],
    ['socle', '#core-list', D.core],
    ['tables', '#tbl-list', D.tables],
    ['services', '#svc-list', D.services],
    ['taches', '#job-list', D.jobs],
    ['decisions', '#adr-list', D.adrs],
  ];
  for (const [view, list, items] of inventories) {
    await go(view);
    const rows = $$(`${list} .row:not(.row-h)`);
    check(rows.length === items.length, `${view}: ${rows.length} rows for ${items.length}`);
    const button = $(`${list} .rowbtn`);
    if (button) {
      click(button, 'a row');
      await tick(3);
      check(
        text('.insp h2') === button.textContent,
        `${view}: the detail shows "${text('.insp h2')}" for "${button.textContent}"`
      );
    }
    type($('.tools .text-in'), NO_MATCH, `the filter of ${view}`);
    await tick(3);
    check(
      rows.every(row => row.hidden) && $(`${list} .empty`)?.hidden === false,
      `${view}: no empty state`
    );
    type($('.tools .text-in'), '', `the filter of ${view}`);
    let exported = -1;
    const detail = { setRows: (_sheet, sheetRows) => (exported = sheetRows.length) };
    w.dispatchEvent(new w.CustomEvent('claude:export', { detail }));
    check(exported === items.length, `${view}: ${exported} rows exported for ${items.length}`);
  }
  const inbound = new Map();
  for (const table of D.tables) {
    for (const target of table.fk) inbound.set(target, (inbound.get(target) ?? 0) + 1);
  }
  const declared = new Set(D.tables.map(table => table.n));
  const [hubTable, references] =
    [...inbound].filter(([name]) => declared.has(name)).sort((a, b) => b[1] - a[1])[0] ?? [];
  if (hubTable) {
    await go('tables');
    click($(`#tbl-list .row[data-key="tbl:${hubTable}"] .rowbtn`), `the row of ${hubTable}`);
    await tick(5);
    check(text('.insp .insp-k').startsWith('Table'), 'tables: the detail is not a table');
    check(
      $$('.insp .chip').length >= references,
      `tables: ${hubTable} shows ${$$('.insp .chip').length} links for ${references} references`
    );
  }
  await go('couverture');
  check(
    $$('.cover').length === D.coverage.length,
    `coverage: ${$$('.cover').length} lines for ${D.coverage.length}`
  );
  for (const line of D.coverage) {
    check(line.n === line.of, `coverage: "${line.l}" holds ${line.n} of ${line.of}`);
  }
  const decision = D.adrs[D.adrs.length - 1];
  const decisionRow = () => $(`#adr-list .row[data-key="adr:${decision.n}"]`);
  await go('decisions');
  click(decisionRow(), `the row of ADR-${decision.n}`);
  await tick(30);
  check(
    w.location.hash === `#adr-${decision.n}`,
    `decisions: address after a click is ${w.location.hash}`
  );
  check(pressed(decisionRow()), 'decisions: the row does not answer');

  // ---- every view opens under its own title, and every icon it draws has a shape
  check(
    Object.values(D.icons).every(nodes => nodes.length > 0),
    'an icon of the data has no shape'
  );
  for (const view of viewIds) {
    await go(view);
    const empty = $$('svg.ic').filter(svg => svg.children.length === 0).length;
    check(empty === 0, `${view}: ${empty} icons drawn without a shape`);
    check($$('.view-head h1').length === 1, `${view}: not exactly one title`);
    check(title() === titles.get(view), `${view}: opens "${title()}"`);
  }

  // ---- addresses: a brick, a decision, every old link
  const brick = D.fbricks[0];
  await go(slug(brick.id));
  check(title() === titles.get('fonctions'), 'address of a functional brick: wrong view');
  check(pressed($(`.tile[data-id="${brick.id}"]`)), 'address of a functional brick: not selected');
  await go(`adr-${D.adrs[0].n}`);
  check(text('.insp .insp-k').startsWith('ADR-'), 'address of a decision: no detail');
  for (const [old, target] of Object.entries(P.aliases)) {
    await go(old);
    check(title() === titles.get(target), `old address ${old} opens "${title()}"`);
  }
  await go('couverture');
  click($('.brand'), 'the link back to the global diagram');
  await tick(30);
  check(title() === master.title, `the brand link opens "${title()}", not the global diagram`);

  // ---- search
  const q = $('#q');
  const boxes = P.plans
    .filter(p => p.id !== P.master)
    .flatMap(p => p.diagrams.flatMap(diagram => diagram.nodes.map(node => ({ plan: p, node }))));
  const names = P.plans.flatMap(p =>
    p.diagrams.flatMap(diagram => diagram.nodes.map(node => node.t.toLowerCase()))
  );
  const unique = boxes.find(
    ({ node }) => names.filter(name => name.includes(node.t.toLowerCase())).length === 1
  );
  const queries = [
    D.bricks[0].name,
    `adr ${decision.n}`,
    D.domains[0].n,
    D.tables[0].n,
    P.doctrine.doors[0].s,
    unique.node.t,
  ];
  const results = () => $$('#results .res');
  for (const query of queries) {
    type(q, query, 'the search field');
    await tick(3);
    check(
      $('#results')?.hidden === false && results().length > 0,
      `search: nothing for "${query}"`
    );
  }
  type(q, NO_MATCH, 'the search field');
  await tick(3);
  check($('#results')?.hidden === false && results().length === 0, 'search: no empty answer');
  // A reader types a plain apostrophe; the page writes a typographic one.
  const typographic = [...boxes.map(({ node }) => node.t), ...D.bricks.map(b => b.name)].find(
    name => name.includes('’')
  );
  if (typographic) {
    type(q, typographic.replaceAll('’', "'"), 'the search field');
    await tick(3);
    check(
      results().some(result => result.querySelector('.res-t')?.textContent === typographic),
      `search: "${typographic}" is not found when typed with a plain apostrophe`
    );
  }
  type(q, unique.node.t, 'the search field');
  await tick(3);
  const found = results().find(
    result =>
      result.querySelector('.res-t')?.textContent === unique.node.t &&
      result.querySelector('.res-s')?.textContent === unique.plan.title
  );
  click(found, `the search result for the box "${unique.node.t}"`);
  await tick(40);
  check(title() === unique.plan.title, `search: opens "${title()}" for a box of ${unique.plan.id}`);
  check($('.dn[aria-pressed="true"]') !== null, 'search: the box is not selected');
  return { plans: P.plans.length, views: viewIds.length };
}

main()
  .then(({ plans, views }) => {
    const page = path.relative(ROOT, PAGE).replaceAll('\\', '/');
    if (failures.length) {
      console.error(`Architecture plan page: ${failures.length} failure(s) in ${page}`);
      for (const failure of failures.slice(0, SHOWN)) console.error(`  ${failure}`);
      if (failures.length > SHOWN) console.error(`  … and ${failures.length - SHOWN} more`);
      process.exit(1);
    }
    console.log(
      `Architecture plan page renders: ${plans} plans, ${views} views, journeys, ` +
        'inventories, coverage, search, addresses.'
    );
    process.exit(0);
  })
  .catch(error => {
    console.error('Architecture plan page: the smoke test crashed.');
    console.error(error);
    process.exit(1);
  });
