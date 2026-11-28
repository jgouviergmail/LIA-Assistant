import { afterEach, describe, expect, it, vi } from 'vitest';
import { canvasContext } from '@/__tests__/fixtures/canvas-context';
import { paintBurst } from '../art/antic-bursts';
import { paintAntic, paintAnticAir, paintAnticGround, type AnticScene } from '../art/antics';
import { paintVisor, type FaceValues, type VisorLook } from '../art/lia-face';
import { paintObjectMotion } from '../art/object-motion';
import { paintPaperPlane, paintSaucer } from '../art/sky-visitors';
import type { CosmeticFrame } from '../cosmetic-effects';
import { COSMETIC_ACTIONS, cosmeticPropTarget } from '../cosmetic-interactions';
import { WORLD } from '../definition';
import { LIA_FEELINGS } from '../lia-feelings';
import { NUDGES, type Burst } from '../prop-antics';
import type { WorldProp } from '../types';
import { gnomeAt } from '../world-life';

afterEach(() => {
  vi.unstubAllGlobals();
});

/** A recording context, and how many shapes were laid on it. */
function recorder() {
  const fill = vi.fn(),
    stroke = vi.fn(),
    fillRect = vi.fn();
  const c = canvasContext({ fill, stroke, fillRect });
  return {
    c,
    drawn: () => fill.mock.calls.length + stroke.mock.calls.length + fillRect.mock.calls.length,
  };
}
const PHASES = Array.from({ length: 41 }, (_, index) => index / 40);
const scene = (extra: Partial<AnticScene> = {}): AnticScene => ({
  time: 12.3,
  season: 'summer',
  reduced: false,
  night: 0,
  quarry: frame => ({ x: frame.point.x + 2, y: frame.point.y + 1 }),
  ...extra,
});
/** One object of the world that gives each response, and the gnome wherever it stands. */
function giverOf(action: CosmeticFrame['action']): WorldProp {
  if (action === 'gnome') return gnomeAt(WORLD, 0)!;
  const prop = WORLD.props.find(item => cosmeticPropTarget(item)?.action === action);
  if (!prop) throw new Error('Nothing in the world answers with ' + action);
  return prop;
}
function frameOf(prop: WorldProp, action: CosmeticFrame['action'], phase: number): CosmeticFrame {
  const point = { x: prop.x + prop.width / 2, y: prop.y + prop.depth / 2 };
  return {
    id: prop.id,
    action,
    point,
    elevation: 1,
    phase,
    origin: { x: point.x + 1, y: point.y },
    by: 'player',
  };
}
/** The turns this lot added: each has an object in the world to give it. */
const TURNS = COSMETIC_ACTIONS.filter(
  action =>
    ![
      'cat',
      'butterfly',
      'pond',
      'fountain',
      'plant',
      'billiards',
      'machine',
      'lamp',
      'screen',
      'workout',
    ].includes(action)
);

