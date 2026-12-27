/**
 * The engine under the scenes: how a track is read, how a scene melts into the next, how it is
 * turned to face the other side, and what a body promises whoever moves it.
 */
import { describe, expect, it } from 'vitest';
import { bodyOf, BIP, EVERY_BODY, nameOf } from '../../__tests__/published';
import { restChannelValues } from '../../../rig/channels';
import { createDrawList } from '../../scene/draws';
import { createTheatre, type TheatreMoment } from '../index';
import { MANNERS } from '../manners';
import { hop, together } from '../moves';
import { BODY_NUMBERS, mirrored, NUMBERS, type BodyNumber } from '../numbers';
import { createPlayer, tracksOf } from '../player';
import { aloneWith, playedBy, SCENES, type SceneName } from '../repertoire';
import type { Scene } from '../scene';
import { arc, readTrack, valueAt } from '../tracks';

const names = Object.keys(SCENES) as SceneName[];
const at = (track: string, t: number) => valueAt(readTrack(track), t);

describe('a track', () => {
  it('holds its first value before it begins and its last one after it ends', () => {
    expect(at('0.5:3 1:7', 0)).toBe(3);
    expect(at('0.5:3 1:7', 2)).toBe(7);
  });

  it('goes from key to key the way each key says', () => {
    expect(at('0:0 1:10l', 0.5)).toBeCloseTo(5, 6);
    expect(at('0:0 1:10h', 0.99)).toBe(0);
    expect(at('0:0 1:10h', 1)).toBe(10);
    expect(at('0:0 1:10o', 0.5)).toBeGreaterThan(8);
    expect(at('0:0 1:10i', 0.5)).toBeLessThan(2);
    // a little past its mark, then back on it
    const past = Array.from({ length: 50 }, (_, i) => at('0:0 1:10b', i / 50));
    expect(Math.max(...past)).toBeGreaterThan(10.3);
  });

  it('goes through its keys without stopping when it is told to, and rests at a turn', () => {
    const speed = (track: string, t: number) => (at(track, t + 0.01) - at(track, t - 0.01)) / 0.02;
    expect(speed('0:0 1:5c 2:10c', 1)).toBeGreaterThan(3);
    expect(Math.abs(speed('0:0 1:5 2:10', 1))).toBeLessThan(0.5);
    expect(Math.abs(speed('0:0 1:5c 2:0c', 1))).toBeLessThan(0.5);
  });

  it('is refused the day it cannot be read', () => {
    expect(() => readTrack('0:0 1:abc')).toThrow('a key nobody can read: 1:abc');
    expect(() => readTrack('0:0 1:2z')).toThrow('a key nobody can read');
    expect(() => readTrack('1:0 0.5:2')).toThrow('keys out of order');
  });

  it('throws a thing over a straight line', () => {
    const [x, high] = arc(0.5, [0, [0, 0, 0]], [1, [2, 0, 0]], 0.6);
    expect(x).toBeCloseTo(1, 6);
    expect(high).toBeCloseTo(0.6, 6);
    expect(arc(1, [0, [0, 0, 0]], [1, [2, 1, 0]], 0.6)).toEqual([2, 1, 0]);
  });
});

describe('the repertoire', () => {
  it.each(names)('%s is written so that everyone can read it', name => {
    const scene: Scene = SCENES[name];
    expect(scene.length).toBeGreaterThan(2);
    expect(scene.face[0][0], 'a scene gives a face from its first instant').toBe(0);
    for (const [when] of scene.face) expect(when).toBeLessThan(scene.length);
    for (const [body, { family }] of Object.entries(MANNERS) as [
      keyof typeof MANNERS,
      (typeof MANNERS)[keyof typeof MANNERS],
    ][])
      for (const [number, keys] of tracksOf(scene, family, body))
        expect(keys.at(-1)!.t, `${body} ${number}`).toBeLessThanOrEqual(scene.length + 0.001);
  });

  it('gives each body one scene of its own, and everyone’s', () => {
    const bodies = Object.keys(MANNERS) as (keyof typeof MANNERS)[];
    for (const name of bodies) {
      const alone = aloneWith({ name });
      expect(alone.length).toBeGreaterThanOrEqual(7);
      for (const scene of alone) expect(playedBy({ name })).toContain(scene);
      // an entrance is never played by someone who is already there
      for (const scene of alone) expect((SCENES[scene] as Scene).begins).toBeUndefined();
    }
    const everyones = bodies.map(name => new Set(playedBy({ name })));
    for (const scene of names) expect(everyones.some(plays => plays.has(scene))).toBe(true);
  });
});

