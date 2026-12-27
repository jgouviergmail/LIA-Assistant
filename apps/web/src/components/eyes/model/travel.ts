/**
 * What the rig does with the whole body, shared between the page and the picture.
 *
 * The body leans, squashes and hops by itself, on its own legs: the picture shows it. Only a
 * long way across the window is the page's, which carries the canvas; the weather then goes
 * with it. The page also draws the shade on the ground, where the feet really are.
 */
import {
  projectBodyMotion,
  type BodyBox,
  type BodyMotionPose,
  type BodyViewport,
} from '../body-motion-geometry';
import { CHANNELS, formatChannel, type ChannelValues } from '../rig/channels';
import { EM_PER_UNIT, GROUND_EM } from './framing';
import type { Footing } from './theatre/actor';

const AT_REST: BodyMotionPose = { x: 0, y: 0, roll: 0, sx: 1, sy: 1 };

/** How far the body goes inside its picture before the page carries the picture, in em. */
const SLACK_EM = 0.6;
const held = (way: number) => SLACK_EM * Math.tanh(way / SLACK_EM);

/** What the page writes itself; it must name channels, or `CHANNELS[channel]` refuses it. */
type PageChannel =
  | 'bodyX'
  | 'bodyY'
  | 'bodyRoll'
  | 'bodySx'
  | 'bodySy'
  | 'bodyShadowX'
  | 'bodyShadowScale'
  | 'bodyShadowOpacity';

export function createTravel(root: HTMLElement) {
  let frame: { box: BodyBox; viewport: BodyViewport } | null = null;
  let far = { x: 0, y: 0 };
  const written = new Map<PageChannel, string>();
  const say = (channel: PageChannel, value: number) => {
    const text = formatChannel(channel, value);
    if (written.get(channel) === text) return;
    written.set(channel, text);
    root.style.setProperty(CHANNELS[channel].cssVar, text);
  };
  return {
    setFrame(box: BodyBox, viewport: BodyViewport) {
      frame = { box, viewport };
    },
    /** Moves the canvas as far as the page must, and answers with what is left to the body. */
    write(values: Readonly<ChannelValues>): BodyMotionPose {
      const wanted: BodyMotionPose = {
        x: values.bodyX,
        y: values.bodyY,
        roll: values.bodyRoll,
        sx: values.bodySx,
        sy: values.bodySy,
      };
      const pose = frame ? projectBodyMotion(wanted, frame.box, frame.viewport) : wanted;
      // a window too small for the body shows it smaller, standing on the same ground
      const size = Math.cbrt(pose.sx * pose.sx * pose.sy);
      const near = { x: held(pose.x), y: pose.y < 0 ? held(pose.y) : 0 };
      far = { x: pose.x - near.x, y: pose.y - near.y };
      say('bodyX', far.x);
      say('bodyY', far.y + GROUND_EM * (1 - size));
      say('bodyRoll', 0);
      say('bodySx', size);
      say('bodySy', size);
      const moving = Math.abs(far.x) + Math.abs(far.y) + Math.abs(size - 1) > 0.002;
      if (root.dataset.bodyMoving !== String(moving)) root.dataset.bodyMoving = String(moving);
      if (near.x === 0 && near.y === 0 && pose.roll === 0 && size === 1 && pose.sx === 1)
        return AT_REST;
      return { ...near, roll: pose.roll, sx: pose.sx / size, sy: pose.sy / size };
    },
    /** The shade under the feet: smaller and paler as they leave the ground. */
    shade({ x, high, wide }: Footing) {
      const close = Math.max(1 - Math.max(high, 0) * 0.28, 0.3);
      say('bodyShadowX', x * EM_PER_UNIT + far.x);
      say('bodyShadowScale', wide * (0.75 + 0.25 * close));
      say('bodyShadowOpacity', close);
    },
    reset() {
      written.clear();
    },
  };
}
