/**
 * The inbox analysis signal (ADR-320): how often the server said the panel changed. Off the
 * chat the person's channel stays open on every page (ADR-406), so the store counts no
 * listeners any more: an open panel always hears its signal.
 */
import { afterEach, expect, it } from 'vitest';
import { useMailAnalysisSignalStore } from '../mailAnalysisStore';

afterEach(() => useMailAnalysisSignalStore.setState({ refreshRequests: 0 }));

it('adds one request each time the server says the panel changed', () => {
  useMailAnalysisSignalStore.getState().requestRefresh();
  useMailAnalysisSignalStore.getState().requestRefresh();
  expect(useMailAnalysisSignalStore.getState().refreshRequests).toBe(2);
});
