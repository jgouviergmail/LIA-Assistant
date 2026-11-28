/**
 * Umbrellas in the rain (owner's requests, 24-25 Nov): « quand il pleut, que tous les avatars et
 * LIA aient un petit parapluie quand ils sont en extérieur (pas les avatars des utilisateurs) »,
 * then « évite les parapluies de la même couleur que les cheveux ».
 */
import { describe, expect, it, vi } from 'vitest';
import { canvasContext } from '@/__tests__/fixtures/canvas-context';
import { AVATAR_COLORS } from '../avatar-catalogue';
import { HEAD_TOP } from '../art/person';
import { LIA_FRAMES } from '../art/lia-atlas';
import { LIA_CUTOUTS } from '../art/lia-cutout';
import {
  CANOPY,
  UMBRELLA_APART,
  UMBRELLA_PLATE,
  colourGap,
  liaUmbrella,
  meshUmbrella,
  plateOver,
  shaftOf,
  umbrellaArm,
  umbrellaColours,
  umbrellaHold,
  underRain,
  type UmbrellaHold,
} from '../art/umbrella';
import type { MeshPoint } from '../art/actor-mesh';
import { WORLD } from '../definition';
import { FolkView } from '../folk-view';
import { QUARTER_FOLK, isResident } from '../quarter-folk';
import { createSimulation, stepSimulation } from '../simulation';
import { isSheltered } from '../shelter';
import type { Point } from '../types';

/** A box of a mesh, as the umbrella draws it: where it starts and how far it reaches. */
interface Box {
  x: number;
  y: number;
  z: number;
  w: number;
  d: number;
  h: number;
}
/** A mesh that records what an umbrella and an arm draw into it. */
function recorder() {
  const boxes: Box[] = [],
    slopes: MeshPoint[][] = [];
  return {
    boxes,
    slopes,
    box: (x: number, y: number, z: number, w: number, d: number, h: number) =>
      boxes.push({ x, y, z, w, d, h }),
    slope: (points: readonly MeshPoint[]) => slopes.push([...points]),
  };
}

function quarter() {
  const sim = createSimulation(WORLD, 4);
  sim.player.position = { ...WORLD.spawn };
  for (let i = 0; i < 30; i++) stepSimulation(sim, 1 / 30, { x: 0, y: 0 });
  return sim;
}

describe('who opens an umbrella', () => {
  it('opens one in the rain out under the sky, never in dry weather nor under a roof', () => {
    const sim = quarter();
    const painter = sim.folk.find(person => person.id === 'resident.painter')!;
    expect(underRain(WORLD, 'rain', painter)).toBe(true);
    for (const weather of ['neutral', 'snow', 'fog'] as const)
      expect(underRain(WORLD, weather, painter)).toBe(false);
    // The chess player plays under the bandstand's roof: he keeps dry.
    const chess = sim.folk.find(person => person.id === 'resident.chess_player')!;
    expect(chess.pose).not.toBeNull();
    expect(underRain(WORLD, 'rain', chess)).toBe(false);
    // Inside a covered place, nobody needs one.
    const covered = WORLD.zones.find(zone => zone.covered)!;
    const inside: Point = { x: covered.x + covered.width / 2, y: covered.y + covered.height / 2 };
    expect(isSheltered(WORLD, inside)).toBe(true);
    expect(underRain(WORLD, 'rain', { position: inside, pose: null })).toBe(false);
  });

  it('holds it in the hand its work leaves free; the musician, both hands playing, wears it', () => {
    const holds = new Map(QUARTER_FOLK.map(person => [person.id, umbrellaHold(person.work)]));
    expect(holds.get('resident.musician')).toBe('hat');
    expect(holds.get('resident.dog_walker')).toBe('left');
    expect(holds.get('resident.painter')).toBe('left');
    expect(holds.get('resident.retiree')).toBe('right');
    expect(holds.get('keeper.cafe')).toBe('right');
  });
});

describe('the colour of an umbrella', () => {
  const colours = umbrellaColours(QUARTER_FOLK);

  it('gives every character of the quarter its own, never near its hair or its hat', () => {
    for (const person of QUARTER_FOLK) {
      const colour = colours.get(person.id);
      if (!colour) throw new Error(person.id + ' has no umbrella');
      if (person.look.hair !== 'bald')
        expect(
          colourGap(colour, AVATAR_COLORS[person.look.hair_color]),
          person.id
        ).toBeGreaterThanOrEqual(UMBRELLA_APART);
      if (person.look.headwear !== 'none')
        expect(
          colourGap(colour, AVATAR_COLORS[person.look.headwear_color]),
          person.id
        ).toBeGreaterThanOrEqual(UMBRELLA_APART);
    }
  });

  it('refuses a black umbrella over black hair, and shares the colours out over the town', () => {
    // The owner's case: black over the student's dark hair read as a hairdo.
    expect(colourGap('#2f3338', AVATAR_COLORS.charcoal)).toBeLessThan(UMBRELLA_APART);
    const counts = new Map<string, number>();
    for (const colour of colours.values()) counts.set(colour, (counts.get(colour) ?? 0) + 1);
    expect(counts.size).toBeGreaterThanOrEqual(7);
    const shares = [...counts.values()];
    expect(Math.max(...shares) - Math.min(...shares)).toBeLessThanOrEqual(1);
  });
});

