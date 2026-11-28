/**
 * The inbox analysis signal (ADR-320): how many panels listen, and how often the server said the
 * panel changed. A panel's cleanup can run twice (Strict Mode, a remount racing an unmount): the
 * second run must not take another panel's place in the count.
 */
import { afterEach, expect, it } from 'vitest';
import { useMailAnalysisSignalStore } from '../mailAnalysisStore';

afterEach(() => useMailAnalysisSignalStore.setState({ refreshRequests: 0, listeners: 0 }));

it('counts every panel that listens and each that stops', () => {
  const first = useMailAnalysisSignalStore.getState().listen();
  const second = useMailAnalysisSignalStore.getState().listen();
  expect(useMailAnalysisSignalStore.getState().listeners).toBe(2);
  first();
  expect(useMailAnalysisSignalStore.getState().listeners).toBe(1);
  second();
  expect(useMailAnalysisSignalStore.getState().listeners).toBe(0);
});

it('stops a panel once when its cleanup runs twice, keeping the other panel counted', () => {
  const leaving = useMailAnalysisSignalStore.getState().listen();
  useMailAnalysisSignalStore.getState().listen();
  leaving();
  leaving();
  // The panel still open keeps the person's channel open off the chat.
  expect(useMailAnalysisSignalStore.getState().listeners).toBe(1);
});

it('never counts below zero, whatever stops', () => {
  const stop = useMailAnalysisSignalStore.getState().listen();
  useMailAnalysisSignalStore.setState({ listeners: 0 });
  stop();
  expect(useMailAnalysisSignalStore.getState().listeners).toBe(0);
});

it('adds one request each time the server says the panel changed', () => {
  useMailAnalysisSignalStore.getState().requestRefresh();
  useMailAnalysisSignalStore.getState().requestRefresh();
  expect(useMailAnalysisSignalStore.getState().refreshRequests).toBe(2);
});
