/**
 * Write the manifest of a 3D companion: what each published file weighs and its hash, and
 * where it comes from. The files themselves are made by `export_bip3d.py` (the body and the
 * props) and by the application's own portrait painter (the still picture), so that what
 * stands behind the model is the model.
 *
 *   node scripts/assets/package_model_art.mjs bip3d apps/web/public/avatars/bip3d/v1
 */
import { createHash } from 'node:crypto';
import { readFileSync, writeFileSync } from 'node:fs';
import path from 'node:path';

const FILES = ['model.bin', 'props.bin', 'still.webp'];
const [character, directory] = process.argv.slice(2);
if (!character || !directory)
  throw new Error('usage: package_model_art.mjs <character> <directory>');

const assets = Object.fromEntries(
  FILES.map(name => {
    const bytes = readFileSync(path.join(directory, name));
    return [
      name,
      { bytes: bytes.length, sha256: createHash('sha256').update(bytes).digest('hex') },
    ];
  })
);
const manifest = {
  version: Number(/v(\d+)$/.exec(path.resolve(directory))?.[1]),
  character,
  source:
    'Original geometry written for LIA (scripts/assets/export_bip3d.py, run in Blender); the still picture is the same model, painted once by the application',
  total_bytes: Object.values(assets).reduce((total, asset) => total + asset.bytes, 0),
  assets,
};
writeFileSync(path.join(directory, 'manifest.json'), `${JSON.stringify(manifest, null, 2)}\n`);
console.log(`${character}: ${manifest.total_bytes} bytes in ${FILES.length} files`);
