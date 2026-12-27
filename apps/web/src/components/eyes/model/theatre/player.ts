/**
 * Plays one scene at a time: its clock, its tracks, the expression its face should wear.
 *
 * A scene that is cut, or that ends away from its place, melts into what follows: every number
 * it gave lets go within a third of a second. Nobody jumps.
 */
import type { EyeExpression } from '../../expression-engine';
import { mix } from '../scene/curves';
import type { BodyName, Family } from './manners';
import { NUMBERS, TURNS, type BodyNumber } from './numbers';
import type { Scene, Score } from './scene';
import { readTrack, valueAt, type Key } from './tracks';

const MELT = 0.32;
type Tracks = ReadonlyMap<string, readonly Key[]>;

/** The numbers of a scene as this body plays them. */
export function tracksOf(scene: Scene, family: Family, name: BodyName): Tracks {
  const { instead } = scene;
  const scores: readonly (Score | undefined)[] = [scene, instead?.[family], instead?.[name]];
  const written = scores.reduce<Record<string, string>>(
    (all, score) => ({ ...all, ...score?.story, ...score?.body }),
    {}
  );
  return new Map(Object.entries(written).map(([key, track]) => [key, readTrack(track)]));
}

const isBodyNumber = (name: string): name is BodyNumber => name in NUMBERS;
const restOf = (name: string) => (isBodyNumber(name) ? NUMBERS[name] : 0);

export interface Player {
  readonly scene: Scene | null;
  /** Since it began, in seconds. */
  readonly time: number;
  /** How many scenes it began: one is not the next, even when they have the same name. */
  readonly performances: number;
  /** The expression the scene asks for now, `null` when it asks for none. */
  readonly face: EyeExpression | null;
  /** Something of a scene still shows: it plays, or it is melting away. */
  readonly moving: boolean;
  play(scene: Scene): void;
  stop(): void;
  step(dt: number): void;
  /** What one number is now worth; its value at rest when nobody gives it. */
  read(name: string, rest?: number): number;
  /** What it will be worth `by` seconds from now: a scene is written in advance. */
  ahead(name: string, by: number, rest?: number): number;
  /** How much of what it changed by since the last picture, read `by` seconds ahead, was a
   * step: what a scene asks at once. */
  stepped(name: string, by: number): number;
  /** Whether the scene poses this number itself. */
  poses(name: BodyNumber): boolean;
}

export function createPlayer(family: Family, body: BodyName): Player {
  let scene: Scene | null = null,
    time = 0,
    melted = MELT,
    next = 0,
    performances = 0,
    /** How long the last picture lasted while a scene played, in seconds. */
    last = 0;
  let face: EyeExpression | null = null;
  let tracks: Tracks = new Map();
  /** How far each number was from its rest when the last scene let go, and how far it is now. */
  const left = new Map<string, number>(),
    given = new Map<string, number>();

  const remaining = (later = 0) => {
    const gone = Math.min(melted + later, MELT) / MELT;
    return gone >= 1 ? 0 : (1 - gone) ** 2 * (1 + 2 * gone);
  };
  const letGo = () => {
    left.clear();
    for (const [name, away] of given)
      if (away) left.set(name, TURNS.has(name) ? away - 360 * Math.round(away / 360) : away);
    given.clear();
    melted = 0;
  };
  const begin = (wanted: Scene | null) => {
    letGo();
    performances += 1;
    scene = wanted;
    time = 0;
    next = 0;
    face = null;
    tracks = wanted ? tracksOf(wanted, family, body) : new Map();
    // what takes over from a scene already holds what that one held
    if (wanted?.begins) melted = MELT;
  };

  return {
    get scene() {
      return scene;
    },
    get time() {
      return time;
    },
    get performances() {
      return performances;
    },
    get face() {
      return face;
    },
    get moving() {
      return scene !== null || melted < MELT;
    },
    play: begin,
    stop() {
      if (scene) begin(null);
    },
    step(dt) {
      melted = Math.min(melted + dt, MELT);
      last = scene ? dt : 0;
      if (!scene) return;
      time += dt;
      while (next < scene.face.length && time >= scene.face[next][0]) {
        face = scene.face[next][1];
        next += 1;
      }
      if (time >= scene.length) begin(null);
    },
    read(name, rest = restOf(name)) {
      const track = tracks.get(name);
      const now = track ? valueAt(track, time) : rest;
      const old = left.get(name);
      const value = old === undefined ? now : mix(now, now + old, remaining());
      given.set(name, value - rest);
      return value;
    },
    ahead(name, by, rest = restOf(name)) {
      const track = tracks.get(name);
      const then = track ? valueAt(track, time + by) : rest;
      const old = left.get(name);
      return old === undefined ? then : mix(then, then + old, remaining(by));
    },
    stepped(name, by) {
      const track = tracks.get(name);
      if (!track || last <= 0) return 0;
      const to = time + by,
        from = to - last;
      let sum = 0;
      for (let i = 1; i < track.length; i += 1) {
        const key = track[i];
        if (key.ease === 'h' && key.t > from && key.t <= to) sum += key.v - track[i - 1].v;
      }
      return sum;
    },
    poses: name => tracks.has(name),
  };
}
