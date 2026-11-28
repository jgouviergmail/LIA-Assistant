import apiClient from '@/lib/api-client';
import { appConfigFixture } from '@/__tests__/fixtures/app-config';
import { act } from '@testing-library/react';
import { fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { createRef } from 'react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { WorldPrototype } from '../WorldPrototype';
import type { WorldSnapshot } from '../types';
import type { WorldRuntime } from '../runtime';
import type { EmoteOutcome } from '../emote-catalogue';
import { WORLD } from '../definition';

const media = vi.hoisted(() => ({ compact: true }));
const local = vi.hoisted(() => ({ outcome: 'accepted' as EmoteOutcome, gestures: [] as string[] }));
const camera = vi.hoisted(() => ({ callBip: vi.fn(), recenter: vi.fn() }));
vi.mock('@/hooks/useMediaQuery', () => ({
  useMediaQuery: (query: string) => !query.includes('reduced-motion') && media.compact,
}));
vi.mock('../WorldPhotoControls', () => ({ WorldPhotoControls: () => null }));
vi.mock('../useWorldRuntime', () => ({
  useWorldRuntime: () => ({
    canvasRef: canvas,
    snapshot,
    failed: false,
    retry: vi.fn(),
    command: (action: (runtime: WorldRuntime) => void) => action(runtimeDouble()),
    focusScene: () => canvas.current?.focus(),
  }),
}));

const canvas = createRef<HTMLCanvasElement>();
function runtimeDouble(): WorldRuntime {
  return {
    photoScene: () => null,
    emote: kind => {
      local.gestures.push(kind);
      return local.outcome;
    },
    setSeason: vi.fn(),
    setQuarter: vi.fn(),
    input: {
      direction: () => ({ x: 0, y: 0 }),
      hold: vi.fn(),
      release: vi.fn(),
      clear: vi.fn(),
      dispose: vi.fn(),
    },
    interact: vi.fn(),
    zoom: vi.fn(),
    recenter: camera.recenter,
    explore: vi.fn(),
    callBip: camera.callBip,
    setReducedMotion: vi.fn(),
    setQuality: vi.fn(),
    setPaused: vi.fn(),
    setHome: vi.fn(),
    setAtmosphere: vi.fn(),
    setRouteVisible: vi.fn(),
    setPrivateSignals: vi.fn(),
    setActingSource: vi.fn(),
    setConversationOpen: vi.fn(),
    offerRemarks: vi.fn(),
    snapshot: () => snapshot,
    destroy: vi.fn(),
  };
}
const snapshot: WorldSnapshot = {
  player: WORLD.spawn,
  bip: WORLD.bipSpawn,
  zone: 'arrival',
  zoom: 1,
  following: true,
  bipFollowing: false,
  metrics: { fps: 0, frameP95: 0, renderP95: 0, sprites: 0, textureBytes: 0 },
};

it('keeps zoom in the main menu and opens settings and follow commands from Actions', async () => {
  const user = userEvent.setup();
  await act(async () => render(<WorldPrototype lng="fr" ownerId="owner" />));
  await user.click(screen.getByRole('button', { name: 'world.controls' }));
  const menu = within(screen.getByRole('region', { name: 'world.controls' }));
  expect(menu.getByRole('button', { name: 'world.zoom_in' })).toBeVisible();
  expect(menu.queryByRole('button', { name: 'world.help' })).not.toBeInTheDocument();
  expect(menu.queryByRole('button', { name: 'world.call_bip' })).not.toBeInTheDocument();
  expect(menu.queryByRole('button', { name: 'world.recenter' })).not.toBeInTheDocument();

  await user.click(screen.getByRole('button', { name: 'world.device.tools' }));
  const actions = within(screen.getByRole('region', { name: 'world.device.tools' }));
  await user.click(actions.getByRole('button', { name: 'world.call_bip' }));
  expect(camera.callBip).toHaveBeenCalledOnce();
  await user.click(actions.getByRole('button', { name: 'world.recenter' }));
  expect(camera.recenter).toHaveBeenCalledOnce();
  await user.click(actions.getByRole('button', { name: 'world.settings.short' }));
  expect(screen.getByRole('dialog')).toBeVisible();
  expect(screen.getByLabelText('world.quality')).toBeInTheDocument();
});

it('starts with separate collapsed Actions and Gestures on both screen sizes', async () => {
  for (const compact of [true, false]) {
    media.compact = compact;
    const view = await act(async () =>
      render(<WorldPrototype lng="fr" ownerId="owner" widgets={<button>Extra action</button>} />)
    );
    expect(screen.getByRole('button', { name: 'world.device.tools' })).toHaveAttribute(
      'aria-expanded',
      'false'
    );
    expect(screen.getByRole('button', { name: 'world.emotes.title' })).toHaveAttribute(
      'aria-expanded',
      'false'
    );
    expect(screen.queryByRole('button', { name: 'Extra action' })).not.toBeInTheDocument();
    view.unmount();
  }
});
beforeEach(() => {
  media.compact = true;
  local.outcome = 'accepted';
  local.gestures = [];
});

for (const compact of [true, false]) {
  it(
    'switches between the three World menus and returns focus after a gesture (compact: ' +
      compact +
      ')',
    async () => {
      media.compact = compact;
      const user = userEvent.setup();
      const send = vi.fn(() => true);
      await act(async () =>
        render(
          <WorldPrototype
            lng="fr"
            ownerId="owner"
            connected
            onEmote={send}
            widgets={<button>Extra action</button>}
          />
        )
      );
      const menu = screen.getByRole('button', { name: 'world.controls' });
      const actions = screen.getByRole('button', { name: 'world.device.tools' });
      const gestures = screen.getByRole('button', { name: 'world.emotes.title' });
      await user.click(menu);
      expect(screen.getByRole('region', { name: 'world.controls' })).toBeVisible();
      await user.click(actions);
      expect(menu).toHaveAttribute('aria-expanded', 'false');
      const extra = screen.getByRole('button', { name: 'Extra action' });
      expect(extra).toBeVisible();
      await user.click(canvas.current!);
      expect(extra).toBeVisible();
      extra.focus();
      await user.keyboard('{Escape}');
      expect(actions).toHaveFocus();
      expect(extra).not.toBeVisible();
      await user.click(actions);
      await user.click(gestures);
      expect(actions).toHaveAttribute('aria-expanded', 'false');
      expect(screen.getAllByRole('menuitem')).toHaveLength(6);
      await user.click(canvas.current!);
      expect(screen.getByRole('menu')).toBeVisible();
      await user.click(screen.getByRole('menuitem', { name: /world.emotes.wave/ }));
      expect(send).toHaveBeenCalledExactlyOnceWith('wave');
      expect(canvas.current).toHaveFocus();
      expect(screen.getByRole('menu')).toBeVisible();
      await user.click(gestures);
      expect(screen.queryByRole('menu')).not.toBeInTheDocument();
      canvas.current?.focus();
      fireEvent.keyDown(canvas.current!, { code: 'Digit3' });
      expect(send).toHaveBeenLastCalledWith('applause');
      await user.click(gestures);
      await user.click(menu);
      expect(menu).toHaveFocus();
      await user.keyboard('{Escape}');
      expect(menu).toHaveAttribute('aria-expanded', 'false');
    }
  );
}

it('follows the parent-controlled World menu and respects a paused scene', async () => {
  const user = userEvent.setup();
  const change = vi.fn();
  const props = { lng: 'fr' as const, ownerId: 'owner', onHudMenuChange: change };
  const { rerender } = await act(async () => render(<WorldPrototype {...props} hudMenu={null} />));
  const menu = screen.getByRole('button', { name: 'world.controls' });
  const gestures = screen.getByRole('button', { name: 'world.emotes.title' });
  await user.click(menu);
  expect(change).toHaveBeenCalledExactlyOnceWith('menu');
  expect(menu).toHaveAttribute('aria-expanded', 'false');
  rerender(<WorldPrototype {...props} hudMenu="menu" />);
  expect(menu).toHaveAttribute('aria-expanded', 'true');
  rerender(<WorldPrototype {...props} hudMenu={null} interactionPaused />);
  expect(gestures).toHaveAttribute('aria-disabled', 'true');
  await user.click(gestures);
  expect(screen.queryByRole('menu')).not.toBeInTheDocument();
});

it('reports a refused local gesture and allows a later gesture', async () => {
  const user = userEvent.setup();
  local.outcome = 'rate_limited';
  await act(async () => render(<WorldPrototype lng="fr" ownerId="owner" />));
  const gestures = screen.getByRole('button', { name: 'world.emotes.title' });
  await user.click(gestures);
  await user.click(screen.getByRole('menuitem', { name: /world.emotes.wave/ }));
  expect(local.gestures).toEqual(['wave']);
  expect(screen.getByRole('status')).toHaveTextContent('world.emotes.rate_limited');
  local.outcome = 'accepted';
  await user.click(screen.getByRole('menuitem', { name: /world.emotes.thanks/ }));
  expect(local.gestures).toEqual(['wave', 'thanks']);
  expect(screen.getByRole('status')).toBeEmptyDOMElement();
});

beforeEach(() => {
  vi.spyOn(apiClient, 'get').mockResolvedValue(appConfigFixture());
});
afterEach(() => vi.restoreAllMocks());
