/**
 * From one frame of the rig to one picture: the body is moved, its face is read, and what
 * surrounds the companion is gathered. Shared by the living companion and by the still
 * portraits, so that a portrait is the very face that was seen alive.
 */
import type { BodyMotionPose } from '../body-motion-geometry';
import { WEATHER_PROP_SHOWN } from '../rig/ambient-prop-writer';
import type { ChannelValues } from '../rig/channels';
import { faceUniforms, readFace } from './faces';
import { EM_PER_UNIT, roomFor, viewOf, widest, type Framing } from './framing';
import type { BodyHeader, Geometry } from './geometry-file';
import type { BodyLook, Picture } from './gpu';
import { composeScene } from './scene';
import { createDrawList } from './scene/draws';
import { placesOf } from './scene/places';
import type { AccessoryMoment, MarkMoment } from './scene/signs';
import { holding, type Garments } from './scene/worn';
import { readBodyOf } from './theatre/anatomy';
import { createTheatre, type Theatre } from './theatre';
import type { Gesture } from './theatre/hand';
import type { BodyName } from './theatre/manners';

export interface Moment {
  readonly values: Readonly<ChannelValues>;
  /** What the rig does with the whole body inside its picture (`travel.ts`). */
  readonly travel: Readonly<BodyMotionPose>;
  readonly mark: MarkMoment | null;
  readonly accessory: AccessoryMoment | null;
  /** Since the last frame, in milliseconds: none for a repaint. */
  readonly elapsed: number;
}

export interface Needs {
  readonly framing: Framing;
  /** Every frame counts: something here travels too fast to be sampled now and then. */
  readonly quick: boolean;
  /** What its things are drawn from: a file is only fetched by a picture that needs it. */
  readonly files: Readonly<Record<'garments' | 'weather' | 'theatre', boolean>>;
}

/** Whose body it is, and how it is seen. */
export interface Character {
  readonly name: BodyName;
  readonly look: BodyLook;
  /** A moment of the hand on it, for whoever decides what comes next. */
  readonly told?: (what: Gesture) => void;
}

/** Whether it is cold enough for what was cut to its body. */
const wears = (v: Readonly<ChannelValues>) =>
  Math.max(v.weatherCold, v.weatherFreezing) > WEATHER_PROP_SHOWN;

/** Below this, a bone or a feature has not moved by a visible amount. */
const UNSEEN = 0.0004;
/** Long enough for everything that follows late to have arrived. */
const SETTLED = 60;

export function createComposer(geometry: Geometry<BodyHeader>, { name, look, told }: Character) {
  const props = createDrawList();
  const body = readBodyOf(name, geometry, look.face);
  const theatre: Theatre = createTheatre(body, props, told);
  const { actor } = theatre,
    places = placesOf(body, look.face);
  /** A scarf goes round the neck of who has one. */
  const neck = body.volumes.body ? actor.carriers.torso : actor.carriers.head;
  let garments: Garments | null = null;
  const face = faceUniforms();
  const daylight = new Float32Array(2);
  const view = new Float32Array(4);
  const seen = [...Object.values(face), daylight];
  // What the last picture showed, to leave the graphics card alone when nothing moved.
  const last = new Float32Array(
    actor.bones.length + seen.reduce((total, part) => total + part.length, 0)
  ).fill(NaN);

  const remember = (part: Readonly<Float32Array>, from: number) => {
    let moved = false;
    for (let i = 0; i < part.length; i += 1) {
      if (Math.abs(part[i] - last[from + i]) < UNSEEN) continue;
      last[from + i] = part[i];
      moved = true;
    }
    return moved;
  };

  return {
    theatre,
    /** What was cut to its body has come. */
    wear(cut: Garments) {
      garments = cut;
    },
    /** Read a frame. `moving` is false for a companion that keeps still. */
    compose(moment: Moment, moving: boolean): Needs {
      const dt = moving ? moment.elapsed / 1000 : SETTLED;
      props.clear();
      const values = theatre.step({
        values: moment.values,
        travel: moment.travel,
        holds: holding(moment.values),
        dt,
      });
      readFace(face, values, look.face);
      theatre.trick(face, look.face);
      daylight[0] = values.lightWarm;
      daylight[1] = values.lightCool;
      const weather = composeScene(props, {
        values,
        moving,
        head: actor.carriers.head,
        neck,
        hand: actor.carriers.hand,
        places,
        garments,
        mark: moment.mark,
        accessory: moment.accessory,
      });
      const sky = props.count;
      theatre.furnish();
      const around = widest(roomFor(actor.extent()), weather.framing);
      return {
        framing: theatre.room ? widest(around, theatre.room) : around,
        quick: moving && (weather.quick || theatre.quick),
        files: {
          garments: wears(values),
          weather: sky > 0,
          theatre: props.count > sky,
        },
      };
    },
    /** Whether the frame just read would be drawn differently from the last one asked. */
    changed(): boolean {
      let moved = remember(actor.bones, 0) || props.count > 0;
      let from = actor.bones.length;
      for (const part of seen) {
        moved = remember(part, from) || moved;
        from += part.length;
      }
      return moved;
    },
    /** Forget the last picture: the next frame is drawn whatever it shows. */
    forget() {
      last.fill(NaN);
    },
    /** How many props the frame shows. */
    get surrounding() {
      return props.count;
    },
    picture(width: number, height: number, framing: Framing): Picture {
      return {
        width,
        height,
        view: viewOf(view, framing),
        pixel: (framing.bottom - framing.top) / height / EM_PER_UNIT,
        bones: actor.bones,
        face,
        daylight,
        props,
      };
    },
  };
}
export type Composer = ReturnType<typeof createComposer>;
