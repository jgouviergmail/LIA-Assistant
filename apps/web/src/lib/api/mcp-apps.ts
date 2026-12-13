/**
 * MCP Apps API Client — Proxy calls from MCP App iframes to backend MCP servers.
 *
 * Routes requests based on server_source:
 * - user  -> POST /api/v1/mcp/servers/{server_id}/app/...
 * - admin -> POST /api/v1/mcp/admin-servers/{server_key}/app/...
 *
 * Both answers are read at the door (ADR-411): what the page hands a widget went
 * through a schema first, and an answer it cannot read is said, then handed on as
 * a failure.
 *
 * Phase: evolution F2.5 — MCP Apps
 */

import { API_URL } from '@/lib/api-config';
import { tryReadAnswer } from '@/lib/server-answer';
import { z } from '@/lib/zod';
import type { McpAppRegistryPayload } from '@/types/mcp-apps';

/** The server a widget belongs to: what the proxy's route is built from. */
export type McpAppTarget = Pick<
  McpAppRegistryPayload,
  'server_source' | 'server_id' | 'server_key'
>;

function getBasePath(target: McpAppTarget): string {
  if (target.server_source === 'admin') {
    return `${API_URL}/mcp/admin-servers/${encodeURIComponent(target.server_key)}`;
  }
  return `${API_URL}/mcp/servers/${encodeURIComponent(target.server_id)}`;
}

/**
 * A proxied call's answer (`McpAppCallToolResponse`): the result's words, and the content
 * blocks and `_meta` the server sent beside them (owner request 2026-12-11).
 */
const callToolAnswerSchema = z.object({
  success: z.boolean(),
  result: z.string().nullish(),
  content: z.array(z.record(z.string(), z.unknown())).nullish(),
  meta: z.record(z.string(), z.unknown()).nullish(),
  error: z.string().nullish(),
});

/** A proxied resource read's answer (`McpAppReadResourceResponse`). */
const readResourceAnswerSchema = z.object({
  success: z.boolean(),
  content: z.string().nullish(),
  mime_type: z.string().nullish(),
  error: z.string().nullish(),
});

export type McpAppCallToolAnswer = z.infer<typeof callToolAnswerSchema>;
export type McpAppReadResourceAnswer = z.infer<typeof readResourceAnswerSchema>;

/** What a widget is told when the page could not read the server's answer. */
const ANSWER_UNREADABLE = 'The answer could not be read';

/**
 * POST a proxied request and read its answer through the schema.
 *
 * @param url - The proxy endpoint.
 * @param body - The request body.
 * @param schema - What the page accepts.
 * @param signal - Aborts the request when its reader no longer waits for it.
 * @returns The answer, or a failure stating the HTTP status or an unreadable answer.
 */
async function postProxied<T extends { success: boolean; error?: string | null }>(
  url: string,
  body: Record<string, unknown>,
  schema: z.ZodType<T>,
  signal?: AbortSignal
): Promise<T | { success: false; error: string }> {
  const response = await fetch(url, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  });
  if (!response.ok) {
    return { success: false, error: `HTTP ${response.status}: ${response.statusText}` };
  }
  const answer = tryReadAnswer(schema, await response.json(), { method: 'POST', endpoint: url });
  return answer ?? { success: false, error: ANSWER_UNREADABLE };
}

export async function mcpAppCallTool(
  target: McpAppTarget,
  toolName: string,
  args: Record<string, unknown>
): Promise<McpAppCallToolAnswer> {
  return postProxied(
    `${getBasePath(target)}/app/call-tool`,
    { tool_name: toolName, arguments: args },
    callToolAnswerSchema
  );
}

export async function mcpAppReadResource(
  target: McpAppTarget,
  uri: string,
  signal?: AbortSignal
): Promise<McpAppReadResourceAnswer> {
  return postProxied(
    `${getBasePath(target)}/app/read-resource`,
    { uri },
    readResourceAnswerSchema,
    signal
  );
}