describe('a player', () => {
  const still: Scene = { length: 1, face: [[0, 'joy']], body: { lean: '0:20 1:20' } };
  const bowed: Scene = { length: 1, face: [[0, 'sad']], body: { bow: '0:0 0.1:30' } };

  it('gives its numbers and its face for as long as it plays, then nothing', () => {
    const player = createPlayer('robot', 'bip');
    expect(player.face).toBeNull();
    player.play(still);
    for (let t = 0; t < 0.5; t += 0.05) player.step(0.05);
    expect(player.face).toBe('joy');
    expect(player.read('lean')).toBeCloseTo(20, 5);
    expect(player.poses('lean')).toBe(true);
    expect(player.poses('bow')).toBe(false);
    for (let t = 0; t < 1; t += 0.05) player.step(0.05);
    expect(player.scene).toBeNull();
    expect(player.face).toBeNull();
    expect(player.read('lean')).toBe(0);
    expect(player.moving).toBe(false);
  });

  it('melts into what follows when it is cut: nobody jumps', () => {
    const player = createPlayer('robot', 'bip');
    const read = () => {
      const lean = player.read('lean');
      player.read('bow');
      return lean;
    };
    player.play(still);
    player.step(0.4);
    const before = read();
    player.play(bowed);
    const values = [before];
    for (let i = 0; i < 30; i += 1) {
      player.step(1 / 60);
      values.push(read());
    }
    for (let i = 1; i < values.length; i += 1)
      expect(Math.abs(values[i] - values[i - 1])).toBeLessThan(2.5);
    expect(values.at(-1)).toBe(0);
  });

  it('plays what a family, or one body, plays instead', () => {
    const scene: Scene = {
      length: 1,
      face: [[0, 'neutral']],
      body: { lean: '0:1' },
      instead: { sprite: { body: { lean: '0:2' } }, moss: { body: { lean: '0:3' } } },
    };
    const leanOf = (family: 'robot' | 'sprite', body: 'bip' | 'moss' | 'lumen') =>
      valueAt(tracksOf(scene, family, body).get('lean')!, 0);
    expect([leanOf('robot', 'bip'), leanOf('sprite', 'lumen'), leanOf('sprite', 'moss')]).toEqual([
      1, 2, 3,
    ]);
  });
});

describe('the numbers of a body', () => {
  it('seen in a mirror, change side or sign, and a second mirror puts them back', () => {
    const given: Partial<Record<BodyNumber, number>> = { raiseR: 80, lean: 12, y: 0.4, lidL: 1 };
    const read = (name: BodyNumber) => given[name] ?? NUMBERS[name];
    const other = mirrored(read);
    expect(other('raiseL')).toBe(80);
    expect(other('raiseR')).toBe(0);
    expect(other('lean')).toBe(-12);
    expect(other('y')).toBe(0.4);
    expect(other('lidR')).toBe(1);
    const back = mirrored(other);
    for (const name of BODY_NUMBERS) expect(back(name) + 0).toBe(read(name) + 0);
  });

  it('put several scores together in the order of time', () => {
    const { y } = together({ y: '0:0 1:1' }, { y: '0.5:3' });
    expect(y).toBe('0:0 0.5:3 1:1');
    const moves = hop(0.4, 0.8, 0.2, { x: [0, 1], legs: 10 });
    for (const track of Object.values(moves)) expect(() => readTrack(track)).not.toThrow();
  });
});

describe('a theatre', () => {
  const moment = (dt: number): TheatreMoment => ({
    values: restChannelValues(),
    travel: { x: 0, y: 0, roll: 0, sx: 1, sy: 1 },
    dt,
  });

  it('asks nothing of the rig while nothing is played, and shows no more than the body', () => {
    const list = createDrawList();
    const theatre = createTheatre(bodyOf(BIP), list);
    theatre.step(moment(1 / 60));
    theatre.furnish();
    expect(theatre.face).toBeNull();
    expect(theatre.quick).toBe(false);
    expect(theatre.room).toBeNull();
    expect(list.count).toBe(0);
  });

  it('asks for the room of its scene, on the other side when it is turned', () => {
    const theatre = createTheatre(bodyOf(BIP), createDrawList());
    theatre.play(SCENES.arrives);
    expect(theatre.room!.left).toBeLessThan(-5);
    theatre.play(SCENES.arrives, true);
    expect(theatre.room!.right).toBeGreaterThan(5);
    // a key is on one side only: its scene has no mirror image
    const boulon = createTheatre(
      bodyOf({ character: 'boulon3d', variant: 'male' }),
      createDrawList()
    );
    const { right } = boulon.room ?? { right: 0 };
    boulon.play(SCENES.rewind, true);
    expect(boulon.room!.right).toBeGreaterThanOrEqual(right);
    expect(boulon.room!.left).toBeGreaterThan(-3);
  });

  it('holds out its hand for a while, and knows the one that meets it', () => {
    for (const wearer of EVERY_BODY) {
      const theatre = createTheatre(bodyOf(wearer), createDrawList());
      const middle = { x: 0, high: 1.2 };
      expect(theatre.offers(middle), nameOf(wearer)).toBe(false);
      theatre.play(SCENES.offered);
      for (let t = 0; t < 1.5; t += 1 / 30) theatre.step(moment(1 / 30));
      expect(theatre.offers(middle), nameOf(wearer)).toBe(true);
      expect(theatre.offers({ x: -4, high: 0.2 }), nameOf(wearer)).toBe(false);
      for (let t = 0; t < 4; t += 1 / 30) theatre.step(moment(1 / 30));
      expect(theatre.offers(middle), 'too late').toBe(false);
    }
  });
});