describe('every turn is painted from its first instant to its last', () => {
  it('paints each response at every phase, in every season, without a fault', () => {
    for (const action of TURNS) {
      const prop = giverOf(action);
      for (const season of ['summer', 'autumn', 'winter', 'spring', 'neutral'] as const) {
        const { c } = recorder();
        for (const phase of PHASES) {
          const frame = frameOf(prop, action, phase);
          const at = scene({ season });
          paintAnticGround(c, prop, frame, at);
          paintAntic(c, prop, frame, at);
          paintAnticAir(c, prop, frame, at);
          // The object's own life is painted with the response it is giving.
          paintObjectMotion(c, prop, at.time, false, undefined, frame, season, 'balanced');
        }
      }
    }
  });

  it('shows something for the turns that are drawn, in the middle of their run', () => {
    const drawnTurns = TURNS.filter(
      action => !['flamingo', 'pinwheel', 'frog', 'gnome'].includes(action)
    );
    for (const action of drawnTurns) {
      const prop = giverOf(action);
      const { c, drawn } = recorder();
      for (const phase of [0.3, 0.5]) {
        const frame = frameOf(prop, action, phase);
        paintAnticGround(c, prop, frame, scene());
        paintAntic(c, prop, frame, scene());
        paintAnticAir(c, prop, frame, scene());
      }
      expect(drawn(), action).toBeGreaterThan(0);
    }
  });

  it('holds one frame under reduced motion for the turns that have one, and paints the rest not at all', () => {
    const still = scene({ reduced: true });
    for (const action of ['gnome', 'flamingo', 'pinwheel', 'frog'] as const) {
      const prop = giverOf(action);
      const { c, drawn } = recorder();
      paintAntic(c, prop, frameOf(prop, action, 0.4), still);
      paintAnticAir(c, prop, frameOf(prop, action, 0.4), still);
      expect(drawn(), action).toBe(0);
    }
    for (const action of ['mole', 'trunk', 'scarecrow', 'boat'] as const) {
      const prop = giverOf(action);
      const first = recorder(),
        later = recorder();
      // Whatever the phase, the same frame is held: the picture does not move.
      paintAntic(first.c, prop, frameOf(prop, action, 0.05), still);
      paintAntic(later.c, prop, frameOf(prop, action, 0.9), still);
      expect(first.drawn(), action).toBeGreaterThan(0);
      expect(later.drawn(), action).toBe(first.drawn());
    }
  });

  it('paints every burst a pokeable kind may throw, through its whole second', () => {
    const bursts = new Set<Burst>(Object.values(NUDGES).map(nudge => nudge.burst));
    expect(bursts.size).toBeGreaterThan(6);
    for (const burst of bursts)
      for (const reduced of [false, true]) {
        const { c, drawn } = recorder();
        for (const phase of PHASES)
          paintBurst(c, burst, { x: 100, y: 200 }, { x: 100, y: 170 }, phase, 7, reduced);
        expect(drawn(), burst).toBeGreaterThan(0);
      }
  });

  it('paints the saucer through its whole visit and the paper plane through its whole flight', () => {
    const flamingo = giverOf('flamingo');
    const { c, drawn } = recorder();
    for (const phase of PHASES) paintSaucer(c, flamingo, phase, phase * 12);
    expect(drawn()).toBeGreaterThan(PHASES.length * 3);
    const sky = recorder();
    // Nobody has thrown one yet.
    paintPaperPlane(sky.c, 2);
    expect(sky.drawn()).toBe(0);
    for (let time = 9; time < 34; time += 0.5) paintPaperPlane(sky.c, time);
    expect(sky.drawn()).toBeGreaterThan(100);
  });
});

describe("LIA's visor is painted for every feeling", () => {
  const values: FaceValues = {
    sxL: 1,
    sxR: 1,
    syL: 1,
    syR: 1,
    blinkL: 0,
    blinkR: 0,
    gazeX: 0.4,
    gazeY: -0.2,
  };
  const look = (extra: Partial<VisorLook>): VisorLook => ({
    feeling: 'plain',
    shut: 0,
    lying: 0,
    time: 3.7,
    still: false,
    ...extra,
  });

  it('draws two eyes and a mouth whatever the feeling, moving or still, open or shut', () => {
    vi.stubGlobal(
      'Path2D',
      class {
        constructor(_path?: string) {}
      }
    );
    const mouth = new Path2D('M 0 0');
    for (const feeling of LIA_FEELINGS)
      for (const still of [false, true])
        for (const shut of [0, 0.5, 1]) {
          const { c, drawn } = recorder();
          paintVisor(c, values, look({ feeling, still, shut }), mouth);
          // At least the two eyes and the mouth.
          expect(drawn(), feeling).toBeGreaterThanOrEqual(3);
        }
  });

  it('never asks the canvas for a shadow blur: a halo is one more shape, not a blur pass', () => {
    const { c } = recorder();
    paintVisor(c, values, look({}), null);
    paintVisor(c, values, look({ feeling: 'love' }), null);
    expect(c.shadowBlur).toBe(0);
  });

  it('all but closes plain eyes when LIA lies down, and leaves a glyph whole', () => {
    const heights = (lying: number) => {
      const roundRect = vi.fn<(x: number, y: number, w: number, h: number, r: number) => void>();
      paintVisor(canvasContext({ roundRect }), values, look({ lying }), null);
      // The eye itself is the smaller of the two shapes laid for it: the halo is the larger.
      return Math.min(...roundRect.mock.calls.map(call => call[3]));
    };
    expect(heights(1)).toBeLessThan(heights(0) * 0.3);
  });
});
