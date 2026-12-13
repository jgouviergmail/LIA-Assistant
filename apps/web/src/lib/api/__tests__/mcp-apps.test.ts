/**
 * The MCP App proxy client reads its answers at the door (ADR-411).
 *
 * A widget's own tool call now comes back whole — its words, the content blocks and the
 * `_meta` the server sent (owner request 2026-12-11) — and what the page hands a widget is
 * read through a schema first: an answer it cannot read is said, and the widget gets a
 * failure rather than whatever arrived.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const { trackAnswerRefusal, checkPageFreshness } = vi.hoisted(() => ({
  trackAnswerRefusal: vi.fn(),
  checkPageFreshness: vi.fn(async (_maxAgeMs?: number) => false),
}));
vi.mock('@/lib/product-telemetry', () => ({ trackAnswerRefusal }));
vi.mock('@/lib/page-freshness', () => ({ checkPageFreshness, remindStalePage: vi.fn() }));

import { mcpAppCallTool, mcpAppReadResource } from '../mcp-apps';
import type { McpAppRegistryPayload } from '@/types/mcp-apps';

/** The refusal is said once the page knows it is not a stale one. */
async function refusalSaid(): Promise<unknown[]> {
  await vi.waitFor(() => expect(trackAnswerRefusal).toHaveBeenCalledOnce());
  return trackAnswerRefusal.mock.calls[0] ?? [];
}

const PAYLOAD: McpAppRegistryPayload = {
  tool_name: 'find_trails_near_location',
  server_name: 'AllTrails',
  html_content: '<html></html>',
  tool_result: '{}',
  server_id: 'srv-1',
  server_key: '',
  server_source: 'user',
  resource_uri: 'ui://widget/trails_search_map.html',
  tool_arguments: {},
};

function answerWith(body: unknown): void {
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status: 200 }))
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  checkPageFreshness.mockResolvedValue(false);
});
afterEach(() => vi.unstubAllGlobals());

describe('mcpAppCallTool', () => {
  it('reads the whole result: the words, the content blocks and the _meta', async () => {
    const content = [{ type: 'image', data: 'iVBORw0KGgo=', mimeType: 'image/png' }];
    answerWith({ success: true, result: '{"trail": 1}', content, meta: { pins: {} } });

    const answer = await mcpAppCallTool(PAYLOAD, 'get_trail_details', { id: 1 });

    expect(answer).toEqual({
      success: true,
      result: '{"trail": 1}',
      content,
      meta: { pins: {} },
    });
    expect(fetch).toHaveBeenCalledWith(
      expect.stringContaining('/mcp/servers/srv-1/app/call-tool'),
      expect.objectContaining({ method: 'POST', credentials: 'include' })
    );
  });

  it('says an answer it cannot read and hands the widget a failure', async () => {
    answerWith({ success: 'yes', result: 42 });

    const answer = await mcpAppCallTool(PAYLOAD, 'get_trail_details', {});

    expect(answer.success).toBe(false);
    const [method, endpoint] = await refusalSaid();
    expect(method).toBe('POST');
    expect(endpoint).toContain('/app/call-tool');
  });

  it('keeps an HTTP failure a failure, without reading a body', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(new Response('nope', { status: 403, statusText: 'Forbidden' }))
    );

    const answer = await mcpAppCallTool(PAYLOAD, 't', {});

    expect(answer).toEqual({ success: false, error: 'HTTP 403: Forbidden' });
    expect(checkPageFreshness).not.toHaveBeenCalled();
  });
});

describe('mcpAppReadResource', () => {
  it('reads a resource answer', async () => {
    answerWith({ success: true, content: '<html></html>', mime_type: 'text/html' });

    const answer = await mcpAppReadResource(PAYLOAD, 'ui://widget/trails_search_map.html');

    expect(answer).toEqual({ success: true, content: '<html></html>', mime_type: 'text/html' });
  });

  it('says a resource answer it cannot read', async () => {
    answerWith({ success: true, content: ['not', 'text'] });

    const answer = await mcpAppReadResource(PAYLOAD, 'ui://widget/x.html');

    expect(answer.success).toBe(false);
    const [, endpoint] = await refusalSaid();
    expect(endpoint).toContain('/app/read-resource');
  });
});
