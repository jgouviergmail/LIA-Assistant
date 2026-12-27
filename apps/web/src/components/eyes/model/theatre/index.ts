/**
 * The theatre of one companion: its body, the scene it plays, the person's hand on it.
 *
 * It is stepped once for each picture, by the picture's own clock. It decides nothing: which
 * scene comes next is the director's business (`director.ts`).
 */
import type { BodyMotionPose } from '../../body-motion-geometry';
import type { EyeExpression } from '../../expression-engine';
import { restChannelValues, type ChannelValues } from '../../rig/channels';
import type { Framing } from '../framing';
import type { DrawList } from '../scene/draws';
import type { FaceSpec, FaceUniforms } from '../faces';
import { createActor, type Actor, type ActorMoment } from './actor';
import type { Body } from './anatomy';
import type { Grip } from './arm';
import { createHand, type Gesture, type Hand, type Pointer } from './hand';
import { NO_AIM, playFace, plays, playTricks, type Aim } from './look';
import { mirrored, together, type BodyNumber, type Numbers, type Reading } from './numbers';
import { createPlayer, type Player } from './player';
import { SIDES, type Side } from './puppet';
import type { Scene } from './scene';
import { createStage, onPicture } from './stage';
import { createWeight, MASSES } from './weight';

export interface TheatreMoment {
  readonly values: Readonly<ChannelValues>;
  /** What the rig does with the whole body inside the picture, in em. */
  readonly travel: Readonly<BodyMotionPose>;
  /** What the weather makes it hold: a fan, in the heat. */
  readonly holds?: Numbers;
  /** Since the last picture, in seconds. */
  readonly dt: number;
}

/** The room every scene may use around the companion, in em: Puce comes from the side. */
export const SCENE_ROOM: Framing = { left: -2.5, right: 2.5, top: -2.4, bottom: 1.7 };

export interface Theatre {
  readonly actor: Actor;
  readonly player: Player;
  readonly hand: Hand;
  /** The face the rig should wear now, `null` when nobody here asks for one. */
  readonly face: EyeExpression | null;
  /** Something moves that the rig knows nothing of: every picture counts. */
  readonly quick: boolean;
  /** What the picture must show around the companion, `null` outside a scene. */
  readonly room: Framing | null;
  /** Begins a scene, facing the other side of the room when asked to. */
  play(scene: Scene, other?: boolean): void;
  stop(): void;
  /** Whether the person's hand, here, meets the one it now holds out. */
  offers(at: Pointer): boolean;
  /** Moves the body to this instant, and answers with the face it now has. */
  step(moment: TheatreMoment): Readonly<ChannelValues>;
  /** What no channel can say of a face: a stolen brow, a drawing that bounces. */
  trick(face: FaceUniforms, spec: FaceSpec): void;
  /** Adds what stands around it to the picture. */
  furnish(): void;
}

/** The share of its way a hand has gone when a scene asks nothing of it. */
const FREE: Readonly<Partial<Record<Side, Grip>>> = {};
/** How far, and how low, something must be for the eyes to reach their corner. */
const SIGHT = { across: 1.3, down: 0.95 } as const;
/** A hand that is held out is met from this near, in units: a finger is not a needle. */
const REACH = 0.6;
const WEIGHED = Object.keys(MASSES) as readonly BodyNumber[];

