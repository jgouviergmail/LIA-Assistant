import type { Sprite } from '../../src/features/world/art/painter';
import type { Season } from '../../src/features/world/season';
import type { Quality } from '../../src/features/world/types';
import { test, expect } from '../fixtures';
import { installArtOracle } from '../fixtures/world-art';

test('world artwork: relighting preserves exact pixels, anchors and coverage', async ({
  page,
}, info) => {
  await installArtOracle(page);
  const result = await page.evaluate(() => {
    const {
      world,
      paintProp,
      propTextureKey,
      bakeRatio,
      SEASONAL_KINDS,
      trimSprite,
      SpriteLayoutCache,
      shadeSprite,
      nightStrength,
    } = window.worldArtOracle;
    const sizes = (sprite: Sprite) => [
      sprite.canvas.width,
      sprite.canvas.height,
      sprite.width,
      sprite.height,
      sprite.anchorX,
      sprite.anchorY,
    ];
    const image = (sprite: Sprite) => {
      const pixels = sprite.canvas
        .getContext('2d')
        ?.getImageData(0, 0, sprite.canvas.width, sprite.canvas.height).data;
      return pixels && new Uint32Array(pixels.buffer, pixels.byteOffset, pixels.length / 4);
    };
    const free = (sprite: Sprite) => {
      sprite.canvas.width = sprite.canvas.height = 0;
    };
    function equal(a: ArrayLike<number> | undefined, b: ArrayLike<number> | undefined): boolean {
      if (!a || !b) return a === b;
      if (a.length !== b.length) return false;
      for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return false;
      return true;
    }
    function difference(a: Sprite, b: Sprite): string | null {
      if (!equal(sizes(a), sizes(b))) return 'frame';
      if (!equal(a.cover?.top, b.cover?.top) || !equal(a.cover?.bottom, b.cover?.bottom))
        return 'coverage';
      const aPixels = image(a),
        bPixels = image(b);
      if (!aPixels || !bPixels || !equal(aPixels, bPixels)) return 'pixels';
      return null;
    }

    const labels = [
      'La librairie des voyageurs',
      'Travellers bookshop',
      'La librería de los viajeros',
      'Buchhandlung für Reisende',
      'Libreria dei viaggiatori',
      '旅行者书店与语言学习',
    ];
    const signed = new Set(['storefront', 'marketStall', 'kiosk', 'languageSign', 'theatreSign']);
    // Retain each authored garland because its wire depends on the native rasterization boundary.
    const paintings = new Map(
      world.props.map(prop => [
        prop.kind === 'garland' ? prop.id : propTextureKey(prop, false, false),
        prop,
      ])
    );
    const representatives = new Set(new Map(world.props.map(prop => [prop.kind, prop])).values());
    const qualities: Quality[] = ['balanced', 'high'];
    const seasons: Season[] = ['neutral', 'spring', 'summer', 'autumn', 'winter'];
    let comparisons = 0;
    let reusedLayouts = 0;
    let daylightComparisons = 0;
    const cache = new SpriteLayoutCache();
    const failures: string[] = [];
    for (const quality of qualities)
      for (const prop of paintings.values()) {
        const representative = representatives.has(prop);
        for (const season of representative && SEASONAL_KINDS.has(prop.kind)
          ? seasons
          : (['autumn'] as const)) {
          for (const label of representative && signed.has(prop.kind) ? labels : [undefined]) {
            cache.clear();
            const inputs = { ratio: bakeRatio(prop, quality), season, label };
            const paint = () => paintProp(prop, inputs.ratio, true, season, 0, undefined, label);
            const discovery = representative ? 'night' : 'morning';
            const first = cache.trim(
              prop,
              inputs,
              shadeSprite(paint(), nightStrength(discovery), discovery)
            );
            free(first);
            const phases = representative
              ? (['night', 'dawn', 'evening', 'morning'] as const)
              : (['night', 'morning'] as const);
            for (const phase of phases) {
              const make = () => shadeSprite(paint(), nightStrength(phase), phase);
              const expected = trimSprite(make());
              const reused = cache.trim(
                prop,
                inputs,
                make(),
                phase === 'morning' ? 'daylight' : 'tinted'
              );
              if (first.cover && reused.cover === first.cover) reusedLayouts++;
              const reason = difference(expected, reused);
              if (reason && failures.length < 10)
                failures.push([prop.id, quality, season, phase, label, reason].join(' / '));
              comparisons++;
              if (phase === 'morning') daylightComparisons++;
              free(expected);
              free(reused);
            }
          }
        }
      }
    return {
      comparisons,
      reusedLayouts,
      daylightComparisons,
      daylightMinimum: paintings.size * qualities.length,
      failures,
    };
  });
  expect(result.comparisons).toBeGreaterThan(1_000);
  expect(result.reusedLayouts).toBeGreaterThan(1_000);
  expect(result.daylightComparisons).toBeGreaterThanOrEqual(result.daylightMinimum);
  expect(result.failures).toEqual([]);
  await info.attach('light-pixel-oracle', {
    body: JSON.stringify(result),
    contentType: 'application/json',
  });
});
