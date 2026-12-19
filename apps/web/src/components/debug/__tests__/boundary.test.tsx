import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, it, vi } from 'vitest';
import { DebugPanelWorkspace, DebugPanelToggle } from '../visibility';
import { DebugPanelSlot } from '../DebugPanelSlot';

const transport = vi.hoisted(() => ({ start: vi.fn(), stop: vi.fn() }));
vi.mock('../transport', () => ({ startObservation: transport.start }));
vi.mock('@/hooks/useMediaQuery', () => ({ useMediaQuery: () => false }));

afterEach(() => {
  vi.restoreAllMocks();
  transport.start.mockReset();
  transport.stop.mockReset();
  Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'visible' });
});

it('owns the real lazy subtree through close, background, scope change and unmount', async () => {
  Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'visible' });
  transport.start.mockImplementation(() => ({ stop: transport.stop, done: Promise.resolve() }));
  const reads = vi.spyOn(Storage.prototype, 'getItem');
  const writes = vi.spyOn(Storage.prototype, 'setItem');
  const user = userEvent.setup();
  const scope = {
    conversation_id: '00000000-0000-4000-8000-000000000001',
    conversation_revision: 1,
  };
  const tree = (revision: number) => (
    <DebugPanelWorkspace available>
      {() => (
        <>
          <DebugPanelToggle />
          <DebugPanelSlot
            ownerId="owner"
            selection={{ ...scope, conversation_revision: revision }}
          />
        </>
      )}
    </DebugPanelWorkspace>
  );
  const view = render(tree(1));
  expect(transport.start).not.toHaveBeenCalled();
  expect(reads).not.toHaveBeenCalled();
  expect(writes).not.toHaveBeenCalled();
  await user.click(screen.getByRole('button'));
  await waitFor(() => expect(transport.start).toHaveBeenCalledTimes(2));
  // Both views follow the discussion shown: its events, and the JEV calls its work makes.
  expect(transport.start).toHaveBeenCalledWith({ kind: 'jev', ...scope }, expect.any(Function));
  await user.click(screen.getByRole('tab', { name: 'chat.debug_panel.jev.title' }));
  expect(transport.stop).not.toHaveBeenCalled();
  expect(transport.start).toHaveBeenCalledTimes(2);
  act(() => {
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' });
    document.dispatchEvent(new Event('visibilitychange'));
  });
  expect(transport.stop).toHaveBeenCalledTimes(2);
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  act(() => {
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'visible' });
    document.dispatchEvent(new Event('visibilitychange'));
  });
  await waitFor(() => expect(transport.start).toHaveBeenCalledTimes(4));
  view.rerender(tree(2));
  expect(transport.stop).toHaveBeenCalledTimes(4);
  expect(transport.start).toHaveBeenCalledWith(
    { ...scope, conversation_revision: 2 },
    expect.any(Function)
  );
  expect(transport.start).toHaveBeenCalledWith(
    { kind: 'jev', ...scope, conversation_revision: 2 },
    expect.any(Function)
  );
  view.unmount();
  expect(transport.stop).toHaveBeenCalledTimes(6);
});
