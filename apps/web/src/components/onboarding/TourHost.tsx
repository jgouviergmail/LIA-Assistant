'use client';

/**
 * The host of the tour: the person's own companion, and the line it says.
 *
 * Drawn by the one renderer of every companion (`EyesFace`), the way the public
 * home's hero draws BIP (`components/landing/home/HeroCompanion.tsx`): alive,
 * looking at the person, with the expression the step hands it. Nothing of the
 * companion is changed here; the tour only asks.
 *
 * Its size is one of the renderer's own presets: a companion is drawn in `em`,
 * so its preset IS its scale, and a transform would blur its canvas.
 */
import dynamic from 'next/dynamic';

import type { EyeExpression } from '@/components/eyes/expression-engine';
import { isModelEyeStyle } from '@/components/eyes/eye-styles';
import { modelAssets } from '@/components/eyes/model/catalogue';
import { useSpiritPlayback } from '@/components/spirit/playback';
import { useLiaGender } from '@/hooks/useLiaGender';
import { useEyesWidgetStore, type EyesSize } from '@/stores/eyesWidgetStore';

import { useTour } from './tour-context';
import { TypedLine } from './TypedLine';

export type TourHostSize = 'regular' | 'hero';

export interface TourHostProps {
  /** What LIA says at this moment, already set for the page. */
  line: string;
  expression: EyeExpression;
  /** `hero` on the step that introduces LIA. */
  size?: TourHostSize;
  /**
   * False while the companion has not said its line yet (it is waking up): the
   * line's room is already taken, so nothing moves when it speaks.
   */
  speaking?: boolean;
}

/** The renderer's preset for each place the host stands in: beside the words, or above them. */
const PRESETS: Record<TourHostSize, { wide: EyesSize; narrow: EyesSize }> = {
  regular: { wide: 'lg', narrow: 'md' },
  hero: { wide: 'xl', narrow: 'lg' },
};

/** The companion of this device, in the body the person chose. */
function useCompanion() {
  const styleId = useEyesWidgetStore(state => state.style);
  const { isMale } = useLiaGender();
  return { styleId, variant: isMale ? ('male' as const) : ('female' as const) };
}

/** Until the renderer arrives, a model's own still picture holds its place. */
function CompanionStill() {
  const { styleId, variant } = useCompanion();
  if (!isModelEyeStyle(styleId)) return null;
  return (
    // eslint-disable-next-line @next/next/no-img-element -- the model's own still, from public/, no optimizer
    <img src={modelAssets(styleId, variant).still} alt="" className="tour-figure-still" />
  );
}

// The renderer is heavy: it comes after the step's words, never before them.
const EyesFace = dynamic(
  () => import('@/components/eyes/EyesFace').then(module => module.EyesFace),
  { ssr: false, loading: CompanionStill }
);

export function TourHost({ line, expression, size = 'regular', speaking = true }: TourHostProps) {
  const { narrow } = useTour();
  const { styleId, variant } = useCompanion();
  // Alive while it is in sight and motion is welcome; a still pose otherwise.
  const { rootRef, playing } = useSpiritPlayback(true);
  const preset = PRESETS[size][narrow ? 'narrow' : 'wide'];
  return (
    <div className="tour-host" data-size={size}>
      <p className="tour-say" data-silent={speaking ? undefined : 'true'}>
        {speaking ? (
          <TypedLine text={line} />
        ) : (
          <span className="tour-say-ghost" data-tour-ghost aria-hidden="true">
            {line}
          </span>
        )}
      </p>
      {/* The preset's own class gives the still picture the companion's scale (`em`). */}
      <span ref={rootRef} className={`tour-figure lia-eyes--${preset}`} aria-hidden="true">
        <EyesFace
          styleId={styleId}
          variant={variant}
          expression={expression}
          gaze={null}
          size={preset}
          animate={playing}
          staticPose={!playing}
          allowSleep={false}
        />
      </span>
    </div>
  );
}
