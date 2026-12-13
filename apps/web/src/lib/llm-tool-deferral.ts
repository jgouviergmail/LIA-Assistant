/**
 * The providers LIA defers tool loading for (ADR-404).
 *
 * Mirrors `DEFERRAL_MECHANISMS` (apps/api/src/infrastructure/llm/tool_deferral.py):
 * a model of any other provider cannot declare deferred tool loading, and the API
 * refuses it. A backend contract test reads this list, so the two cannot drift.
 */
export const DEFERRED_TOOL_PROVIDERS = ['anthropic', 'openai'] as const;

/** Whether a model of this provider may declare deferred tool loading. */
export function providerDefersTools(provider: string): boolean {
  return (DEFERRED_TOOL_PROVIDERS as readonly string[]).includes(provider);
}
