'use client';

import * as React from 'react';
import { Bell, BellRing, ListChecks, Smartphone, Monitor, Trash2 } from '@/lib/icons';
import { FormSection } from '@/components/ui/form-section';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { InfoBox } from '@/components/ui/info-box';
import { LoadingSpinner } from '@/components/ui/loading-spinner';
import { Switch } from '@/components/ui/switch';
import { Label } from '@/components/ui/label';
import { useTranslation } from '@/i18n/client';
import { type Language } from '@/i18n/settings';
import { SettingsSection } from '@/components/settings/SettingsSection';
import { useFCMToken } from '@/hooks/useFCMToken';
import { useAuth } from '@/hooks/useAuth';
import { useApplicationAccountLifetime } from '@/hooks/useApplicationAccountLifetime';
import { focusKeyProps, useFocusKeeper } from '@/hooks/useFocusKeeper';
import { NotificationPrompt } from '@/components/notifications/NotificationPrompt';
import { NtfySettings } from '@/components/settings/ntfy/NtfySettings';
import { NotificationEventSettings } from '@/components/settings/NotificationEventSettings';
import { toast } from 'sonner';
import { getDeviceType } from '@/lib/firebase';
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from '@/components/ui/alert-dialog';

interface NotificationSettingsProps {
  lng: Language;
}

/**
 * Icon for device type
 */
function DeviceIcon({ type }: { type: string }) {
  switch (type) {
    case 'ios':
    case 'android':
      return <Smartphone className="h-4 w-4" />;
    default:
      return <Monitor className="h-4 w-4" />;
  }
}

export function NotificationSettings({ lng }: NotificationSettingsProps) {
  const { user } = useAuth();
  return (
    <AccountNotificationSettings key={user?.id ?? 'signed-out'} ownerId={user?.id} lng={lng} />
  );
}

