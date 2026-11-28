import { expect, it, vi } from 'vitest';
import { TrainingDeparture } from '../training-departure';

it('keeps a failed close reachable after its view leaves and joins concurrent closes', async () => {
  const owner = new TrainingDeparture();
  const settle = vi
    .fn<() => Promise<boolean>>()
    .mockResolvedValueOnce(false)
    .mockResolvedValueOnce(true);
  const release = owner.retain('first', settle);
  expect(await owner.close('stranger')).toBe(false);
  expect(settle).not.toHaveBeenCalled();
  const first = owner.close('first');
  expect(owner.close('first')).toBe(first);
  expect(await first).toBe(false);
  expect(owner.owner()).toBe('first');
  expect(await owner.close('first')).toBe(true);
  expect(owner.owner()).toBeNull();
  const next = owner.retain('second', async () => true);
  release();
  expect(owner.owner()).toBe('second');
  next();
});

it('never takes over an unresolved local owner and retains a rejected closure', async () => {
  const owner = new TrainingDeparture();
  owner.retain('first', async () => {
    throw Error('transport not joined');
  });
  expect(() => owner.retain('second', async () => true)).toThrow('training_live_local_owner_held');
  expect(await owner.close('first')).toBe(false);
  expect(owner.owner()).toBe('first');
});
