'use client';

/**
 * Composio, the managed platform of personal MCP servers (ADR-413): its catalogue and
 * the person's acts on it — connect, verify, repair, choose the tools, disconnect.
 *
 * Every answer is read at the door through the schemas of `lib/composio.ts`
 * (ADR-411). The catalogue is the person's: their key reads it, their servers say where
 * they stand with each toolkit, so it is asked only while their platform is usable.
 */
import { useCallback } from 'react';

import { useApiQuery } from '@/hooks/useApiQuery';
import apiClient from '@/lib/api-client';
import {
  composioCataloguePageSchema,
  composioConnectResultSchema,
  composioDisconnectSchema,
  composioServerStatusSchema,
  composioSetupFormSchema,
  composioSetupResultSchema,
  composioToolsSchema,
  type ComposioCataloguePage,
  type ComposioConnectResult,
  type ComposioSetupForm,
  type ComposioToolkitState,
  type ComposioTools,
} from '@/lib/composio';
import { readAnswer } from '@/lib/server-answer';

const BASE = '/mcp/composio';

/** What the person asks of the catalogue (the page's controls). */
export interface ComposioCatalogueCriteria {
  q: string;
  category: string;
  state: ComposioToolkitState | 'all';
  page: number;
}

/** The catalogue's page size: the page's choice, within the API's bound (held by a test). */
export const COMPOSIO_CATALOGUE_PAGE_SIZE = 48;

export const COMPOSIO_CATALOGUE_START: ComposioCatalogueCriteria = {
  q: '',
  category: '',
  state: 'all',
  page: 1,
};

/**
 * One page of the person's Composio catalogue for the criteria, its exact total and
 * the categories counted over the whole catalogue.
 *
 * @param criteria - The page's search, category, state and page.
 * @param enabled - Whether the person's platform is usable (else nothing is asked).
 * @param revision - Bumped after an act: the same page is read again in place.
 */
export function useComposioCatalogue(
  criteria: ComposioCatalogueCriteria,
  enabled: boolean,
  revision: number
) {
  return useApiQuery<ComposioCataloguePage>(`${BASE}/toolkits`, {
    componentName: 'ComposioCatalogue',
    enabled,
    decode: composioCataloguePageSchema,
    params: {
      q: criteria.q.trim() || undefined,
      category: criteria.category || undefined,
      state: criteria.state === 'all' ? undefined : criteria.state,
      offset: (criteria.page - 1) * COMPOSIO_CATALOGUE_PAGE_SIZE,
      limit: COMPOSIO_CATALOGUE_PAGE_SIZE,
    },
    refreshOn: [revision],
  });
}

/**
 * Every tool of a server's toolkit and which it exposes (read when its picker opens).
 *
 * @param serverId - The person's Composio server.
 */
export function useComposioTools(serverId: string) {
  return useApiQuery<ComposioTools>(`${BASE}/servers/${serverId}/tools`, {
    componentName: 'ComposioTools',
    decode: composioToolsSchema,
  });
}

/**
 * What creating a toolkit's project auth config asks, and whether the person's project
 * already holds one (read when the setup opens, ADR-413).
 */
export function useComposioSetup(slug: string) {
  return useApiQuery<ComposioSetupForm>(`${BASE}/toolkits/${encodeURIComponent(slug)}/setup`, {
    componentName: 'ComposioSetup',
    decode: composioSetupFormSchema,
  });
}

/** The person's acts on Composio, each answer read through its schema. */
export function useComposioActions() {
  const connect = useCallback(async (slug: string): Promise<ComposioConnectResult> => {
    const endpoint = `${BASE}/toolkits/${encodeURIComponent(slug)}/connect`;
    return readAnswer(composioConnectResultSchema, await apiClient.post<unknown>(endpoint), {
      method: 'POST',
      endpoint,
    });
  }, []);

  /** Ask Composio whether the toolkit is authorized; resolves to the server's status now. */
  const verify = useCallback(async (serverId: string): Promise<string> => {
    const endpoint = `${BASE}/servers/${serverId}/verify`;
    const server = readAnswer(composioServerStatusSchema, await apiClient.post<unknown>(endpoint), {
      method: 'POST',
      endpoint,
    });
    return server.status;
  }, []);

  const repair = useCallback(async (serverId: string): Promise<void> => {
    await apiClient.post<unknown>(`${BASE}/servers/${serverId}/repair`);
  }, []);

  const chooseTools = useCallback(async (serverId: string, chosen: string[]): Promise<void> => {
    await apiClient.put<unknown>(`${BASE}/servers/${serverId}/tools`, { tools: chosen });
  }, []);

  /** Disconnect; resolves to whether Composio's own session and account were removed too. */
  const disconnect = useCallback(async (serverId: string): Promise<boolean> => {
    const endpoint = `${BASE}/servers/${serverId}`;
    return readAnswer(composioDisconnectSchema, await apiClient.delete<unknown>(endpoint), {
      method: 'DELETE',
      endpoint,
    }).vendor_cleared;
  }, []);

  /**
   * Create a toolkit's project auth config from the person's values: they leave in this
   * one request, and nothing of them is kept by the page once the dialog closes.
   */
  const createSetup = useCallback(
    async (slug: string, mode: string, values: Record<string, string>): Promise<void> => {
      const endpoint = `${BASE}/toolkits/${encodeURIComponent(slug)}/setup`;
      readAnswer(
        composioSetupResultSchema,
        await apiClient.post<unknown>(endpoint, { mode, values }),
        { method: 'POST', endpoint }
      );
    },
    []
  );

  return { connect, verify, repair, chooseTools, disconnect, createSetup };
}
