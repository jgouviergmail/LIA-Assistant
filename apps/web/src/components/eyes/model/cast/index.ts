/** Every 3D companion: what it is painted with and the face it wears. */
import type { SpiritVariant } from '@/components/spirit/catalogue';
import { MODELS, type ModelCharacter } from '../catalogue';
import type { BodyName } from '../theatre/manners';
import type { BodyLook } from '../gpu';
import { BIP_PALETTE, bipFace } from './bip';
import { BOULON_PALETTE, boulonFace } from './boulon';
import { nimboLook, orbitLook } from './floating';
import { oscarLook } from './oscar';
import { screenLook } from './screen';
import { lumenLook, mossLook, spiritLook } from './sprites';

export type Variant = SpiritVariant;

const LOOKS: Readonly<Record<Exclude<BodyName, 'monitor'>, (female: boolean) => BodyLook>> = {
  bip: female => ({ palette: BIP_PALETTE, face: bipFace(female) }),
  boulon: female => ({ palette: BOULON_PALETTE, face: boulonFace(female) }),
  oscar: oscarLook,
  moss: mossLook,
  lumen: lumenLook,
  spirit: spiritLook,
  nimbo: nimboLook,
  orbit: orbitLook,
};

/** A companion as the page names it, with the gender its body is really made for. */
export interface Wearer {
  readonly character: ModelCharacter;
  readonly variant: Variant;
}
/** Its body, and what it looks like: a screen shows the face its style draws. */
export function castOf({ character, variant }: Wearer): { name: BodyName; look: BodyLook } {
  const { body, faceStyle } = MODELS[character];
  const look = body === 'monitor' ? screenLook(faceStyle) : LOOKS[body](variant === 'female');
  return { name: body, look };
}
