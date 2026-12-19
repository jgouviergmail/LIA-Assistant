/**
 * The companions that are real 3D models (ADR-425).
 *
 * A model replaces nothing: it is one more choice beside the drawn companions, with one body
 * for both genders. It plays the performances of the character it is made from, beat for
 * beat, and only the way it is drawn is its own.
 */
import type { CompanionCharacter } from '@/components/spirit/companion-catalogue';
import type { BodyFootprint } from '../body-support';
import type { RigEyeStyleId } from '../eye-styles';

export const MODEL_CHARACTERS = ['bip3d'] as const;
export type ModelCharacter = (typeof MODEL_CHARACTERS)[number];

export interface ModelDefinition {
  /** The character whose moods, scenes and timing it plays. */
  readonly acting: CompanionCharacter;
  /** The native face those performances are written on. */
  readonly faceStyle: RigEyeStyleId;
  /** Published files are immutable: a new shape gets a new version. */
  readonly version: number;
  /** Where its soles meet the ground, in em from the centre of the frame: what keeps a
   * leaning or squashing body planted. */
  readonly soles: BodyFootprint;
}

export const MODELS = {
  bip3d: {
    acting: 'bip',
    faceStyle: 'billes',
    version: 1,
    soles: { left: [-0.311, 1.14], right: [0.311, 1.14] },
  },
} as const satisfies Record<ModelCharacter, ModelDefinition>;

export function isModelCharacter(value: unknown): value is ModelCharacter {
  return typeof value === 'string' && (MODEL_CHARACTERS as readonly string[]).includes(value);
}

/** The body, what surrounds it, and the picture shown until (or instead of) the model. */
export function modelAssets(character: ModelCharacter) {
  const base = `/avatars/${character}/v${MODELS[character].version}`;
  return {
    body: `${base}/model.bin`,
    props: `${base}/props.bin`,
    still: `${base}/still.webp`,
  } as const;
}