export function createTheatre(
  body: Body,
  list: DrawList,
  told: (what: Gesture) => void = () => {}
): Theatre {
  const { anatomy } = body;
  const actor = createActor(body),
    player = createPlayer(anatomy.family, anatomy.name);
  const hand = createHand(actor, told);
  const keeper = createStage(actor, player, list),
    { stage } = keeper;
  const played = restChannelValues();
  /** The scene as the body hears it: in a mirror when it faces the other side. */
  const heard = (straight: Reading): Reading => {
    const reversed = mirrored(straight);
    return name => (keeper.mirrored ? reversed(name) : straight(name));
  };
  const written = heard(name => player.read(name));
  /** What the body does of it: what a muscle gives has a mass to move (`weight.ts`). */
  const weight = createWeight({
    ahead: by => heard(name => player.ahead(name, by)),
    stepped: by => heard(name => player.stepped(name, by)),
  });
  const scene: Reading = name => weight.shows(name) ?? written(name);
  let held: Numbers = {};
  const read: Reading = name =>
    together(name, together(name, scene(name), hand.numbers[name]), held[name]);
  const other = (name: BodyNumber) =>
    keeper.mirrored
      ? (name.replace(/[LR]$/, side => (side === 'L' ? 'R' : 'L')) as BodyNumber)
      : name;
  const poses = (name: BodyNumber) => player.poses(other(name));

  /** Where the scene looks: its own tracks, then what it watches. */
  const aims = (): readonly Aim[] => {
    const found: Aim[] = [];
    if (poses('gazeX') || poses('gazeY'))
      found.push({ x: scene('gazeX'), y: scene('gazeY'), much: 1 });
    else if (player.moving) found.push(melting());
    const target = player.scene?.watches?.(stage);
    if (target) {
      const eyes = stage.on('head', [0, anatomy.marks.eyes, 0.7]);
      const across = (target.at[0] - eyes[0]) / SIGHT.across;
      found.push({
        x: Math.min(Math.max(keeper.mirrored ? -across : across, -1), 1),
        y: Math.min(Math.max((eyes[1] - target.at[1]) / SIGHT.down, -1), 1),
        much: target.much,
      });
    }
    if (hand.aim.much > 0) found.push(hand.aim);
    return found;
  };
  /** A scene that has just let go: its last look lets go with the rest. */
  const melting = (): Aim => {
    const x = scene('gazeX'),
      y = scene('gazeY');
    return x || y ? { x, y, much: Math.min(Math.hypot(x, y) * 2, 1) } : NO_AIM;
  };

  /** Where the scene wants the hands, as places of the room. */
  const grips = () => {
    const asked = player.scene?.grips?.(stage);
    if (!asked) return FREE;
    const out: Partial<Record<Side, Grip>> = {};
    for (const side of SIDES) {
      const one = asked[side];
      if (!one) continue;
      const [across, high, near] = one.own ? one.at : stage.fit(one.at);
      const real = keeper.mirrored ? (side === 'l' ? 'r' : 'l') : side;
      out[real] = { at: [keeper.mirrored ? -across : across, -near, high], hold: one.hold };
    }
    return out;
  };

  return {
    actor,
    player,
    hand,
    get face() {
      return player.face ?? hand.face;
    },
    get quick() {
      return player.moving || hand.busy;
    },
    get room() {
      if (!player.scene) return null;
      const { room } = player.scene;
      const asked = { ...SCENE_ROOM, ...room };
      return keeper.mirrored ? { ...asked, left: -asked.right, right: -asked.left } : asked;
    },
    play(next, otherSide = false) {
      keeper.mirrored = otherSide && !next.oneSided;
      player.play(next);
      // nobody sees an entrance begin: it is where it comes from already
      if (next.begins === 'entrance') weight.arrive();
    },
    stop: player.stop,
    offers(at) {
      const place = player.scene?.offers?.(stage);
      if (!place) return false;
      const [x, high] = onPicture(place);
      const away = Math.hypot(at.x - (keeper.mirrored ? -x : x), at.high - high);
      return away < REACH || hand.touches(at);
    },
    step({ values, travel, holds = {}, dt }) {
      held = holds;
      player.step(dt);
      // what the scene let go of is what it had written, whatever the body had yet done of it
      for (const name of WEIGHED) written(name);
      weight.step(dt);
      hand.step(dt);
      playFace(played, values, read, aims());
      const moment: ActorMoment = {
        values: played,
        travel,
        read,
        poses,
        heldBy: hand.heldBy,
        grips,
        dt,
      };
      actor.step(moment);
      return played;
    },
    trick(face, spec) {
      if (plays(poses)) playTricks(face, spec, read);
    },
    furnish() {
      player.scene?.things?.(stage);
      hand.draw(stage.put);
    },
  };
}
