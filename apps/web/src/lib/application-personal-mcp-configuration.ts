import { tryReadAnswer } from '@/lib/server-answer';
import { z } from '@/lib/zod';
import type { ApplicationCommandStatus } from '@/types/application-commands';
import { applicationCommandStatusSchema } from '@/types/application-commands';

export const personalMCPConfigurationSelectionSchema = z
  .object({
    server_id: z.string().uuid().nullable(),
    creating: z.boolean(),
    requires_private_browser_form: z.literal(true),
    // A key of the known catalogue the assistant proposed to add: the form
    // opens filled with that server's PUBLIC facts. Present only when chosen.
    known_server: z.string().min(1).optional(),
  })
  .strict()
  .refine(value => value.creating === (value.server_id === null))
  .refine(value => value.creating || value.known_server === undefined);

/** Browser-only original DTO projection. Cached schemas and stored diagnostic text are discarded. */
export const personalMCPFormSourceSchema = z.object({
  id: z.string().uuid(),
  name: z.string().min(1).max(100),
  url: z.string().min(1).max(2048),
  // `managed`: a platform's server (Composio, ADR-413): one such server must not refuse the list.
  auth_type: z.enum(['none', 'api_key', 'bearer', 'oauth2', 'managed']),
  header_name: z.string().nullable(),
  oauth_scopes: z.string().nullable(),
  domain_description: z.string().nullable(),
  timeout_seconds: z.number().int().min(5).max(120),
  iterative_mode: z.boolean(),
  has_credentials: z.boolean(),
  has_oauth_credentials: z.boolean(),
});
export const personalMCPFormListSchema = z.object({
  servers: z.array(personalMCPFormSourceSchema),
  total: z.number().int().nonnegative(),
});

export type PersonalMCPConfigurationSelection = z.infer<
  typeof personalMCPConfigurationSelectionSchema
>;

/** The key a command's values carry this operation under: what it asks, then what it saved. */
export const PERSONAL_MCP_CONFIGURATION = 'personal_mcp_configuration';

const configurationReceipt = z.object({
  server_id: z.string().uuid(),
  configuration_saved: z.literal(true),
  connection_verified: z.literal(false),
});

/**
 * What a waiting command asks the form for, unread: a committed outcome carries what was
 * saved under the same key, which is no selection.
 */
export function askedPersonalMCPConfiguration(status: ApplicationCommandStatus): unknown {
  return status.outcome?.committed ? undefined : status.outcome?.values[PERSONAL_MCP_CONFIGURATION];
}

/**
 * Whether the save's answer confirms the server the form was opened for, read through the door.
 *
 * @param value - The answer of `POST /application-commands/{id}/personal-mcp`.
 * @param status - The command's status the form was opened from.
 * @param selected - What that status asked, as the door read it.
 * @returns True only for a committed save of the selected server.
 */
export function acceptsPersonalMCPConfiguration(
  value: unknown,
  status: ApplicationCommandStatus,
  selected: PersonalMCPConfigurationSelection | null
): boolean {
  const origin = {
    method: 'POST',
    endpoint: `/application-commands/${encodeURIComponent(status.command_id)}/personal-mcp`,
  } as const;
  const result = tryReadAnswer(applicationCommandStatusSchema, value, origin);
  if (
    !result ||
    result.command_id !== status.command_id ||
    result.operation_id !== 'personal_mcp.configuration' ||
    result.phase !== 'committed' ||
    !result.outcome?.committed
  )
    return false;
  const receipt = tryReadAnswer(
    configurationReceipt,
    result.outcome.values[PERSONAL_MCP_CONFIGURATION],
    { ...origin, part: PERSONAL_MCP_CONFIGURATION }
  );
  return !!receipt && !!selected && (selected.creating || receipt.server_id === selected.server_id);
}

/**
 * The status line of the card.
 *
 * @param closed - The confirmation still waits for its form, and the instance
 *   has closed the personal servers since: the form cannot be offered, so the
 *   confirmed action cannot complete there. Everything the command itself
 *   says — saved, running, expired, failed, unknown — is said first.
 */
export function personalMCPConfigurationMessage(
  status: ApplicationCommandStatus,
  mode: string,
  expired: boolean,
  closed: boolean
): string {
  const message = commandMessage(status, mode, expired);
  return closed && message === 'mcp_configuration_waiting' ? 'secure_failed' : message;
}

/** What the command says of itself, whatever the instance offers now. */
function commandMessage(status: ApplicationCommandStatus, mode: string, expired: boolean): string {
  if (mode === 'done' || status.outcome?.committed) return 'mcp_configuration_saved';
  if (mode === 'uncertain' || status.outcome?.error_code === 'COMPLETION_UNKNOWN')
    return 'secure_unknown';
  if (expired || status.phase === 'expired') return 'secure_expired';
  if (status.phase === 'failed' || status.phase === 'conflict') return 'secure_failed';
  if (mode === 'busy' || status.phase === 'claimed' || status.phase === 'resuming')
    return 'secure_running';
  return 'mcp_configuration_waiting';
}
