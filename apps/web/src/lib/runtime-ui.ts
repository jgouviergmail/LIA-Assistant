import { isValidEyeStyle, type EyeStyleId } from '@/components/eyes/eye-styles';

/** Non-secret, bounded operator campaign identifier; empty means no campaign. */
export function normalizeAvatarStyleRolloutId(value: unknown): string | null {
  if (typeof value !== 'string') return null;
  const id = value.trim();
  return /^[a-zA-Z0-9][a-zA-Z0-9._:-]{0,79}$/.test(id) ? id : null;
}

/**
 * The style of a campaign that names none: what every campaign selected before campaigns
 * named their style, and the only one a page built before then can apply (ADR-342
 * amendment 2026-12-19). Deliberately not `DEFAULT_EYE_STYLE`: a default may change, the
 * meaning of a published campaign may not.
 */
export const UNNAMED_ROLLOUT_STYLE: EyeStyleId = 'bip';

/** One explicit operator campaign: its marker, and the look it selects once per browser. */
export interface AvatarStyleRollout {
  id: string;
  style: EyeStyleId;
}

export interface RuntimeUiConfig {
  /** For pages built before campaigns named their style: they apply BIP to any id they
   * read, so a campaign is shown to them only when BIP is what it selects. */
  avatarStyleRolloutId: string | null;
  avatarStyleRollout: AvatarStyleRollout | null;
}

/**
 * The campaign an operator declared, or none. A style the registry does not know disables
 * the campaign: spending its identifier on another look would make it unrepeatable.
 */
export function resolveAvatarStyleRollout(id: unknown, style: unknown): AvatarStyleRollout | null {
  const rolloutId = normalizeAvatarStyleRolloutId(id);
  if (!rolloutId) return null;
  const named = typeof style === 'string' ? style.trim() : '';
  if (!named) return { id: rolloutId, style: UNNAMED_ROLLOUT_STYLE };
  return isValidEyeStyle(named) ? { id: rolloutId, style: named } : null;
}

/** The answer of `GET /api/runtime-ui`, each campaign in the form its reader can honour. */
export function runtimeUiConfig(rollout: AvatarStyleRollout | null): RuntimeUiConfig {
  return {
    avatarStyleRolloutId: rollout?.style === UNNAMED_ROLLOUT_STYLE ? rollout.id : null,
    avatarStyleRollout: rollout,
  };
}

/** The campaign an answer names, when it names a valid one. */
export function avatarStyleRolloutFromConfig(value: unknown): AvatarStyleRollout | null {
  if (!value || typeof value !== 'object' || !('avatarStyleRollout' in value)) return null;
  const rollout = value.avatarStyleRollout;
  if (!rollout || typeof rollout !== 'object' || !('id' in rollout) || !('style' in rollout))
    return null;
  const id = normalizeAvatarStyleRolloutId(rollout.id);
  return id && isValidEyeStyle(rollout.style) ? { id, style: rollout.style } : null;
}
