'use client';

/** One renderer boundary for the floating companion and its settings previews. */
import type { ExpressiveEyesProps } from './ExpressiveEyes';
import { DEFAULT_EYE_STYLE, isModelEyeStyle, isRigEyeStyle, type EyeStyleId } from './eye-styles';
import { ModelCompanion } from './model/ModelCompanion';
import { MonitorCompanion } from './MonitorCompanion';
import { SpiritCompanion } from '@/components/spirit/SpiritCompanion';
import type { SpiritVariant } from '@/components/spirit/catalogue';

export type EyesFaceProps = Omit<ExpressiveEyesProps, 'styleId'> & {
  styleId?: EyeStyleId;
  variant: SpiritVariant;
  /** Hybrid and 3D previews stay fixed until the parent explicitly wakes them. */
  animate?: boolean;
};

export function EyesFace({
  styleId = DEFAULT_EYE_STYLE,
  variant,
  animate = true,
  ...props
}: EyesFaceProps) {
  if (isModelEyeStyle(styleId))
    return <ModelCompanion {...props} character={styleId} variant={variant} animate={animate} />;
  if (!isRigEyeStyle(styleId))
    return <SpiritCompanion {...props} character={styleId} variant={variant} animate={animate} />;
  return (
    <MonitorCompanion
      {...props}
      styleId={styleId}
      motionEnabled={animate}
      volumeVariant={variant}
    />
  );
}
