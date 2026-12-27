/**
 * Write the manifest of 3D companions: what each published file weighs and its hash, and
 * where it comes from. The shapes are made by `export_companion.py` (a body and what is cut to
 * it) and `export_props.py` (what they share), run in Blender; each still picture is the same
 * model painted once by the application's own composer, so that what stands behind the model is
 * the model.
 *
 *   node scripts/assets/package_model_art.mjs apps/web/public/avatars/boulon3d/v2 [more folders]
 */
import { createHash } from 'node:crypto';
import { readFileSync, readdirSync, writeFileSync } from 'node:fs';
import path from 'node:path';

const directories = process.argv.slice(2);
if (directories.length === 0)
  throw new Error('usage: package_model_art.mjs <published directory> [more directories]');

for (const directory of directories) {
  const [character, version] = path.resolve(directory).split(path.sep).slice(-2);
  const files = readdirSync(directory)
    .filter(name => /\.(bin|webp)$/.test(name))
    .sort();
  const assets = Object.fromEntries(
    files.map(name => {
      const bytes = readFileSync(path.join(directory, name));
      return [
        name,
        { bytes: bytes.length, sha256: createHash('sha256').update(bytes).digest('hex') },
      ];
    })
  );
  const manifest = {
    version: Number(/^v(\d+)$/.exec(version)?.[1]),
    character,
    source:
      'Original geometry written for LIA (scripts/assets/export_companion.py and export_props.py, run in Blender); a still picture is the same model, painted once by the application',
    total_bytes: Object.values(assets).reduce((total, asset) => total + asset.bytes, 0),
    assets,
  };
  writeFileSync(path.join(directory, 'manifest.json'), `${JSON.stringify(manifest, null, 2)}\n`);
  console.log(`${character}/${version}: ${manifest.total_bytes} bytes in ${files.length} files`);
}
