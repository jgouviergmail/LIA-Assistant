import { afterEach, expect, it } from 'vitest';
import { DEBUG_METRICS_HISTORY_KEY } from '@/lib/constants';
import { conversationScopeKey } from '@/lib/conversation-selection';
import { readLegacy } from '../legacy';
const scope = { conversation_id: '00000000-0000-4000-8000-000000000001', conversation_revision: 1 };
afterEach(() => sessionStorage.clear());
it('keeps an explicitly scoped legacy summary without fabricating a run or copying private content', () => {
  const raw = JSON.stringify([
    {
      id: 'not-a-run',
      timestamp: '2026-12-01T10:00:00Z',
      query: 'PRIVATE',
      metrics: {
        code: 'PRIVATE',
        llm_summary: {
          total_calls: 2,
          total_tokens_in: 10,
          total_tokens_out: 4,
          total_cost_eur: 0.1,
        },
      },
    },
  ]);
  sessionStorage.setItem(DEBUG_METRICS_HISTORY_KEY, raw);
  expect(readLegacy('owner', scope)).toEqual([]);
  sessionStorage.setItem(
    `${DEBUG_METRICS_HISTORY_KEY}.${conversationScopeKey('owner', scope)}`,
    raw
  );
  const rows = readLegacy('owner', scope);
  expect(rows).toHaveLength(1);
  expect(rows[0].calls).toBe(2);
  expect(JSON.stringify(rows)).not.toMatch(/PRIVATE|not-a-run|run_id/);
  expect(readLegacy('another', scope)).toEqual([]);
  expect(readLegacy('owner', { ...scope, conversation_revision: 2 })).toEqual([]);
});
