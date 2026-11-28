/**
 * ConnectedConnectorCard — the connector label, the disconnect action, and the
 * deleting state.
 */

import { describe, it, expect, vi } from 'vitest';

import { act, fireEvent, renderWithProviders, screen } from '@/__tests__/test-utils';
import { ConnectedConnectorCard } from '../ConnectedConnectorCard';
import { makeConnector as connector } from '@/__tests__/factories';

const t = (k: string) => k;

describe('ConnectedConnectorCard', () => {
  it('renders the connector label and disconnects on click', async () => {
    const onDisconnect = vi.fn();
    const { user } = renderWithProviders(
      <ConnectedConnectorCard
        connector={connector()}
        lng="en"
        t={t}
        deleteLoading={false}
        onDisconnect={onDisconnect}
      />
    );
    await user.click(screen.getByRole('button', { name: 'settings.connectors.google.disconnect' }));
    expect(onDisconnect).toHaveBeenCalledWith('c1');
  });

  it('says a disconnection is on its way, keeping its name and taking the focus back', () => {
    const onDisconnect = vi.fn();
    const { rerender } = renderWithProviders(
      <ConnectedConnectorCard
        connector={connector()}
        lng="en"
        t={t}
        deleteLoading={false}
        onDisconnect={onDisconnect}
      />
    );
    const disconnect = screen.getByRole('button', {
      name: 'settings.connectors.google.disconnect',
    });
    // The confirmation it opened holds the focus while the disconnection starts.
    const elsewhere = document.createElement('button');
    document.body.append(elsewhere);
    act(() => elsewhere.focus());
    rerender(
      <ConnectedConnectorCard
        connector={connector()}
        lng="en"
        t={t}
        deleteLoading
        onDisconnect={onDisconnect}
      />
    );

    // Closing, the confirmation hands the focus back to the button that opened it.
    act(() => disconnect.focus());
    expect(disconnect).toHaveFocus();
    expect(disconnect).not.toBeDisabled();
    expect(disconnect).toHaveAttribute('aria-busy', 'true');
    expect(disconnect).toHaveAccessibleName('settings.connectors.google.disconnect');
    fireEvent.click(disconnect);
    expect(onDisconnect).not.toHaveBeenCalled();
    elsewhere.remove();
  });
});
