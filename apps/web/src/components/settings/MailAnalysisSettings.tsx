'use client';

/**
 * The inbox analysis in the settings (L10c, 2026-11-25): the same switches as the panel's
 * dialog above the Tools' mailbox — ONE form behind two doors (`AnalysisSettingsForm`) —, read
 * without opening the mailbox (`useMailAnalysisSettings`).
 *
 * The section shows the person's RECORD whatever the operator's switch says (ADR-280): turning
 * the analysis off is always possible; turning it on while the instance does not offer it is
 * refused, said in the Tools' words, and the section says why beforehand. Absent where the
 * deployment mounts no analysis. The mails themselves are read where they are shown: a link
 * opens the Tools' mailbox.
 */

import { AnalysisSettingsForm } from '@/components/workbench/mail/analysis/AnalysisSettingsForm';
import { SettingsSection } from '@/components/settings/SettingsSection';
import { RetryButton } from '@/components/ui/retry-button';
import { Skeleton } from '@/components/ui/skeleton';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useAuth } from '@/hooks/useAuth';
import {
  useMailAnalysisSettings,
  type MailAnalysisSettingsState,
} from '@/hooks/useMailAnalysisSettings';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { capabilityMounted } from '@/lib/capability-availability';
import { ArrowUpRight, ScanSearch } from '@/lib/icons';
import { toolHref } from '@/lib/workbench/search';
import type { BaseSettingsProps } from '@/types/settings';
import type { MailAnalysisSettings as Switches } from '@/types/mail-analysis';

function MailAnalysisBody({
  lng,
  switches,
  state,
}: {
  lng: Language;
  switches: Switches;
  state: MailAnalysisSettingsState;
}) {
  const { t } = useTranslation(lng);
  return (
    <div className="space-y-5" aria-busy={state.refreshing || undefined}>
      {!switches.available && (
        <p className="text-sm text-muted-foreground">{t('workbench.mail.analysis.unavailable')}</p>
      )}
      <AnalysisSettingsForm
        lng={lng}
        switches={{
          enabled: switches.enabled,
          attachmentText: switches.attachment_text_enabled,
          switching: state.switching,
          setEnabled: state.setEnabled,
          setAttachmentText: state.setAttachmentText,
        }}
      />
      <a
        href={toolHref('mail', lng)}
        className="inline-flex items-center gap-1.5 text-sm font-medium text-primary hover:underline"
      >
        {t('settings.mail_analysis.open')}
        <ArrowUpRight className="size-4" aria-hidden="true" />
      </a>
    </div>
  );
}

function AccountMailAnalysisSettings({ lng }: BaseSettingsProps) {
  const { t } = useTranslation(lng);
  const { config } = useAppConfig();
  const mounted = capabilityMounted(config, 'mail_analysis');
  const state = useMailAnalysisSettings(mounted);
  if (!mounted) return null;
  let body;
  if (state.settings) {
    body = <MailAnalysisBody lng={lng} switches={state.settings} state={state} />;
  } else if (state.error) {
    body = (
      <div className="flex items-center gap-3">
        <p className="text-sm text-muted-foreground">{t('common.error')}</p>
        <RetryButton
          type="button"
          size="sm"
          busy={state.reading}
          onRetry={() => void state.retry()}
        >
          {t('common.retry')}
        </RetryButton>
      </div>
    );
  } else {
    body = <Skeleton className="h-40 w-full" label={t('workbench.mail.analysis.loading')} />;
  }
  return (
    <SettingsSection
      value="mail-analysis"
      title={t('workbench.mail.analysis.title')}
      description={t('settings.mail_analysis.description')}
      icon={ScanSearch}
    >
      {body}
    </SettingsSection>
  );
}

export function MailAnalysisSettings({ lng }: BaseSettingsProps) {
  const { user } = useAuth();
  return user ? <AccountMailAnalysisSettings key={user.id} lng={lng} /> : null;
}
