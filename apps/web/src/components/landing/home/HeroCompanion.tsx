'use client';

/**
 * BIP in 3D, large, in the hero: the same renderer as the floating companion and the settings
 * previews (`EyesFace`, ADR-425), loaded after the page so the model never sits on the critical
 * path. Until it arrives, its still picture holds the place. It looks at the visitor and takes
 * the expression the hero hands it; the owner's rules hold (one-stroke mouth, rigid limbs).
 */

import dynamic from 'next/dynamic';

import type { EyeExpression } from '@/components/eyes/expression-engine';
import { modelAssets } from '@/components/eyes/model/catalogue';

import styles from './home.module.css';

/** The model's still, shipped with the model (`public/avatars/bip3d`). */
const BIP_STILL_SRC = modelAssets('bip3d', 'male').still;

function CompanionStill() {
  return (
    // eslint-disable-next-line @next/next/no-img-element -- the model's own still, from public/, no optimizer
    <img src={BIP_STILL_SRC} alt="" width={160} height={160} className={styles.still} />
  );
}

const EyesFace = dynamic(
  () => import('@/components/eyes/EyesFace').then(module => module.EyesFace),
  {
    ssr: false,
    loading: CompanionStill,
  }
);

export function HeroCompanion({ expression }: { expression: EyeExpression }) {
  return (
    <div className={styles.companion} aria-hidden="true">
      <EyesFace styleId="bip3d" variant="male" expression={expression} gaze={null} size="xl" />
    </div>
  );
}
