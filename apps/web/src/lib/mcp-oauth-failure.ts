import type { TFunction } from 'i18next';

import { getApiErrorCode } from '@/lib/api-error';

/**
 * Why an MCP OAuth authorization could not start, as the API names it
 * (`MCPOAuthFailure`, held equal by `test_oauth_failure_web_contract.py`).
 */
export const MCP_OAUTH_FAILURES = [
  'authorization_server_not_found',
  'metadata_unavailable',
  'pkce_unsupported',
  'client_required',
  'issuer_changed',
  'callback_not_configured',
  'authorization_endpoint_refused',
] as const;
export type MCPOAuthFailure = (typeof MCP_OAUTH_FAILURES)[number];

/** The prefix this door's codes carry (`detail.code`, `user_mcp/authorization_errors`). */
export const MCP_OAUTH_CODE_PREFIX = 'mcp_oauth_';

/**
 * The reason a refused authorization names, when it names one this page words.
 *
 * Read by both surfaces that start an authorization: the server's card in the settings
 * and the authorization card the assistant shows in the chat.
 */
export function mcpOAuthFailureOf(error: unknown): MCPOAuthFailure | undefined {
  const code = getApiErrorCode(error);
  if (!code?.startsWith(MCP_OAUTH_CODE_PREFIX)) return undefined;
  const reason = code.slice(MCP_OAUTH_CODE_PREFIX.length);
  return MCP_OAUTH_FAILURES.find(failure => failure === reason);
}

/** The key of the sentence that states a reason. */
export function mcpOAuthFailureKey(failure: MCPOAuthFailure): string {
  return `settings.mcp.oauth_failures.${failure}`;
}

/**
 * What a refused authorization tells the person, wherever it is shown.
 *
 * A reason the API names speaks from its code, in the person's language. Anything else —
 * a failure the flow did not name, a request that never got an answer — is the generic
 * failure: the text such an error carries (the browser's « Failed to fetch », an English
 * sentence of the API) is not written for the person and is never shown.
 */
export function mcpOAuthFailureMessage(error: unknown, t: TFunction): string {
  const failure = mcpOAuthFailureOf(error);
  return failure ? t(mcpOAuthFailureKey(failure)) : t('settings.mcp.oauth_error');
}
