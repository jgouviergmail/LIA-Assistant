/**
 * « Installer LIA » always leads to the self-hosting guide, and becomes the page's primary way
 * in when the demo cannot be tried: a page whose only full button is greyed has no way in.
 */

import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { INSTALL_GUIDE_URL } from '@/components/landing/constants';

import { InstallButton } from '../InstallButton';

const fetchMock = vi.fn();

function answer(body: unknown): void {
  fetchMock.mockResolvedValue({ ok: true, json: () => Promise.resolve(body) });
}

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
});
afterEach(() => {
  vi.unstubAllGlobals();
});

describe('InstallButton', () => {
  it('leads to the self-hosting guide in a new tab, second to the demo while it is open', async () => {
    answer({
      enabled: true,
      url: 'https://demo.example',
      capabilities: { memory: { enabled: true, family: 'remember' } },
    });
    render(<InstallButton label="Installer LIA" />);

    const link = screen.getByRole('link', { name: 'Installer LIA' });
    expect(link).toHaveAttribute('href', INSTALL_GUIDE_URL);
    expect(link).toHaveAttribute('target', '_blank');
    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    expect(link).toHaveAttribute('data-emphasis', 'secondary');
  });

  it('becomes the primary way in while the demo is paused', async () => {
    answer({ enabled: false, url: null, capabilities: null });
    render(<InstallButton label="Installer LIA" />);

    await waitFor(() =>
      expect(screen.getByRole('link', { name: 'Installer LIA' })).toHaveAttribute(
        'data-emphasis',
        'primary'
      )
    );
  });
});
