/**
 * An MCP App receives its tool's WHOLE result, and the whole bubble (2026-12-11).
 *
 * AllTrails' map reads its pins from the result's `_meta`: without it the widget was an
 * empty grey area (measured on the real widget). The proxy hands the widget the result's
 * content blocks and `_meta` (`McpAppPayload.tool_result_content` / `tool_result_meta`),
 * and a one-line answer never squeezes the frame to an iframe's intrinsic 300 px.
 */
import { test, expect, waitForHydration, loadedChatRoutes, type MockRoute } from '../fixtures';
import { expectNoOverflow } from './overflow-report';

/**
 * A widget that speaks the MCP Apps handshake and writes what its result carried. Inline:
 * nothing leaves the machine.
 */
const PIN_COUNTER_WIDGET = `<!doctype html><html><body><p id="out">waiting</p><script>
window.addEventListener('message', function (event) {
  var message = event.data || {};
  if (message.id === 1 && message.result) {
    parent.postMessage({ jsonrpc: '2.0', method: 'ui/notifications/initialized' }, '*');
  }
  if (message.method === 'ui/notifications/tool-result') {
    var meta = message.params && message.params._meta;
    var pins = meta && meta.pins ? Object.keys(meta.pins).length : 0;
    document.getElementById('out').textContent = 'pins: ' + pins;
  }
});
parent.postMessage({ jsonrpc: '2.0', id: 1, method: 'ui/initialize', params: {} }, '*');
</script></body></html>`;

function widgetRoutes(): MockRoute[] {
  const payload = {
    registry_id: 'mcp_app_pins',
    tool_name: 'find_trails_near_location',
    server_name: 'Trails',
    html_content: PIN_COUNTER_WIDGET,
    tool_result: JSON.stringify({ trails: [{ id: 1 }, { id: 2 }] }),
    tool_result_content: [{ type: 'text', text: 'Two trails.' }],
    tool_result_meta: { pins: { '1': [6.87, 45.92], '2': [6.9, 45.93] } },
    server_id: '00000000-0000-4000-8000-0000000000aa',
    server_key: '',
    server_source: 'user',
    resource_uri: 'ui://widget/trails_search_map.html',
    tool_arguments: {},
  };
  return [
    ...loadedChatRoutes(),
    {
      url: '**/api/v1/conversations/me/messages*',
      json: {
        messages: [
          {
            id: '00000000-0000-4000-8000-000000000312',
            role: 'assistant',
            content:
              '<p>Two trails.</p><div class="lia-mcp-app" data-registry-id="mcp_app_pins"></div>',
            created_at: '2026-12-11T08:00:00Z',
            message_metadata: {
              widgets: {
                mcp_app_pins: {
                  id: 'mcp_app_pins',
                  type: 'MCP_APP',
                  payload,
                  meta: { source: 'mcp_user_trails', timestamp: '2026-12-11T08:00:00Z' },
                },
              },
            },
          },
        ],
        conversation_id: '00000000-0000-4000-8000-000000000032',
        total_count: 1,
        has_more: false,
        next_cursor: null,
      },
    },
  ];
}

for (const width of [1280, 390] as const) {
  test(`an MCP App receives its result's _meta and the whole bubble — ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await authenticate({ language: 'en', response_display_mode: 'markdown' });
    await mockApi(widgetRoutes());
    await page.goto('/en/dashboard/chat');
    await waitForHydration(page);

    const widget = page.frameLocator('iframe.lia-mcp-app-widget__iframe');
    await expect(widget.locator('#out')).toHaveText('pins: 2');
    const bubble = await page.locator('.message-bubble-assistant').first().boundingBox();
    const frame = await page.locator('.lia-mcp-app-widget').first().boundingBox();
    expect(bubble && bubble.width > 0.85 * Math.min(width, 1180)).toBe(true);
    expect(frame && bubble && frame.width > 0.85 * bubble.width).toBe(true);
    await expectNoOverflow(page, `widget ${width}`);
  });
}
