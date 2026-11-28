import { renderHook } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { ApiError } from '@/lib/api-client';
import type { RemarkScene } from '../lia-remarks';
import { useWorldRemarks } from '../useWorldRemarks';

const mocks = vi.hoisted(() => ({
  mutate: vi.fn(),
  features: {} as {
    world_enabled?: boolean;
    world_remarks_enabled?: boolean;
    world_remarks_lot_size?: number;
  },
  capabilities: undefined as Record<string, { enabled: boolean; family: string }> | undefined,
}));
vi.mock('@/hooks/useApiMutation', () => ({ useApiMutation: () => ({ mutate: mocks.mutate }) }));
vi.mock('@/hooks/useAppConfig', () => ({
  useAppConfig: () => ({ config: { features: mocks.features, capabilities: mocks.capabilities } }),
}));

const SCENE: RemarkScene = { time_of_day: 'night', weather: 'rain', season: 'autumn' };
let clock = 1000;
beforeEach(() => {
  clock = 1000;
  mocks.mutate.mockReset();
  mocks.features = { world_enabled: true, world_remarks_enabled: true, world_remarks_lot_size: 6 };
  mocks.capabilities = undefined;
  vi.spyOn(performance, 'now').mockImplementation(() => clock);
});
afterEach(() => vi.restoreAllMocks());

it('offers no source to local exploration, nor where the instance offers none', () => {
  expect(renderHook(() => useWorldRemarks(false)).result.current).toBeUndefined();
  mocks.features = { world_enabled: true, world_remarks_enabled: false, world_remarks_lot_size: 6 };
  expect(renderHook(() => useWorldRemarks(true)).result.current).toBeUndefined();
  mocks.features = { world_enabled: true, world_remarks_enabled: true };
  expect(renderHook(() => useWorldRemarks(true)).result.current).toBeUndefined();
  mocks.features = {};
  expect(renderHook(() => useWorldRemarks(true)).result.current).toBeUndefined();
  expect(mocks.mutate).not.toHaveBeenCalled();
});

it('offers no source where the operator closed the World, whatever the deployment says', () => {
  expect(renderHook(() => useWorldRemarks(true)).result.current?.lotSize).toBe(6);
  mocks.capabilities = { world: { enabled: false, family: 'social' } };
  expect(renderHook(() => useWorldRemarks(true)).result.current).toBeUndefined();
  mocks.capabilities = { world: { enabled: true, family: 'social' } };
  expect(renderHook(() => useWorldRemarks(true)).result.current?.lotSize).toBe(6);
  mocks.features = { world_enabled: false, world_remarks_enabled: true, world_remarks_lot_size: 6 };
  mocks.capabilities = undefined;
  expect(renderHook(() => useWorldRemarks(true)).result.current).toBeUndefined();
});

it('asks the server for the stops and the scene, and hands back its lines', async () => {
  mocks.mutate.mockResolvedValue({ lines: { pier: 'The fish ignore me.' } });
  const source = renderHook(() => useWorldRemarks(true)).result.current;
  expect(source?.lotSize).toBe(6);
  expect(await source?.write(['pier', 'moles'], SCENE)).toEqual({ pier: 'The fish ignore me.' });
  expect(mocks.mutate).toHaveBeenCalledExactlyOnceWith('/world/companion/remarks', {
    places: ['pier', 'moles'],
    scene: SCENE,
  });
});

it('answers with nothing when the lot fails, and leaves the server alone for a while', async () => {
  mocks.mutate.mockRejectedValue(new ApiError('unavailable', 503));
  const source = renderHook(() => useWorldRemarks(true)).result.current!;
  expect(await source.write(['pier'], SCENE)).toEqual({});
  clock += 60 * 1000;
  expect(await source.write(['pier'], SCENE)).toEqual({});
  expect(mocks.mutate).toHaveBeenCalledTimes(1);
  // Five minutes on, it may try again.
  clock += 5 * 60 * 1000;
  mocks.mutate.mockResolvedValue({ lines: { pier: 'Back.' } });
  expect(await source.write(['pier'], SCENE)).toEqual({ pier: 'Back.' });
  expect(mocks.mutate).toHaveBeenCalledTimes(2);
});

it('waits an hour after a ceiling, and stops for the visit when the instance refuses', async () => {
  mocks.mutate.mockRejectedValue(new ApiError('limit', 429));
  const limited = renderHook(() => useWorldRemarks(true)).result.current!;
  expect(await limited.write(['pier'], SCENE)).toEqual({});
  clock += 30 * 60 * 1000;
  expect(await limited.write(['pier'], SCENE)).toEqual({});
  expect(mocks.mutate).toHaveBeenCalledTimes(1);
  clock += 31 * 60 * 1000;
  await limited.write(['pier'], SCENE);
  expect(mocks.mutate).toHaveBeenCalledTimes(2);

  mocks.mutate.mockReset();
  mocks.mutate.mockRejectedValue(new ApiError('disabled', 400));
  const refused = renderHook(() => useWorldRemarks(true)).result.current!;
  expect(await refused.write(['pier'], SCENE)).toEqual({});
  clock += 24 * 60 * 60 * 1000;
  expect(await refused.write(['pier'], SCENE)).toEqual({});
  expect(mocks.mutate).toHaveBeenCalledTimes(1);
});
