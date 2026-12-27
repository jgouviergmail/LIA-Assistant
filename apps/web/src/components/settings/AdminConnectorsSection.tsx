'use client';

import { toast } from 'sonner';
import { Cable } from '@/lib/icons';
import { Button } from '@/components/ui/button';
import { ListSkeleton } from '@/components/ui/skeleton';
import { CONNECTOR_LABELS, isValidConnectorType } from '@/constants/connectors';
import { useApiQuery } from '@/hooks/useApiQuery';
import { useApiMutation } from '@/hooks/useApiMutation';
import { useTranslation } from '@/i18n/client';
import { SettingsSection } from '@/components/settings/SettingsSection';
import type { BaseSettingsProps } from '@/types/settings';
import { Badge } from '@/components/ui/badge';

// API endpoint constant to avoid duplication
const GLOBAL_CONFIG_ENDPOINT = '/connectors/admin/global-config';

/**
 * Global per-connector availability, as served by
 * `/connectors/admin/global-config`. Exported so tests can build a complete,
 * contract-conformant fixture instead of duplicating the shape.
 */
export interface ConnectorConfig {
  id: string;
  connector_type: string;
  is_enabled: boolean;
  disabled_reason: string | null;
  updated_at: string;
}

/**
 * Admin-manageable connector category keys.
 * Labels and descriptions come from i18n.
 * Only includes REAL connectors that are actually implemented in the backend.
 * Future connectors (slack, notion, github) are excluded until implemented.
 */
export const ADMIN_CONNECTOR_CATEGORIES = {
  google_oauth: [
    'google_gmail',
    'google_calendar',
    'google_drive',
    'google_contacts',
    'google_tasks',
    'google_places',
    // LIA's own mailbox (spec 2026-12-23): closing the type disconnects every mailbox.
    'google_lia_mailbox',
  ],
  apple: ['apple_email', 'apple_calendar', 'apple_contacts'],
  microsoft_oauth: [
    'microsoft_outlook',
    'microsoft_calendar',
    'microsoft_contacts',
    'microsoft_tasks',
    'microsoft_onedrive',
  ],
  // Platform-key Google services (global GOOGLE_API_KEY, no per-user OAuth):
  // the operator switches them on for the whole deployment.
  google_api: ['google_routes', 'google_weather', 'google_environment'],
  external: [
    'wikipedia',
    'perplexity',
    'brave_search',
    // The instance's own web search (lot 18): the operator runs it, the
    // administrator can switch it off like any keyless service.
    'searxng',
    'browser',
    // The cinema of the Media section (2026-11-26): the instance's TMDB key.
    'tmdb',
  ],
  smart_home: ['philips_hue'],
  telephony: ['elevenlabs_telephony', 'fishaudio_telephony'],
} as const;

type CategoryKey = keyof typeof ADMIN_CONNECTOR_CATEGORIES;

// Helper to safely get connector label (service names are universal, not translated)
const getConnectorLabel = (type: string): string => {
  if (isValidConnectorType(type)) {
    return CONNECTOR_LABELS[type];
  }
  return type;
};

