import { describe, expect, it, vi } from 'vitest';

import { singleUseSpender } from '../single-use';

describe('singleUseSpender', () => {
  it('sends a secret once and hands every caller the same answer', async () => {
    const spend = singleUseSpender<string>();
    const request = vi.fn(async () => 'verified');

    const first = spend('token-1', request);
    const second = spend('token-1', request);

    expect(second).toBe(first);
    await expect(first).resolves.toBe('verified');
    await expect(spend('token-1', request)).resolves.toBe('verified');
    expect(request).toHaveBeenCalledTimes(1);
  });

  it('spends each secret on its own', async () => {
    const spend = singleUseSpender<string>();
    const request = vi.fn(async () => 'verified');

    await spend('token-1', request);
    await spend('token-2', request);

    expect(request).toHaveBeenCalledTimes(2);
  });

  it('keeps a refusal: a secret refused once is never sent again', async () => {
    const spend = singleUseSpender<string>();
    const request = vi.fn(async () => {
      throw new Error('refused');
    });

    await expect(spend('token-1', request)).rejects.toThrow('refused');
    await expect(spend('token-1', request)).rejects.toThrow('refused');
    expect(request).toHaveBeenCalledTimes(1);
  });

  it('keeps a request that throws before its promise exists as a refusal', async () => {
    const spend = singleUseSpender<string>();
    const request = vi.fn((): Promise<string> => {
      throw new Error('no verifier');
    });

    await expect(spend('code-1', request)).rejects.toThrow('no verifier');
    await expect(spend('code-1', request)).rejects.toThrow('no verifier');
    expect(request).toHaveBeenCalledTimes(1);
  });
});
