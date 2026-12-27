/**
 * The weight of a body (`weight.ts`): what a mass makes of what it is asked, what a player reads
 * ahead for it, what a theatre shows of a scene, what a scene moves by itself, and what a trunk
 * leaves behind when it bends or turns.
 */
import { describe, expect, it } from 'vitest';
import { bodyOf, BIP } from '../../__tests__/published';
import { restChannelValues } from '../../../rig/channels';
import { between, DEGREES, smooth } from '../../scene/curves';
import { createDrawList } from '../../scene/draws';
import { createTheatre, type Theatre, type TheatreMoment } from '../index';
import { createTrail, type Motion } from '../inertia';
import { BODY_NUMBERS, NUMBERS, type BodyNumber } from '../numbers';
import { createPlayer } from '../player';
import { hopping, puce } from '../puce';
import type { Place, Scene } from '../scene';
import {
  carried,
  createWeight,
  latenessOf,
  MASSES,
  sameTurn,
  type Asked,
  type Mass,
  type Moving,
} from '../weight';

const FRAME = 1 / 60;
/** A mass that goes a little past its mark, and one that never does. */
const LIGHT: Mass = { swings: 5, damped: 0.74 },
  WHOLE: Mass = { swings: 5, damped: 1 };

/** A mass carried along what it is asked, one picture after the other. */
function follow(mass: Mass, asked: (t: number) => number, seconds: number, frame = FRAME) {
  const state: Moving = { x: asked(0), v: 0 };
  const shown = [state.x];
  const pictures = Math.round(seconds / frame);
  for (let i = 1; i <= pictures; i += 1) {
    carried(state, asked((i - 1) * frame), asked(i * frame), frame, mass);
    shown.push(state.x);
  }
  return shown;
}
/** How far it goes from one picture to the next. */
const movesOf = (shown: readonly number[]) => shown.slice(1).map((x, i) => x - shown[i]);
const most = (values: readonly number[]) => Math.max(...values.map(Math.abs));

describe('a mass', () => {
  const atOnce = (t: number) => (t >= 0.1 ? 40 : 0);

  it('stays where it is while nothing asks it to move', () => {
    for (const x of follow(LIGHT, () => 12, 1)) expect(x).toBe(12);
  });

  it('never changes speed at once, and comes to what it is asked', () => {
    const shown = follow(LIGHT, atOnce, 1);
    const moves = movesOf(shown);
    // what is asked goes forty in one picture: its speed changes by all of it, twice
    expect(most(movesOf(moves))).toBeLessThan(40 * 0.25);
    expect(Math.abs(moves[Math.round(0.1 / FRAME) - 1])).toBeLessThan(40 * 0.1);
    expect(shown.at(-1)).toBeCloseTo(40, 2);
  });

  it('goes a little past its mark when it is stopped dead, never when all of it is held', () => {
    const past = Math.max(...follow(LIGHT, atOnce, 1)) - 40;
    expect(past).toBeGreaterThan(0.5);
    expect(past).toBeLessThan(2.5);
    expect(Math.max(...follow(WHOLE, atOnce, 1))).toBeLessThanOrEqual(40);
  });

  it('answers a swing as a mass on a spring does', () => {
    const answered = (hertz: number) => {
      const shown = follow(LIGHT, t => Math.sin(2 * Math.PI * hertz * t), 3);
      const settled = shown.slice(Math.round(2 / FRAME));
      return (Math.max(...settled) - Math.min(...settled)) / 2;
    };
    const inTheory = (hertz: number) => {
      const pace = hertz / LIGHT.swings;
      return 1 / Math.hypot(1 - pace * pace, 2 * LIGHT.damped * pace);
    };
    for (const hertz of [1, 2, 4])
      expect(Math.abs(answered(hertz) - inTheory(hertz)), `${hertz} Hz`).toBeLessThan(0.05);
    // what no arm could do is what is lost: ten swings a second are all but swallowed
    expect(answered(10)).toBeLessThan(0.3);
  });

  it('is where it would be whatever the pace of the pictures', () => {
    const swung = (t: number) => 30 * Math.sin(2 * Math.PI * t);
    const at = (frame: number) => follow(LIGHT, swung, 1.3, frame).at(-1) ?? 0;
    expect(Math.abs(at(1 / 30) - at(1 / 120))).toBeLessThan(0.5);
    expect(Math.abs(at(1 / 60) - at(1 / 120))).toBeLessThan(0.5);
  });

  it('is behind what leads it at a steady pace by its own lateness', () => {
    for (const mass of [LIGHT, WHOLE, { swings: 4.2, damped: 0.92 }]) {
      const reached = follow(mass, t => 100 * t, 2).at(-1) ?? 0;
      // to within one step of the integration, which a picture is cut into
      expect(Math.abs((200 - reached) / 100 - latenessOf(mass))).toBeLessThan(0.004);
    }
  });

  it('is simply where it is asked when the page has slept', () => {
    const state: Moving = { x: 0, v: 50 };
    carried(state, 0, 30, 1.5, LIGHT);
    expect(state).toEqual({ x: 30, v: 0 });
  });

  it('counts a whole turn as no turn at all', () => {
    expect(sameTurn(10, 370)).toBe(360);
    expect(sameTurn(350, -10)).toBe(-360);
    expect(sameTurn(0, 179) + 0).toBe(0);
    expect(sameTurn(0, 181)).toBe(360);
  });
});

