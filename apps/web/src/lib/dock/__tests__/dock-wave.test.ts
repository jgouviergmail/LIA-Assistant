/**
 * The wave of the header row: how much an icon grows and how far it steps
 * aside, from its distance to the pointer alone.
 *
 * What must hold, whatever the tuning:
 *  - the icon under the pointer is the largest and the growth dies out at the
 *    wave's reach, with no step anywhere (a glide never jumps);
 *  - the icons keep their order and never touch, at ANY pointer position;
 *  - a tile never covers the neighbouring glyph;
 *  - the approach to a target never overshoots, at any frame rate.
 */

import { describe, expect, it } from 'vitest';

import {
  DOCK_TUNING,
  dockBell,
  dockItemFrame,
  dockWarp,
  easeToward,
  nearestIndex,
} from '../dock-wave';

/** The header row's geometry from `dock`: 36 px slots, 4 px apart, a 16 px glyph. */
const SLOT = 36;
const PITCH = 40;
const GLYPH = 16;
const CENTRES = Array.from({ length: 13 }, (_, index) => 200 + index * PITCH);
/** The keyboard's ring around a tile (`ring-2`), scaled with it. */
const RING = 2;
/** The header's row is 64 px tall, the slots stand in its middle. */
const ROW_HEIGHT = 64;
/** Below `xl` the first tile rests 16 px from the logo (`gap-4`). */
const LOGO_ROOM = 16;

describe('dockBell', () => {
  const reach = DOCK_TUNING.reach;

  it('is whole under the pointer and nothing from the reach on', () => {
    expect(dockBell(0, reach)).toBe(1);
    expect(dockBell(reach, reach)).toBe(0);
    expect(dockBell(-reach, reach)).toBe(0);
    expect(dockBell(reach * 3, reach)).toBe(0);
  });

  it('is the same on both sides and only falls with the distance', () => {
    let previous = 1;
    for (let distance = 1; distance <= reach; distance += 1) {
      const value = dockBell(distance, reach);
      expect(value).toBeCloseTo(dockBell(-distance, reach), 12);
      expect(value).toBeLessThanOrEqual(previous);
      previous = value;
    }
  });

  it('never steps: one pixel of travel moves it by a few hundredths at most', () => {
    for (let distance = -reach - 5; distance <= reach + 5; distance += 1) {
      expect(Math.abs(dockBell(distance + 1, reach) - dockBell(distance, reach))).toBeLessThan(
        0.03
      );
    }
  });
});

describe('dockWarp', () => {
  const reach = DOCK_TUNING.reach;

  it('leaves the pointed spot in place and pushes each side away from it', () => {
    expect(dockWarp(0, reach)).toBe(0);
    expect(dockWarp(30, reach)).toBeGreaterThan(0);
    expect(dockWarp(-30, reach)).toBeCloseTo(-dockWarp(30, reach), 12);
  });

  it('is the area under the bell: its slope is the bell itself', () => {
    const step = 0.01;
    for (const distance of [-90, -40, -5, 0, 12, 40, 80, 105]) {
      const slope =
        (dockWarp(distance + step, reach) - dockWarp(distance - step, reach)) / (2 * step);
      expect(slope).toBeCloseTo(dockBell(distance, reach), 3);
    }
  });

  it('pushes no further past the reach', () => {
    expect(dockWarp(reach, reach)).toBeCloseTo(reach / 2, 9);
    expect(dockWarp(reach * 4, reach)).toBeCloseTo(reach / 2, 9);
    expect(dockWarp(-reach * 4, reach)).toBeCloseTo(-reach / 2, 9);
  });
});

