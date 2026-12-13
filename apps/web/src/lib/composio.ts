/**
 * Composio, the managed platform of personal MCP servers (ADR-413), as the page reads it.
 *
 * Every answer of `/mcp/composio/*` is read through these schemas at the door
 * (ADR-411): their closed lists are held to the server's vocabularies by
 * `test_web_closed_lists_guard.py`, the refusal codes and the return's words by
 * `apps/api/tests/unit/domains/user_mcp/composio/test_web_contract.py`.
 */
import type { TFunction } from 'i18next';

import { getApiCommandErrorCode } from '@/lib/api-error';
import { z } from '@/lib/zod';

/** Where the person stands with a toolkit (`schemas.ToolkitState`). */
export const composioToolkitStateSchema = z.enum([
  'available',
  'connected',
  'disabled',
  'pending',
  'error',
]);
export type ComposioToolkitState = z.infer<typeof composioToolkitStateSchema>;

/** How a toolkit connects (`schemas.ToolkitConnectionKind`). */
export const composioConnectionSchema = z.enum([
  'none',
  'managed',
  'oauth',
  'credentials',
  'setup',
]);
export type ComposioConnection = z.infer<typeof composioConnectionSchema>;

export const composioToolkitSchema = z.object({
  slug: z.string(),
  name: z.string(),
  description: z.string(),
  logo: z.string().nullable(),
  tools_count: z.number(),
  categories: z.array(z.string()),
  connection: composioConnectionSchema,
  state: composioToolkitStateSchema,
  server_id: z.string().nullable(),
});
export type ComposioToolkit = z.infer<typeof composioToolkitSchema>;

export const composioCataloguePageSchema = z.object({
  items: z.array(composioToolkitSchema),
  total: z.number(),
  offset: z.number(),
  limit: z.number(),
  categories: z.array(z.object({ name: z.string(), count: z.number() })),
});
export type ComposioCataloguePage = z.infer<typeof composioCataloguePageSchema>;

export const composioConnectResultSchema = z.object({
  server_id: z.string(),
  /** connected: usable now; authorize: open redirect_url; pending: being prepared elsewhere. */
  status: z.enum(['connected', 'authorize', 'pending']),
  redirect_url: z.string().nullable().optional(),
});
export type ComposioConnectResult = z.infer<typeof composioConnectResultSchema>;

export const composioToolSchema = z.object({
  slug: z.string(),
  name: z.string(),
  description: z.string(),
  read_only: z.boolean(),
  exposed: z.boolean(),
});
export type ComposioTool = z.infer<typeof composioToolSchema>;

export const composioToolsSchema = z.object({
  tools: z.array(composioToolSchema),
  cap: z.number(),
});
export type ComposioTools = z.infer<typeof composioToolsSchema>;

export const composioDisconnectSchema = z.object({ vendor_cleared: z.boolean() });

/** One value a toolkit's project auth config asks for (`ComposioSetupField`). */
export const composioSetupFieldSchema = z.object({
  name: z.string(),
  /** The vendor's own words (English), drawn where no translation names the field. */
  label: z.string(),
  description: z.string(),
  required: z.boolean(),
  secret: z.boolean(),
  default: z.string().nullable(),
});
export type ComposioSetupField = z.infer<typeof composioSetupFieldSchema>;

/** One way a toolkit authenticates (`ComposioSetupScheme`). */
export const composioSetupSchemeSchema = z.object({
  mode: z.string(),
  /** The address the person registers in their own OAuth application, if it has one. */
  redirect_uri: z.string().nullable(),
  fields: z.array(composioSetupFieldSchema),
});
export type ComposioSetupScheme = z.infer<typeof composioSetupSchemeSchema>;

/** What creating a toolkit's project auth config asks (`ComposioSetupForm`, ADR-413). */
export const composioSetupFormSchema = z.object({
  slug: z.string(),
  name: z.string(),
  configured: z.boolean(),
  schemes: z.array(composioSetupSchemeSchema),
});
export type ComposioSetupForm = z.infer<typeof composioSetupFormSchema>;

export const composioSetupResultSchema = z.object({ configured: z.boolean() });

/** The fields the page names in the person's language; any other keeps the vendor's words. */
export const COMPOSIO_SETUP_KNOWN_FIELDS = ['client_id', 'client_secret', 'scopes'] as const;

/** The schemes the page names in the person's language; any other keeps the vendor's name. */
export const COMPOSIO_SETUP_KNOWN_MODES = ['OAUTH2', 'S2S_OAUTH2'] as const;

/** A setup field's label: translated when the page knows it, else the vendor's words. */
export function composioSetupFieldLabel(
  field: ComposioSetupField,
  t: TFunction
): { text: string; vendor: boolean } {
  const known = COMPOSIO_SETUP_KNOWN_FIELDS.find(name => name === field.name);
  return known
    ? { text: t(`settings.mcp.composio.setup.fields.${known}`), vendor: false }
    : { text: field.label, vendor: true };
}