export default function AdminConnectorsSection({ lng }: BaseSettingsProps) {
  const { t } = useTranslation(lng, 'translation');

  // Use generic API query hook
  const {
    data: configs = [],
    loading,
    setData,
  } = useApiQuery<ConnectorConfig[]>(GLOBAL_CONFIG_ENDPOINT, {
    componentName: 'AdminConnectorsSection',
    initialData: [],
  });

  // Use generic mutation hook for updates
  const { mutate: updateConfig } = useApiMutation({
    method: 'PUT',
    componentName: 'AdminConnectorsSection',
  });

  const getConfig = (connectorType: string): ConnectorConfig | undefined => {
    return configs.find(c => c.connector_type === connectorType);
  };

  const isEnabled = (connectorType: string): boolean => {
    const config = getConfig(connectorType);
    // If no config exists, assume enabled (default behavior)
    return config ? config.is_enabled : true;
  };

  const handleToggle = async (connectorType: string, currentStatus: boolean) => {
    const action = currentStatus
      ? t('settings.admin.connectors.actions.disable')
      : t('settings.admin.connectors.actions.enable');
    let disabled_reason: string | null = null;

    if (currentStatus) {
      // Disabling - ask for reason
      disabled_reason = prompt(
        t('settings.admin.connectors.disable_prompt', { name: getConnectorLabel(connectorType) })
      );
      if (!disabled_reason) return; // User cancelled
    }

    try {
      await updateConfig(`${GLOBAL_CONFIG_ENDPOINT}/${connectorType}`, {
        is_enabled: !currentStatus,
        disabled_reason,
      });

      // Optimistic update: update local state
      setData(prev => {
        if (!prev) return prev;
        const existingConfig = prev.find(c => c.connector_type === connectorType);
        if (existingConfig) {
          // Update existing config
          return prev.map(c =>
            c.connector_type === connectorType
              ? {
                  ...c,
                  is_enabled: !currentStatus,
                  disabled_reason,
                  updated_at: new Date().toISOString(),
                }
              : c
          );
        } else {
          // Add new config
          return [
            ...prev,
            {
              id: connectorType,
              connector_type: connectorType,
              is_enabled: !currentStatus,
              disabled_reason,
              updated_at: new Date().toISOString(),
            },
          ];
        }
      });
    } catch {
      toast.error(t('settings.admin.connectors.errors.toggle', { action: action.toLowerCase() }));
    }
  };

  // Loading state
  if (loading) {
    return (
      <SettingsSection
        value="admin-connectors"
        title={t('settings.admin.connectors.title')}
        description={t('settings.admin.connectors.description')}
        icon={Cable}
      >
        <ListSkeleton rows={3} label={t('settings.admin.connectors.loading')} />
      </SettingsSection>
    );
  }

  // Main content
  const content = (
    <div className="space-y-6">
      {(Object.keys(ADMIN_CONNECTOR_CATEGORIES) as CategoryKey[]).map(categoryKey => {
        const connectors = ADMIN_CONNECTOR_CATEGORIES[categoryKey];

        return (
          <div key={categoryKey}>
            <div className="mb-3">
              <h3 className="text-lg font-medium text-foreground">
                {t(`settings.admin.connectors.categories.${categoryKey}.label`)}
              </h3>
              <p className="text-xs text-muted-foreground">
                {t(`settings.admin.connectors.categories.${categoryKey}.description`)}
              </p>
            </div>
            <div className="space-y-2">
              {connectors.map(connectorType => {
                const config = getConfig(connectorType);
                const enabled = isEnabled(connectorType);

                return (
                  <div
                    key={connectorType}
                    className="flex items-center justify-between p-4 border border-border rounded-lg bg-background hover:bg-muted/50 transition-colors"
                  >
                    <div className="flex-1">
                      <div className="flex items-center gap-2">
                        <span className="font-medium text-foreground">
                          {getConnectorLabel(connectorType)}
                        </span>
                        {enabled ? (
                          <Badge variant="success">
                            {t('settings.admin.connectors.status.enabled')}
                          </Badge>
                        ) : (
                          <Badge variant="secondary">
                            {t('settings.admin.connectors.status.disabled')}
                          </Badge>
                        )}
                      </div>
                      <div className="text-sm text-muted-foreground mt-1">
                        {t(`settings.admin.connectors.connector_descriptions.${connectorType}`)}
                      </div>
                      {config?.disabled_reason && (
                        <div className="text-xs text-destructive mt-1">
                          {t('settings.admin.connectors.reason_label')} {config.disabled_reason}
                        </div>
                      )}
                    </div>
                    <Button
                      variant={enabled ? 'destructive' : 'success'}
                      size="sm"
                      onClick={() => handleToggle(connectorType, enabled)}
                      className="min-w-[100px] justify-center"
                    >
                      {enabled
                        ? t('settings.admin.connectors.actions.disable')
                        : t('settings.admin.connectors.actions.enable')}
                    </Button>
                  </div>
                );
              })}
            </div>
          </div>
        );
      })}
    </div>
  );

  return (
    <SettingsSection
      value="admin-connectors"
      title={t('settings.admin.connectors.title')}
      description={t('settings.admin.connectors.description')}
      icon={Cable}
    >
      {content}
    </SettingsSection>
  );
}
