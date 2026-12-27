/**
 * A body has weight.
 *
 * A scene writes where each joint is asked to be. What the body shows is what a mass on a muscle
 * makes of it: no part changes speed at once, what is heavy answers later than what is light, and
 * what is stopped dead goes a little past its mark before it settles. Where the body stands is
 * not weighed, a hop is a throw and the floor is what stops it; nor is its face.
 *
 * A scene is written in advance, so each joint is asked a little ahead of time, by its own
 * lateness: what was written still falls on its beat, and only what no body could do is lost.
 */
import { ASLEEP, STEP } from './elastic';
import { TURNS, type BodyNumber, type Reading } from './numbers';

/** How a part answers what it is asked. */
export interface Mass {
  /** How many times a second it would swing if nothing held it back: the lighter, the more. */
  readonly swings: number;
  /** How much of that swing is held back: at 1 it settles without ever going past its mark. */
  readonly damped: number;
  /** The share of its own lateness it shows, from 0, on the beat, to 1: what a shoulder carries
   * arrives after the shoulder. */
  readonly late?: number;
}

const TRUNK: Mass = { swings: 4.2, damped: 0.92 },
  TURNING: Mass = { swings: 4.2, damped: 1 },
  HEAD: Mass = { swings: 5.2, damped: 0.7, late: 0.3 },
  ARM: Mass = { swings: 5, damped: 0.74 },
  FOREARM: Mass = { swings: 6.2, damped: 0.64, late: 0.5 },
  WRIST: Mass = { swings: 7.5, damped: 0.56, late: 0.8 },
  LEG: Mass = { swings: 6.5, damped: 0.86 };

/** Every number a muscle gives, and the mass it moves. */
export const MASSES: Readonly<Partial<Record<BodyNumber, Mass>>> = {
  lean: TRUNK,
  sway: TRUNK,
  bow: TRUNK,
  fold: TRUNK,
  spin: TURNING,
  turn: TURNING,
  tilt: HEAD,
  nod: HEAD,
  yaw: HEAD,
  raiseL: ARM,
  raiseR: ARM,
  forwardL: ARM,
  forwardR: ARM,
  bendL: FOREARM,
  bendR: FOREARM,
  twistL: FOREARM,
  twistR: FOREARM,
  wristL: WRIST,
  wristR: WRIST,
  pitchL: LEG,
  pitchR: LEG,
  outL: LEG,
  outR: LEG,
  liftL: LEG,
  liftR: LEG,
};

/** Under this it neither moves nor is asked to. */
const AT_REST = 1e-7;

/** How long a mass is behind what leads it at a steady pace, in seconds. */
export const latenessOf = ({ swings, damped }: Mass) => damped / (Math.PI * swings);

/** Where something is, and how fast it goes. */
export interface Moving {
  x: number;
  v: number;
}

/** Carries a mass for `dt` seconds towards what it is asked, which went from `from` to `to`. */
export function carried(state: Moving, from: number, to: number, dt: number, mass: Mass): void {
  if (dt >= ASLEEP) {
    state.x = to;
    state.v = 0;
    return;
  }
  if (dt <= 0) return;
  if (from === to && Math.abs(to - state.x) < AT_REST && Math.abs(state.v) < AT_REST) return;
  const pull = (2 * Math.PI * mass.swings) ** 2,
    held = 2 * mass.damped * 2 * Math.PI * mass.swings;
  const count = Math.ceil(dt / STEP),
    h = dt / count;
  let { x, v } = state;
  for (let i = 1; i <= count; i += 1) {
    const asked = from + ((to - from) * i) / count;
    v += (pull * (asked - x) - held * v) * h;
    x += v * h;
  }
  state.x = x;
  state.v = v;
}

/** A whole turn more or less is the same place: what is asked may say it either way. */
export const sameTurn = (from: number, to: number) => 360 * Math.round((to - from) / 360);

/** What a scene asks, read as a body reads it. */
export interface Asked {
  /** Every number, that long from now. */
  readonly ahead: (by: number) => Reading;
  /** How much of what a number was asked since the last picture was asked at once: a step is
   * taken at once, whatever the weight. */
  readonly stepped: (by: number) => Reading;
}

export interface Weight {
  /** What the body does of a number, `undefined` for one nothing weighs. */
  shows(name: BodyNumber): number | undefined;
  step(dt: number): void;
  /** It is there already: nobody saw it come. */
  arrive(): void;
}

interface Part extends Moving {
  readonly name: BodyNumber;
  readonly mass: Mass;
  readonly turns: boolean;
  readonly ahead: Reading;
  readonly stepped: Reading;
  /** What it was asked at the last picture. */
  asked: number;
}

export function createWeight(scene: Asked): Weight {
  const parts = new Map<BodyNumber, Part>();
  for (const [name, mass] of Object.entries(MASSES) as [BodyNumber, Mass][]) {
    const lead = latenessOf(mass) * (1 - (mass.late ?? 0));
    parts.set(name, {
      name,
      mass,
      turns: TURNS.has(name),
      ahead: scene.ahead(lead),
      stepped: scene.stepped(lead),
      asked: 0,
      x: 0,
      v: 0,
    });
  }
  let there = false;
  return {
    shows: name => parts.get(name)?.x,
    step(dt) {
      for (const part of parts.values()) {
        const to = part.ahead(part.name);
        if (!there || dt >= ASLEEP) {
          part.x = part.asked = to;
          part.v = 0;
          continue;
        }
        if (dt <= 0) continue;
        let leap = part.stepped(part.name);
        if (part.turns) leap += sameTurn(part.asked + leap, to);
        part.x += leap;
        carried(part, part.asked + leap, to, dt, part.mass);
        part.asked = to;
      }
      there = true;
    },
    arrive() {
      there = false;
    },
  };
}