describe('dockItemFrame', () => {
  it('draws an icon at rest while the row is not engaged', () => {
    expect(dockItemFrame(0, 0)).toEqual({ glyphScale: 1, tileScale: 1, shift: 0, drop: 0 });
  });

  it('draws an icon at rest beyond the reach, however engaged the row is', () => {
    const far = dockItemFrame(DOCK_TUNING.reach + 1, 1);
    expect(far.glyphScale).toBe(1);
    expect(far.tileScale).toBe(1);
    expect(far.drop).toBe(0);
  });

  it('shows a large version of the pointed icon: close to three times its size', () => {
    // Owner, 2026-11-26: « en agrandissant encore un peu plus pour améliorer l'impact ».
    const peak = dockItemFrame(0, 1);
    expect(peak.glyphScale).toBeGreaterThanOrEqual(2.6);
    expect(peak.glyphScale).toBeLessThanOrEqual(3);
    expect(peak.shift).toBe(0);
  });

  it('grows the neighbours less, in the order of their distance', () => {
    const scales = [0, 1, 2, 3].map(step => dockItemFrame(step * PITCH, 1).glyphScale);
    expect(scales[0]).toBeGreaterThan(scales[1]);
    expect(scales[1]).toBeGreaterThan(scales[2]);
    expect(scales[2]).toBeGreaterThanOrEqual(scales[3]);
  });

  it('keeps the neighbours clearly smaller than the pointed icon', () => {
    // Owner, 2026-11-26: neighbours of nearly the pointed icon's size read as a
    // second selection. They still take part in the wave, so that it does not
    // pop, at about half the pointed icon's size; the next ones keep their own.
    const peak = dockItemFrame(0, 1).glyphScale;
    const neighbour = dockItemFrame(PITCH, 1).glyphScale;
    expect(neighbour / peak).toBeLessThanOrEqual(0.6);
    expect(neighbour).toBeGreaterThanOrEqual(1.3);
    expect(dockItemFrame(2 * PITCH, 1).glyphScale).toBeLessThanOrEqual(1.02);
  });

  it('keeps the tile under its glyph: it grows, and less than the glyph does', () => {
    const peak = dockItemFrame(0, 1);
    expect(peak.tileScale).toBeGreaterThan(1);
    expect(peak.tileScale * SLOT).toBeGreaterThan(peak.glyphScale * GLYPH);
    expect(peak.tileScale).toBeLessThan(peak.glyphScale);
  });

  it('follows the engagement from rest to the whole wave', () => {
    const half = dockItemFrame(0, 0.5);
    const whole = dockItemFrame(0, 1);
    expect(half.glyphScale - 1).toBeCloseTo((whole.glyphScale - 1) / 2, 9);
    expect(half.drop).toBeCloseTo(whole.drop / 2, 9);
  });
});

