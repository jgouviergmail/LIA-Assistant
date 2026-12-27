/**
 * Eye-style registry — single source of truth for the selectable looks of the
 * expressive-eyes widget (settings › preferences › personalization).
 *
 * Every selectable style declares its renderer and six localized labels.
 * Native skins also declare their CSS material and complete rig geometry.
 * Hybrid characters compose original 3D bodies with a real native facial rig.
 * Models are real 3D companions: the same rig plays them, and they have a life of their own.
 */

import {
  COMPANION_CHARACTERS,
  type CompanionCharacter,
} from '@/components/spirit/companion-catalogue';
import { isModelCharacter, MODEL_CHARACTERS, type ModelCharacter } from './model/catalogue';

export const RIG_EYE_STYLE_IDS = [
  'cozmo',
  'capsules',
  'billes',
  'amande',
  'traits',
  'anneaux',
] as const;

export type RigEyeStyleId = (typeof RIG_EYE_STYLE_IDS)[number];

export const HYBRID_EYE_STYLE_IDS = COMPANION_CHARACTERS;
/** Drawn by the page: a native skin, or an offline sculpt behind a native face. */
export type DrawnEyeStyleId = RigEyeStyleId | CompanionCharacter;
export const DRAWN_EYE_STYLE_IDS = [...RIG_EYE_STYLE_IDS, ...HYBRID_EYE_STYLE_IDS] as const;
export const MODEL_EYE_STYLE_IDS = MODEL_CHARACTERS;
export const EYE_STYLE_IDS = [...MODEL_EYE_STYLE_IDS, ...DRAWN_EYE_STYLE_IDS] as const;

export type EyeStyleId = (typeof EYE_STYLE_IDS)[number];

export const EYE_STYLE_RENDERERS = {
  cozmo: 'rig',
  capsules: 'rig',
  billes: 'rig',
  amande: 'rig',
  traits: 'rig',
  anneaux: 'rig',
  spirit: 'hybrid',
  moss: 'hybrid',
  lumen: 'hybrid',
  nimbo: 'hybrid',
  orbit: 'hybrid',
  bip: 'hybrid',
  boulon: 'hybrid',
  oscar: 'hybrid',
  bip3d: 'model',
  boulon3d: 'model',
  oscar3d: 'model',
  moss3d: 'model',
  lumen3d: 'model',
  spirit3d: 'model',
  nimbo3d: 'model',
  orbit3d: 'model',
  cozmo3d: 'model',
  capsules3d: 'model',
  billes3d: 'model',
  amande3d: 'model',
  traits3d: 'model',
  anneaux3d: 'model',
} as const satisfies Record<EyeStyleId, 'rig' | 'hybrid' | 'model'>;

/**
 * The avatar of a browser that has saved no preference yet: a new installation, a new device
 * (ADR-425 amendment 2026-12-19). A saved style is kept; a campaign naming no style still
 * selects Bip (`UNNAMED_ROLLOUT_STYLE`).
 */
export const DEFAULT_EYE_STYLE: EyeStyleId = 'bip3d';

/** Raw rig hosts require native geometry. Hybrid selections route through EyesFace. */
export const DEFAULT_RIG_EYE_STYLE: RigEyeStyleId = 'cozmo';

/** Geometry boundary: the hybrid renderer explicitly selects a real native skin. */
export function isRigEyeStyle(value: EyeStyleId): value is RigEyeStyleId {
  return EYE_STYLE_RENDERERS[value] === 'rig';
}

/** A real 3D companion. Some have one body for everyone (`MODELS`, `model/catalogue.ts`). */
export function isModelEyeStyle(value: EyeStyleId): value is ModelCharacter {
  return isModelCharacter(value);
}

/** Strict runtime guard (persisted values, future deep links). */
export function isValidEyeStyle(value: unknown): value is EyeStyleId {
  return typeof value === 'string' && (EYE_STYLE_IDS as readonly string[]).includes(value);
}
