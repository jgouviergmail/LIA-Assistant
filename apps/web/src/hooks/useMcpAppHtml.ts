'use client';

/**
 * useMcpAppHtml — the page of an MCP App whose message left it to its server.
 *
 * An MCP App's page is its server's `ui://` resource. A message past the widget budget keeps
 * the widget's data and leaves the page to the server (`html_deferred`, owner request
 * 2026-12-11: AllTrails' map weighs 1.9 MB); it is read again through the proxy when the
 * widget shows. The read belongs to the effect's lifetime: deferred to a microtask, so a
 * Strict Mode cleanup cancels it before it leaves, and aborted when the widget goes.
 */

import { useEffect, useMemo, useState } from 'react';

import { mcpAppReadResource } from '@/lib/api/mcp-apps';
import type { McpAppRegistryPayload } from '@/types/mcp-apps';

/** The widget's page: known, being read, or refused by its server. */
export type McpAppHtml =
  | { status: 'ready'; payload: McpAppRegistryPayload }
  | { status: 'loading' }
  | { status: 'failed' };

/** What one read gave, keyed by the resource it read. */
interface PageRead {
  key: string;
  html: string | null;
}

/**
 * The payload a widget renders, its page read from its server when the message left it there.
 *
 * @param payload - The widget's registry payload.
 * @returns The payload with its page (the same object across renders), or the read's state.
 */
export function useMcpAppHtml(payload: McpAppRegistryPayload): McpAppHtml {
  const deferred = payload.html_deferred === true && !payload.html_content;
  const { server_source, server_id, server_key, resource_uri } = payload;
  const key = [server_source, server_id, server_key, resource_uri].join('\u0000');
  const [read, setRead] = useState<PageRead | null>(null);

  useEffect(() => {
    if (!deferred) return;
    const controller = new AbortController();
    const settle = (html: string | null) => {
      if (!controller.signal.aborted) setRead({ key, html });
    };
    queueMicrotask(() => {
      if (controller.signal.aborted) return;
      mcpAppReadResource(
        { server_source, server_id, server_key },
        resource_uri,
        controller.signal
      ).then(
        answer => settle(answer.success && answer.content ? answer.content : null),
        () => settle(null)
      );
    });
    return () => controller.abort();
  }, [deferred, key, server_source, server_id, server_key, resource_uri]);

  return useMemo((): McpAppHtml => {
    if (!deferred) return { status: 'ready', payload };
    if (read?.key !== key) return { status: 'loading' };
    if (read.html === null) return { status: 'failed' };
    return { status: 'ready', payload: { ...payload, html_content: read.html } };
  }, [deferred, key, payload, read]);
}
