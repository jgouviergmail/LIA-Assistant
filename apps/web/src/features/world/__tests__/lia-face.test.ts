import { describe, expect, it } from 'vitest';
import { LIA_FACES, LiaVisor, VISOR_SWAP_SECONDS } from '../art/lia-face';
import { BLINK_GAP, LiaFaceLife, gazeToward } from '../art/lia-face-life';
import { LIA_FEELINGS } from '../lia-feelings';

/** The same small generator the rig's own life uses: a seed lives one life. */
function seeded(seed: number): () => number {
  let state = seed >>> 0 || 1;
  return () => {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
    return state / 4294967296;
  };
}

describe("what LIA's visor shows", () => {
  it('gives every feeling a face, and keeps plain eyes for the ones the rig can act alone', () => {
    expect(Object.keys(LIA_FACES).sort()).toEqual([...LIA_FEELINGS].sort());
    expect(LIA_FACES.plain).toEqual({ expression: 'neutral', glyph: null });
    // A wink, a question and a start are the rig's own: the eyes stay eyes.
    for (const feeling of ['cheeky', 'curious', 'startled'] as const)
      expect(LIA_FACES[feeling].glyph).toBeNull();
    const drawn = LIA_FEELINGS.filter(feeling => LIA_FACES[feeling].glyph);
    expect(new Set(drawn.map(feeling => LIA_FACES[feeling].glyph)).size).toBe(drawn.length);
  });

  it('changes feeling behind a blink of its own: shut on the old one, open on the new', () => {
    const visor = new LiaVisor();
    expect(visor.at(0, false)).toEqual({ feeling: 'plain', shut: 0 });
    visor.cue('love', 10, 5);
    expect(visor.feeling).toBe('love');
    const closing = visor.at(10 + VISOR_SWAP_SECONDS * 0.25, false);
    expect(closing.feeling).toBe('plain');
    expect(closing.shut).toBeGreaterThan(0.5);
    const opening = visor.at(10 + VISOR_SWAP_SECONDS * 0.75, false);
    expect(opening.feeling).toBe('love');
    expect(opening.shut).toBeGreaterThan(0.5);
    expect(visor.at(10.01 + VISOR_SWAP_SECONDS, false)).toEqual({ feeling: 'love', shut: 0 });
  });

  it('lets a feeling lapse back to plain eyes, and repeats nothing when asked twice', () => {
    const visor = new LiaVisor();
    visor.cue('glad', 0, 3);
    visor.at(1, false);
    // Asked again, it holds: no second blink in the middle of a smile.
    visor.cue('glad', 2, 3);
    expect(visor.at(2.01, false)).toEqual({ feeling: 'glad', shut: 0 });
    expect(visor.at(4.9, false).feeling).toBe('glad');
    // It lapses three seconds after it was last asked for.
    visor.at(5, false);
    expect(visor.feeling).toBe('plain');
    expect(visor.at(5.01 + VISOR_SWAP_SECONDS, false)).toEqual({ feeling: 'plain', shut: 0 });
  });

  it('swaps at once under reduced motion, and when the scene clock went back', () => {
    const still = new LiaVisor();
    still.cue('dizzy', 4, 9);
    expect(still.at(4, true)).toEqual({ feeling: 'dizzy', shut: 0 });
    const rewound = new LiaVisor();
    rewound.cue('cross', 100, 9);
    expect(rewound.at(2, false)).toEqual({ feeling: 'cross', shut: 0 });
  });
});

describe("the life of LIA's eyes", () => {
  /** Run a stretch of scene time and report when the blinks started. */
  function blinks(seed: number, seconds: number, from = 0): number[] {
    const life = new LiaFaceLife(seeded(seed));
    const found: number[] = [];
    for (let time = from; time < from + seconds; time += 1 / 60)
      if (life.step(time)) found.push(time);
    return found;
  }

  it('blinks every few seconds, never in a burst, and the same seed blinks alike', () => {
    const first = blinks(7, 120);
    expect(first).toEqual(blinks(7, 120));
    expect(first).not.toEqual(blinks(8, 120));
    // Two minutes hold between a dozen and sixty blinks.
    expect(first.length).toBeGreaterThan(12);
    expect(first.length).toBeLessThan(60);
    const gaps = first.slice(1).map((time, index) => time - first[index]);
    // A double blink is the only short gap, and nothing waits longer than the longest gap.
    expect(Math.min(...gaps)).toBeGreaterThan(0.25);
    expect(Math.max(...gaps)).toBeLessThan(BLINK_GAP[1] + 0.5);
    expect(gaps.some(gap => gap < 0.5)).toBe(true);
  });

  it('never blinks on the frame it comes back into view, nor to catch up on lost time', () => {
    const life = new LiaFaceLife(seeded(3));
    for (let time = 0; time < 5; time += 1 / 60) life.step(time);
    // A minute out of sight, then one frame: nothing is owed.
    expect(life.step(65)).toBe(false);
    expect(life.gaze).toBeNull();
    let soon = 0;
    for (let time = 65; time < 65.5; time += 1 / 60) if (life.step(time)) soon++;
    expect(soon).toBeLessThanOrEqual(1);
    // A clock that went back is another scene: the schedule starts over.
    expect(life.step(1)).toBe(false);
    expect(life.gaze).toBeNull();
  });

  it('looks straight ahead most of the time, and glances sideways more than up or down', () => {
    const life = new LiaFaceLife(seeded(11));
    let ahead = 0,
      aside = 0;
    const glances = new Set<string>();
    for (let time = 0; time < 240; time += 1 / 30) {
      life.step(time);
      const gaze = life.gaze;
      if (!gaze) {
        ahead++;
        continue;
      }
      aside++;
      glances.add(gaze.x + ':' + gaze.y);
      expect(Math.abs(gaze.x)).toBeLessThanOrEqual(0.85);
      expect(Math.abs(gaze.y)).toBeLessThanOrEqual(0.3);
    }
    expect(ahead).toBeGreaterThan(aside);
    expect(glances.size).toBeGreaterThan(8);
  });

  it('turns a direction in the scene into a gaze of the face it is drawn on', () => {
    // View 0 faces the lower right of the screen, view 1 the lower left.
    expect(gazeToward(0, { x: 90, y: 45 })).toEqual({
      x: expect.closeTo(0, 2),
      y: expect.closeTo(0, 2),
    });
    expect(gazeToward(1, { x: -90, y: 45 })).toEqual({
      x: expect.closeTo(0, 2),
      y: expect.closeTo(0, 2),
    });
    // Someone to the left of where it faces draws the eyes left, and above draws them up.
    expect(gazeToward(0, { x: 0, y: 80 })!.x).toBeLessThan(-0.5);
    expect(gazeToward(1, { x: 0, y: 80 })!.x).toBeGreaterThan(0.5);
    expect(gazeToward(0, { x: 80, y: -40 })!.y).toBeLessThan(-0.4);
    for (const view of [0, 1])
      for (const toward of [
        { x: 500, y: -500 },
        { x: -500, y: 500 },
      ]) {
        const gaze = gazeToward(view, toward)!;
        expect(Math.abs(gaze.x)).toBeLessThanOrEqual(1);
        expect(Math.abs(gaze.y)).toBeLessThanOrEqual(1);
      }
    // What stands on its own feet is looked at straight; a back view has no eyes to turn.
    expect(gazeToward(0, { x: 2, y: 1 })).toEqual({ x: 0, y: 0 });
    expect(gazeToward(2, { x: 50, y: 50 })).toBeNull();
    expect(gazeToward(0, { x: Number.NaN, y: 0 })).toBeNull();
  });
});