/** A scene as the weight hears it: what each number is asked at any time. */
function hearing(written: Partial<Record<BodyNumber, (t: number) => number>>) {
  let now = 0,
    steps: Partial<Record<BodyNumber, number>> = {};
  const asked: Asked = {
    ahead: by => name => written[name]?.(now + by) ?? NUMBERS[name],
    stepped: () => name => steps[name] ?? 0,
  };
  const weight = createWeight(asked);
  return {
    weight,
    get now() {
      return now;
    },
    /** One picture more, in which this much was asked at once. */
    picture(atOnce: Partial<Record<BodyNumber, number>> = {}) {
      now += FRAME;
      steps = atOnce;
      weight.step(FRAME);
    },
  };
}

describe('the weight of a body', () => {
  it('weighs what a muscle gives, the same on both sides, and neither its place nor its face', () => {
    const { weight, picture } = hearing({});
    picture();
    const unweighed: readonly BodyNumber[] = ['x', 'y', 'z', 'gazeX', 'gazeY', 'lids', 'curve'];
    for (const name of unweighed) expect(weight.shows(name), name).toBeUndefined();
    for (const name of BODY_NUMBERS) {
      expect(weight.shows(name) === undefined, name).toBe(!(name in MASSES));
      const twin = BODY_NUMBERS.find(other => other === name.replace(/L$/, 'R'));
      if (twin && name in MASSES) expect(MASSES[twin], name).toBe(MASSES[name]);
    }
  });

  it('is where it is asked the first time it is seen, and when it makes an entrance', () => {
    let asked = 70;
    const { weight, picture } = hearing({ raiseR: () => asked });
    picture();
    expect(weight.shows('raiseR')).toBe(70);
    asked = 10;
    weight.arrive();
    picture();
    expect(weight.shows('raiseR')).toBe(10);
    picture();
    expect(weight.shows('raiseR')).toBe(10);
  });

  it('starts no gesture at full speed, and ends it where it was written', () => {
    let asked = 0;
    const { weight, picture } = hearing({ raiseR: () => asked });
    picture();
    asked = 40;
    picture();
    expect(weight.shows('raiseR')).toBeLessThan(40 * 0.1);
    for (let i = 0; i < 60; i += 1) picture();
    expect(weight.shows('raiseR')).toBeCloseTo(40, 1);
  });

  it('takes at once what is asked at once', () => {
    let asked = 0;
    const { weight, picture } = hearing({ raiseR: () => asked });
    picture();
    asked = 40;
    picture({ raiseR: 40 });
    expect(weight.shows('raiseR')).toBeCloseTo(40, 9);
  });

  it('does not unwind a turn that went all the way round', () => {
    let asked = 10;
    const { weight, picture } = hearing({ spin: () => asked, lean: () => asked });
    picture();
    asked = 370;
    picture();
    expect(weight.shows('spin')).toBeCloseTo(370, 9);
    // what does not turn has all that way to go
    expect(weight.shows('lean')).toBeLessThan(100);
  });

  it('shows on the beat what is written at a steady pace, and a head a little after it', () => {
    const pace = 60;
    const heard = hearing({ lean: t => pace * t, tilt: t => pace * t });
    for (let i = 0; i < 120; i += 1) heard.picture();
    const written = pace * heard.now;
    expect(Math.abs(written - (heard.weight.shows('lean') ?? 0))).toBeLessThan(0.3);
    const behind = written - (heard.weight.shows('tilt') ?? 0);
    const head = MASSES.tilt;
    if (!head?.late) throw new Error('a head shows a share of its lateness');
    expect(Math.abs(behind - pace * head.late * latenessOf(head))).toBeLessThan(0.3);
    expect(behind).toBeGreaterThan(0.3);
  });
});