/** A scheme's name and what it means for the person, translated when the page knows it. */
export function composioSetupModeLabel(
  mode: string,
  t: TFunction
): { title: string; description: string | null } {
  const known = COMPOSIO_SETUP_KNOWN_MODES.find(name => name === mode);
  return known
    ? {
        title: t(`settings.mcp.composio.setup.modes.${known.toLowerCase()}`),
        description: t(`settings.mcp.composio.setup.modes.${known.toLowerCase()}_hint`),
      }
    : { title: mode, description: null };
}

/** What the page reads of the server a verification or a repair answers with. */
export const composioServerStatusSchema = z.object({ status: z.string() });

/** The only host a toolkit's logo is drawn from (`COMPOSIO_LOGO_HOST`). */
export const COMPOSIO_LOGO_HOST = 'logos.composio.dev';

/**
 * A logo the page may draw: on the vendor's logo host, over https — anything else is
 * no logo (the glyph shows).
 */
export function composioLogo(url: string | null | undefined): string | null {
  if (!url) return null;
  try {
    const parsed = new URL(url);
    return parsed.protocol === 'https:' && parsed.hostname === COMPOSIO_LOGO_HOST ? url : null;
  } catch {
    return null;
  }
}

/**
 * Every reason the API refuses a Composio request for (`errors.ComposioRefusal`, in its
 * order): each is worded in the six languages, any other code is the generic failure.
 */
export const COMPOSIO_REFUSALS = [
  'COMPOSIO_PLATFORM_UNAVAILABLE',
  'COMPOSIO_KEY_REJECTED',
  'COMPOSIO_SETUP_REQUIRED',
  'COMPOSIO_SESSION_MISSING',
  'COMPOSIO_NOT_FOUND',
  'COMPOSIO_RATE_LIMITED',
  'COMPOSIO_UNAVAILABLE',
  'COMPOSIO_INVALID_REQUEST',
  'COMPOSIO_SERVER_LIMIT',
  'COMPOSIO_TOOLS_INVALID',
  'COMPOSIO_NOT_MANAGED',
  'COMPOSIO_RETURN_UNCONFIGURED',
  'COMPOSIO_SETUP_NOT_NEEDED',
  'COMPOSIO_SETUP_INVALID',
  'COMPOSIO_SETUP_EXISTS',
] as const;
export type ComposioRefusal = (typeof COMPOSIO_REFUSALS)[number];

/** The refusal a failed request names, when it names one this page words. */
export function composioRefusalOf(error: unknown): ComposioRefusal | undefined {
  const code = getApiCommandErrorCode(error);
  return COMPOSIO_REFUSALS.find(refusal => refusal === code);
}

/**
 * What a failed Composio request tells the person: the reason the API names, in their
 * language; anything else (no answer, an unnamed failure) is the generic failure — the
 * text an error carries is never shown.
 */
export function composioFailureMessage(error: unknown, t: TFunction): string {
  const refusal = composioRefusalOf(error);
  return refusal
    ? t(`settings.mcp.composio.errors.${refusal.toLowerCase()}`)
    : t('settings.mcp.composio.errors.generic');
}

/** The settings page's parameter a Connect Link's return lands with (`COMPOSIO_RETURN_PARAM`). */
export const COMPOSIO_RETURN_PARAM = 'composio';

/** The parameter naming the toolkit a return is about (`COMPOSIO_RETURN_TOOLKIT_PARAM`). */
export const COMPOSIO_RETURN_TOOLKIT_PARAM = 'toolkit';

/** How a Connect Link's return went (`connection.ReturnResult`). */
export const COMPOSIO_RETURN_RESULTS = ['connected', 'pending', 'failed'] as const;
export type ComposioReturnResult = (typeof COMPOSIO_RETURN_RESULTS)[number];

/** The return's result, when the parameter carries one the page words. */
export function composioReturnResult(value: string | null): ComposioReturnResult | undefined {
  return COMPOSIO_RETURN_RESULTS.find(result => result === value);
}

/** What the settings page says of a Connect Link's return. */
export interface ComposioReturnNotice {
  kind: 'success' | 'info' | 'error';
  /** The sentence's key: named after the toolkit when the return names one. */
  key: string;
  toolkit: string | undefined;
}

/** The notice a settings URL carries from a Connect Link's return, or null for none. */
export function composioReturnNotice(params: {
  get(name: string): string | null;
}): ComposioReturnNotice | null {
  const result = composioReturnResult(params.get(COMPOSIO_RETURN_PARAM));
  if (!result) return null;
  const toolkit = params.get(COMPOSIO_RETURN_TOOLKIT_PARAM) || undefined;
  return {
    kind: result === 'connected' ? 'success' : result === 'pending' ? 'info' : 'error',
    key: `settings.mcp.composio.return.${result}${toolkit ? '' : '_unnamed'}`,
    toolkit,
  };
}
