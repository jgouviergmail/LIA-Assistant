'use client';

import { useHydrated } from '@/hooks/useHydrated';

import { useEffect } from 'react';
import { useTheme } from 'next-themes';
import { toast } from 'sonner';
import { useColorTheme } from '@/lib/theme-context';
import { Palette } from '@/lib/icons';
import { InfoBox } from '@/components/ui/info-box';
import { ListSkeleton } from '@/components/ui/skeleton';
import { OptionCard } from '@/components/ui/option-card';
import { useTranslation } from '@/i18n/client';
import { type Language } from '@/i18n/settings';
import { SettingsSection } from '@/components/settings/SettingsSection';
import { DisplayModeSelector } from '@/components/settings/DisplayModeSelector';
import { IconStyleSelector } from '@/components/settings/IconStyleSelector';
import { useAuth } from '@/hooks/useAuth';
import { useColorThemeChoice } from '@/hooks/useColorThemeChoice';
import { COLOR_THEME_SWATCHES, COLOR_THEMES, type ColorThemeName } from '@/lib/color-themes';

interface ThemeSelectorProps {
  lng: Language;
}

export function ThemeSelector({ lng }: ThemeSelectorProps) {
  const { resolvedTheme } = useTheme();
  const { colorTheme, setColorTheme } = useColorTheme();
  const mounted = useHydrated();
  const { t } = useTranslation(lng);
  const { user } = useAuth();
  // The act of choosing a colour (screen, account, profile) is one door, shared with the tour.
  const { choose } = useColorThemeChoice();

  // Sync theme from user on mount (if user has a saved theme)
  // Intentionally excludes colorTheme/setColorTheme to avoid re-triggering on local changes
  // This is a one-way sync: user preference → local state (not bidirectional)
  useEffect(() => {
    if (user?.color_theme && user.color_theme !== colorTheme) {
      setColorTheme(user.color_theme as ColorThemeName);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.color_theme]);

  // Avoid flash during loading

  const isDarkMode = resolvedTheme === 'dark';

  const pick = async (name: ColorThemeName) => {
    try {
      await choose(name);
    } catch {
      // The colour is on screen and the account did not take it: the next page load would undo
      // it without a word. Said in the words the display mode beside it uses for the same failure.
      toast.error(t('settings.theme.save_error'));
    }
  };

  const content = (
    <div className="space-y-4">
      {!mounted ? (
        <ListSkeleton rows={4} label={t('common.loading')} />
      ) : (
        <>
          {/* Display mode first: it decides WHICH variant of the accents below
              is on screen, so choosing an accent before a mode is backwards. */}
          <DisplayModeSelector lng={lng} />
          <IconStyleSelector lng={lng} />

          <div className="grid gap-3">
            {COLOR_THEMES.map(name => {
              // The swatch is the accent itself, in the mode on screen (`COLOR_THEME_SWATCHES`).
              const previewColor = COLOR_THEME_SWATCHES[name][isDarkMode ? 'dark' : 'light'];

              return (
                <OptionCard
                  key={name}
                  selected={colorTheme === name}
                  onClick={() => void pick(name)}
                  aria-label={t(`settings.theme.themes.${name}.label`)}
                  icon={
                    <span
                      className="block size-5 rounded-full border border-border shadow-sm"
                      style={{ backgroundColor: previewColor }}
                    />
                  }
                  title={t(`settings.theme.themes.${name}.label`)}
                  description={t(`settings.theme.themes.${name}.description`)}
                />
              );
            })}
          </div>

          <InfoBox>
            <p className="text-xs text-muted-foreground">{t('settings.theme.dark_mode_tip')}</p>
          </InfoBox>
        </>
      )}
    </div>
  );

  return (
    <SettingsSection
      value="theme"
      title={t('settings.theme.title')}
      description={t('settings.theme.description')}
      icon={Palette}
    >
      {content}
    </SettingsSection>
  );
}