describe('a player, read ahead', () => {
  const rises: Scene = {
    length: 2,
    face: [[0, 'neutral']],
    body: { lean: '0:0 1:10l 2:10', lidL: '0:0 0.5:1h 2:1' },
  };

  it('says what a number will be worth, as it is written', () => {
    const player = createPlayer('robot', 'bip');
    player.play(rises);
    player.step(0.2);
    expect(player.ahead('lean', 0.1)).toBeCloseTo(3, 6);
    expect(player.ahead('lean', 5)).toBe(10);
    expect(player.ahead('bow', 0.1)).toBe(0);
  });

  it('reads a scene that melts away as it will have melted', () => {
    const still: Scene = { length: 1, face: [[0, 'joy']], body: { lean: '0:20 1:20' } };
    const empty: Scene = { length: 1, face: [[0, 'sad']] };
    const player = createPlayer('robot', 'bip');
    player.play(still);
    player.step(0.4);
    player.read('lean');
    player.play(empty);
    const ahead: number[] = [],
      read: number[] = [];
    for (let i = 0; i < 10; i += 1) {
      ahead.push(player.ahead('lean', 0.05));
      player.step(0.05);
      read.push(player.read('lean'));
    }
    ahead.forEach((value, i) => expect(value).toBeCloseTo(read[i], 9));
    expect(ahead[0]).toBeGreaterThan(10);
    expect(ahead[0]).toBeLessThan(20);
    expect(read.at(-1)).toBe(0);
  });

  it('counts what is asked at once, the picture it is asked, and nothing else', () => {
    const player = createPlayer('robot', 'bip');
    expect(player.stepped('lidL', 0)).toBe(0);
    player.play(rises);
    player.step(0.4);
    expect(player.stepped('lidL', 0)).toBe(0);
    // the same picture, read a little ahead, has it coming
    expect(player.stepped('lidL', 0.15)).toBe(1);
    player.step(0.2);
    expect(player.stepped('lidL', 0)).toBe(1);
    expect(player.stepped('lean', 0)).toBe(0);
    player.step(0.2);
    expect(player.stepped('lidL', 0)).toBe(0);
  });
});

const moment = (dt: number): TheatreMoment => ({
  values: restChannelValues(),
  travel: { x: 0, y: 0, roll: 0, sx: 1, sy: 1 },
  dt,
});
/** BIP on its stage, already there for a few pictures. */
function onStage() {
  const list = createDrawList();
  const theatre = createTheatre(bodyOf(BIP), list);
  const picture = (shown = true) => {
    list.clear();
    theatre.step(moment(FRAME));
    if (shown) theatre.furnish();
  };
  for (let i = 0; i < 6; i += 1) picture();
  return { theatre, list, picture };
}
function handOf(theatre: Theatre): readonly [number, number, number] {
  const arm = theatre.actor.arms.r;
  if (!arm) throw new Error('BIP has a right arm');
  return [arm.tip[0], arm.tip[1], arm.tip[2]];
}
const apart = (a: readonly number[], b: readonly number[]) =>
  Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);

