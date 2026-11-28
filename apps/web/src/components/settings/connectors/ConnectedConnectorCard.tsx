/**
 * ConnectedConnectorCard component.
 * Displays a connected connector with disconnect button and optional preferences dropdown.
 */

'use client';

import { Button } from '@/components/ui/button';
import { focusKeyProps } from '@/hooks/useFocusKeeper';
import { formatDate } from '@/lib/format';
import { Clock, Unplug } from '@/lib/icons';
import { ConnectorIcon } from './ConnectorIcon';
import { CONNECTOR_LABELS, isValidConnectorType } from '@/constants/connectors';
import { CONNECTORS_WITH_PREFERENCES, PREFERENCE_FIELDS } from './constants';
import { PreferenceDropdown } from './PreferenceDropdown';
import type { Language } from '@/i18n/settings';
import type { Connector, ConnectorPreferences } from './types';

interface ConnectedConnectorCardProps {
  connector: Connector;
  lng: Language;
  t: (key: string) => string;
  /** This connector's disconnection is on its way: its button says so. */
  deleteLoading: boolean;
  /** Another connector's disconnection is on its way: the button refuses, focusable. */
  disconnectRefused?: boolean;
  onDisconnect: (connectorId: string) => void;
  // Preferences props (optional)
  savedPrefs?: ConnectorPreferences;
  savingPreference?: string | null;
  onSelectPreference?: (connectorId: string, connectorType: string, value: string) => void;
}

function getConnectorLabel(type: string): string {
  // Handle legacy google_gmail -> gmail mapping
  const normalizedType = type === 'google_gmail' ? 'gmail' : type;
  if (isValidConnectorType(normalizedType)) {
    return CONNECTOR_LABELS[normalizedType];
  }
  // Fallback: format type as title case
  return type.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
}

export function ConnectedConnectorCard({
  connector,
  lng,
  t,
  deleteLoading,
  disconnectRefused = false,
  onDisconnect,
  savedPrefs = {},
  savingPreference,
  onSelectPreference,
}: ConnectedConnectorCardProps) {
  const hasPreferences = CONNECTORS_WITH_PREFERENCES.includes(connector.connector_type);
  const prefField = PREFERENCE_FIELDS[connector.connector_type] || '';
  const isSaving = savingPreference === connector.id;

  return (
    <div className="p-4 bg-card [--lia-field-background:var(--color-background)] rounded-surface border">
      <div className="flex items-center justify-between gap-2">
        {/* min-w-0 keeps long labels wrapping inside the row on narrow phones
            (flex min-width:auto otherwise inflates the track past the
            viewport — the recurring mobile-overflow mechanism). */}
        <div className="flex min-w-0 items-center gap-3">
          <span className="shrink-0">
            <ConnectorIcon connectorType={connector.connector_type} />
          </span>
          <div className="min-w-0">
            <div className="font-medium break-words">
              {getConnectorLabel(connector.connector_type)}
            </div>
            <div className="text-xs text-muted-foreground flex items-center gap-1">
              <Clock className="h-3 w-3 shrink-0" />
              {formatDate(connector.created_at, lng, { dateStyle: 'short' })}
            </div>
          </div>
        </div>
        {/* Busy, never disabled, while a disconnection runs: the confirmation closing on the
            press that starts it hands the focus back to this button. Keyed: the list's keeper
            gives the focus on when the disconnected card leaves. */}
        <Button
          variant="ghost"
          size="icon"
          onClick={() => {
            if (!disconnectRefused) onDisconnect(connector.id);
          }}
          isLoading={deleteLoading}
          aria-disabled={disconnectRefused || undefined}
          {...focusKeyProps('disconnect', connector.id)}
          className="shrink-0 text-destructive hover:text-destructive hover:bg-destructive/10"
          title={t('settings.connectors.google.disconnect')}
        >
          <Unplug className="h-4 w-4" />
        </Button>
      </div>

      {/* Preferences dropdown for Calendar and Tasks */}
      {hasPreferences && onSelectPreference && (
        <PreferenceDropdown
          connector={connector}
          savedValue={prefField ? savedPrefs[prefField] || '' : ''}
          saving={isSaving}
          t={t}
          onSelect={onSelectPreference}
        />
      )}
    </div>
  );
}
