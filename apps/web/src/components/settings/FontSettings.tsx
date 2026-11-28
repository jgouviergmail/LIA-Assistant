'use client';

import { useSyncExternalStore } from 'react';
import { useFontFamily, type FontFamilyName } from '@/lib/font-context';
import { FONT_DEFINITIONS } from '@/constants/fonts';
import { Type } from '@/lib/icons';
import { InfoBox } from '@/components/ui/info-box';
import { ListSkeleton } from '@/components/ui/skeleton';
import { OptionCard } from '@/components/ui/option-card';
import { useTranslation } from '@/i18n/client';
import { type Language } from '@/i18n/settings';
import { SettingsSection } from '@/components/settings/SettingsSection';
import { useAuth } from '@/hooks/useAuth';
import { useApiMutation } from '@/hooks/useApiMutation';
import type { User } from '@/lib/auth';

interface FontSettingsProps {
  lng: Language;
}

const hydrationSubscribe = () => () => {};

export function FontSettings({ lng }: FontSettingsProps) {
  const { fontFamily, setFontFamily } = useFontFamily();
  // The provider reads the stored font client-side only: the choices render
  // after hydration, never in the server's markup with the default selected.
  const mounted = useSyncExternalStore(
    hydrationSubscribe,
    () => true,
    () => false
  );
  const { t } = useTranslation(lng);
  const { user, refreshUser } = useAuth();

  // API mutation to save font preference
  const { mutate: updateFont } = useApiMutation<{ font_family: string }, User>({
    method: 'PATCH',
    componentName: 'FontSettings',
    onSuccess: async () => {
      await refreshUser?.();
    },
  });

  const handleFontChange = async (fontName: FontFamilyName) => {
    // Update local state immediately for responsive UI
    setFontFamily(fontName);

    // Save to backend if user is authenticated
    if (user?.id) {
      await updateFont(`/users/${user.id}`, { font_family: fontName });
    }
  };

  const content = (
    <div className="space-y-4">
      {!mounted ? (
        <ListSkeleton rows={4} label={t('common.loading')} />
      ) : (
        <>
          <div className="grid gap-3">
            {FONT_DEFINITIONS.map(fontOption => {
              const isSelected = fontFamily === fontOption.name;

              return (
                <OptionCard
                  key={fontOption.name}
                  selected={isSelected}
                  onClick={() => handleFontChange(fontOption.name)}
                  aria-label={t(`settings.font.fonts.${fontOption.name}.label`)}
                  icon={
                    <span
                      className="w-8 text-center text-base font-medium"
                      style={{ fontFamily: fontOption.fontFamily }}
                    >
                      Aa
                    </span>
                  }
                  title={t(`settings.font.fonts.${fontOption.name}.label`)}
                  description={t(`settings.font.fonts.${fontOption.name}.description`)}
                  detail={
                    <span
                      className="text-sm text-foreground/80"
                      style={{ fontFamily: fontOption.fontFamily }}
                    >
                      {t('settings.font.sample_text')}
                    </span>
                  }
                />
              );
            })}
          </div>

          <InfoBox>
            <p className="text-xs text-muted-foreground">{t('settings.font.info_note')}</p>
          </InfoBox>
        </>
      )}
    </div>
  );

  return (
    <SettingsSection
      value="font"
      title={t('settings.font.title')}
      description={t('settings.font.description')}
      icon={Type}
    >
      {content}
    </SettingsSection>
  );
}
