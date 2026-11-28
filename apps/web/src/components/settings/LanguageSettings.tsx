'use client';

import { useHydrated } from '@/hooks/useHydrated';

import { useState, useEffect } from 'react';
import { useAuth } from '@/hooks/useAuth';
import { useApiMutation } from '@/hooks/useApiMutation';
import { Languages, Info } from '@/lib/icons';
import { InfoBox } from '@/components/ui/info-box';
import { ListSkeleton } from '@/components/ui/skeleton';
import { OptionCard } from '@/components/ui/option-card';
import { Label } from '@/components/ui/label';
import { LanguageFlag } from '@/components/icons/LanguageFlag';
import { useTranslation } from '@/i18n/client';
import { type Language, languages, languageNames, setLocaleCookie } from '@/i18n/settings';
import { switchLanguageInPath } from '@/utils/i18n-path-utils';
import { toast } from 'sonner';
import { logger } from '@/lib/logger';
import { type User } from '@/lib/auth';
import { useRouter } from 'next/navigation';
import {
  frontendToBackendLocale,
  backendToFrontendLocale,
  getBrowserLanguageForBackend,
} from '@/utils/locale-mapping';
import { SettingsSection } from '@/components/settings/SettingsSection';
import type { BaseSettingsProps } from '@/types/settings';

function useSelectedLanguage(lng: Language, language: string | null | undefined) {
  const [selected, setSelected] = useState<Language>(() =>
    language ? backendToFrontendLocale(language) : lng
  );
  const [source, setSource] = useState({ lng, language });
  if (source.lng !== lng || source.language !== language) {
    setSource({ lng, language });
    if (source.language !== language && language) setSelected(backendToFrontendLocale(language));
    else if (source.lng !== lng) setSelected(lng);
  }
  return [selected, setSelected] as const;
}

