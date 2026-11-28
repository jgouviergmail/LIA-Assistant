/**
 * What the lockfile pins for this package, and what is actually installed.
 *
 * Every local gate (eslint, tsc, vitest) reads `node_modules`, while the production
 * image installs from the lockfile. When the two drift apart, the local gates are
 * green against packages production will never see: on 2026-11-18 the host still
 * had i18next 26 when the lockfile pinned 27, and the production build failed on
 * types no local check had read. Pure functions; the runner is
 * `check-installed-lockfile.mjs`.
 */

/** The dependency groups of one importer of a pnpm v9 lockfile. */
const GROUPS = ['dependencies', 'devDependencies', 'optionalDependencies'];

/**
 * Read one importer's pinned versions out of a pnpm lockfile, without a YAML parser.
 *
 * @param {string} text - The lockfile's text.
 * @param {string} importer - The importer's path, e.g. `apps/web`.
 * @returns {{ name: string, version: string, optional: boolean }[]} Each direct
 *   dependency with the version the lockfile resolves it to; workspace links and
 *   local files are left out, they have no version to compare.
 */
export function pinnedVersions(text, importer) {
  const lines = text.split(/\r?\n/);
  const start = lines.indexOf('importers:');
  if (start < 0) throw new Error('No importers in this lockfile');
  const head = lines.findIndex(
    (line, index) => index > start && (line === `  ${importer}:` || line === `  '${importer}':`)
  );
  if (head < 0) throw new Error(`The lockfile has no importer ${importer}`);
  const pinned = [];
  let group = null,
    name = null;
  for (const line of lines.slice(head + 1)) {
    // The next importer, or the next top-level section, ends this one.
    if (/^ {0,2}\S/.test(line)) break;
    const opened = /^ {4}(\w+):$/.exec(line);
    if (opened) {
      group = GROUPS.includes(opened[1]) ? opened[1] : null;
      name = null;
      continue;
    }
    const named = /^ {6}('?)(.+?)\1:$/.exec(line);
    if (named) {
      name = group ? named[2] : null;
      continue;
    }
    const version = /^ {8}version: (.+)$/.exec(line);
    if (!version || !name) continue;
    const value = version[1].trim().replace(/^'|'$/g, '');
    if (/^(link|file|workspace):/.test(value)) continue;
    // What follows the version in parentheses are the peers it was resolved with.
    const bare = value.split('(')[0];
    // An alias resolves to another package: `name@version`.
    const at = bare.lastIndexOf('@');
    pinned.push({
      name,
      version: at > 0 ? bare.slice(at + 1) : bare,
      optional: group === 'optionalDependencies',
    });
  }
  return pinned;
}

/**
 * Compare what the lockfile pins with what is installed.
 *
 * @param {{ name: string, version: string, optional: boolean }[]} pinned
 * @param {(name: string) => string | null} installed - The installed version of a
 *   package, or null when it is not installed at all.
 * @returns {{ name: string, pinned: string, installed: string | null }[]} Every
 *   dependency installed at another version, or missing; an optional dependency
 *   absent from this platform is no drift.
 */
export function drift(pinned, installed) {
  const found = [];
  for (const item of pinned) {
    const version = installed(item.name);
    if (version === null && item.optional) continue;
    if (version !== item.version)
      found.push({ name: item.name, pinned: item.version, installed: version });
  }
  return found;
}
