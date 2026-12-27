#!/usr/bin/env node
/**
 * Say which translations of the user guide are behind their French, and record
 * the ones that have been redone (`user-guide-parts.mjs` says how).
 *
 * Recording is a statement, never a repair: name a part here once its five
 * translations say what its French says today.
 *
 * Usage (from the repository root):
 *     node apps/web/scripts/user-guide-stamp.mjs              # what is behind
 *     node apps/web/scripts/user-guide-stamp.mjs mail voice   # these parts are translated again
 *     node apps/web/scripts/user-guide-stamp.mjs --all        # every part is
 */
import { readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

import {
  GUIDE_SOURCE,
  GUIDE_TRANSLATIONS,
  guideParts,
  partsBehind,
  stampsAfter,
  withStamps,
} from './user-guide-parts.mjs';

const directory = fileURLToPath(new URL('../src/data/user-guide/text/', import.meta.url));
const pathOf = lng => join(directory, `${lng}.json`);

function main(names) {
  const source = JSON.parse(readFileSync(pathOf(GUIDE_SOURCE), 'utf8'));
  const parts = Object.keys(guideParts(source));
  const redone = names.includes('--all') ? parts : names;
  const unknown = redone.filter(name => !parts.includes(name));
  if (unknown.length > 0) {
    console.error(`The guide has no part named ${unknown.join(', ')}.`);
    console.error(`Its parts: ${parts.join(', ')}.`);
    return 2;
  }

  let behind = 0;
  for (const lng of GUIDE_TRANSLATIONS) {
    const text = readFileSync(pathOf(lng), 'utf8');
    const src = stampsAfter(source, JSON.parse(text), redone);
    if (redone.length > 0) writeFileSync(pathOf(lng), withStamps(text, src));
    const late = partsBehind(source, { src });
    behind += late.length;
    console.log(`${lng}: ${late.length === 0 ? 'up to date' : `behind on ${late.join(', ')}`}`);
  }
  return behind === 0 ? 0 : 1;
}

process.exitCode = main(process.argv.slice(2));
