'use client';
import { BarChart3, Bot, MessageSquareText, RefreshCw } from '@/lib/icons';
import { useAuth } from '@/hooks/useAuth';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useSmsSettings } from '@/hooks/useSmsSettings';
import { useSmsManagement } from '@/hooks/useSmsManagement';
import { useSmsPreferenceUpdate } from '@/hooks/useSmsPreferenceUpdate';
import { formatFileSize } from '@/lib/format';
import { smsAvailable, smsSendingAvailable } from '@/lib/sms/availability';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { SettingsSection } from '@/components/settings/SettingsSection';
import { SmsSendingSettings } from '@/components/settings/SmsSendingSettings';
import { Disclosure } from '@/components/ui/disclosure';
import { ListSkeleton } from '@/components/ui/skeleton';
import { Button } from '@/components/ui/button';
import { Switch } from '@/components/ui/switch';
import { Label } from '@/components/ui/label';
import { SmsTokenSettings } from '@/components/sms/SmsTokenSettings';
import { SmsConfirmation } from '@/components/sms/SmsConfirmation';
import type { SmsPreferences, SmsSettings as SmsSettingsView } from '@/types/sms';
import { cn } from '@/lib/utils';

export function SmsSettings({ lng }: { lng: Language }) {
  const { config } = useAppConfig();
  const { user } = useAuth();
  if (!smsAvailable(config)) return null;
  return (
    <AccountSmsSettings
      key={user?.id ?? 'signed-out'}
      lng={lng}
      sendingOffered={smsSendingAvailable(config)}
    />
  );
}
/**
 * How SMS reach LIA — the push, the ingestion tokens, the assistant's access, the
 * statistics. The SMS themselves (consult, block a sender, erase) are the
 * « SMS » page's (`SmsWorkspace`), behind the header's « SMS ».
 */
