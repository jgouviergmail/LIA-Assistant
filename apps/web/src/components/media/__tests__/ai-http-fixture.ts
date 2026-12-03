/** The receipt wire, shared by legacy Media surface tests; model answers remain test-owned. */
import type { RequestConfig } from '@/lib/api-client';
import type { MediaAIReceipt, MediaOperation, MediaAIResults } from '@/types/media-ai';
import { generateUUID } from '@/lib/utils';

type Get = (path: string, config?: RequestConfig) => Promise<unknown>;
type Post = (path: string, body?: unknown, config?: RequestConfig) => Promise<unknown>;
function operationOf(path: string): MediaOperation | null {
  switch (path) {
    case '/media/ai/tonight':
      return 'tonight';
    case '/media/ai/search':
      return 'search';
    case '/media/ai/why':
      return 'why';
    case '/media/ai/translate':
      return 'translate';
    default:
      return null;
  }
}
export const account = { id: '', timezone: 'Europe/Paris', language: 'fr' };
const receipts = new Map<string, MediaAIReceipt>();
export function resetAIAccount(): void {
  account.id = generateUUID();
  receipts.clear();
  sessionStorage.clear();
}
export function receiptWire(get: Get, post: Post) {
  return {
    get: async (path: string, config?: RequestConfig): Promise<unknown> => {
      if (path === '/media/ai/metadata')
        return {
          timeout_seconds: { tonight: 180, search: 180, why: 240, translate: 600 },
          poll_budget_seconds: 60,
        };
      if (path.startsWith('/media/ai/requests/')) {
        const found = receipts.get(path.split('/').at(-1) ?? '');
        if (!found) throw new Error('receipt unavailable');
        return { ...found, replayed: true };
      }
      return get(path, config);
    },
    post: async (path: string, body?: unknown, config?: RequestConfig): Promise<unknown> => {
      const result = await post(path, body, config);
      const operation = operationOf(path);
      if (!operation) return result;
      if (
        !body ||
        typeof body !== 'object' ||
        !('request_id' in body) ||
        typeof body.request_id !== 'string'
      ) {
        throw new Error('A paid UI request omitted its identity');
      }
      // Test authors supply the endpoint's complete answer; only its HTTP envelope changes.
      const answer = result as MediaAIResults[MediaOperation];
      const receipt: MediaAIReceipt = {
        request_id: body.request_id,
        operation,
        state: 'succeeded',
        deadline: '2026-12-01T10:00:00Z',
        result_available: true,
        result: answer,
        original_usage: answer.usage,
        cost_known: true,
        response_origin: answer.held ? 'held' : 'generated',
        replayed: false,
        error_code: null,
      };
      receipts.set(body.request_id, receipt);
      return receipt;
    },
  };
}
