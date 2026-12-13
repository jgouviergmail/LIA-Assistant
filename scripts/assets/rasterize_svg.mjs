#!/usr/bin/env node
/**
 * Rasterize a still SVG drawing to a transparent PNG at an exact size, offline.
 *
 * ffmpeg (the packaging encoder) has no SVG decoder, so the drawing is painted by
 * the pinned Chromium the hermetic e2e package already installs: no new
 * dependency. Usage: node rasterize_svg.mjs <in.svg> <out.png> <width> <height>
 */
import { readFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { dirname, resolve } from 'node:path';

const here = dirname(fileURLToPath(import.meta.url));
const require = createRequire(resolve(here, '../../apps/web/e2e/package.json'));
const { chromium } = require('@playwright/test');

const [input, output, widthArg, heightArg] = process.argv.slice(2);
const width = Number(widthArg);
const height = Number(heightArg);
if (!input || !output || !Number.isInteger(width) || !Number.isInteger(height))
  throw new Error('Expected <in.svg> <out.png> <width> <height>');
const svg = await readFile(resolve(input), 'utf8');
if (!svg.startsWith('<svg xmlns="http://www.w3.org/2000/svg"'))
  throw new Error('Expected a standalone SVG drawing');

const browser = await chromium.launch();
try {
  const page = await browser.newPage({ viewport: { width, height }, deviceScaleFactor: 1 });
  const source = `data:image/svg+xml;base64,${Buffer.from(svg).toString('base64')}`;
  await page.setContent(
    '<!doctype html><body style="margin:0;background:transparent">' +
      `<img id="art" alt="" style="display:block;width:${width}px;height:${height}px" src="${source}">`
  );
  await page.waitForFunction(() => {
    const art = document.getElementById('art');
    return art instanceof HTMLImageElement && art.complete && art.naturalWidth > 0;
  });
  await page.locator('#art').screenshot({ path: resolve(output), omitBackground: true });
} finally {
  await browser.close();
}
process.stdout.write(`${output}: ${width}x${height}\n`);
