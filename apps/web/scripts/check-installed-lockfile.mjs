#!/usr/bin/env node
/**
 * Refuse to vouch for the local gates when `node_modules` is not what the lockfile pins.
 *
 * Runs first in `task lint:frontend`: eslint and tsc read the installed packages, and a
 * green verdict over stale ones says nothing about the production build, which installs
 * from the lockfile (see `installed-lockfile.mjs`). In CI the install is frozen, so this
 * holds by construction; on a workstation it catches a lockfile that moved under an
 * install nobody refreshed.
 *
 * Usage (from apps/web): node scripts/check-installed-lockfile.mjs
 */
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

import { drift, pinnedVersions } from './installed-lockfile.mjs';

const MODULES = fileURLToPath(new URL('../node_modules/', import.meta.url));
const LOCKFILE = new URL('../../../pnpm-lock.yaml', import.meta.url);

/** @param {string} name */
function installed(name) {
  const manifest = join(MODULES, name, 'package.json');
  if (!existsSync(manifest)) return null;
  return JSON.parse(readFileSync(manifest, 'utf8')).version ?? null;
}

const pinned = pinnedVersions(readFileSync(LOCKFILE, 'utf8'), 'apps/web');
const found = drift(pinned, installed);
if (found.length) {
  console.error(`❌ ${found.length} installed package(s) differ from pnpm-lock.yaml:`);
  for (const item of found)
    console.error(
      `   ${item.name}: installed ${item.installed ?? 'nothing'}, lockfile ${item.pinned}`
    );
  console.error(
    '\nThe checks that follow would read packages production never installs.' +
      '\nRe-align from the repository root with `pnpm install --frozen-lockfile`, then run them again.'
  );
  process.exit(1);
}
console.log(`✅ ${pinned.length} direct dependencies installed as pnpm-lock.yaml pins them.`);
