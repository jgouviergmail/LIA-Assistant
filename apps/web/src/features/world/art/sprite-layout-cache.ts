import type { Season } from '../season';
import type { WorldProp } from '../types';
import type { Sprite } from './painter';
import { trimSpriteWithLayout, type SpriteLayout } from './sprite-trim';

const MAX_LAYOUT_BYTES = 2 * 1024 * 1024;
const MAX_LAYOUTS = 1024;
// Account for frame and crop scalars, identity fields and stored bytes alongside the arrays.
const LAYOUT_METADATA_BYTES = 12 * 8;

interface PaintInputs {
  readonly ratio: number;
  readonly season: Season;
  readonly label: string | undefined;
}
interface Entry {
  readonly inputs: PaintInputs;
  readonly layout: SpriteLayout;
  readonly bytes: number;
}

/** Geometry of static colour textures within one renderer. The prop reference carries the
 * authored appearance, including details that the existing shared texture key can omit. */
export class SpriteLayoutCache {
  private readonly entries = new Map<WorldProp, Entry>();
  private used = 0;

  constructor(
    private readonly maxBytes = MAX_LAYOUT_BYTES,
    private readonly maxEntries = MAX_LAYOUTS
  ) {}

  get bytes(): number {
    return this.used;
  }

  trim(
    prop: WorldProp,
    inputs: PaintInputs,
    sprite: Sprite,
    light: 'daylight' | 'tinted' = 'tinted'
  ): Sprite {
    const kept = this.entries.get(prop);
    const compatible =
      kept &&
      kept.inputs.ratio === inputs.ratio &&
      kept.inputs.season === inputs.season &&
      kept.inputs.label === inputs.label;
    // Chromium's accelerated rasterizer needs the read to reproduce the garland's thin strokes.
    const replay = light === 'daylight' && prop.kind !== 'garland';
    const result = trimSpriteWithLayout(
      sprite,
      compatible ? kept.layout : undefined,
      replay ? 'known-paint' : 'readback'
    );
    if (kept) this.drop(prop, kept);
    if (result.layout) this.retain(prop, inputs, result.layout);
    return result.sprite;
  }

  private retain(prop: WorldProp, inputs: PaintInputs, layout: SpriteLayout): void {
    const bytes =
      layout.cover.top.byteLength +
      layout.cover.bottom.byteLength +
      (inputs.label?.length ?? 0) * 2 +
      LAYOUT_METADATA_BYTES;
    if (bytes > this.maxBytes) return;
    this.entries.set(prop, { inputs, layout, bytes });
    this.used += bytes;
    for (const [oldProp, entry] of this.entries) {
      if (this.used <= this.maxBytes && this.entries.size <= this.maxEntries) break;
      this.drop(oldProp, entry);
    }
  }

  private drop(prop: WorldProp, entry: Entry): void {
    this.entries.delete(prop);
    this.used -= entry.bytes;
  }

  invalidate(matches: (prop: WorldProp) => boolean): void {
    for (const [prop, entry] of this.entries) {
      if (matches(prop)) this.drop(prop, entry);
    }
  }

  clear(): void {
    this.entries.clear();
    this.used = 0;
  }
}
