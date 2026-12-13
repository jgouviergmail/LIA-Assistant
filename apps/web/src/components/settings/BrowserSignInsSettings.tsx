'use client';

/**
 * The sites where LIA stays signed in (ADR-403): the sign-ins the person chose to keep when
 * they took the wheel of the browser. A RECORD, shown whenever the browser is mounted: each
 * site, when it was kept, when it was last used and until when; any one forgotten at once.
 */

import { toast } from 'sonner';
import { KeyRound, Trash2 } from '@/lib/icons';
import { SettingsSection } from '@/components/settings/SettingsSection';
import { RetryButton } from '@/components/ui/retry-button';
import { RowActions } from '@/components/ui/row-actions';
import { useAppConfig } from '@/hooks/useAppConfig';
import { browserMounted } from '@/lib/browser/availability';
import { useKeptSignIns } from '@/hooks/useKeptSignIns';
import { useTranslation } from '@/i18n/client';
import { formatInstant } from '@/lib/format-instant';
import type { BaseSettingsProps } from '@/types/settings';
import type { KeptSignIn } from '@/lib/browser-takeover';

const PREFIX = 'settings.browser_sign_ins';

export function BrowserSignInsSettings({ lng }: BaseSettingsProps) {
  const { t } = useTranslation(lng);
  const { config } = useAppConfig();
  const mounted = browserMounted(config);
  const kept = useKeptSignIns(mounted);

  if (!mounted) return null;

  const forget = async (signIn: KeptSignIn) => {
    if (!(await kept.forget(signIn.id))) toast.error(t(`${PREFIX}.forget_failed`));
  };

  return (
    <SettingsSection
      value="browser-sign-ins"
      title={t('settings.browser_sign_ins.title')}
      description={t('settings.browser_sign_ins.description')}
      icon={KeyRound}
    >
      {kept.loadError ? (
        <div className="flex items-center gap-3">
          <p className="text-sm text-muted-foreground">{t('common.error')}</p>
          <RetryButton
            variant="link"
            className="h-auto p-0 pr-3"
            busy={kept.loading || kept.refreshing}
            onRetry={kept.refetch}
          >
            {t('common.retry')}
          </RetryButton>
        </div>
      ) : kept.signIns.length === 0 ? (
        <p className="text-sm text-muted-foreground" aria-busy={kept.loading}>
          {kept.loading ? t('common.loading') : t(`${PREFIX}.empty`)}
        </p>
      ) : (
        <ul className="divide-y rounded-lg border" aria-busy={kept.refreshing}>
          {kept.signIns.map(signIn => (
            <li key={signIn.id} className="flex items-center gap-3 px-3 py-2">
              <div className="min-w-0 flex-1">
                <p className="break-words text-sm font-medium">{signIn.site}</p>
                <p className="text-xs text-muted-foreground">
                  {signIn.last_used_at
                    ? t(`${PREFIX}.last_used`, { date: formatInstant(signIn.last_used_at, lng) })
                    : t(`${PREFIX}.never_used`)}
                  {' · '}
                  {t(`${PREFIX}.until`, { date: formatInstant(signIn.expires_at, lng) })}
                </p>
              </div>
              <RowActions
                menuLabel={t(`${PREFIX}.row_menu`, { site: signIn.site })}
                actions={[
                  {
                    key: 'forget',
                    label: t(`${PREFIX}.forget`, { site: signIn.site }),
                    icon: Trash2,
                    tone: 'destructive',
                    onSelect: () => void forget(signIn),
                  },
                ]}
              />
            </li>
          ))}
        </ul>
      )}
    </SettingsSection>
  );
}