describe('a body on its stage', () => {
  it('raises no arm at once, however it is written', () => {
    const sudden: Scene = {
      length: 2,
      face: [[0, 'neutral']],
      body: { raiseR: '0:0 0.3:0 0.32:90l 2:90' },
    };
    const { theatre, picture } = onStage();
    theatre.play(sudden);
    const hands: (readonly number[])[] = [];
    for (let i = 0; i < 90; i += 1) {
      picture();
      hands.push(handOf(theatre));
    }
    const way = apart(hands[0], hands[hands.length - 1]);
    const travels = hands.slice(1).map((hand, i) => apart(hand, hands[i]));
    expect(way).toBeGreaterThan(0.5);
    // written, it goes all its way in a picture or two
    expect(Math.max(...travels)).toBeLessThan(way * 0.4);
    expect(travels.find(travel => travel > 0.001)).toBeLessThan(way * 0.12);
    expect(most(movesOf(travels))).toBeLessThan(way * 0.25);
  });

  it('is where it comes from when it makes an entrance, and nowhere else at once', () => {
    const raised = (begins?: 'entrance'): Scene => ({
      length: 2,
      face: [[0, 'neutral']],
      body: { raiseR: '0:90 2:90' },
      ...(begins ? { begins } : {}),
    });
    const afterOnePicture = (scene: Scene) => {
      const { theatre, picture } = onStage();
      theatre.play(scene);
      picture();
      const first = handOf(theatre);
      for (let i = 0; i < 60; i += 1) picture();
      return apart(first, handOf(theatre));
    };
    expect(afterOnePicture(raised('entrance'))).toBeLessThan(0.02);
    expect(afterOnePicture(raised())).toBeGreaterThan(0.3);
  });
});

describe('what a scene moves by itself', () => {
  const SPRING: Mass = { swings: 6, damped: 0.72 };
  function staged(asked: (t: number) => number, turns = false) {
    const seen: number[] = [];
    const scene: Scene = {
      length: 3,
      face: [[0, 'neutral']],
      things: s => {
        seen.push(s.weighed('thing', asked(s.t), SPRING, turns));
      },
    };
    return { ...onStage(), scene, seen };
  }

  it('is where it is asked the first time it is seen, then follows without a jump', () => {
    const { theatre, picture, scene, seen } = staged(t => (t < 0.5 ? 0 : 30));
    theatre.play(scene);
    for (let i = 0; i < 100; i += 1) picture();
    expect(seen[0]).toBe(0);
    expect(most(movesOf(seen))).toBeLessThan(30 * 0.35);
    expect(seen.at(-1)).toBeCloseTo(30, 1);
  });

  it('comes back where it is asked when nobody saw it for a while', () => {
    const { theatre, picture, scene, seen } = staged(t => (t < 0.505 ? 0 : 30));
    theatre.play(scene);
    for (let i = 0; i < 32; i += 1) picture();
    expect(seen.at(-1)).toBeGreaterThan(0);
    expect(seen.at(-1)).toBeLessThan(15);
    for (let i = 0; i < 12; i += 1) picture(false);
    picture();
    expect(seen.at(-1)).toBe(30);
  });

  it('remembers nothing of the scene before', () => {
    const { theatre, picture, scene, seen } = staged(t => 10 + 60 * t);
    theatre.play(scene);
    for (let i = 0; i < 20; i += 1) picture();
    expect(seen.at(-1)).toBeGreaterThan(20);
    theatre.play(scene);
    picture();
    expect(seen.at(-1)).toBeCloseTo(10 + 60 * FRAME, 9);
  });

  it('takes the short way round when it is something that turns', () => {
    const jumps = (t: number) => (t < 0.3 ? 350 : 10);
    const turning = staged(jumps, true),
      straight = staged(jumps);
    for (const { theatre, picture, scene } of [turning, straight]) {
      theatre.play(scene);
      for (let i = 0; i < 60; i += 1) picture();
    }
    const after = Math.round(0.3 / FRAME) + 1;
    for (const x of turning.seen.slice(after)) expect(Math.abs(x)).toBeLessThan(13);
    expect(straight.seen.slice(after).some(x => x > 100 && x < 250)).toBe(true);
  });
});

