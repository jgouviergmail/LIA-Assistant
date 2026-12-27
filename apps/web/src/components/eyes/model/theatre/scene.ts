/**
 * What a scene is made of, and what it may ask of the stage it plays on.
 *
 * A scene is a few seconds of numbers written as tracks (`tracks.ts`), the expressions its face
 * wears on the way, and the things around it. It is written once, in BIP's room, for every
 * body: the stage brings each place to the same place of whoever plays it (`fit.ts`), and the
 * body does with each number what its joints allow.
 */
import type { EyeExpression } from '../../expression-engine';
import type { Framing } from '../framing';
import type { Matrix } from '../matrix';
import type { PropName } from '../scene/draws';
import type { Anatomy } from './anatomy';
import type { Place } from './fit';
import type { BodyName, Family } from './manners';
import type { BodyNumber } from './numbers';
import type { Side } from './puppet';
import type { Mass } from './weight';

export type { Place } from './fit';
export type { Side } from './puppet';

/** The numbers of a body, and the scene's own ones, which only its things read. */
export interface Score {
  readonly body?: Readonly<Partial<Record<BodyNumber, string>>>;
  readonly story?: Readonly<Record<string, string>>;
}
export type Cue = readonly [at: number, expression: EyeExpression];

/** A place a hand aims at: it goes as far as its arm is long, never further. */
export interface GripAsk {
  readonly at: Place;
  readonly hold: number;
  /** Already in this body's own place: not to be brought there again. */
  readonly own?: boolean;
}

export interface Scene extends Score {
  /** In seconds. */
  readonly length: number;
  readonly face: readonly Cue[];
  /** `entrance`: it begins away from its place, or turned away, so it may only be played when
   * nobody sees it come. `follows`: it begins where the scene before it stands. */
  readonly begins?: 'entrance' | 'follows';
  /** It plays with something the body has on one side only: it has no mirror image. */
  readonly oneSided?: true;
  /** What a family, or one body, plays instead. */
  readonly instead?: Readonly<Partial<Record<Family | BodyName, Score>>>;
  readonly grips?: (s: Stage) => Readonly<Partial<Record<Side, GripAsk>>>;
  readonly things?: (s: Stage) => void;
  /** What it keeps its eyes on, and how much. */
  readonly watches?: (s: Stage) => { readonly at: Place; readonly much: number } | null;
  /** What the picture must show around it, in em from the middle of the frame; the usual room
   * by default. What only passes may leave the window. */
  readonly room?: Partial<Framing>;
  /** What the person must see for the story to be told, in em from the middle of the frame. */
  readonly seen?: Partial<Readonly<Record<'left' | 'right' | 'above', number>>>;
  /** Where it now holds out its hand to the person's, while it does. */
  readonly offers?: (s: Stage) => Place | null;
}

export interface ThingOptions {
  /** Degrees around X, then Y, then Z. */
  readonly turn?: readonly [number, number, number];
  readonly scale?: number | readonly [number, number, number];
  /** Carried by a part of the body instead of standing in the room. */
  readonly on?: Readonly<Matrix>;
  readonly colour?: readonly [number, number, number];
  readonly solid?: number;
  /** Laid over what is solid, and hiding nothing. */
  readonly clear?: boolean;
  readonly beat?: readonly number[];
  readonly own?: boolean;
}
export interface HeldOptions extends ThingOptions {
  /** From the end of the hand: along the arm, up, then towards the viewer. */
  readonly out?: number;
  readonly up?: number;
  readonly near?: number;
}

export interface Stage {
  /** Since the scene began, in seconds. */
  readonly t: number;
  /** One of the numbers of the scene, its own ones included. */
  k(name: string, rest?: number): number;
  readonly card: Anatomy;
  /** Where each part of the body carries a point of the model at rest. */
  readonly torso: Readonly<Matrix>;
  readonly head: Readonly<Matrix>;
  readonly extra: Readonly<Matrix>;
  /** Where a place of this very body, at rest, now is. */
  on(part: 'torso' | 'head' | 'extra', place: Place): Place;
  /** Where a place of BIP's is on this body. */
  fit(place: Place): Place;
  /** The same place of the room, moved out of the body if it stood in it. */
  clear(place: Place, radius: number): Place;
  /** A place that is remembered: read again until `until`, the same ever after. */
  mark(name: string, until: number, place: () => Place): Place;
  /** What a scene moves by itself has a mass too (`weight.ts`): asked this, it answers what its
   * weight lets it, remembered under that name. `turns` for what may go all the way round. */
  weighed(name: string, asked: number, mass: Mass, turns?: boolean): number;
  /** Puts something somewhere, and answers where it really stands. */
  put(part: PropName, at: Place, options?: ThingOptions): Place;
  /** Where the end of a hand really is, and which way its arm points. */
  hand(side: Side): { readonly at: Place; readonly way: Place };
  /** Where this face's mouth comes when the body bends over that much: what it drinks from
   * waits for it there. */
  mouth(bow: number, nod: number): Place;
  /** What a hand holds: the hand leads, the thing follows, always at the same place of it. */
  held(part: PropName, side: Side, options?: HeldOptions): Place;
}
