import { act, render, screen } from '@testing-library/react';
import { useState } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { useCompactConversationDock } from '../useCompactConversationDock';

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function Dock({ active = true }: { active?: boolean }) {
  const [host, setHost] = useState<HTMLDivElement | null>(null);
  useCompactConversationDock(host, active);
  return (
    <div>
      <div ref={setHost} data-testid="dock" />
    </div>
  );
}

/**
 * Browser boundary: CSS fixed positions describe the LAYOUT viewport in every engine,
 * while WebKit's client rectangles follow the VISUAL viewport during a keyboard pan
 * (other engines keep them layout-relative). The scene is given in layout coordinates.
 */
function geometry(clientOrigin: 'visual' | 'layout', scene: DOMRect, size: [number, number]) {
  const viewport = Object.assign(new EventTarget(), {
    width: size[0],
    height: size[1],
    offsetTop: 0,
    offsetLeft: 0,
  });
  vi.stubGlobal('visualViewport', viewport);
  const client = (rect: DOMRect) =>
    clientOrigin === 'visual'
      ? new DOMRect(
          rect.left - viewport.offsetLeft,
          rect.top - viewport.offsetTop,
          rect.width,
          rect.height
        )
      : rect;
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (
    this: HTMLElement
  ) {
    if (this.style.position !== 'fixed') return client(scene);
    return client(
      new DOMRect(parseFloat(this.style.left) || 0, parseFloat(this.style.top) || 0, 0, 0)
    );
  });
  const keyboard = (height: number, pan: number) =>
    act(() => {
      viewport.height = height;
      viewport.offsetTop = pan;
      viewport.dispatchEvent(new Event('resize'));
      viewport.dispatchEvent(new Event('scroll'));
    });
  return { viewport, keyboard };
}

const dockGeometry = (dock: HTMLElement) => ({
  bottom: dock.style.bottom,
  keyboard: dock.dataset.keyboard,
  height: dock.style.getPropertyValue('--world-compact-height'),
});

describe.each(['layout', 'visual'] as const)(
  'client rectangles relative to the %s viewport',
  origin => {
    it('limits the compact surface to the scene when the app footer is above the viewport bottom', () => {
      geometry(origin, new DOMRect(0, 73, 568, 207), [568, 320]);
      render(<Dock />);
      expect(screen.getByTestId('dock').style.getPropertyValue('--world-compact-height')).toBe(
        '191px'
      );
    });

    it('raises the compact composer above the phone keyboard and releases its geometry', () => {
      const { viewport, keyboard } = geometry(origin, new DOMRect(0, 60, 390, 784), [390, 844]);
      const view = render(<Dock />);
      const dock = screen.getByTestId('dock');
      expect(dock.style.bottom).toBe('');
      keyboard(320, 40);
      expect(dock.style.bottom).toBe('492px');
      expect(dock.dataset.keyboard).toBe('true');
      expect(
        Number.parseFloat(dock.style.getPropertyValue('--world-compact-height'))
      ).toBeLessThanOrEqual(284);
      view.rerender(<Dock active={false} />);
      expect(dock.style.bottom).toBe('');
      expect(dock.style.getPropertyValue('--world-compact-height')).toBe('');
      act(() => viewport.dispatchEvent(new Event('resize')));
      expect(dock.style.bottom).toBe('');
    });

    it('keeps the composer docked at full height however far iOS pans to reveal the caret', () => {
      // A phone scene from 72 to 836 px; the keyboard leaves 464 px visible. iOS pans the
      // visual viewport to reveal the caret, by an amount that differs between the first
      // focus and a later reveal (a cleared field after sending, a caret restored).
      const { keyboard } = geometry(origin, new DOMRect(0, 72, 390, 764), [390, 844]);
      render(<Dock />);
      const dock = screen.getByTestId('dock');
      keyboard(464, 232);
      expect(dockGeometry(dock)).toEqual({ bottom: '148px', keyboard: 'true', height: '320px' });
      keyboard(464, 300);
      // Even a 72 px overlap raises the bottom dock without compacting the history.
      expect(dockGeometry(dock)).toEqual({ bottom: '80px', keyboard: 'false', height: '320px' });
      keyboard(464, 0);
      expect(dockGeometry(dock)).toEqual({ bottom: '380px', keyboard: 'true', height: '320px' });
    });
  }
);

it('measures from one fixed marker that leaves the page with the dock', () => {
  geometry('visual', new DOMRect(0, 72, 390, 764), [390, 844]);
  const view = render(<Dock />);
  expect(document.querySelectorAll('[data-viewport-probe]')).toHaveLength(1);
  view.rerender(<Dock active={false} />);
  expect(document.querySelectorAll('[data-viewport-probe]')).toHaveLength(0);
  view.rerender(<Dock />);
  view.unmount();
  expect(document.querySelectorAll('[data-viewport-probe]')).toHaveLength(0);
});
