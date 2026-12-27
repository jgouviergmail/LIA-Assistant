/**
 * The demonstrator's state is read ONCE per page: the home page shows its way in twice (the hero
 * and « Commencer »), the demo page four times (its button, its mosaic, its lists, its closing
 * row). Under `DemoAvailabilityProvider` every consumer shares that read; a consumer on a page
 * without one still reads on its own.
 */

import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { DemoAvailabilityProvider, useDemoAvailability } from '../useDemoAvailability';

const fetchMock = vi.fn();

function Consumer({ name }: { name: string }) {
  const { state, url } = useDemoAvailability();
  return (
    <p data-testid={name}>
      {state} {url ?? ''}
    </p>
  );
}

beforeEach(() => {
  fetchMock.mockReset();
  fetchMock.mockResolvedValue({
    ok: true,
    json: () =>
      Promise.resolve({
        enabled: true,
        url: 'https://demo.example',
        capabilities: { memory: { enabled: true, family: 'remember' } },
      }),
  });
  vi.stubGlobal('fetch', fetchMock);
});
afterEach(() => {
  vi.unstubAllGlobals();
});

describe('useDemoAvailability', () => {
  it('shares one read between every consumer under the provider', async () => {
    render(
      <DemoAvailabilityProvider>
        <Consumer name="first" />
        <Consumer name="second" />
      </DemoAvailabilityProvider>
    );

    await waitFor(() =>
      expect(screen.getByTestId('first')).toHaveTextContent('open https://demo.example')
    );
    expect(screen.getByTestId('second')).toHaveTextContent('open https://demo.example');
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('reads on its own when no provider is above it', async () => {
    render(<Consumer name="alone" />);

    await waitFor(() => expect(screen.getByTestId('alone')).toHaveTextContent('open'));
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});
