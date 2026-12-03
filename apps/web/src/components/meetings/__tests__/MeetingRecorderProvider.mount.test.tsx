/**
 * The configuration that offers the meetings often answers after the first
 * render. The provider keeps one shape whatever it says, so the dashboard
 * under it is mounted once (a remount read every page resource twice,
 * reopened its streams and could pay the briefing's text twice, measured
 * 2026-12-03), and the recorder asks the server only while the feature is on.
 */

import { useEffect } from 'react';
import { describe, expect, it, vi, beforeEach } from 'vitest';

import { renderWithProviders, screen, waitFor } from '@/__tests__/test-utils';
import { useMeetingRecorderStore } from '@/stores/meetingRecorderStore';
import type { MeetingDetail } from '@/types/meetings';

import { MeetingRecorderProvider, useMeetingRecorderContext } from '../MeetingRecorderProvider';

const active = vi.hoisted(() => vi.fn(async (): Promise<MeetingDetail | null> => null));

vi.mock('@/lib/meetings/api', async importOriginal => {
  const original = await importOriginal<typeof import('@/lib/meetings/api')>();
  return { ...original, meetingsApi: { ...original.meetingsApi, active } };
});

vi.mock('@/hooks/useLocalizedRouter', () => ({
  useLocalizedRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
}));

const mounted = vi.fn();
const unmounted = vi.fn();

/** A page under the provider: says what it reads and when it mounts. */
function Page() {
  const recorder = useMeetingRecorderContext();
  useEffect(() => {
    mounted();
    return () => {
      unmounted();
    };
  }, []);
  return <span data-testid="phase">{recorder?.phase ?? 'none'}</span>;
}

function dashboard(enabled: boolean) {
  return (
    <MeetingRecorderProvider lng="en" ownerId="owner-1" enabled={enabled}>
      <Page />
    </MeetingRecorderProvider>
  );
}

describe('MeetingRecorderProvider — one mount whatever the configuration says', () => {
  beforeEach(() => {
    useMeetingRecorderStore.getState().reset();
    active.mockClear();
    mounted.mockClear();
    unmounted.mockClear();
  });

  it('keeps the page mounted when the meetings are turned on, then off', async () => {
    const view = renderWithProviders(dashboard(false));
    expect(screen.getByTestId('phase')).toHaveTextContent('none');
    const mountsBefore = mounted.mock.calls.length;
    expect(mountsBefore).toBeGreaterThan(0);
    // Off: the recorder asks the server nothing.
    expect(active).not.toHaveBeenCalled();

    view.rerender(dashboard(true));
    await waitFor(() => expect(screen.getByTestId('phase')).toHaveTextContent('idle'));
    await waitFor(() => expect(active).toHaveBeenCalledTimes(1));

    view.rerender(dashboard(false));
    expect(screen.getByTestId('phase')).toHaveTextContent('none');

    expect(mounted).toHaveBeenCalledTimes(mountsBefore);
    expect(unmounted).not.toHaveBeenCalled();
    expect(active).toHaveBeenCalledTimes(1);
  });

  it('starts a new recorder for another account', async () => {
    const view = renderWithProviders(dashboard(true));
    await waitFor(() => expect(active).toHaveBeenCalledTimes(1));
    view.rerender(
      <MeetingRecorderProvider lng="en" ownerId="owner-2" enabled>
        <Page />
      </MeetingRecorderProvider>
    );
    await waitFor(() => expect(active).toHaveBeenCalledTimes(2));
    expect(unmounted).toHaveBeenCalled();
  });
});
