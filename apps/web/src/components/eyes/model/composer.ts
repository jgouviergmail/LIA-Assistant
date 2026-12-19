/**
 * From one frame of the rig to one picture: the bones are posed, the face is read, and what
 * surrounds the companion is gathered. Shared by the living companion and by the still
 * portraits, so that a portrait is the very face that was seen alive.
 */
import type { BodyMotionPose } from '../body-motion-geometry';
import type { ChannelValues } from '../rig/channels';
import { faceUniforms, readFace } from './bip-face';
import { poseBip } from './bip-pose';
import { EM_PER_UNIT, viewOf, type Framing } from './framing';
import type { BodyHeader } from './geometry-file';
import type { Picture } from './gpu';
import type { Matrix } from './matrix';
import { composeScene, type SceneNeeds } from './scene';
import { createDrawList } from './scene/draws';
import type { AccessoryMoment, MarkMoment } from './scene/signs';
import { fanning } from './scene/worn';
import { createSkeleton } from './skeleton';

export interface Moment {
  readonly values: Readonly<ChannelValues>;
  /** What the page does to the whole canvas (`body-stage-writer.ts`). */
  readonly stage: Readonly<BodyMotionPose>;
  readonly mark: MarkMoment | null;
  readonly accessory: AccessoryMoment | null;
}

/** Below this, a bone or a feature has not moved by a visible amount. */
const UNSEEN = 0.0004;

export function createComposer(header: BodyHeader) {
  const skeleton = createSkeleton(header);
  const props = createDrawList();
  const face = faceUniforms();
  const daylight = new Float32Array(2);
  const view = new Float32Array(4);
  const seen = [...Object.values(face), daylight];
  let bones: Matrix = new Float32Array(header.bones.length * 12);
  // What the last picture showed, to leave the graphics card alone when nothing moved.
  const last = new Float32Array(
    bones.length + seen.reduce((total, part) => total + part.length, 0)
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
    /** Read a frame. `moving` is false for a companion that keeps still. */
    compose(moment: Moment, moving: boolean): SceneNeeds {
      const { values } = moment;
      poseBip(skeleton, values, fanning(values));
      bones = skeleton.solve();
      readFace(face, values);
      daylight[0] = values.lightWarm;
      daylight[1] = values.lightCool;
      return composeScene(props, {
        ...moment,
        moving,
        head: skeleton.carrier('head'),
        body: skeleton.carrier('body'),
        hand: skeleton.carrier('hand.R'),
      });
    },
    /** Whether the frame just read would be drawn differently from the last one asked. */
    changed(): boolean {
      let moved = remember(bones, 0) || props.count > 0;
      let from = bones.length;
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
        bones,
        face,
        daylight,
        props,
      };
    },
  };
}
export type Composer = ReturnType<typeof createComposer>;