describe('an umbrella in a body', () => {
  /** The head's box, as `person.ts` builds it, in the body's own frame. */
  const HEAD = { x: 0.18, y: 0.17, width: 0.7, depth: 0.68 };

  it('opens its canopy over the head and any hat, wide enough to cover it', () => {
    for (const hold of ['right', 'left', 'hat'] as UmbrellaHold[]) {
      const mesh = recorder();
      meshUmbrella(mesh, hold, hold === 'left' ? 0.84 : 0.02, 0, '#c8462b');
      const points = mesh.slopes.flat();
      expect(points.length, hold).toBeGreaterThan(20);
      // Over the head, and over the crown of the tallest hat (its crown ends at 2.24).
      for (const [, , z] of points) expect(z, hold).toBeGreaterThan(HEAD_TOP + 0.4);
      // Its middle reaches over the head's middle.
      const middle = { x: HEAD.x + HEAD.width / 2, y: HEAD.y + HEAD.depth / 2 };
      const xs = points.map(([x]) => x),
        ys = points.map(([, y]) => y);
      expect(Math.min(...xs), hold).toBeLessThan(middle.x);
      expect(Math.max(...xs), hold).toBeGreaterThan(middle.x);
      expect(Math.min(...ys), hold).toBeLessThan(middle.y);
      expect(Math.max(...ys), hold).toBeGreaterThan(middle.y);
    }
  });

  it('raises the holding arm beside the head, the shaft through its fist and up under the canopy', () => {
    for (const x of [0.02, 0.84]) {
      const hold = x > 0.5 ? 'left' : 'right';
      const arm = recorder(),
        umbrella = recorder();
      umbrellaArm(arm, x, 0, '#336699', '#f3d5bc');
      meshUmbrella(umbrella, hold, x, 0, '#2f4f86');
      const fist = arm.boxes.at(-1)!;
      const shaft = umbrella.boxes.find(box => box.h > 1)!;
      // Beside the head, never through it.
      const middle = shaftOf(x);
      expect(middle < HEAD.x || middle > HEAD.x + HEAD.width, hold).toBe(true);
      // Through the fist, and from below it up to under the canopy.
      expect(shaft.x).toBeGreaterThanOrEqual(fist.x);
      expect(shaft.x + shaft.w).toBeLessThanOrEqual(fist.x + fist.w);
      expect(shaft.z).toBeLessThan(fist.z);
      expect(shaft.z + shaft.h).toBeGreaterThanOrEqual(CANOPY.rim);
    }
  });

  it('raises a name plate over the canopy, its ferrule included', () => {
    const plate = plateOver(83, true);
    expect(plate).toBe(UMBRELLA_PLATE);
    // The plate's lower edge stands over the ferrule's top, in scene pixels.
    expect(plate - 10).toBeGreaterThan((CANOPY.tip + 0.09) * 32);
    expect(plateOver(96, true)).toBe(96 > UMBRELLA_PLATE ? 96 : UMBRELLA_PLATE);
    expect(plateOver(83, false)).toBe(83);
  });

  it("bakes a character's umbrella into its own sprite, only while it rains on it", () => {
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(canvasContext({}));
    const sim = quarter();
    const view = new FolkView(WORLD);
    for (const person of sim.folk.filter(folk => isResident(folk.id))) {
      const dry = view.sprite(person, true),
        wet = view.sprite(person, true, true);
      expect(wet, person.id).not.toBe(dry);
      expect(view.sprite(person, true, true), person.id).toBe(wet);
      // The canopy over the head makes the sprite taller than the dry one.
      expect(wet.height, person.id).toBeGreaterThan(dry.height);
    }
    vi.restoreAllMocks();
  });
});

describe("LIA's umbrella", () => {
  it('raises its near arm out to the side, never its fist before its visor', () => {
    LIA_FRAMES.forEach((frame, view) => {
      const umbrella = liaUmbrella(view, frame.width);
      const arm = LIA_CUTOUTS[view].arms[1];
      const [hx] = umbrella.hand;
      // Out to the side, further from the middle of the picture than its shoulder.
      const middle = frame.width / 2;
      expect(Math.abs(hx - middle), String(view)).toBeGreaterThan(Math.abs(arm.pivot[0] - middle));
      // In the outer fifth of the picture: the shaft rises at the side of the head.
      expect(hx < frame.width * 0.3 || hx > frame.width * 0.7, String(view)).toBe(true);
      // Raised: the fist is above the shoulder's pivot.
      expect(umbrella.hand[1], String(view)).toBeLessThan(arm.pivot[1] + 1);
    });
  });

  it('opens its canopy over the head, wider than it, leaning toward the hand', () => {
    LIA_FRAMES.forEach((frame, view) => {
      const umbrella = liaUmbrella(view, frame.width);
      expect(umbrella.half * 2, String(view)).toBeGreaterThan(frame.width);
      expect(umbrella.centre - umbrella.half, String(view)).toBeLessThan(frame.width * 0.15);
      expect(umbrella.centre + umbrella.half, String(view)).toBeGreaterThan(frame.width * 0.85);
      const toward = Math.sign(umbrella.hand[0] - frame.width / 2);
      expect(Math.sign(umbrella.centre - frame.width / 2), String(view)).toBe(toward);
      // Its rim at the top of the head, its tip above.
      expect(umbrella.rim - umbrella.rise, String(view)).toBeLessThan(0);
    });
  });
});