function AccountNotificationSettings({
  lng,
  ownerId,
}: NotificationSettingsProps & { ownerId: string | undefined }) {
  const { t } = useTranslation(lng);
  const { isCurrent } = useApplicationAccountLifetime(ownerId);
  const {
    permissionStatus,
    isSupported,
    isConfigured,
    isLoading,
    registeredTokens,
    unregisterToken,
    refreshTokens,
  } = useFCMToken();

  const [showPrompt, setShowPrompt] = React.useState(false);
  const [deletingTokenId, setDeletingTokenId] = React.useState<string | null>(null);
  const [showDisableConfirm, setShowDisableConfirm] = React.useState(false);
  // A removed device's row leaves holding the focus its confirmation gave back: the keyboard
  // goes to the next device's Remove, else to the section's first control (its switch).
  const contentRef = React.useRef<HTMLDivElement>(null);
  useFocusKeeper(contentRef, { fallbacks: () => [contentRef.current] });

  // Find current device token
  const currentDeviceType = typeof window !== 'undefined' ? getDeviceType() : 'web';
  const currentDeviceToken = registeredTokens.find(
    t => t.device_type === currentDeviceType && t.is_active
  );

  // Handle token deletion
  const handleDeleteToken = async (tokenId: string) => {
    if (!isCurrent()) return;
    setDeletingTokenId(tokenId);
    try {
      await unregisterToken(tokenId);
      if (!isCurrent()) return;
      toast.success(t('settings.notifications.device_removed'));
    } catch {
      if (isCurrent()) toast.error(t('settings.notifications.device_remove_error'));
    } finally {
      if (isCurrent()) setDeletingTokenId(null);
    }
  };

  // Handle disabling notifications for current device
  const handleDisableCurrentDevice = async () => {
    if (!currentDeviceToken || !isCurrent()) return;

    setDeletingTokenId(currentDeviceToken.id);
    try {
      await unregisterToken(currentDeviceToken.id);
      if (!isCurrent()) return;
      toast.success(t('settings.notifications.disabled_success'));
    } catch {
      if (isCurrent()) toast.error(t('settings.notifications.device_remove_error'));
    } finally {
      if (isCurrent()) {
        setDeletingTokenId(null);
        setShowDisableConfirm(false);
      }
    }
  };

  // Handle successful permission grant
  const handlePermissionSuccess = () => {
    refreshTokens();
  };

  return (
    <>
      <SettingsSection
        value="notifications"
        title={t('settings.notifications.title')}
        description={t('settings.notifications.description')}
        icon={Bell}
      >
        {/* Three panels (owner request 2026-12-07): where the pushes go — this device and the
            registered ones, ntfy — then what reaches the person for each event (ADR-406). */}
        <div ref={contentRef} className="space-y-4">
          <FormSection
            surface="nested"
            icon={Smartphone}
            title={t('settings.notifications.registered_devices')}
          >
            {/* Status Section - Switch toggle */}
            <div className="flex items-center justify-between rounded-lg border bg-card p-3">
              <div className="flex-1">
                <Label
                  htmlFor="notifications-switch"
                  className="text-sm font-medium cursor-pointer"
                >
                  {t('settings.notifications.enable_notifications')}
                </Label>
                <p className="text-xs text-muted-foreground">
                  {t('settings.notifications.enable_description')}
                </p>
              </div>
              <Switch
                id="notifications-switch"
                checked={
                  isSupported &&
                  isConfigured &&
                  permissionStatus === 'granted' &&
                  !!currentDeviceToken
                }
                onCheckedChange={checked => {
                  if (checked) {
                    // Enable: show permission prompt
                    setShowPrompt(true);
                  } else if (currentDeviceToken) {
                    // Disable: show confirmation
                    setShowDisableConfirm(true);
                  }
                }}
                busy={
                  isLoading || (!!currentDeviceToken && deletingTokenId === currentDeviceToken.id)
                }
                disabled={!isSupported || !isConfigured || permissionStatus === 'denied'}
              />
            </div>

            {/* Not configured warning */}
            {isSupported && !isConfigured && (
              <div className="rounded-lg border border-warning/20 bg-warning/10 p-4">
                <p className="text-sm text-warning">
                  {t('settings.notifications.not_configured_admin')}
                </p>
              </div>
            )}

            {/* Permission denied help */}
            {permissionStatus === 'denied' && (
              <InfoBox variant="error" className="p-4">
                <p className="text-sm text-destructive">
                  {t('settings.notifications.permission_denied_help')}
                </p>
              </InfoBox>
            )}

            {/* Registered Devices: the panel's title names them. */}
            {permissionStatus === 'granted' && registeredTokens.length > 0 && (
              <div className="space-y-3">
                <div className="space-y-2">
                  {registeredTokens.map(token => (
                    <div
                      key={token.id}
                      className="flex items-center justify-between rounded-lg border bg-card p-3"
                    >
                      <div className="flex items-center gap-3">
                        <div className="rounded-lg bg-background p-2">
                          <DeviceIcon type={token.device_type} />
                        </div>
                        <div>
                          <p className="text-sm font-medium">
                            {token.device_name ||
                              t(`settings.notifications.device_${token.device_type}`)}
                          </p>
                          <p className="text-xs text-muted-foreground">
                            {token.is_active
                              ? t('settings.notifications.device_active')
                              : t('settings.notifications.device_inactive')}
                          </p>
                        </div>
                      </div>

                      <AlertDialog>
                        <AlertDialogTrigger asChild>
                          {/* Busy, never disabled, while its device is removed: the closing
                            confirmation hands the focus back to this trigger. */}
                          <Button
                            variant="ghost"
                            size="icon"
                            aria-label={t('settings.notifications.remove_device_title')}
                            isLoading={deletingTokenId === token.id}
                            {...focusKeyProps('remove-device', token.id)}
                          >
                            <Trash2 className="h-4 w-4 text-destructive" />
                          </Button>
                        </AlertDialogTrigger>
                        <AlertDialogContent>
                          <AlertDialogHeader>
                            <AlertDialogTitle>
                              {t('settings.notifications.remove_device_title')}
                            </AlertDialogTitle>
                            <AlertDialogDescription>
                              {t('settings.notifications.remove_device_description')}
                            </AlertDialogDescription>
                          </AlertDialogHeader>
                          <AlertDialogFooter>
                            <AlertDialogCancel>{t('common.cancel')}</AlertDialogCancel>
                            <AlertDialogAction onClick={() => handleDeleteToken(token.id)}>
                              {t('common.delete')}
                            </AlertDialogAction>
                          </AlertDialogFooter>
                        </AlertDialogContent>
                      </AlertDialog>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* No devices registered */}
            {permissionStatus === 'granted' && registeredTokens.length === 0 && !isLoading && (
              <EmptyState icon={Smartphone} description={t('settings.notifications.no_devices')} />
            )}

            {/* Loading state */}
            {isLoading && (
              <div className="flex items-center justify-center p-4">
                <LoadingSpinner size="lg" spinnerColor="muted" />
              </div>
            )}
          </FormSection>

          {/* ntfy: the same notifications, through an app that needs no Google services (ADR-391) */}
          <FormSection
            surface="nested"
            icon={BellRing}
            title={t('settings.notifications.ntfy.title')}
          >
            <NtfySettings lng={lng} />
          </FormSection>

          {/* What reaches the person for each event: push, toast, banner (ADR-406). */}
          <FormSection surface="nested" icon={ListChecks} title={t('notifications.grid.title')}>
            <NotificationEventSettings lng={lng} />
          </FormSection>
        </div>
      </SettingsSection>

      {/* Notification Permission Dialog */}
      <NotificationPrompt
        lng={lng}
        open={showPrompt}
        onOpenChange={setShowPrompt}
        onSuccess={handlePermissionSuccess}
      />

      {/* Disable Notifications Confirmation Dialog */}
      <AlertDialog open={showDisableConfirm} onOpenChange={setShowDisableConfirm}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t('settings.notifications.disable_title')}</AlertDialogTitle>
            <AlertDialogDescription>
              {t('settings.notifications.disable_description')}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t('common.cancel')}</AlertDialogCancel>
            <AlertDialogAction onClick={handleDisableCurrentDevice}>
              {t('settings.notifications.disable_confirm')}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}
