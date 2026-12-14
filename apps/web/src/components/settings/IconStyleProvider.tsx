'use client';

import { createContext, useContext, type ReactNode } from 'react';
import { useAccountGeneration } from '@/hooks/useAccountGeneration';
import { useAuth } from '@/hooks/useAuth';
import { useIconStylePreference, type IconStylePreference } from '@/hooks/useIconStylePreference';
import type { User } from '@/lib/auth';
import { DEFAULT_ICON_STYLE, type IconStyleUpdate } from '@/lib/icon-style';
import { IconStyleContext } from '@/lib/icon-style-context';

const PreferenceContext = createContext<IconStylePreference>({
  style: DEFAULT_ICON_STYLE,
  saving: false,
  failed: false,
  selectStyle: () => {},
  retry: () => {},
});

function AccountIconStyleProvider({
  user,
  applyUserUpdate,
  children,
}: {
  user: User | null;
  applyUserUpdate: (updated: IconStyleUpdate) => boolean;
  children: ReactNode;
}) {
  const preference = useIconStylePreference(user, applyUserUpdate);
  return (
    <PreferenceContext.Provider value={preference}>
      <IconStyleContext.Provider value={preference.style}>{children}</IconStyleContext.Provider>
    </PreferenceContext.Provider>
  );
}

/**
 * The account's icon preference around the WHOLE application (the root layout,
 * above the authentication gate). Its optimistic choice must not outlive the
 * account it belongs to, so the preference remounts when an account is left;
 * the first account learnt is adopted without remounting anything. Keyed on the
 * account itself, it remounted every page of a signed-in visitor once
 * `/auth/me` answered (demonstrator, 2026-12-14).
 */
export function IconStyleProvider({ children }: { children: ReactNode }) {
  const { user, applyUserUpdate } = useAuth();
  const generation = useAccountGeneration(user?.id ?? null);
  return (
    <AccountIconStyleProvider key={generation} user={user} applyUserUpdate={applyUserUpdate}>
      {children}
    </AccountIconStyleProvider>
  );
}

export function useIconStyleSettings(): IconStylePreference {
  return useContext(PreferenceContext);
}
