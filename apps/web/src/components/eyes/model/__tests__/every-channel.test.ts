/**
 * Every movement the rig knows reaches a 3D companion (owner decision, 2026-12-19: « all the
 * base movements are kept »). Each channel is moved alone and something of what is shown must
 * change: a bone, the face, what surrounds it, what the page does to the picture. A channel that
 * only shapes a drawing is named below, with its reason, and the screens show those.
 */
import { describe, expect, it } from 'vitest';
import {
  CHANNEL_KEYS,
  restChannelValues,
  type ChannelKey,
  type ChannelValues,
  type EyeChannelBase,
} from '../../rig/channels';
import { castOf, type Wearer } from '../cast';
import { createComposer } from '../composer';
import { BODY_FRAMING } from '../framing';
import { createTravel } from '../travel';
import { MODEL_CSS_CHANNELS } from '../writer';
import { BIP, publishedBody, publishedGarments } from './published';

/** What BIP does not show, because only a drawing has it: the screens do. */
const PER_EYE: Partial<Record<EyeChannelBase, string>> = {
  strokeArc: 'the contour of the two stroke skins',
  strokeRound: 'the contour of the two stroke skins',
  strokeHorizontal: 'the contour of the two stroke skins',
  strokeWeight: 'the contour of the two stroke skins',
  baseRot: "a drawn skin's own lean; BIP's round eyes have none",
  lidR: 'the rounding of a clipped lid; the lids of the glass are curves already',
  rTop: 'the corner of a drawn eye',
  rBot: 'the corner of a drawn eye',
  rvTop: 'the corner of a drawn eye',
  rvBot: 'the corner of a drawn eye',
};
const DRAWN = new Map<string, string>(
  Object.entries(PER_EYE).flatMap(([base, reason]): [string, string][] => [
    [`${base}L`, reason],
    [`${base}R`, reason],
  ])
);
const UNREAD = new Map<string, string>([
  ['mouthArc', 'the size of mouthCurve, which is read with its sign'],
  ['ambientPulse', 'a swell the sheet reads for a still drop; the bead here runs on ambientFall'],
  ['bodySupport', 'a drawing is kept on its ground by it; the puppet stands on its own soles'],
  ['bodySupportSide', 'the foot a drawing leans on; the puppet shifts its own weight'],
  ['bodyShadowX', 'the shade is where the feet really are (`travel.ts`)'],
  ['bodyShadowScale', 'the shade is as wide as the body really stands high (`travel.ts`)'],
  ['bodyShadowOpacity', 'the shade pales as the feet really leave the ground (`travel.ts`)'],
]);

/** Weathers under which the phases and the trail have something to move. */
const WEATHERS: readonly Partial<ChannelValues>[] = [
  {},
  { weatherRain: 0.7, weatherCold: 0.65, weatherHot: 0.85 },
  { weatherFreezing: 1, weatherHeat: 1, weatherSnow: 1, weatherSun: 1, weatherCloud: 1 },
];

/** Everything a frame shows, as text. */
function shown(values: ChannelValues, wearer: Wearer = BIP): string {
  const root = document.createElement('span');
  const travel = createTravel(root);
  const composer = createComposer(publishedBody(wearer), castOf(wearer));
  const { knot, ends, band } = publishedGarments(wearer).header.places;
  composer.wear({ knot, ends, band });
  composer.compose(
    { values, travel: travel.write(values), mark: null, accessory: null, elapsed: 400 },
    true
  );
  travel.shade(composer.theatre.actor.footing);
  const { bones, face, daylight, props } = composer.picture(435, 435, BODY_FRAMING);
  const round = (part: ArrayLike<number>) => Array.from(part, v => v.toFixed(4)).join(' ');
  return [
    round(bones),
    ...Object.values(face).map(round),
    round(daylight),
    ...props.draws
      .slice(0, props.count)
      .map(d => `${d.part} ${round(d.place)} ${round(d.tint)} ${round(d.beat)}`),
    root.style.cssText,
    MODEL_CSS_CHANNELS.map(key => values[key].toFixed(4)).join(' '),
  ].join('\n');
}

/** A value each channel takes in real performances, far enough from rest to be seen. */
function nudged(key: ChannelKey, rest: number): number {
  if (key === 'weatherCloud') return 1 - rest;
  if (/^((sx|sy|browS|pupil)[LR]|mass|glow|bodyS[xy]|bodyShadow(Scale|Opacity))$/.test(key))
    return rest * 0.93;
  if (/^(oy|lid)/.test(key)) return rest + 20;
  if (/(arm|wrist|leg|foot|rot|Rot|tilt|Roll|stretchA)/.test(key)) return rest + 6;
  if (key === 'bodySupport') return 0;
  return rest + (rest > 0.5 ? -0.21 : 0.21);
}

describe('a 3D companion plays the whole rig', () => {
  it.each(CHANNEL_KEYS.filter(key => !UNREAD.has(key) && !DRAWN.has(key)))('shows %s', key => {
    const visible = WEATHERS.some(weather => {
      // A foot pressed on the ground, a squashed eye or a fast look give the quiet ones a hold.
      const values: ChannelValues = {
        ...restChannelValues(),
        bodySx: 1.1,
        bodySy: 0.92,
        bodyRoll: 5,
        syL: 0.8,
        syR: 0.8,
        mouthOpen: 0.3,
        stretchK: 0.05,
        ...weather,
      };
      return shown({ ...values, [key]: nudged(key, values[key]) }) !== shown(values);
    });
    expect(visible, `${key} moves nothing on a 3D companion`).toBe(true);
  });

  it.each(CHANNEL_KEYS.filter(key => DRAWN.has(key)))('a screen shows %s', key => {
    const rest = { ...restChannelValues(), strokeRoundL: 0.5, strokeRoundR: 0.5 };
    const nudge = { ...rest, [key]: nudged(key, rest[key]) };
    const screens = ['cozmo3d', 'traits3d'] as const;
    expect(
      screens.some(character => {
        const wearer = { character, variant: 'male' } as const;
        return shown(nudge, wearer) !== shown(rest, wearer);
      }),
      `${key} moves nothing on a screen`
    ).toBe(true);
  });

  it('leaves unread only what another number says, and still knows every name it lists', () => {
    for (const [key, reason] of [...UNREAD, ...DRAWN]) {
      expect(CHANNEL_KEYS).toContain(key);
      expect(reason.length).toBeGreaterThan(10);
    }
  });
});
