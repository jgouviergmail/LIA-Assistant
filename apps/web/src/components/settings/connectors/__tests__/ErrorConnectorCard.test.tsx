/**
 * ErrorConnectorCard — the error status display and the reconnect action.
 */

import { describe, it, expect, vi } from 'vitest';

import { renderWithProviders, screen } from '@/__tests__/test-utils';
import { ErrorConnectorCard } from '../ErrorConnectorCard';
import { makeConnector } from '@/__tests__/factories';
import type { Connector } from '../types';

const t = (k: string) => k;

function connector(over: Partial<Connector> = {}): Connector {
  return makeConnector({ connector_type: 'gmail', status: 'error', ...over });
}

describe('ErrorConnectorCard', () => {
  it('shows the error status and reconnects on click', async () => {
    const onReconnect = vi.fn();
    const { user } = renderWithProviders(
      <ErrorConnectorCard
        connector={connector()}
        t={t}
        reconnecting={false}
        onReconnect={onReconnect}
      />
    );
    expect(screen.getByText('settings.connectors.health.error_status')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /reconnect/i }));
    expect(onReconnect).toHaveBeenCalledWith('gmail');
  });

  it('says the reconnection is on its way on the pressed button, which keeps the keyboard', async () => {
    const onReconnect = vi.fn();
    const { user, rerender } = renderWithProviders(
      <ErrorConnectorCard
        connector={connector()}
        t={t}
        reconnecting={false}
        onReconnect={onReconnect}
      />
    );
    const reconnect = screen.getByRole('button', { name: /reconnect/i });
    await user.click(reconnect);

    rerender(
      <ErrorConnectorCard connector={connector()} t={t} reconnecting onReconnect={onReconnect} />
    );

    expect(reconnect).toHaveAttribute('aria-busy', 'true');
    expect(reconnect).not.toBeDisabled();
    expect(reconnect).toHaveFocus();
    await user.click(reconnect);
    expect(onReconnect).toHaveBeenCalledOnce();
  });
});
