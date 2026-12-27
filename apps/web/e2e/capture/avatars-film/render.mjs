/**
 * Renders the film of the 3D avatars and publishes it with its record.
 *
 *   node apps/web/e2e/capture/avatars-film/render.mjs                 writes public/landing/avatars
 *   node apps/web/e2e/capture/avatars-film/render.mjs --draft <dir>   keeps it elsewhere
 *   … --master <file>                                                also keeps the lossless film
 *   … --stills                                                       paints, instead of the film, the
 *                        still picture of every published body; `package_model_art.mjs` follows
 *
 * The page is built by the web's own Vite on the application's sources, opened in Chrome on the
 * computer's graphics card, and asked for one picture after the other; ffmpeg writes a VP9 film, an
 * H.264 one for who cannot read it, and the poster. The record says the revision of each file and
 * when each part begins: the page's words follow it (`src/lib/landing/avatars-film.ts`).
 */
import { execFileSync, spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import {
  copyFileSync,
  createReadStream,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  rmSync,
  statSync,
  writeFileSync,
} from 'node:fs';
import http from 'node:http';
import { createRequire } from 'node:module';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const web = path.resolve(here, '../../..');
const draft = process.argv.indexOf('--draft');
const keepMaster = process.argv.indexOf('--master');
const out =
  draft > 0 ? path.resolve(process.argv[draft + 1]) : path.join(web, 'public/landing/avatars');
/** The poster is the whole company waving: this long before the end. */
const POSTER_BEFORE_END = 1.5;
/** The H.264 film's average rate: about 65 kB a second, for a film of two minutes. */
const MP4_BITRATE = '520k';
/**
 * The VP9 film is made at constant quality. At an average rate, the encoder had spent its budget
 * before the end: the whole company, the richest part, got 157 kbit/s and came out in blocks
 * (measured 2026-12-20). At this quality every part keeps its SSIM above 0.98, in about 7 MB.
 */
const VP9_QUALITY = '50';
/** Under this mean SSIM against its master, a part is refused, and nothing is published. */
const LEAST_SSIM = 0.97;
/** A player guesses the colours of a film that does not name them. */
const BT709 = [
  ...['-colorspace', 'bt709', '-color_primaries', 'bt709'],
  ...['-color_trc', 'bt709', '-color_range', 'tv'],
];
const INHERIT = { stdio: ['ignore', 'inherit', 'inherit'] };

const { build } = await import(
  pathToFileURL(createRequire(path.join(web, 'package.json')).resolve('vite')).href
);
const { chromium } = createRequire(path.join(web, 'e2e/package.json'))('@playwright/test');

const dist = mkdtempSync(path.join(tmpdir(), 'avatars-film-'));
await build({
  configFile: false,
  root: here,
  base: './',
  publicDir: false,
  logLevel: 'error',
  cacheDir: path.join(dist, '.vite'),
  resolve: { alias: { '@': path.join(web, 'src') } },
  define: { 'process.env.NODE_ENV': '"production"' },
  build: { outDir: dist, emptyOutDir: false, target: 'es2022' },
});

const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript' };
const server = http.createServer((request, answer) => {
  const { pathname } = new URL(request.url, 'http://film');
  const root = pathname.startsWith('/avatars/') ? path.join(web, 'public') : dist;
  const file = path.join(root, path.normalize(pathname));
  if (!file.startsWith(root) || !existsSync(file) || !statSync(file).isFile()) {
    answer.writeHead(404).end();
    return;
  }
  answer.writeHead(200, {
    'content-type': TYPES[path.extname(file)] ?? 'application/octet-stream',
  });
  createReadStream(file).pipe(answer);
});
await new Promise(done => server.listen(0, '127.0.0.1', done));

const browser = await chromium.launch({
  channel: 'chrome',
  args: ['--ignore-gpu-blocklist', '--enable-gpu'],
});
let failed = null;
try {
  const page = await browser.newPage();
  page.on('pageerror', error => console.error(error.message));
  await page.goto(`http://127.0.0.1:${server.address().port}/index.html`);
  await page.waitForFunction(() => document.title !== 'wait', null, { timeout: 60_000 });
  const title = await page.title();
  if (title !== 'ready') throw new Error(title);
  if (process.argv.includes('--stills')) {
    const root = draft > 0 ? out : path.join(web, 'public');
    for (const [name, picture] of await page.evaluate(() => window.paintStills())) {
      const target = path.join(root, name);
      mkdirSync(path.dirname(target), { recursive: true });
      writeFileSync(target, Buffer.from(picture.slice(picture.indexOf(',') + 1), 'base64'));
      console.log(name, statSync(target).size);
    }
  } else await film(page);
} catch (error) {
  failed = error;
} finally {
  await browser.close();
  server.close();
  rmSync(dist, { recursive: true, force: true });
}
if (failed) throw failed;

/**
 * How much of its master each part of an encoded film keeps: the mean SSIM of its pictures.
 *
 * @param {string} master - The lossless film.
 * @param {string} encoded - One of its encodings.
 * @param {number[]} starts - When each part begins, in seconds.
 * @param {number} fps - Pictures a second.
 * @returns {number[]} One mean a part, in order.
 */
function keptPerPart(master, encoded, starts, fps) {
  const report = execFileSync(
    'ffmpeg',
    [
      ...['-hide_banner', '-loglevel', 'error', '-i', encoded, '-i', master, '-lavfi'],
      '[0:v]format=yuv420p[a];[1:v]format=yuv420p[b];[a][b]ssim=stats_file=-',
      ...['-f', 'null', '-'],
    ],
    { encoding: 'utf8', maxBuffer: 1 << 28 }
  );
  const each = [...report.matchAll(/All:([0-9.]+)/g)].map(match => Number(match[1]));
  if (each.length === 0) throw new Error(`no SSIM read for ${encoded}`);
  return starts.map((start, i) => {
    const from = Math.round(start * fps),
      to = i + 1 < starts.length ? Math.round(starts[i + 1] * fps) : each.length;
    const slice = each.slice(from, to);
    return slice.reduce((sum, value) => sum + value, 0) / slice.length;
  });
}

async function film(page) {
  const fps = await page.evaluate(() => window.film.fps);

  mkdirSync(out, { recursive: true });
  const name = extension => path.join(out, `avatars-film.${extension}`);
  // encoded beside the master first: a film is published only once every part was looked at
  const staged = extension => path.join(dist, `avatars-film.${extension}`);
  const quiet = ['-hide_banner', '-loglevel', 'error', '-y'];
  // A master first, then each encoding in two passes: the second one knows where the bits go.
  const master = path.join(dist, 'master.mkv');
  const ffmpeg = spawn(
    'ffmpeg',
    [
      ...quiet,
      ...['-f', 'image2pipe', '-framerate', String(fps), '-c:v', 'png', '-i', '-'],
      ...['-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv444p'],
      ...['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '4', ...BT709, master],
    ],
    { stdio: ['pipe', 'inherit', 'inherit'] }
  );
  const closed = new Promise((done, refuse) =>
    ffmpeg.on('close', code => (code === 0 ? done() : refuse(new Error(`ffmpeg ${code}`))))
  );

  const begins = new Map();
  let count = 0;
  for (let over = false; !over;) {
    const batch = await page.evaluate(() => {
      const pictures = [];
      for (let i = 0; i < 20; i += 1) {
        const picture = window.film.next();
        if (!picture) return { pictures, over: true };
        pictures.push([window.film.part, picture.slice(picture.indexOf(',') + 1)]);
      }
      return { pictures, over: false };
    });
    for (const [part, encoded] of batch.pictures) {
      if (!begins.has(part)) begins.set(part, count / fps);
      count += 1;
      if (!ffmpeg.stdin.write(Buffer.from(encoded, 'base64')))
        await new Promise(done => ffmpeg.stdin.once('drain', done));
    }
    over = batch.over;
  }
  ffmpeg.stdin.end();
  await closed;
  if (keepMaster > 0) copyFileSync(master, path.resolve(process.argv[keepMaster + 1]));

  // A whole picture where each part begins: « next » lands there without decoding what precedes.
  const wholes = [...begins.values()].map(at => Math.max(at - 0.5 / fps, 0).toFixed(4)).join(',');
  const encode = (args, target) => {
    const passes = path.join(dist, 'passes');
    const common = [...quiet, '-i', master, '-an', '-pix_fmt', 'yuv420p', '-g', '300', ...BT709];
    common.push('-force_key_frames', wholes, ...args);
    const log = ['-passlogfile', passes];
    execFileSync('ffmpeg', [...common, '-pass', '1', ...log, '-f', 'null', '-'], INHERIT);
    execFileSync('ffmpeg', [...common, '-pass', '2', ...log, target], INHERIT);
  };
  const vp9 = ['-c:v', 'libvpx-vp9', '-b:v', '0', '-crf', VP9_QUALITY];
  vp9.push('-deadline', 'good', '-cpu-used', '1', '-row-mt', '1', '-threads', '8');
  encode([...vp9, '-tile-columns', '2'], staged('webm'));
  // a level that the chips of older phones promise to read: it bounds how many pictures they keep
  const h264 = ['-c:v', 'libx264', '-b:v', MP4_BITRATE, '-preset', 'slower', '-tune', 'animation'];
  encode([...h264, '-level', '4.0', '-movflags', '+faststart'], staged('mp4'));
  const parts = [...begins.keys()],
    starts = [...begins.values()];
  for (const extension of ['webm', 'mp4']) {
    const kept = keptPerPart(master, staged(extension), starts, fps);
    const poor = parts.filter((_, i) => kept[i] < LEAST_SSIM);
    console.log(extension, parts.map((part, i) => `${part} ${kept[i].toFixed(3)}`).join(', '));
    if (poor.length > 0)
      throw new Error(`${extension}: ${poor.join(', ')} under SSIM ${LEAST_SSIM}`);
  }
  for (const extension of ['webm', 'mp4']) copyFileSync(staged(extension), name(extension));

  const seconds = count / fps;
  execFileSync('ffmpeg', [
    ...quiet,
    ...['-ss', String(seconds - POSTER_BEFORE_END), '-i', master, '-frames:v', '1'],
    ...['-c:v', 'libwebp', '-quality', '82', name('webp')],
  ]);
  const revision = extension =>
    createHash('sha256')
      .update(readFileSync(name(extension)))
      .digest('hex')
      .slice(0, 12);
  const record = {
    seconds: Math.round(seconds * 10) / 10,
    frames: count,
    fps,
    webm: revision('webm'),
    mp4: revision('mp4'),
    poster: revision('webp'),
    begins: [...begins.values()].map(at => Math.round(at * 1000) / 1000),
  };
  writeFileSync(name('json'), `${JSON.stringify(record, null, 2)}\n`);
  for (const extension of ['webm', 'mp4', 'webp'])
    console.log(name(extension), Math.round(statSync(name(extension)).size / 1024), 'kB');
  console.log(record.seconds, 's', [...begins.keys()].join(' '));
}