export function LanguageSettings({ lng }: BaseSettingsProps) {
  const { user, refreshUser } = useAuth();
  const { t } = useTranslation(lng);
  const router = useRouter();
  const mounted = useHydrated();
  const browserLanguage = mounted ? getBrowserLanguageForBackend() : null;
  const [selectedLanguage, setSelectedLanguage] = useSelectedLanguage(lng, user?.language);

  // Detect browser language on mount (once)
  useEffect(() => {
    const detected = getBrowserLanguageForBackend();

    logger.info('LanguageSettings mounted', {
      component: 'LanguageSettings',
      userId: user?.id,
      userLanguage: user?.language,
      browserLanguage: detected,
      urlLanguage: lng,
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []); // Intentionally run only on mount - user/lng captured in closure for logging only

  // Mutation hook for updating language
  const { mutate: updateLanguage, loading: updating } = useApiMutation<{ language: string }, User>({
    method: 'PATCH',
    componentName: 'LanguageSettings',
    onSuccess: async updatedUser => {
      toast.success(t('settings.language.update_success'));

      if (updatedUser.language) {
        const frontendLocale = backendToFrontendLocale(updatedUser.language);
        setSelectedLanguage(frontendLocale);

        // Update locale cookie for next-i18n-router
        setLocaleCookie(frontendLocale);

        // Navigate to the same page with new language
        const pathname = window.location.pathname;
        const newPathname = switchLanguageInPath(pathname, frontendLocale);

        // Only navigate if the path changed
        if (newPathname !== pathname) {
          router.push(`${newPathname}${window.location.search}${window.location.hash}`);
        }
      }

      logger.info('Language updated successfully', {
        component: 'LanguageSettings',
        old_language: user?.language,
        new_language: updatedUser.language,
      });

      // The PATCH already confirmed this value. A presentation refresh must
      // neither hide that success nor leave an unhandled callback rejection.
      try {
        await refreshUser?.();
      } catch (error) {
        logger.error(
          'Failed to refresh account after saving language',
          error instanceof Error ? error : new Error(String(error)),
          { component: 'LanguageSettings' }
        );
      }
    },
    onError: error => {
      toast.error(t('settings.language.update_error'));
      logger.error('Failed to update language', error, { component: 'LanguageSettings' });
    },
  });

  const handleLanguageChange = async (frontendLang: Language) => {
    if (!user?.id) {
      logger.warn('Cannot update language: no user ID', { component: 'LanguageSettings' });
      return;
    }

    // Don't update if already the same language
    if (frontendLang === selectedLanguage) {
      logger.info('Language already set to this value', {
        component: 'LanguageSettings',
        language: frontendLang,
      });
      return;
    }

    // Convert frontend locale to backend language code
    const backendLanguage = frontendToBackendLocale(frontendLang);

    logger.info('Updating language', {
      component: 'LanguageSettings',
      userId: user.id,
      oldLanguage: user.language,
      newLanguage: backendLanguage,
      frontendLocale: frontendLang,
    });

    // Call API to update in database
    await updateLanguage(`/users/${user.id}`, { language: backendLanguage });
  };

  if (!user) return null;

  // Use selectedLanguage (initialized from URL lng), no fallback to 'fr'
  const currentLanguage = selectedLanguage;
  const browserLanguageFrontend = browserLanguage ? backendToFrontendLocale(browserLanguage) : null;
  const isBrowserDetected = browserLanguageFrontend === currentLanguage;

  const content = (
    <div className="space-y-4">
      {!mounted ? (
        <ListSkeleton rows={4} label={t('common.loading')} />
      ) : (
        <>
          {/* Current language display */}
          {currentLanguage && (
            <div className="rounded-lg border border-primary/20 bg-primary/5 p-4 space-y-2">
              <div className="flex items-start justify-between gap-4">
                <div className="flex-1 space-y-1">
                  <Label className="text-sm font-medium">{t('settings.language.current')}</Label>
                  <p className="text-base font-semibold text-primary flex items-center gap-2">
                    <LanguageFlag language={currentLanguage} />
                    <span>{languageNames[currentLanguage].native}</span>
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {languageNames[currentLanguage].english}
                  </p>
                </div>
                {isBrowserDetected && (
                  <div className="rounded-lg bg-success/10 px-2 py-1 text-xs text-success">
                    {t('settings.language.browser_match')}
                  </div>
                )}
              </div>
            </div>
          )}

          {/* Browser language suggestion */}
          {browserLanguageFrontend && browserLanguageFrontend !== currentLanguage && (
            <div className="rounded-lg border border-primary/20 bg-primary/5 p-3 space-y-2">
              <div className="flex items-start gap-2">
                <Info className="h-4 w-4 text-primary mt-0.5 shrink-0" />
                <div className="flex-1 space-y-2">
                  <p className="text-sm text-foreground">
                    {t('settings.language.browser_suggestion')}
                  </p>
                  <button
                    type="button"
                    onClick={() => {
                      if (!updating) void handleLanguageChange(browserLanguageFrontend);
                    }}
                    aria-disabled={updating}
                    className="inline-flex items-center gap-1.5 text-sm font-medium text-primary hover:underline disabled:opacity-50"
                  >
                    {/* The spaces join the name; the flag is decorative and out of it. */}
                    {t('settings.language.use_browser')}{' '}
                    <LanguageFlag language={browserLanguageFrontend} />{' '}
                    <span>({languageNames[browserLanguageFrontend].native})</span>
                  </button>
                </div>
              </div>
            </div>
          )}

          {/* Language list */}
          <div className="space-y-2">
            <Label>{t('settings.language.available_languages')}</Label>
            <div className="grid gap-2">
              {languages.map(language => {
                const isSelected = language === currentLanguage;
                const { native, english } = languageNames[language];

                return (
                  <OptionCard
                    key={language}
                    // The guard — not `disabled` — is what stops the re-select.
                    // Disabling the button the click just landed on blurs it
                    // (the browser drops a disabled control from the tab order),
                    // so a keyboard user is thrown back to <body> and loses
                    // their place. `aria-current` states the selection instead,
                    // and the option stays focusable and reachable.
                    onClick={() => {
                      if (updating || isSelected) return;
                      handleLanguageChange(language);
                    }}
                    aria-disabled={updating}
                    selected={isSelected}
                    announce="current"
                    icon={<LanguageFlag language={language} />}
                    title={native}
                    description={english}
                  />
                );
              })}
            </div>
          </div>

          {/* Info note */}
          <InfoBox>
            <p className="text-xs text-muted-foreground">{t('settings.language.info_note')}</p>
          </InfoBox>
        </>
      )}
    </div>
  );

  return (
    <SettingsSection
      value="language"
      title={t('settings.language.title')}
      description={t('settings.language.description')}
      icon={Languages}
    >
      {content}
    </SettingsSection>
  );
}
