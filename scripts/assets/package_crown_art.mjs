#!/usr/bin/env node
/**
 * Half the frost crown's circumference, one still: the native ring and its
 * fitted fallback both read it (ADR-294, follow-up of 2026-12-08). Both
 * dimensions are powers of two, because the native texture is mipmapped.
 *
 * Usage: node package_crown_art.mjs inputs.json public/avatars/crown/v1
 * Records: key `crown`, the reviewed raster of `frost_crown_art.py`, and the
 * exact authoring note (the generator and its version) as its prompt.
 */
import { readFile } from 'node:fs/promises';
import { join, resolve } from 'node:path';
import { encodeArtwork, isMain, publishImmutablePack } from './art-packaging.mjs';

export const CROWN_ART_SIZE = [512, 128];

export async function publishCrownArt(inputs, outputPath) {
  if (!Array.isArray(inputs) || inputs.length !== 1 || inputs[0]?.key !== 'crown')
    throw new Error('The frost crown requires exactly one `crown` artwork');
  const [width, height] = CROWN_ART_SIZE;
  return publishImmutablePack(outputPath, 48 * 1024, async stage => {
    const result = await encodeArtwork(
      inputs[0],
      join(stage, 'crown.webp'),
      width,
      height,
      40 * 1024
    );
    return {
      version: 1,
      total_bytes: result.record.bytes,
      source:
        'Original vector frost crown (scripts/assets/frost_crown_art.py), half its circumference; ' +
        'native geometry wraps it around each head and mirrors the other half',
      artwork: { crown: result.artwork },
      assets: { crown: { ...result.record, alpha: true } },
      delivery: { codec: 'WebP', quality: 94, animation: false },
    };
  });
}

if (isMain(import.meta.url)) {
  const [inputPath, outputPath] = process.argv.slice(2);
  if (!inputPath || !outputPath)
    throw new Error('Expected reviewed crown inputs and version directory');
  const inputs = JSON.parse(await readFile(resolve(inputPath), 'utf8'));
  const manifest = await publishCrownArt(inputs, resolve(outputPath));
  process.stdout.write(`crown/v1: ${manifest.total_bytes} bytes\n`);
}
