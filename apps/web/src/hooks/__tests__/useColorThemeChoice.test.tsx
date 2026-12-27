/**
 * useColorThemeChoice — choosing the application's colour, as one act.
 *
 * The colour is the ACCOUNT's: the root layout applies the account's colour at
 * every page load (`ColorPreferencesSync`), so a choice written to the browser
 * alone is undone at the next reload. The act therefore draws the colour at
 * once, writes it to the account, and reads the profile again.
 */
import { act, renderHook } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { useColorThemeChoice } from '../useColorThemeChoice';

const world = vi.hoisted(() => ({
  setColorTheme: vi.fn(),
  refreshUser: vi.fn(),
  patch: vi.fn(),
  user: { id: 'u-1' } as { id: string } | null,
}));

vi.mock('@/lib/theme-context', () => ({
  useColorTheme: () => ({ colorTheme: 'default', setColorTheme: world.setColorTheme }),
}));
vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({ user: world.user, refreshUser: world.refreshUser }),
}));
vi.mock('@/lib/api-client', async importOriginal => {
  const actual = await importOriginal<typeof import('@/lib/api-client')>();
  return { ...actual, default: { ...actual.default, patch: world.patch } };
});

beforeEach(() => {
  world.user = { id: 'u-1' };
  for (const spy of [world.setColorTheme, world.refreshUser, world.patch]) spy.mockReset();
  world.patch.mockResolvedValue({});
  world.refreshUser.mockResolvedValue(undefined);
});

describe('useColorThemeChoice', () => {
  it('gives the colour in force', () => {
    const { result } = renderHook(() => useColorThemeChoice());

    expect(result.current.colorTheme).toBe('default');
  });

  it('draws the colour before the account has answered', async () => {
    let answer: (value: unknown) => void = () => {};
    world.patch.mockReturnValue(new Promise(resolve => (answer = resolve)));
    const { result } = renderHook(() => useColorThemeChoice());

    let chosen: Promise<void> = Promise.resolve();
    act(() => {
      chosen = result.current.choose('sunset');
    });

    expect(world.setColorTheme).toHaveBeenCalledExactlyOnceWith('sunset');
    expect(world.refreshUser).not.toHaveBeenCalled();

    await act(async () => {
      answer({});
      await chosen;
    });
  });

  it('writes the colour to the account, then reads the profile again', async () => {
    const { result } = renderHook(() => useColorThemeChoice());

    await act(() => result.current.choose('ocean'));

    expect(world.patch).toHaveBeenCalledTimes(1);
    expect(world.patch.mock.calls[0].slice(0, 2)).toEqual(['/users/u-1', { color_theme: 'ocean' }]);
    expect(world.refreshUser).toHaveBeenCalledTimes(1);
  });

  it('writes nothing where nobody is signed in: the colour is this browser’s', async () => {
    world.user = null;
    const { result } = renderHook(() => useColorThemeChoice());

    await act(() => result.current.choose('forest'));

    expect(world.setColorTheme).toHaveBeenCalledExactlyOnceWith('forest');
    expect(world.patch).not.toHaveBeenCalled();
    expect(world.refreshUser).not.toHaveBeenCalled();
  });

  it('tells its caller when the account did not take the colour, which stays on screen', async () => {
    world.patch.mockRejectedValue(new Error('unreachable'));
    const { result } = renderHook(() => useColorThemeChoice());

    let refused: unknown = null;
    await act(async () => {
      await result.current.choose('slate').catch((error: unknown) => {
        refused = error;
      });
    });

    expect(refused).toBeInstanceOf(Error);
    expect(world.setColorTheme).toHaveBeenCalledExactlyOnceWith('slate');
    expect(world.refreshUser).not.toHaveBeenCalled();
  });
});
