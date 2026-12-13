/**
 * McpAppWidget — widget airlock rendering tests (ADR-098).
 *
 * The widget must load the same-origin airlock shell (never srcDoc — that
 * would inherit the strict app CSP and re-break CDN-based widgets like
 * Excalidraw) and deliver the widget HTML via postMessage on iframe load.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, fireEvent, act, screen, waitFor } from '@testing-library/react';

import { McpAppWidget } from '../McpAppWidget';
import { WIDGET_FRAME_PATH } from '@/lib/csp';
import type { McpAppReadResourceAnswer } from '@/lib/api/mcp-apps';
import type { McpAppRegistryPayload } from '@/types/mcp-apps';

const { mcpAppReadResource } = vi.hoisted(() => ({
  mcpAppReadResource:
    vi.fn<
      (
        target: Pick<McpAppRegistryPayload, 'server_source' | 'server_id' | 'server_key'>,
        uri: string,
        signal?: AbortSignal
      ) => Promise<McpAppReadResourceAnswer>
    >(),
}));
vi.mock('@/lib/api/mcp-apps', () => ({ mcpAppReadResource }));

vi.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));

// The bridge wires window listeners + API calls — out of scope for these
// rendering tests (it is exercised end-to-end via the runtime validation).
const { useMcpAppBridge } = vi.hoisted(() => ({ useMcpAppBridge: vi.fn() }));
vi.mock('@/hooks/useMcpAppBridge', () => ({ useMcpAppBridge }));

const PAYLOAD: McpAppRegistryPayload = {
  tool_name: 'create_view',
  server_name: 'Excalidraw',
  html_content: '<!doctype html><html><body>widget</body></html>',
  tool_result: '{}',
  server_id: '',
  server_key: 'excalidraw',
  server_source: 'admin',
  resource_uri: 'ui://excalidraw/view',
  tool_arguments: {},
};

/** A reopened message whose page was left to its server (`html_deferred`). */
const DEFERRED: McpAppRegistryPayload = {
  ...PAYLOAD,
  server_id: 'srv-9',
  server_key: '',
  server_source: 'user',
  resource_uri: 'ui://widget/trails_search_map.html',
  html_content: '',
  html_deferred: true,
};
const DEFERRED_ITEM = { type: 'MCP_APP', payload: DEFERRED };
const ITEMS: Record<string, { type: string; payload: McpAppRegistryPayload }> = {
  'reg-1': { type: 'MCP_APP', payload: PAYLOAD },
  'reg-deferred': DEFERRED_ITEM,
};

vi.mock('@/lib/registry-context', () => ({
  useRegistryItem: (id: string) => ITEMS[id],
}));

describe('McpAppWidget (airlock rendering)', () => {
  it('renders an iframe pointing at the airlock shell, not srcDoc', () => {
    const { container } = render(<McpAppWidget registryId="reg-1" />);
    const iframe = container.querySelector('iframe');
    expect(iframe).not.toBeNull();
    expect(iframe!.getAttribute('src')).toBe(WIDGET_FRAME_PATH);
    expect(iframe!.hasAttribute('srcdoc')).toBe(false);
  });

  it('keeps the opaque-origin sandbox (no allow-same-origin)', () => {
    const { container } = render(<McpAppWidget registryId="reg-1" />);
    const sandbox = container.querySelector('iframe')!.getAttribute('sandbox')!;
    expect(sandbox).toContain('allow-scripts');
    expect(sandbox).not.toContain('allow-same-origin');
  });

  it('delivers the widget HTML to the shell via postMessage on iframe load', () => {
    const { container } = render(<McpAppWidget registryId="reg-1" />);
    const iframe = container.querySelector('iframe')!;
    const postMessage = vi.fn();
    // jsdom iframes have no real contentWindow navigation — stub it.
    Object.defineProperty(iframe, 'contentWindow', {
      value: { postMessage },
      configurable: true,
    });

    fireEvent.load(iframe);

    expect(postMessage).toHaveBeenCalledTimes(1);
    expect(postMessage).toHaveBeenCalledWith(
      { type: 'lia:widget-html', html: PAYLOAD.html_content },
      '*'
    );
  });

  it('renders the unavailable placeholder when the registry item is missing', () => {
    const { container } = render(<McpAppWidget registryId="unknown" />);
    expect(container.querySelector('iframe')).toBeNull();
    expect(container.querySelector('.lia-mcp-app__placeholder')).not.toBeNull();
  });
});

