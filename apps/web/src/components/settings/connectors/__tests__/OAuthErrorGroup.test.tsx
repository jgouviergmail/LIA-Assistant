/**
 * OAuthErrorGroup — the grouped reconnection of one provider's expired services. The Google and
 * the Microsoft groups share one busy flag: only the button pressed says it is on its way, the
 * other refuses, focusable.
 */

import { useState } from 'react';
import { describe, it, expect, vi } from 'vitest';

import { renderWithProviders, screen } from '@/__tests__/test-utils';
import { makeConnector } from '@/__tests__/factories';
import { Accordion } from '@/components/ui/accordion';
import { useBulkReconnect } from '@/hooks/useBulkReconnect';
import type { BulkProvider } from '@/lib/connectors/bulk-reconnect';
import { OAuthErrorGroup } from '../OAuthErrorGroup';
import type { Connector } from '../types';

const { post } = vi.hoisted(() => ({ post: vi.fn() }));
vi.mock('@/lib/api-client', () => ({ default: { post } }));
vi.mock('@/lib/safe-navigation', () => ({ navigateToAuthorizationUrl: vi.fn() }));

const t = (k: string) => k;

function expired(provider: BulkProvider, over: Partial<Connector> = {}): Connector {
  return makeConnector({
    status: 'error',
    bulk_reconnect_provider: provider,
    oauth_grant_id: `${provider}-grant`,
    ...over,
  });
}

/** Both providers' groups, as « My connectors » draws them: one busy flag for the two. */
function BothGroups({ start }: { start: (provider: BulkProvider) => void }) {
  const [busy, setBusy] = useState(false);
  const group = (provider: BulkProvider, connectors: Connector[]) => (
    <OAuthErrorGroup
      provider={provider}
      connectors={connectors}
      busy={busy}
      reconnectingConnector={null}
      onBulkReconnect={() => {
        start(provider);
        setBusy(true);
      }}
      onReconnect={vi.fn()}
      t={t}
    />
  );
  return (
    <Accordion type="multiple" defaultValue={['error-google', 'error-microsoft']}>
      {group('google', [expired('google', { id: 'g1', connector_type: 'gmail_send' })])}
      {group('microsoft', [
        expired('microsoft', { id: 'm1', connector_type: 'microsoft_outlook' }),
      ])}
    </Accordion>
  );
}

/** « My connectors »' own wiring: one `useBulkReconnect` for both providers' groups. */
function WithTheHook() {
  const bulk = useBulkReconnect(t);
  return (
    <>
      <Accordion type="multiple" defaultValue={['error-google', 'error-microsoft']}>
        <OAuthErrorGroup
          provider="google"
          // Two accounts: the press opens the account choice.
          connectors={[
            expired('google', { id: 'g1', connector_type: 'gmail_send', oauth_grant_id: 'a' }),
            expired('google', { id: 'g2', connector_type: 'google_drive', oauth_grant_id: 'b' }),
          ]}
          busy={bulk.busy}
          reconnectingConnector={null}
          onBulkReconnect={candidates => bulk.start('google', candidates)}
          onReconnect={vi.fn()}
          t={t}
        />
        <OAuthErrorGroup
          provider="microsoft"
          connectors={[expired('microsoft', { id: 'm1', connector_type: 'microsoft_outlook' })]}
          busy={bulk.busy}
          reconnectingConnector={null}
          onBulkReconnect={candidates => bulk.start('microsoft', candidates)}
          onReconnect={vi.fn()}
          t={t}
        />
      </Accordion>
      {bulk.dialog && (
        <button type="button" onClick={bulk.closeDialog}>
          dismiss-account-choice
        </button>
      )}
    </>
  );
}

describe('OAuthErrorGroup', () => {
  it('forgets a press that only opened the account choice: the other provider spins alone', async () => {
    // The grouped consent of the other provider stays on its way within the test.
    post.mockReturnValue(new Promise(() => {}));
    const { user } = renderWithProviders(<WithTheHook />);
    const google = screen.getByRole('button', {
      name: 'settings.connectors.bulk_reconnect.google_action',
    });
    const microsoft = screen.getByRole('button', {
      name: 'settings.connectors.bulk_reconnect.microsoft_action',
    });

    await user.click(google);
    await user.click(screen.getByRole('button', { name: 'dismiss-account-choice' }));
    await user.click(microsoft);

    expect(post).toHaveBeenCalledExactlyOnceWith('/connectors/oauth-bulk/microsoft/authorize', {
      connector_types: ['microsoft_outlook'],
    });
    expect(microsoft).toHaveAttribute('aria-busy', 'true');
    expect(google).toHaveAttribute('aria-disabled', 'true');
    expect(google).not.toHaveAttribute('aria-busy');
  });

  it('spins the pressed provider’s button alone, the other one refusing, focusable', async () => {
    const start = vi.fn();
    const { user } = renderWithProviders(<BothGroups start={start} />);
    const google = screen.getByRole('button', {
      name: 'settings.connectors.bulk_reconnect.google_action',
    });
    const microsoft = screen.getByRole('button', {
      name: 'settings.connectors.bulk_reconnect.microsoft_action',
    });

    await user.click(google);

    expect(start).toHaveBeenCalledExactlyOnceWith('google');
    expect(google).toHaveAttribute('aria-busy', 'true');
    expect(google).toHaveFocus();
    expect(microsoft).not.toHaveAttribute('aria-busy');
    expect(microsoft).toHaveAttribute('aria-disabled', 'true');
    expect(microsoft).not.toBeDisabled();
    await user.click(microsoft);
    expect(start).toHaveBeenCalledOnce();
  });
});
