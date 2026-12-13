import { getApiCommandErrorCode, getApiErrorStatus } from '@/lib/api-error';
import { isSafeRedirectUrl } from '@/lib/safe-navigation';
import { tryReadAnswer, type AnswerOrigin } from '@/lib/server-answer';
import { z } from '@/lib/zod';
import {
  applicationCommandStatusSchema,
  type ApplicationCommandStatus,
} from '@/types/application-commands';

/** The key a command's values carry this operation under: what it asks, then what it saved. */
export const PERSONAL_MCP_OAUTH = 'personal_mcp_oauth';

export const personalMCPOAuthSelectionSchema = z.object({
  id: z.string().uuid(),
  requires_provider_authorization: z.literal(true),
  requires_original_browser_completion: z.literal(true),
});
export type PersonalMCPOAuthSelection = z.infer<typeof personalMCPOAuthSelectionSchema>;
const startResponse = z
  .object({ command_id: z.string().uuid(), authorization_url: z.string().max(16_384) })
  .strict();
const savedReceipt = z.object({
  server_id: z.string().uuid(),
  authorization_saved: z.literal(true),
  connection_verified: z.literal(false),
});

const commandPath = (commandId: string, step: 'start' | 'complete'): AnswerOrigin => ({
  method: 'POST',
  endpoint: `/application-commands/${encodeURIComponent(commandId)}/personal-mcp-oauth/${step}`,
});

/**
 * What a command asks the authorization for, unread: the outcome a resumption keeps, never a
 * committed one, whose same key carries what was saved.
 */
export function askedPersonalMCPOAuth(status: ApplicationCommandStatus): unknown {
  const observed = status.phase === 'resuming' ? status.prior_outcome : status.outcome;
  return observed?.committed ? undefined : observed?.values[PERSONAL_MCP_OAUTH];
}

/**
 * The provider's authorization address the start's answer gives, read through the door.
 *
 * @param value - The answer of `POST /application-commands/{id}/personal-mcp-oauth/start`.
 * @param commandId - The command the start was asked for.
 * @returns A safe address for this command, or null.
 */
export function personalMCPOAuthURL(value: unknown, commandId: string): string | null {
  const result = tryReadAnswer(startResponse, value, commandPath(commandId, 'start'));
  if (!result || result.command_id !== commandId || !isSafeRedirectUrl(result.authorization_url))
    return null;
  return result.authorization_url;
}

/**
 * Whether the completion's answer confirms the selected server, read through the door.
 *
 * @param value - The answer of `POST /application-commands/{id}/personal-mcp-oauth/complete`.
 * @param status - The command's status the authorization was started from.
 * @param selected - What that status asked, as the door read it.
 * @returns True only for a committed authorization of the selected server.
 */
export function acceptsPersonalMCPOAuth(
  value: unknown,
  status: ApplicationCommandStatus,
  selected: PersonalMCPOAuthSelection | null
): boolean {
  const origin = commandPath(status.command_id, 'complete');
  const result = tryReadAnswer(applicationCommandStatusSchema, value, origin);
  if (
    !result ||
    result.command_id !== status.command_id ||
    result.operation_id !== 'personal_mcp.oauth_authorize' ||
    result.phase !== 'committed' ||
    !result.outcome?.committed
  )
    return false;
  const receipt = tryReadAnswer(savedReceipt, result.outcome.values[PERSONAL_MCP_OAUTH], {
    ...origin,
    part: PERSONAL_MCP_OAUTH,
  });
  return !!receipt && !!selected && receipt.server_id === selected.id;
}

/** The provider has not answered yet: the completion is asked again, never failed. */
export function isPersonalMCPOAuthPending(error: unknown): boolean {
  return getApiErrorStatus(error) === 409 && getApiCommandErrorCode(error) === 'OAUTH_PENDING';
}

export function personalMCPOAuthMessage(
  status: ApplicationCommandStatus,
  mode: string,
  expired: boolean
): string {
  if (mode === 'done' || status.outcome?.committed) return 'mcp_oauth_saved';
  if (mode === 'uncertain' || status.outcome?.error_code === 'COMPLETION_UNKNOWN')
    return 'secure_unknown';
  if (expired || status.phase === 'expired') return 'secure_expired';
  if (status.phase === 'failed' || status.phase === 'conflict') return 'secure_failed';
  if (mode === 'busy') return 'secure_running';
  if (mode === 'pending') return 'mcp_oauth_pending';
  return status.phase === 'resuming' ? 'mcp_oauth_returned' : 'mcp_oauth_waiting';
}