describe('McpAppWidget (a page left to its server)', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('reads the page from its server once, then delivers it to the shell', async () => {
    mcpAppReadResource.mockResolvedValue({
      success: true,
      content: '<html>map</html>',
      mime_type: 'text/html;profile=mcp-app',
    });

    const { container } = render(<McpAppWidget registryId="reg-deferred" />);

    // While the page is read, the widget says so and no frame runs an empty page.
    expect(screen.getByRole('status')).toHaveTextContent('mcp_apps.loading');
    expect(container.querySelector('iframe')).toBeNull();

    const iframe = await waitFor(() => {
      const frame = container.querySelector('iframe');
      expect(frame).not.toBeNull();
      return frame!;
    });
    expect(mcpAppReadResource).toHaveBeenCalledOnce();
    expect(mcpAppReadResource.mock.calls[0]?.[0]).toMatchObject({
      server_source: 'user',
      server_id: 'srv-9',
    });
    expect(mcpAppReadResource.mock.calls[0]?.[1]).toBe('ui://widget/trails_search_map.html');

    const postMessage = vi.fn();
    Object.defineProperty(iframe, 'contentWindow', { value: { postMessage }, configurable: true });
    fireEvent.load(iframe);
    expect(postMessage).toHaveBeenCalledWith(
      { type: 'lia:widget-html', html: '<html>map</html>' },
      '*'
    );

    // The bridge receives the payload WITH its page, the same object on every render.
    const bridged = vi.mocked(useMcpAppBridge).mock.calls.map(call => call[1]);
    expect(bridged.at(-1)?.html_content).toBe('<html>map</html>');
    expect(new Set(bridged).size).toBe(1);
  });

  it('says the widget is unavailable when its server refuses the page', async () => {
    mcpAppReadResource.mockResolvedValue({ success: false, error: 'HTTP 403: Forbidden' });

    const { container } = render(<McpAppWidget registryId="reg-deferred" />);

    await waitFor(() => expect(container.textContent).toContain('mcp_apps.error'));
    expect(container.querySelector('iframe')).toBeNull();
    expect(useMcpAppBridge).not.toHaveBeenCalled();
  });

  it('says the widget is unavailable when the read itself fails', async () => {
    mcpAppReadResource.mockRejectedValue(new TypeError('Failed to fetch'));

    const { container } = render(<McpAppWidget registryId="reg-deferred" />);

    await waitFor(() => expect(container.textContent).toContain('mcp_apps.error'));
    expect(container.querySelector('iframe')).toBeNull();
  });

  it('abandons a read the widget no longer waits for', async () => {
    let signal: AbortSignal | undefined;
    mcpAppReadResource.mockImplementation((_target, _uri, received) => {
      signal = received;
      return new Promise(() => {});
    });

    const { unmount } = render(<McpAppWidget registryId="reg-deferred" />);
    await waitFor(() => expect(mcpAppReadResource).toHaveBeenCalledOnce());
    unmount();

    expect(signal?.aborted).toBe(true);
  });

  it('never reads a page the message kept', () => {
    render(<McpAppWidget registryId="reg-1" />);

    expect(mcpAppReadResource).not.toHaveBeenCalled();
  });
});

describe('McpAppWidget (liveness)', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers();
  });
  afterEach(() => vi.useRealTimers());

  it('keeps the frame mounted while waiting for the handshake', () => {
    const { container } = render(<McpAppWidget registryId="reg-1" />);
    act(() => {
      vi.advanceTimersByTime(5_000);
    });
    expect(container.querySelector('iframe')).not.toBeNull();
    expect(container.textContent).not.toContain('mcp_apps.frame_timeout');
  });

  it('surfaces the failure notice WITHOUT unmounting the frame', () => {
    // Non-destructive on purpose: the airlock shell HAS loaded and the widget
    // may be painting something even if it never spoke the protocol.
    // Destroying a possibly-working widget to show an error is the worse bug.
    const { container } = render(<McpAppWidget registryId="reg-1" />);
    act(() => {
      vi.advanceTimersByTime(20_000);
    });
    expect(container.textContent).toContain('mcp_apps.frame_timeout');
    expect(container.querySelector('iframe')).not.toBeNull();
  });

  it('clears the notice when the widget finally speaks', () => {
    const { container } = render(<McpAppWidget registryId="reg-1" />);
    act(() => {
      vi.advanceTimersByTime(20_000);
    });
    expect(container.textContent).toContain('mcp_apps.frame_timeout');

    // The bridge reports the handshake through the onReady callback.
    const onReady = vi.mocked(useMcpAppBridge).mock.calls.at(-1)?.[2]?.onReady;
    expect(onReady).toBeTypeOf('function');
    act(() => onReady!());

    expect(container.textContent).not.toContain('mcp_apps.frame_timeout');
    expect(container.querySelector('iframe')).not.toBeNull();
  });

  it('shows the shell-relayed boot failure as plain text in the notice', () => {
    // The one line that makes a phone report actionable without a console.
    const { container } = render(<McpAppWidget registryId="reg-1" />);
    const onWidgetError = vi.mocked(useMcpAppBridge).mock.calls.at(-1)?.[2]?.onWidgetError;
    expect(onWidgetError).toBeTypeOf('function');

    // A hostile widget can forge the detail — markup must render as TEXT.
    act(() => onWidgetError!('Failed to load: https://esm.sh/react <b>x</b>'));
    act(() => {
      vi.advanceTimersByTime(20_000);
    });

    expect(container.textContent).toContain('mcp_apps.frame_error_detail');
    expect(container.textContent).toContain('Failed to load: https://esm.sh/react <b>x</b>');
    expect(container.querySelector('.lia-skill-app-widget__fallback-detail b')).toBeNull();
  });

  it('clears the relayed detail on retry', () => {
    const { container } = render(<McpAppWidget registryId="reg-1" />);
    const onWidgetError = vi.mocked(useMcpAppBridge).mock.calls.at(-1)?.[2]?.onWidgetError;
    act(() => onWidgetError!('boom'));
    act(() => {
      vi.advanceTimersByTime(20_000);
    });
    expect(container.textContent).toContain('boom');

    const retry = container.querySelector('.lia-skill-app-widget__fallback-retry')!;
    act(() => {
      fireEvent.click(retry);
    });
    expect(container.textContent).not.toContain('boom');
  });
});
