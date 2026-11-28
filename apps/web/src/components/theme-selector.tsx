'use client';

import { useHydrated } from '@/hooks/useHydrated';

import { useEffect } from 'react';
import { useTheme } from 'next-themes';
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
import { useApiMutation } from '@/hooks/useApiMutation';
import type { User } from '@/lib/auth';

// Available themes definition (labels and descriptions come from translations)
// Colors aligned with globals.css for an accurate preview
const THEMES = [
  {
    name: 'default' as const,
    // Professional Blue - slate blue
    primaryColor: 'oklch(55% 0.13 240)',
    darkPrimaryColor: 'oklch(68% 0.20 250)',
  },
  {
    name: 'ocean' as const,
    // Deep Teal - sophisticated and calming
    primaryColor: 'oklch(58% 0.14 185)',
    darkPrimaryColor: 'oklch(72% 0.16 185)',
  },
  {
    name: 'forest' as const,
    // Sage Green - modern and organic
    primaryColor: 'oklch(52% 0.10 145)',
    darkPrimaryColor: 'oklch(68% 0.14 145)',
  },
  {
    name: 'sunset' as const,
    // Rose - elegant and warm
    primaryColor: 'oklch(58% 0.12 10)',
    darkPrimaryColor: 'oklch(72% 0.15 10)',
  },
  {
    name: 'slate' as const,
    // Lavender - refined and calm
    primaryColor: 'oklch(55% 0.12 290)',
    darkPrimaryColor: 'oklch(72% 0.14 290)',
  },
] as const;

interface ThemeSelectorProps {
  lng: Language;
}

export function ThemeSelector({ lng }: ThemeSelectorProps) {
  const { resolvedTheme } = useTheme();
  const { colorTheme, setColorTheme } = useColorTheme();
  const mounted = useHydrated();
  const { t } = useTranslation(lng);
  const { user, refreshUser } = useAuth();

  // API mutation to save theme preference
  const { mutate: updateTheme } = useApiMutation<{ color_theme: string }, User>({
    method: 'PATCH',
    componentName: 'ThemeSelector',
    onSuccess: async () => {
      await refreshUser?.();
    },
  });

  // Sync theme from user on mount (if user has a saved theme)
  // Intentionally excludes colorTheme/setColorTheme to avoid re-triggering on local changes
  // This is a one-way sync: user preference → local state (not bidirectional)
  useEffect(() => {
    if (user?.color_theme && user.color_theme !== colorTheme) {
      setColorTheme(user.color_theme as (typeof THEMES)[number]['name']);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.color_theme]);

  // Avoid flash during loading

  const isDarkMode = resolvedTheme === 'dark';

  const handleThemeChange = async (themeName: (typeof THEMES)[number]['name']) => {
    // Update local state immediately for responsive UI
    setColorTheme(themeName);

    // Save to backend if user is authenticated
    if (user?.id) {
      await updateTheme(`/users/${user.id}`, { color_theme: themeName });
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
            {THEMES.map(themeOption => {
              const isSelected = colorTheme === themeOption.name;
              const previewColor = isDarkMode
                ? themeOption.darkPrimaryColor
                : themeOption.primaryColor;

              return (
                <OptionCard
                  key={themeOption.name}
                  selected={isSelected}
                  onClick={() => handleThemeChange(themeOption.name)}
                  aria-label={t(`settings.theme.themes.${themeOption.name}.label`)}
                  icon={
                    <span
                      className="block size-5 rounded-full border border-border shadow-sm"
                      style={{ backgroundColor: previewColor }}
                    />
                  }
                  title={t(`settings.theme.themes.${themeOption.name}.label`)}
                  description={t(`settings.theme.themes.${themeOption.name}.description`)}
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
