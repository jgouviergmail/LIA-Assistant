'use client';

/**
 * A companion that is a real 3D model (ADR-425).
 *
 * The page says WHAT it does, with the very props and `data-*` of every other companion; the
 * rig decides how, exactly as it does for a drawn one; the model shows it. Only five boxes
 * stand here, because the body, the face, the garments and the weather are one picture.
 *
 * Three things can fill that picture, each standing behind the next: a still image of the
 * model (it is in the first HTML, it stays where no graphics card answers, and it is all a
 * waiting preview shows), a portrait painted once, and the living model on its own canvas.
 */
import { cn } from '@/lib/utils';
import type { SpiritVariant } from '@/components/spirit/catalogue';
import type { ExpressiveEyesProps } from '../ExpressiveEyes';
import { useEyesRig } from '../useEyesRig';
import { modelAssets, MODELS, type ModelCharacter } from './catalogue';
import { modelWriter, type ModelWay } from './writer';

export type ModelCompanionProps = Omit<ExpressiveEyesProps, 'styleId'> & {
  character: ModelCharacter;
  /** Whose body it wears. One that is made for both stays the same; the choice stays readable
   * on the page. */
  variant: SpiritVariant;
  /** A preview stays its own still picture until it is pointed at. */
  animate: boolean;
};

const wayOf = ({ staticPose, animate }: ModelCompanionProps): ModelWay => {
  if (staticPose) return 'portrait';
  return animate ? 'live' : 'picture';
};

/** The performance of the character it is made from, shown by the model's own writer. */
function useModelRig(
  {
    character,
    variant,
    expression,
    gaze,
    size,
    blinking = false,
    blinkMask = false,
    gesture = null,
    gazeDurationMs,
    idleFamily = 'calm',
    emphasis = 1,
    responseWeight = 1,
    life = true,
    allowSleep,
  }: ModelCompanionProps,
  way: ModelWay
) {
  const { acting, faceStyle } = MODELS[character];
  return useEyesRig({
    expression,
    styleId: faceStyle,
    characterId: acting,
    family: idleFamily,
    gaze,
    gazeDurationMs,
    blinking,
    blinkMask,
    gesture,
    emphasis,
    responseWeight,
    life,
    allowSleep,
    staticPose: way !== 'live',
    idleScale: size === 'xl' ? 44 / 64 : 1,
    createWriter: modelWriter(character, variant, way),
  });
}

/** What it is doing, written on the page as every companion writes it. */
function stateOf(
  {
    character,
    variant,
    expression,
    blinking,
    gesture,
    emote,
    emoteLeaving,
    accessory,
    idleFamily = 'calm',
    life = true,
  }: ModelCompanionProps,
  still: boolean
) {
  return {
    'data-renderer': 'model',
    'data-model': 'picture',
    'data-style': character,
    'data-character': character,
    'data-avatar-variant': variant,
    'data-expression': expression,
    'data-family': idleFamily,
    'data-gesture': gesture ?? undefined,
    'data-blinking': blinking ? 'true' : undefined,
    'data-emote': emote ?? undefined,
    'data-emote-leaving': emote && emoteLeaving ? 'true' : undefined,
    'data-accessory': accessory ?? undefined,
    'data-life': life ? undefined : 'off',
    'data-motion': still ? 'off' : undefined,
  };
}

export function ModelCompanion(props: ModelCompanionProps) {
  const { character, variant, size, life = true, className } = props;
  const way = wayOf(props);
  const rootRef = useModelRig(props, way);
  return (
    <span
      ref={rootRef}
      aria-hidden="true"
      {...stateOf(props, way !== 'live')}
      className={cn('lia-eyes', 'lia-model', `lia-eyes--${size}`, className)}
    >
      {life ? (
        <span aria-hidden="true" className="lia-ambient-weather lia-ambient-weather--night" />
      ) : null}
      <span className="lia-head-shadow" />
      <span className="lia-body-motion">
        <span
          className="lia-model-layer lia-model-picture"
          style={{ backgroundImage: `url('${modelAssets(character, variant).still}')` }}
        />
        {way === 'picture' ? null : (
          <canvas
            aria-hidden="true"
            className="lia-model-layer lia-model-portrait"
            data-model-canvas="portrait"
          />
        )}
        {way === 'live' ? (
          <canvas
            aria-hidden="true"
            className="lia-model-layer lia-model-live"
            data-model-canvas="live"
          />
        ) : null}
      </span>
    </span>
  );
}
