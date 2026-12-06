#!/usr/bin/env node
/**
 * Write the landing's chapter illustrations from the owner's masters (owner request 2026-12-05).
 *
 * The masters are one folder, as the owner keeps them: the French pictures at its root as PNG,
 * every other language in a sub-folder named by its code (`EN/`, `DE/`, `ES/`, `IT/`, `ZH/`), each
 * picture there prefixed by that code (`EN_<name>.webp`). A picture's name is its chapter's
 * French one; `MASTER_NAMES` maps each to the id `src/lib/landing/chapter-illustrations.ts`
 * declares (that module is loaded through Node's type stripping, so the script cannot write a
 * name the page does not read).
 *
 * Writes `public/landing/chapters/<language>/<id>-<width>.webp` for every width the module
 * lists — never enlarged — and `public/landing/chapters/manifest.json`, the SHA-256 of every
 * master, the revision each address carries. A missing master stops the run before anything is
 * written; files no illustration names any more are removed. The guard
 * `src/lib/landing/__tests__/chapter-illustrations.guard.test.ts` holds the files to the module.
 *
 * Why files rather than the image optimizer: ADR-330. sharp is the encoder Next itself ships,
 * resolved from there as `build-capture-variants.mjs` does, with the same WebP 82 / effort 6.
 *
 * Usage (from the repository root):
 *     node apps/web/scripts/build-chapter-illustrations.mjs "<masters folder>"
 */
import { createHash } from 'node:crypto';
import { existsSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import {
  CHAPTER_ILLUSTRATION_IDS,
  CHAPTER_ILLUSTRATION_LANGUAGES,
  CHAPTER_ILLUSTRATION_WIDTHS,
  CHAPTER_ILLUSTRATIONS_DIRECTORY,
  CHAPTER_ILLUSTRATIONS_MANIFEST,
  chapterIllustrationPath,
} from '../src/lib/landing/chapter-illustrations.ts';
import { formatJson } from './format-json.mjs';

const require = createRequire(import.meta.url);
const sharp = require(
  require.resolve('sharp', { paths: [dirname(require.resolve('next/package.json'))] })
);

const WEBP = { quality: 82, effort: 6 };

/** Each illustration's master, by its chapter's French name (the owner's file names). */
const MASTER_NAMES = {
  tools: 'LIA, ton assistant IA personnel',
  act: 'LIA _ Avant, pendant et après vos échanges',
  know: 'LIA, le contexte de ta journée',
  anticipate: 'LIA reprend le dossier au bon moment',
  control: 'LIA, ton agent IA en toute confiance',
  grow: 'LIA, de tes sources au livrable',
  connect: 'LIA, ton entourage connecté',
  inform: 'LIA, ton univers intelligent en français',
  document: 'LIA, tout ton travail centralisé',
  practice: 'LIA _ Répète, pratique, concentre-toi',
  world: 'Bienvenue dans le monde de LIA',
  arguments: 'LIA, votre agent IA personnel',
};

const here = fileURLToPath(new URL('.', import.meta.url));
const publicDir = resolve(here, '..', 'public');
const onDisk = publicPath => join(publicDir, ...publicPath.split('/').filter(Boolean));

const [mastersArg] = process.argv.slice(2);
if (!mastersArg) {
  console.error('usage: build-chapter-illustrations.mjs <masters folder>');
  process.exit(2);
}
const mastersDir = resolve(mastersArg);

/** A folder's files by their NFC name: OneDrive may hand the accents decomposed. */
function filesOf(folder) {
  if (!existsSync(folder)) return new Map();
  return new Map(readdirSync(folder).map(name => [name.normalize('NFC'), join(folder, name)]));
}

/** Where a language's master of an illustration is, or null when the folder holds none. */
function masterOf(id, language) {
  const name = MASTER_NAMES[id].normalize('NFC');
  if (language === 'fr') return filesOf(mastersDir).get(`${name}.png`) ?? null;
  const code = language.toUpperCase();
  return filesOf(join(mastersDir, code)).get(`${code}_${name}.webp`) ?? null;
}

// Every master first: a run that would leave a language half-drawn writes nothing.
const missing = [];
const masters = [];
for (const id of CHAPTER_ILLUSTRATION_IDS) {
  if (!(id in MASTER_NAMES)) missing.push(`${id}: no master name declared`);
  for (const language of CHAPTER_ILLUSTRATION_LANGUAGES) {
    const path = id in MASTER_NAMES ? masterOf(id, language) : null;
    if (path === null) missing.push(`${language}/${id}`);
    else masters.push({ id, language, path });
  }
}
if (missing.length > 0) {
  console.error(`missing masters in ${mastersDir}:\n  ${missing.join('\n  ')}`);
  process.exit(1);
}

const sources = {};
const expected = new Set(['manifest.json']);
for (const { id, language, path } of masters) {
  mkdirSync(onDisk(`${CHAPTER_ILLUSTRATIONS_DIRECTORY}/${language}`), { recursive: true });
  const bytes = readFileSync(path);
  const image = sharp(bytes, { limitInputPixels: false });
  for (const width of CHAPTER_ILLUSTRATION_WIDTHS) {
    const variant = chapterIllustrationPath(id, language, width);
    await image
      .clone()
      .resize({ width, withoutEnlargement: true })
      .webp(WEBP)
      .toFile(onDisk(variant));
    expected.add(variant.slice(CHAPTER_ILLUSTRATIONS_DIRECTORY.length + 1));
  }
  sources[language] = {
    ...sources[language],
    [id]: { sha256: createHash('sha256').update(bytes).digest('hex') },
  };
  console.log(`${language}/${id}: ${CHAPTER_ILLUSTRATION_WIDTHS.length} webp`);
}

// What no illustration names any more leaves with its name.
let removed = 0;
const root = onDisk(CHAPTER_ILLUSTRATIONS_DIRECTORY);
for (const entry of readdirSync(root, { withFileTypes: true })) {
  if (entry.isDirectory()) {
    for (const name of readdirSync(join(root, entry.name))) {
      if (!expected.has(`${entry.name}/${name}`)) {
        rmSync(join(root, entry.name, name));
        removed += 1;
      }
    }
  } else if (!expected.has(entry.name)) {
    rmSync(join(root, entry.name));
    removed += 1;
  }
}

const manifest = {
  generator: 'apps/web/scripts/build-chapter-illustrations.mjs',
  widths: [...CHAPTER_ILLUSTRATION_WIDTHS],
  webp: WEBP,
  sources,
};
writeFileSync(onDisk(CHAPTER_ILLUSTRATIONS_MANIFEST), formatJson(manifest));
console.log(
  `${masters.length} illustrations, ${expected.size - 1} variants written to ${root}` +
    (removed ? `, ${removed} orphan(s) removed` : '')
);
