#!/usr/bin/env node
/**
 * Layout audit of the architecture plan page, in a real browser.
 *
 * The page lays its diagrams out itself (docs/maps/architecture/plan.js): a box
 * a plan file puts in the wrong cell touches its neighbour, an arrow crosses a
 * box, a label lands on a zone title. jsdom lays nothing out, so this audit opens
 * the page in the pinned Chromium the hermetic e2e package already installs (no
 * new dependency) and measures every diagram of every plan.
 *
 * It measures twice, because the text decides the size of a box: once with the
 * page's web fonts held back (what a reader gets when the font host is blocked),
 * once with them when the network gives them.
 *
 * Usage (from the repository root):
 *   node scripts/audit/architecture_plan_layout.mjs                # the generated file
 *   node scripts/audit/architecture_plan_layout.mjs <page.html>
 *   node scripts/audit/architecture_plan_layout.mjs <https://…>    # as a site serves it
 *
 * Given an address, whatever the browser refuses or reports (a content policy
 * that blocks the page's script, a script error) is a failure too.
 */
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const TARGET = process.argv[2] ?? path.join(ROOT, 'apps/web/public/architecture-plan.html');
const SERVED = /^https?:\/\//.test(TARGET);
const ADDRESS = SERVED ? TARGET : pathToFileURL(path.resolve(TARGET)).href;
const require = createRequire(path.join(ROOT, 'apps/web/e2e/package.json'));
const { chromium } = require('@playwright/test');

const VIEWPORT = { width: 1440, height: 900 };
const FONT_HOSTS = /^https:\/\/fonts\.(googleapis|gstatic)\.com\//;
const SHOWN = 60;

/** Runs IN the page: every diagram of every plan, measured as the browser laid it out. */
async function measure() {
  // Clearances, in CSS pixels of the diagram's own frame (a zoom does not change them).
  const BOX_GAP = 8;
  const ZONE_GAP = 4;
  const TITLE_PAD = 24;
  const SHORTEST_ARROW = 14;
  const STEP = 4;
  const SETTLE_MS = 140;

  const P = window.LIA_PLANS;
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  const near = (a, b, m) =>
    a.x < b.x + b.w + m && a.x + a.w + m > b.x && a.y < b.y + b.h + m && a.y + a.h + m > b.y;
  const within = (pt, b, m) =>
    pt.x > b.x + m && pt.x < b.x + b.w - m && pt.y > b.y + m && pt.y < b.y + b.h - m;
  const issues = [];
  let diagrams = 0;
  if (document.fonts && document.fonts.ready) await document.fonts.ready;

  for (const plan of P.plans) {
    location.hash = plan.id;
    await wait(SETTLE_MS);
    const figures = [...document.querySelectorAll('.fig')];
    if (figures.length !== plan.diagrams.length) {
      issues.push(
        `${plan.id}: ${figures.length} figures drawn for ${plan.diagrams.length} diagrams`
      );
    }
    figures.forEach((figure, index) => {
      const diagram = plan.diagrams[index];
      if (!diagram) return;
      diagrams += 1;
      const say = text => issues.push(`${plan.id}#${index}: ${text}`);
      const stage = figure.querySelector('.stage');
      const W = stage.offsetWidth;
      const H = stage.offsetHeight;
      const boxes = [...stage.querySelectorAll('.dn')].map(el => ({
        id: el.dataset.id,
        x: el.offsetLeft,
        y: el.offsetTop,
        w: el.offsetWidth,
        h: el.offsetHeight,
        el,
      }));
      const known = new Set(boxes.map(box => box.id));
      const zones = [...stage.querySelectorAll('.zone')].map(el => {
        const zone = diagram.zones[Number(el.dataset.z)];
        const label = el.firstElementChild;
        return {
          t: zone.t,
          outer: !!zone.outer,
          members: new Set(zone.nodes),
          x: el.offsetLeft,
          y: el.offsetTop,
          w: el.offsetWidth,
          h: el.offsetHeight,
          title: {
            x: el.offsetLeft + label.offsetLeft,
            y: el.offsetTop + label.offsetTop,
            w: label.offsetWidth,
            h: label.offsetHeight,
          },
        };
      });

      const zoneOf = new Map();
      for (const zone of zones) {
        if (zone.outer) continue;
        for (const id of zone.members) {
          if (zoneOf.has(id)) say(`box ${id} belongs to two zones`);
          zoneOf.set(id, zone.t);
        }
      }
      boxes.forEach((box, i) => {
        if (box.el.scrollWidth > box.el.clientWidth + 1) say(`the text of box ${box.id} overflows`);
        if (box.x < 0 || box.y < 0 || box.x + box.w > W + 1 || box.y + box.h > H + 1) {
          say(`box ${box.id} is outside the diagram`);
        }
        for (const other of boxes.slice(i + 1)) {
          if (near(box, other, BOX_GAP)) say(`boxes ${box.id} and ${other.id} touch`);
        }
      });
      zones.forEach((zone, i) => {
        if (zone.title.w + TITLE_PAD > zone.w) say(`zone "${zone.t}" is narrower than its title`);
        if (zone.outer) return;
        for (const box of boxes) {
          if (!zone.members.has(box.id) && near(box, zone, 0)) {
            say(`box ${box.id} sits in zone "${zone.t}", which does not hold it`);
          }
        }
        for (const other of zones.slice(i + 1)) {
          if (!other.outer && near(zone, other, ZONE_GAP)) {
            say(`zones "${zone.t}" and "${other.t}" touch`);
          }
        }
      });

      const labels = [...stage.querySelectorAll('text.el')].map(el => {
        const box = el.getBBox();
        return { t: el.textContent, x: box.x, y: box.y, w: box.width, h: box.height };
      });
      labels.forEach((label, i) => {
        for (const box of boxes) {
          if (near(label, box, -1)) say(`label "${label.t}" covers box ${box.id}`);
        }
        for (const zone of zones) {
          if (near(label, zone.title, -1))
            say(`label "${label.t}" covers the title of zone "${zone.t}"`);
        }
        for (const other of labels.slice(i + 1)) {
          if (near(label, other, -1)) say(`labels "${label.t}" and "${other.t}" overlap`);
        }
        if (label.x < 0 || label.x + label.w > W || label.y < 0 || label.y + label.h > H) {
          say(`label "${label.t}" is outside the diagram`);
        }
      });

      const arrows = [...stage.querySelectorAll('g.e')];
      for (const arrow of arrows) {
        const line = arrow.querySelector('path.ed');
        const { a, b } = arrow.dataset;
        const name = `arrow ${a} > ${b}`;
        const length = line.getTotalLength();
        if (length < SHORTEST_ARROW) say(`${name} is ${Math.round(length)} px long`);
        const crossed = new Set();
        const titles = new Set();
        let outside = false;
        for (let at = 0; at <= length; at += STEP) {
          const pt = line.getPointAtLength(at);
          if (pt.x < 2 || pt.x > W - 2 || pt.y < 2 || pt.y > H - 2) outside = true;
          for (const box of boxes) {
            if (box.id !== a && box.id !== b && within(pt, box, 1)) crossed.add(box.id);
          }
          for (const zone of zones) if (within(pt, zone.title, 0)) titles.add(zone.t);
        }
        for (const id of crossed) say(`${name} crosses box ${id}`);
        for (const t of titles) say(`${name} crosses the title of zone "${t}"`);
        if (outside) say(`${name} leaves the diagram`);
        for (const end of [a, b]) {
          if (!known.has(end) && !end.startsWith('z:'))
            say(`${name} ends on ${end}, which is no box`);
        }
      }
      if (arrows.length !== diagram.edges.length) {
        say(`${arrows.length} arrows drawn for ${diagram.edges.length}`);
      }
    });
  }
  const loaded = [...document.fonts].filter(font => font.status === 'loaded').length;
  return { issues, diagrams, loaded };
}

