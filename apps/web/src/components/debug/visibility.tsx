'use client';

import {
  createContext,
  useCallback,
  useContext,
  useId,
  useState,
  useRef,
  useSyncExternalStore,
  type ReactNode,
  type RefObject,
} from 'react';
import { useTranslation } from 'react-i18next';
import { Activity } from '@/lib/icons';
import { Button } from '@/components/ui/button';
import { useMediaQuery } from '@/hooks/useMediaQuery';
import { DebugSurfaceVisibility } from './surface';

interface DebugControls {
  available: boolean;
  open: boolean;
  visible: boolean;
  desktop: boolean;
  panelId: string;
  triggerRef: RefObject<HTMLButtonElement | null>;
  setOpen(open: boolean): void;
}
const Context = createContext<DebugControls | null>(null);

/** This small shell owns intent only: no diagnostic imports, storage or requests. */
export function DebugPanelWorkspace({
  available,
  children,
}: {
  available: boolean;
  children(desktopOpen: boolean): ReactNode;
}) {
  const [intent, setIntent] = useState({ available, open: false });
  const triggerRef = useRef<HTMLButtonElement>(null);
  // An authority change retires the opening, before any child effects commit.
  if (intent.available !== available) setIntent({ available, open: false });
  const open = intent.available === available && intent.open;
  const setOpen = (value: boolean) => {
    setIntent({ available, open: value });
    if (!value) triggerRef.current?.focus();
  };
  const surfaceVisible = useContext(DebugSurfaceVisibility);
  const eligible = available && open && surfaceVisible;
  const panelId = useId();
  const subscribe = useCallback(
    (changed: () => void) => {
      if (!eligible) return () => {};
      document.addEventListener('visibilitychange', changed);
      return () => document.removeEventListener('visibilitychange', changed);
    },
    [eligible]
  );
  const foreground = useSyncExternalStore(
    subscribe,
    () => eligible && document.visibilityState === 'visible',
    () => false
  );
  const visible = eligible && foreground;
  const desktop = useMediaQuery('(min-width: 1024px)', visible);
  return (
    <Context.Provider value={{ available, open, visible, desktop, panelId, triggerRef, setOpen }}>
      {children(visible && desktop)}
    </Context.Provider>
  );
}

export function useDebugPanelControls(): DebugControls {
  const value = useContext(Context);
  if (!value) throw new Error('Debug controls require their workspace');
  return value;
}

export function DebugPanelToggle() {
  const { t } = useTranslation();
  const { available, open, setOpen, panelId, triggerRef } = useDebugPanelControls();
  if (!available) return null;
  return (
    <Button
      ref={triggerRef}
      type="button"
      variant={open ? 'secondary' : 'ghost'}
      size="icon"
      className="h-10 w-10 shrink-0 rounded-lg"
      aria-label={t('chat.debug_panel.title')}
      title={t('chat.debug_panel.title')}
      aria-expanded={open}
      aria-controls={open ? panelId : undefined}
      onClick={() => setOpen(!open)}
    >
      <Activity className="h-4 w-4" aria-hidden="true" />
    </Button>
  );
}
