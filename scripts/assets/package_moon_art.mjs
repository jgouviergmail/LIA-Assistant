#!/usr/bin/env node
/**
 * The night's moon, one still: it stands behind the whole companion, larger than
 * it (ADR-294, follow-up of 2026-12-13). Its side is a power of two, crisp up to
 * about 250 CSS pixels on a two-density screen.
 *
 * Usage: node package_moon_art.mjs inputs.json public/avatars/moon/v1
 * Records: key `moon`, the reviewed raster of `moon_backdrop_art.py`, and the
 * exact authoring note (the generator, its source drawing and that drawing's
 * hash) as its prompt.
 */
import { readFile } from 'node:fs/promises';
import { join, resolve } from 'node:path';
import { encodeArtwork, isMain, publishImmutablePack } from './art-packaging.mjs';

export const MOON_ART_SIZE = [512, 512];

export async function publishMoonArt(inputs, outputPath) {
  if (!Array.isArray(inputs) || inputs.length !== 1 || inputs[0]?.key !== 'moon')
    throw new Error('The night moon requires exactly one `moon` artwork');
  const [width, height] = MOON_ART_SIZE;
  return publishImmutablePack(outputPath, 40 * 1024, async stage => {
    const result = await encodeArtwork(
      inputs[0],
      join(stage, 'moon.webp'),
      width,
      height,
      32 * 1024
    );
    return {
      version: 1,
      total_bytes: result.record.bytes,
      source:
        "The context pack's night crescent (avatars/context/v1/night.webp) enlarged by " +
        'scripts/assets/moon_backdrop_art.py, its outline redrawn crisp; it stands behind the companion',
      artwork: { moon: result.artwork },
      assets: { moon: { ...result.record, alpha: true } },
      delivery: { codec: 'WebP', quality: 94, animation: false },
    };
  });
}

if (isMain(import.meta.url)) {
  const [inputPath, outputPath] = process.argv.slice(2);
  if (!inputPath || !outputPath)
    throw new Error('Expected reviewed moon inputs and version directory');
  const inputs = JSON.parse(await readFile(resolve(inputPath), 'utf8'));
  const manifest = await publishMoonArt(inputs, resolve(outputPath));
  process.stdout.write(`moon/v1: ${manifest.total_bytes} bytes\n`);
}
