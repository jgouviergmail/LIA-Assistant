import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { StrictMode } from 'react';
import { describe, expect, it, vi } from 'vitest';
import { DebugPanelToggle, DebugPanelWorkspace, useDebugPanelControls } from '../visibility';
import { DebugSurfaceVisibility } from '../surface';

function Probe() {
  const control = useDebugPanelControls();
  return <div data-testid="effective">{String(control.visible)}</div>;
}

describe('effective debug visibility', () => {
  it('reads and subscribes to the viewport only while displayed, and reads the current width on reopening', async () => {
    const nativeMedia = window.matchMedia.bind(window);
    const viewport = '(min-width: 1024px)';
    const mql = nativeMedia(viewport);
    const add = vi.spyOn(mql, 'addEventListener');
    const remove = vi.spyOn(mql, 'removeEventListener');
    const media = vi.fn(() => mql);
    vi.stubGlobal('matchMedia', (query: string) =>
      query === viewport ? media() : nativeMedia(query)
    );
    const user = userEvent.setup();
    try {
      const view = render(
        <DebugPanelWorkspace available>
          {wide => (
            <>
              <DebugPanelToggle />
              <output>{String(wide)}</output>
            </>
          )}
        </DebugPanelWorkspace>
      );
      expect(media).not.toHaveBeenCalled();
      await user.click(screen.getByRole('button'));
      expect(add).toHaveBeenCalledTimes(1);
      await user.click(screen.getByRole('button'));
      expect(remove).toHaveBeenCalledTimes(1);
      media.mockClear();
      Object.defineProperty(mql, 'matches', { configurable: true, value: true });
      window.dispatchEvent(new Event('resize'));
      expect(media).not.toHaveBeenCalled();
      await user.click(screen.getByRole('button'));
      expect(screen.getByRole('status')).toHaveTextContent('true');
      view.unmount();
      expect(remove).toHaveBeenCalledTimes(2);
    } finally {
      vi.unstubAllGlobals();
      vi.restoreAllMocks();
    }
  });
  it('permission is not an opening; visibility follows explicit open and document state', async () => {
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'visible' });
    const user = userEvent.setup();
    render(
      <StrictMode>
        <DebugPanelWorkspace available>
          {() => (
            <>
              <DebugPanelToggle />
              <Probe />
            </>
          )}
        </DebugPanelWorkspace>
      </StrictMode>
    );
    expect(screen.getByTestId('effective')).toHaveTextContent('false');
    await user.click(screen.getByRole('button'));
    expect(screen.getByTestId('effective')).toHaveTextContent('true');
    act(() => {
      Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' });
      document.dispatchEvent(new Event('visibilitychange'));
    });
    expect(screen.getByTestId('effective')).toHaveTextContent('false');
    act(() => {
      Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'visible' });
      document.dispatchEvent(new Event('visibilitychange'));
    });
    expect(screen.getByTestId('effective')).toHaveTextContent('true');
    await user.click(screen.getByRole('button'));
    expect(screen.getByTestId('effective')).toHaveTextContent('false');
  });
  it('withdrawal removes the capability and unmounts observation', async () => {
    const user = userEvent.setup();
    const child = () => (
      <>
        <DebugPanelToggle />
        <Probe />
      </>
    );
    const view = render(<DebugPanelWorkspace available>{child}</DebugPanelWorkspace>);
    await user.click(screen.getByRole('button'));
    view.rerender(<DebugPanelWorkspace available={false}>{child}</DebugPanelWorkspace>);
    expect(screen.queryByRole('button')).not.toBeInTheDocument();
    expect(screen.getByTestId('effective')).toHaveTextContent('false');
    view.rerender(<DebugPanelWorkspace available>{child}</DebugPanelWorkspace>);
    expect(screen.getByTestId('effective')).toHaveTextContent('false');
  });
  it('suspends observation when World covers its retained chat', async () => {
    const user = userEvent.setup();
    const child = () => (
      <>
        <DebugPanelToggle />
        <Probe />
      </>
    );
    const view = render(
      <DebugSurfaceVisibility value>
        <DebugPanelWorkspace available>{child}</DebugPanelWorkspace>
      </DebugSurfaceVisibility>
    );
    await user.click(screen.getByRole('button'));
    view.rerender(
      <DebugSurfaceVisibility value={false}>
        <DebugPanelWorkspace available>{child}</DebugPanelWorkspace>
      </DebugSurfaceVisibility>
    );
    expect(screen.getByTestId('effective')).toHaveTextContent('false');
  });
});