async function audit(browser, webFonts) {
  const context = await browser.newContext({ viewport: VIEWPORT, ignoreHTTPSErrors: true });
  try {
    const page = await context.newPage();
    const said = [];
    page.on('pageerror', error => said.push(`script error: ${error.message}`));
    page.on('console', message => {
      const fromFonts = FONT_HOSTS.test(message.location().url ?? '');
      if (SERVED && message.type() === 'error' && !fromFonts)
        said.push(`browser: ${message.text()}`);
    });
    if (!webFonts) await page.route(FONT_HOSTS, route => route.abort());
    const response = await page.goto(ADDRESS, { waitUntil: 'load' });
    if (SERVED && !response?.ok()) said.push(`${ADDRESS} answered ${response?.status()}`);
    try {
      await page.waitForFunction(() => window.LIA_PLANS && document.querySelector('.dn'), null, {
        timeout: 15_000,
      });
    } catch (error) {
      // What the browser said is the reason: a policy that blocks the script, a script error.
      throw new Error(said.length ? said.join(' | ') : error.message.split('\n')[0]);
    }
    const measured = await page.evaluate(measure);
    return { ...measured, issues: [...said, ...measured.issues] };
  } finally {
    await context.close();
  }
}

const browser = await chromium.launch();
let failed = false;
try {
  for (const webFonts of [false, true]) {
    const label = webFonts ? 'with the web fonts' : 'without the web fonts';
    let result;
    try {
      result = await audit(browser, webFonts);
    } catch (error) {
      console.error(`Layout ${label}: the page did not draw. ${error.message.split('\n')[0]}`);
      failed = true;
      continue;
    }
    const { issues, diagrams, loaded } = result;
    if (webFonts && loaded === 0) {
      console.log(`Layout ${label}: not measured, the font host did not answer.`);
      continue;
    }
    if (issues.length) {
      failed = true;
      console.error(`Layout ${label}: ${issues.length} finding(s) over ${diagrams} diagrams`);
      for (const issue of issues.slice(0, SHOWN)) console.error(`  ${issue}`);
      if (issues.length > SHOWN) console.error(`  … and ${issues.length - SHOWN} more`);
    } else {
      console.log(`Layout ${label}: ${diagrams} diagrams measured, nothing touches or crosses.`);
    }
  }
} finally {
  await browser.close();
}
process.exit(failed ? 1 : 0);
