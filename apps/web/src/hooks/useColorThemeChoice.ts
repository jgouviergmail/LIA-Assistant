'use client';

/**
 * Choosing the application's colour, as one act.
 *
 * The colour is the ACCOUNT's (`users.color_theme`): the root layout applies the
 * account's colour at every page load (`ColorPreferencesSync`), so a choice
 * written to the browser alone (`useColorTheme().setColorTheme`) is undone at
 * the next reload. The act draws the colour at once, writes it to the account,
 * then reads the profile again, so that every reader of the account agrees.
 *
 * Shared by the settings (`ThemeSelector`) and by the guided tour
 * (`components/onboarding/steps/LookStep.tsx`).
 */
import { useCallback } from 'react';

import { useApiMutation } from '@/hooks/useApiMutation';
import { useAuth } from '@/hooks/useAuth';
import type { User } from '@/lib/auth';
import type { ColorThemeName } from '@/lib/color-themes';
import { useColorTheme } from '@/lib/theme-context';

export interface ColorThemeChoice {
  /** The colour on screen. */
  colorTheme: ColorThemeName;
  /**
   * Draws the colour, then writes it to the account and reads the profile again. With nobody
   * signed in, the colour is this browser's and nothing is written. Rejects when the account
   * did not take it: the screen keeps the colour, and it is the caller's to say so.
   */
  choose: (theme: ColorThemeName) => Promise<void>;
}

export function useColorThemeChoice(): ColorThemeChoice {
  const { colorTheme, setColorTheme } = useColorTheme();
  const { user, refreshUser } = useAuth();
  const { mutate } = useApiMutation<{ color_theme: string }, User>({
    method: 'PATCH',
    componentName: 'ColorThemeChoice',
    onSuccess: async () => {
      await refreshUser?.();
    },
  });
  const userId = user?.id;

  const choose = useCallback(
    async (theme: ColorThemeName) => {
      // The screen first: the person sees their choice before the server has answered.
      setColorTheme(theme);
      if (userId) await mutate(`/users/${userId}`, { color_theme: theme });
    },
    [setColorTheme, userId, mutate]
  );

  return { colorTheme, choose };
}
