'use client';

/**
 * A companion that is a real 3D model (ADR-425).
 *
 * The page says WHAT it does, with the very props and `data-*` of every other companion; the
 * rig decides how, exactly as it does for a drawn one; the model shows it. Only five boxes
 * stand here, because the body, the face, the garments and the weather are one picture.
 *
 * Three things can fill that picture, each standing behind the next: a still image of the
 * model (it is in the first HTML, and stays where no graphics card answers), a portrait
 * painted once, and the living model on its own canvas.
 */
import { cn } from '@/lib/utils';
import type { SpiritVariant } from '@/components/spirit/catalogue';
import type { ExpressiveEyesProps } from '../ExpressiveEyes';
import { useEyesRig } from '../useEyesRig';
import { modelAssets, MODELS, type ModelCharacter } from './catalogue';
import { MODEL_WRITERS } from './writer';

export type ModelCompanionProps = Omit<ExpressiveEyesProps, 'styleId'> & {
  character: ModelCharacter;
  /** A model is the same for both; the choice stays readable on the page. */
  variant: SpiritVariant;
  animate: boolean;
};

/** The performance of the character it is made from, shown by the model's own writer. */
function useModelRig(
  {
    character,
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
  still: boolean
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
    staticPose: still,
    idleScale: size === 'xl' ? 44 / 64 : 1,
    createWriter: MODEL_WRITERS[character][still ? 'still' : 'live'],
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
  const { character, size, animate, staticPose = false, life = true, className } = props;
  const still = staticPose || !animate;
  const rootRef = useModelRig(props, still);
  return (
    <span
      ref={rootRef}
      aria-hidden="true"
      {...stateOf(props, still)}
      className={cn('lia-eyes', 'lia-model', `lia-eyes--${size}`, className)}
    >
      {life ? (
        <span aria-hidden="true" className="lia-ambient-weather lia-ambient-weather--night" />
      ) : null}
      <span className="lia-head-shadow" />
      <span className="lia-body-motion">
        <span
          className="lia-model-layer lia-model-picture"
          style={{ backgroundImage: `url('${modelAssets(character).still}')` }}
        />
        <canvas
          aria-hidden="true"
          className="lia-model-layer lia-model-portrait"
          data-model-canvas="portrait"
        />
        {still ? null : (
          <canvas
            aria-hidden="true"
            className="lia-model-layer lia-model-live"
            data-model-canvas="live"
          />
        )}
      </span>
    </span>
  );
}
