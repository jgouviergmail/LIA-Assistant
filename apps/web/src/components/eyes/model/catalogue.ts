/**
 * The companions that are real 3D models (ADR-425).
 *
 * A model replaces nothing: it is one more choice beside the drawn companions. It plays the
 * performances of the character it is made from, beat for beat, and only the way it is shown is
 * its own. This is the light half of what a model is: what paints and moves it is only fetched
 * by a page that shows one.
 */
import type { SpiritVariant } from '@/components/spirit/catalogue';
import type { CompanionCharacter } from '@/components/spirit/companion-catalogue';
import type { RigEyeStyleId } from '../eye-styles';
import type { BodyName } from './theatre/manners';

export const MODEL_CHARACTERS = [
  'bip3d',
  'boulon3d',
  'oscar3d',
  'moss3d',
  'lumen3d',
  'spirit3d',
  'nimbo3d',
  'orbit3d',
  'cozmo3d',
  'capsules3d',
  'billes3d',
  'amande3d',
  'traits3d',
  'anneaux3d',
] as const;
export type ModelCharacter = (typeof MODEL_CHARACTERS)[number];

export interface ModelDefinition {
  /** Whose body it is: the six screens share one. */
  readonly body: BodyName;
  /** The character whose moods, scenes and timing it plays; a screen plays the style itself. */
  readonly acting: CompanionCharacter | undefined;
  /** The native face those performances are written on, which a screen also shows. */
  readonly faceStyle: RigEyeStyleId;
  /** One body for everyone, or one for each gender. */
  readonly bodies: 'one' | 'two';
  /** Published files are immutable: a new shape gets a new version. */
  readonly version: number;
}

const character = (body: CompanionCharacter, version = 1): ModelDefinition => ({
  body,
  acting: body,
  faceStyle: 'billes',
  bodies: 'two',
  version,
});
const screen = (faceStyle: RigEyeStyleId): ModelDefinition => ({
  body: 'monitor',
  acting: undefined,
  faceStyle,
  bodies: 'one',
  version: 1,
});

export const MODELS: Readonly<Record<ModelCharacter, ModelDefinition>> = {
  bip3d: character('bip', 2),
  boulon3d: character('boulon', 2),
  oscar3d: character('oscar', 2),
  moss3d: character('moss', 2),
  lumen3d: character('lumen', 2),
  spirit3d: character('spirit', 2),
  nimbo3d: character('nimbo', 2),
  orbit3d: character('orbit', 2),
  cozmo3d: screen('cozmo'),
  capsules3d: screen('capsules'),
  billes3d: screen('billes'),
  amande3d: screen('amande'),
  traits3d: screen('traits'),
  anneaux3d: screen('anneaux'),
};

/** How many avatars one may choose among: a companion has one body for each gender, a screen one. */
export const BODY_COUNT = MODEL_CHARACTERS.reduce(
  (total, model) => total + (MODELS[model].bodies === 'two' ? 2 : 1),
  0
);

export function isModelCharacter(value: unknown): value is ModelCharacter {
  return typeof value === 'string' && (MODEL_CHARACTERS as readonly string[]).includes(value);
}

/** The gender a body is really made for: one that is everyone's has none. */
export const bodyVariant = (model: ModelCharacter, variant: SpiritVariant): SpiritVariant =>
  MODELS[model].bodies === 'one' ? 'male' : variant;

/** What every companion shares: the weather, then what the scenes bring on stage. */
const SHARED = '/avatars/props3d/v1';

/** The body, what is cut to it, what surrounds it, and the picture shown until (or instead of)
 * the model. */
export function modelAssets(model: ModelCharacter, variant: SpiritVariant) {
  const { body, bodies, faceStyle, version } = MODELS[model];
  const own = `/avatars/${body}3d/v${version}/${bodies === 'one' ? 'all' : variant}`;
  return {
    body: `${own}.bin`,
    garments: `${own}-garments.bin`,
    weather: `${SHARED}/weather.bin`,
    theatre: `${SHARED}/theatre.bin`,
    still: body === 'monitor' ? `${own}-${faceStyle}.webp` : `${own}.webp`,
  } as const;
}