function AccountSmsSettings({ lng, sendingOffered }: { lng: Language; sendingOffered: boolean }) {
  const { t } = useTranslation(lng, 'translation');
  const data = useSmsSettings();
  const actions = useSmsManagement();
  const preferenceUpdate = useSmsPreferenceUpdate(data.settings);
  const busy = actions.busy || preferenceUpdate.saving;
  const settings = data.settings.data;
  const fields: { field: keyof SmsPreferences; label: string; hint?: string }[] = [
    { field: 'ingestion_enabled', label: t('sms.ingestion') },
    { field: 'assistant_enabled', label: t('sms.assistant'), hint: t('sms.assistant_hint') },
  ];
  const save = (field: keyof SmsPreferences, value: boolean) => {
    if (!busy) void preferenceUpdate.updatePreference(field, value);
  };
  return (
    <SettingsSection
      value="sms"
      title={t('sms.settings_title')}
      description={t('sms.description')}
      icon={MessageSquareText}
    >
      <div
        className="min-w-0 space-y-2"
        aria-busy={data.settings.loading || data.settings.refreshing || busy}
      >
        {(data.settings.error || data.tokens.error || actions.error || preferenceUpdate.error) && (
          <p role="alert" className="text-sm text-destructive">
            {t('sms.unavailable')}
          </p>
        )}
        {actions.uncertain && (
          <p role="alert" className="text-sm text-destructive">
            {t('sms.unknown_result')}
          </p>
        )}
        {!settings && data.settings.loading && (
          <ListSkeleton rows={3} label={t('common.loading')} />
        )}
        {settings && (
          <>
            {/* The page's own switch, unfolded at its head like « Activer les
                notifications proactives » on the notifications page: a fold
                around one switch only hid it (owner request 2026-10-21). */}
            <div className="flex items-center justify-between gap-4 pb-4">
              <div className="min-w-0 space-y-0.5">
                <Label htmlFor="sms-push_enabled" className="text-sm font-medium">
                  {t('sms.push')}
                </Label>
                <p id="sms-push_enabled-hint" className="text-xs text-muted-foreground">
                  {t('sms.push_hint')}
                </p>
              </div>
              <Switch
                id="sms-push_enabled"
                aria-describedby="sms-push_enabled-hint"
                checked={settings.preferences.push_enabled}
                aria-disabled={busy}
                onCheckedChange={value => save('push_enabled', value)}
              />
            </div>
            {/* Sending SMS through the iPhone (spec 2026-11-18): after the push switch. */}
            <SmsSendingSettings lng={lng} />
            <SmsTokenSettings data={data} actions={actions} />
            <Disclosure icon={Bot} title={t('sms.assistant')} surface="nested">
              <div className="space-y-3 pt-2">
                {fields.map(({ field, label, hint }) => (
                  <div
                    key={field}
                    className="flex min-w-0 items-center justify-between gap-4 rounded-lg border bg-card p-3"
                  >
                    <div className="min-w-0 space-y-1">
                      <Label htmlFor={`sms-${field}`}>{label}</Label>
                      {hint && (
                        <p id={`sms-${field}-hint`} className="text-xs text-muted-foreground">
                          {hint}
                        </p>
                      )}
                    </div>
                    <Switch
                      id={`sms-${field}`}
                      aria-describedby={hint ? `sms-${field}-hint` : undefined}
                      checked={settings.preferences[field]}
                      aria-disabled={busy}
                      onCheckedChange={value => save(field, value)}
                    />
                  </div>
                ))}
                <p className="text-xs text-muted-foreground">{t('sms.filter_hint')}</p>
              </div>
            </Disclosure>
            <SmsStatistics lng={lng} settings={settings} sendingOffered={sendingOffered} />
          </>
        )}
        <Button
          variant="outline"
          onClick={() => {
            void data.refresh().catch(() => {});
          }}
        >
          <RefreshCw
            className={cn(
              'h-4 w-4',
              (data.settings.loading || data.settings.refreshing) && 'motion-safe:animate-spin'
            )}
            aria-hidden="true"
          />
          {t('common.refresh')}
        </Button>
        <SmsConfirmation actions={actions} />
      </div>
    </SettingsSection>
  );
}
/**
 * What arrived and what LIA handed over, counted apart (owner, 2026-11-19). The quota is the
 * whole archive's, a sent SMS included; the push deliveries are the received SMS'.
 */
function SmsStatistics({
  lng,
  settings,
  sendingOffered,
}: {
  lng: Language;
  settings: SmsSettingsView;
  sendingOffered: boolean;
}) {
  const { t } = useTranslation(lng, 'translation');
  const sent = settings.sent;
  return (
    <Disclosure icon={BarChart3} title={t('sms.stats_title')} defaultOpen surface="nested">
      <div className="space-y-2 pt-2 text-sm">
        <p className="font-medium">{t('sms.usage', { count: settings.usage.message_count })}</p>
        {/* A sent SMS stays in the record once sending is switched off; with sending never
            offered and nothing sent, the page says nothing of it. */}
        {sent && (sendingOffered || sent.total > 0) && (
          <p className="font-medium">{t('sms.sent_count', { count: sent.total })}</p>
        )}
        {sent && sent.total > 0 && (
          <p>
            {t('sms.sent_outcomes', {
              emailed: sent.emailed,
              failed: sent.failed,
              unknown: sent.unknown,
              in_progress: sent.in_progress,
            })}
          </p>
        )}
        <p>
          {t('sms.quota', {
            used: formatFileSize(settings.usage.logical_bytes, lng),
            max: formatFileSize(settings.usage.max_logical_bytes, lng),
          })}
        </p>
        <p>
          {t('sms.receipts', {
            count: settings.usage.receipt_count,
            max: settings.usage.max_receipts,
          })}
        </p>
        <p>
          {t('sms.deliveries', {
            ...settings.device_deliveries,
            pending: settings.device_deliveries.pending + settings.device_deliveries.sending,
          })}
        </p>
      </div>
    </Disclosure>
  );
}