describe('Puce', () => {
  const STOPS: readonly Place[] = [
    [0, 0, 0],
    [0.5, 0, 0],
    [1, 0, 0],
  ];

  it('lands a hop before she takes the next: only the first one gathers itself', () => {
    expect(hopping(1, 1, 0.5, STOPS).squash).toBeCloseTo(0.72, 6);
    // the very instant the second hop begins, she is still landing the first
    const lands = hopping(1.5, 1, 0.5, STOPS);
    expect(lands.at).toEqual(STOPS[1]);
    expect(lands.squash).toBeGreaterThan(1);
    expect(lands.squash).toBeCloseTo(hopping(1.5 - 1e-7, 1, 0.5, STOPS).squash ?? 0, 4);
    expect(hopping(9, 1, 0.5, STOPS).at).toEqual(STOPS[2]);
  });

  it('has everything a scene poses of her weighed, her turn as a turn', () => {
    const asked = new Map<string, boolean>();
    const { theatre, picture } = onStage();
    theatre.play({
      length: 1,
      face: [[0, 'neutral']],
      things: s => {
        puce(
          {
            ...s,
            weighed: (name, wanted, mass, turns = false) => {
              asked.set(name, turns);
              return s.weighed(name, wanted, mass, turns);
            },
          },
          { at: [1.6, 0, 0.2], own: true }
        );
      },
    });
    picture();
    expect([...asked]).toEqual([
      ['puce.yaw', true],
      ['puce.lean', false],
      ['puce.bow', false],
      ['puce.squash', false],
      ['puce.across', false],
      ['puce.up', false],
      ['puce.lids', false],
    ]);
  });

  it('turns as a small thing does when she is asked to turn at once', () => {
    const { theatre, list, picture } = onStage();
    theatre.play({
      length: 3,
      face: [[0, 'neutral']],
      things: s => {
        puce(s, { at: [1.6, 0, 0.2], yaw: s.t < 0.5 ? 0 : 90, own: true });
      },
    });
    const headings: number[] = [];
    for (let i = 0; i < 100; i += 1) {
      picture();
      const chip = list.draws.slice(0, list.count).find(draw => draw.part === 'chip');
      if (!chip) throw new Error('she is on stage');
      headings.push(Math.abs(Math.atan2(chip.place[4], chip.place[0])) / DEGREES);
    }
    expect(headings[0]).toBeCloseTo(0, 6);
    expect(most(movesOf(headings))).toBeLessThan(90 * 0.35);
    expect(headings.at(-1)).toBeCloseTo(90, 0);
  });
});

describe('what a trunk carries', () => {
  const STILL: Motion = { x: 0, y: 0, lean: 0, bow: 0, spin: 0 };

  it('is left behind when the trunk begins to bend, and catches up', () => {
    const trail = createTrail();
    let last = trail.step(STILL, FRAME, 1),
      arms = 0,
      head = 0;
    for (let i = 1; i <= 150; i += 1) {
      const bow = 30 * smooth(between(i * FRAME, 0, 0.3));
      last = trail.step({ ...STILL, bow }, FRAME, 1);
      arms = Math.min(arms, last.forward);
      head = Math.min(head, last.nod);
    }
    expect(arms).toBeLessThan(-1);
    expect(head).toBeLessThan(-0.3);
    expect(Math.abs(last.forward)).toBeLessThan(0.2);
    expect(Math.abs(last.nod)).toBeLessThan(0.1);
  });

  it('is thrown out when the trunk turns, whichever way, and not by a whole turn at once', () => {
    const thrown = (pace: number) => {
      const trail = createTrail();
      let out = 0;
      for (let i = 0; i < 60; i += 1) {
        const { raise } = trail.step({ ...STILL, spin: pace * i * FRAME }, FRAME, 1);
        out = Math.max(out, Math.min(raise.l, raise.r));
      }
      return out;
    };
    expect(thrown(360)).toBeGreaterThan(2);
    expect(thrown(-360)).toBeCloseTo(thrown(360), 9);
    const trail = createTrail();
    trail.step(STILL, FRAME, 1);
    const { raise } = trail.step({ ...STILL, spin: 360 }, FRAME, 1);
    expect(raise.l).toBeCloseTo(0, 9);
    expect(raise.r).toBeCloseTo(0, 9);
  });

  it('is carried whole by a body that holds everything still', () => {
    const trail = createTrail();
    trail.step(STILL, FRAME, 0);
    const held = trail.step({ ...STILL, bow: 20, spin: 40, lean: 10 }, FRAME, 0);
    expect(Math.abs(held.forward) + Math.abs(held.nod) + Math.abs(held.raise.l)).toBe(0);
  });
});
