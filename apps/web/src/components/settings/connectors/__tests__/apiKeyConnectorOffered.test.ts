/**
 * Which API-key connector cards the instance offers: never one whose feature it does not
 * (gate-keeper, ADR-061). Composio needs personal MCP servers AND its own capability.
 */
import { describe, expect, it } from 'vitest';

import type { CapabilityConfig } from '@/lib/capability-availability';

import { apiKeyConnectorOffered } from '../constants';

function config(
  capabilities: CapabilityConfig['capabilities'] = {},
  features: Partial<NonNullable<CapabilityConfig['features']>> = {}
): CapabilityConfig {
  return { capabilities, features: { composio_enabled: true, ...features } };
}

describe('apiKeyConnectorOffered', () => {
  it('offers Composio where the instance mounts it and leaves it on', () => {
    expect(apiKeyConnectorOffered('composio', config())).toBe(true);
  });

  it('withdraws Composio when its ceiling, its switch or MCP is off', () => {
    expect(apiKeyConnectorOffered('composio', config({}, { composio_enabled: false }))).toBe(false);
    expect(
      apiKeyConnectorOffered('composio', config({ composio: { enabled: false, family: 'reach' } }))
    ).toBe(false);
    expect(
      apiKeyConnectorOffered('composio', config({ mcp: { enabled: false, family: 'reach' } }))
    ).toBe(false);
    expect(apiKeyConnectorOffered('composio', config({}, { mcp_user_enabled: false }))).toBe(false);
  });

  it('keeps offering the connectors that need no feature', () => {
    expect(apiKeyConnectorOffered('brave_search', null)).toBe(true);
    expect(apiKeyConnectorOffered('perplexity', config())).toBe(true);
  });
});