describe('the wave over the header row', () => {
  /** Every icon's drawn span for a pointer position, the row fully engaged. */
  function drawn(pointer: number) {
    return CENTRES.map(centre => {
      const frame = dockItemFrame(centre - pointer, 1);
      const middle = centre + frame.shift;
      return {
        middle,
        glyph: (GLYPH * frame.glyphScale) / 2,
        tile: (SLOT * frame.tileScale) / 2,
      };
    });
  }

  it('keeps the icons in order and apart at every pointer position', () => {
    for (let pointer = CENTRES[0] - 60; pointer <= CENTRES[12] + 60; pointer += 1) {
      const row = drawn(pointer);
      for (let index = 1; index < row.length; index += 1) {
        const gap =
          row[index].middle - row[index].glyph - (row[index - 1].middle + row[index - 1].glyph);
        expect(gap, `pointer ${pointer}, icons ${index - 1}/${index}`).toBeGreaterThanOrEqual(10);
      }
    }
  });

  it('never lays a tile over the neighbouring glyph', () => {
    for (let pointer = CENTRES[0] - 60; pointer <= CENTRES[12] + 60; pointer += 1) {
      const row = drawn(pointer);
      for (let index = 1; index < row.length; index += 1) {
        const left = row[index - 1];
        const right = row[index];
        expect(
          right.middle - right.glyph - (left.middle + left.tile),
          `pointer ${pointer}, tile ${index - 1} against glyph ${index}`
        ).toBeGreaterThanOrEqual(0);
        expect(
          right.middle - right.tile - (left.middle + left.glyph),
          `pointer ${pointer}, tile ${index} against glyph ${index - 1}`
        ).toBeGreaterThanOrEqual(0);
      }
    }
  });

  it('keeps two tiles apart, so that a tinted tile never covers its neighbour', () => {
    // The page on screen tints its tile: pointing the icon beside it must not
    // lay one rounded square over the other.
    for (let pointer = CENTRES[0] - 60; pointer <= CENTRES[12] + 60; pointer += 1) {
      const row = drawn(pointer);
      for (let index = 1; index < row.length; index += 1) {
        const gap =
          row[index].middle - row[index].tile - (row[index - 1].middle + row[index - 1].tile);
        expect(gap, `pointer ${pointer}, tiles ${index - 1}/${index}`).toBeGreaterThanOrEqual(3);
      }
    }
  });

  it("leaves room for the keyboard's ring around the large tile", () => {
    // The keyboard centres the wave on the icon it reaches.
    for (let at = 1; at < CENTRES.length - 1; at += 1) {
      const row = drawn(CENTRES[at]);
      const ring = row[at].tile + RING * dockItemFrame(0, 1).tileScale;
      expect(
        row[at].middle - ring - (row[at - 1].middle + row[at - 1].tile)
      ).toBeGreaterThanOrEqual(1);
      expect(
        row[at + 1].middle - row[at + 1].tile - (row[at].middle + ring)
      ).toBeGreaterThanOrEqual(1);
    }
  });

  it("keeps the large tile and its ring inside the header's height", () => {
    const peak = dockItemFrame(0, 1);
    const half = (SLOT * peak.tileScale) / 2 + RING * peak.tileScale;
    expect(ROW_HEIGHT / 2 + peak.drop + half).toBeLessThanOrEqual(ROW_HEIGHT - 1);
    expect(ROW_HEIGHT / 2 + peak.drop - half).toBeGreaterThanOrEqual(1);
  });

  it('moves the ends of the row by less than the room the logo leaves', () => {
    // The first tile may breathe into the 16 px gap, never reach the logo; the
    // last one has the same allowance before the controls.
    for (let pointer = CENTRES[0]; pointer <= CENTRES[12]; pointer += 1) {
      const row = drawn(pointer);
      const ring = pointer === CENTRES[0] ? RING * dockItemFrame(0, 1).tileScale : 0;
      expect(CENTRES[0] - SLOT / 2 - (row[0].middle - row[0].tile - ring)).toBeLessThanOrEqual(
        LOGO_ROOM - 1
      );
      expect(row[12].middle + row[12].tile - (CENTRES[12] + SLOT / 2)).toBeLessThanOrEqual(
        LOGO_ROOM - 1
      );
    }
  });

  it('glides: one pixel of pointer travel moves no icon by more than a pixel', () => {
    for (let pointer = CENTRES[0] - 60; pointer < CENTRES[12] + 60; pointer += 1) {
      const before = drawn(pointer);
      const after = drawn(pointer + 1);
      for (let index = 0; index < before.length; index += 1) {
        expect(Math.abs(after[index].middle - before[index].middle)).toBeLessThan(1);
        expect(Math.abs(after[index].glyph - before[index].glyph)).toBeLessThan(0.5);
      }
    }
  });
});

describe('easeToward', () => {
  it('arrives without ever passing its target, whatever the frame length', () => {
    for (const frame of [4, 8, 16.7, 33, 50, 400]) {
      let value = 0;
      for (let elapsed = 0; elapsed < 2000; elapsed += frame) {
        const next = easeToward(value, 1, frame, 90);
        expect(next).toBeGreaterThanOrEqual(value);
        expect(next).toBeLessThanOrEqual(1);
        value = next;
      }
      expect(value).toBeGreaterThan(0.999);
    }
  });

  it('covers the same ground in the same time at 60 and at 120 frames a second', () => {
    let slow = 0;
    for (let frame = 0; frame < 6; frame += 1) slow = easeToward(slow, 1, 1000 / 60, 90);
    let fast = 0;
    for (let frame = 0; frame < 12; frame += 1) fast = easeToward(fast, 1, 1000 / 120, 90);
    expect(fast).toBeCloseTo(slow, 9);
  });

  it('stays put when no time has passed', () => {
    expect(easeToward(0.4, 1, 0, 90)).toBe(0.4);
  });
});

describe('nearestIndex', () => {
  it('names the icon whose middle is closest', () => {
    expect(nearestIndex(CENTRES, CENTRES[4] + 3)).toBe(4);
    expect(nearestIndex(CENTRES, CENTRES[4] + 19)).toBe(4);
    expect(nearestIndex(CENTRES, CENTRES[4] + 21)).toBe(5);
  });

  it('holds the ends of the row for a pointer beyond them', () => {
    expect(nearestIndex(CENTRES, -500)).toBe(0);
    expect(nearestIndex(CENTRES, 5000)).toBe(12);
  });

  it('names nothing in an empty row', () => {
    expect(nearestIndex([], 10)).toBeNull();
  });
});
