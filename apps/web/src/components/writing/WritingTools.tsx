'use client';

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import { Button } from '@/components/ui/button';
import { useMediaQuery } from '@/hooks/useMediaQuery';
import { useWritingViewport } from '@/hooks/useWritingViewport';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { ImagePlus, Sparkles, Type, X } from '@/lib/icons';

type Panel = 'format' | 'insert' | 'lia';
const ICONS = { format: Type, insert: ImagePlus, lia: Sparkles } as const;
interface Tools {
  active: Panel | null;
  desktop: boolean;
  /** The formatting tools are unfolded beside the document. */
  unfolded: boolean;
  setUnfolded: (unfolded: boolean) => void;
  id: (panel: Panel) => string;
  close: () => void;
}
const Context = createContext<Tools | null>(null);

/** The width from which LIA's panel and the tools stand beside the document. */
export const WRITING_BESIDE_QUERY = '(min-width: 1024px)';

/**
 * How the tools are shown, and the fold of the formatting tools on a wide screen. The fold is
 * the workspace's, not the editor's: an editor replaced under its tools (an insertion that
 * rebuilds the document, an accepted proposal, a restored version) finds them as they stood.
 * Outside a workspace there is no fold to share (`unfolded` undefined).
 */
export function useWritingToolPresentation() {
  const tools = useContext(Context);
  return {
    mobile: tools !== null && !tools.desktop,
    unfolded: tools?.unfolded,
    setUnfolded: tools?.setUnfolded,
  };
}

export function WritingTools({
  lng,
  insertable,
  children,
}: {
  lng: Language;
  insertable: boolean;
  children: ReactNode;
}) {
  const { t } = useTranslation(lng);
  const root = useRef<HTMLDivElement>(null);
  const buttons = useRef<Partial<Record<Panel, HTMLButtonElement>>>({});
  const prefix = useId();
  const desktop = useMediaQuery(WRITING_BESIDE_QUERY);
  const [active, setActive] = useState<Panel | null>(null);
  const [unfolded, setUnfolded] = useState(false);
  useWritingViewport(root);
  const id = useCallback((panel: Panel) => `${prefix}-${panel}`, [prefix]);
  const close = useCallback(() => {
    setActive(null);
    if (active) buttons.current[active]?.focus({ preventScroll: true });
  }, [active]);
  useEffect(() => {
    if (!active || desktop) return;
    const escape = (event: KeyboardEvent) => {
      if (
        event.key === 'Escape' &&
        !event.defaultPrevented &&
        root.current?.contains(document.activeElement)
      ) {
        event.preventDefault();
        close();
      }
    };
    document.addEventListener('keydown', escape);
    return () => {
      document.removeEventListener('keydown', escape);
    };
  }, [active, desktop, close]);
  const value = useMemo(
    () => ({ active, desktop, unfolded, setUnfolded, id, close }),
    [active, desktop, unfolded, id, close]
  );
  return (
    <Context.Provider value={value}>
      <div ref={root} className="min-w-0 pb-28 lg:pb-0">
        {children}
        {!desktop && (
          <nav
            aria-label={t('writing.dock.tools')}
            className="fixed left-1/2 z-40 flex max-w-[calc(100%-1.5rem)] -translate-x-1/2 gap-1 rounded-xl border bg-card p-1 shadow-lg"
            style={{
              bottom:
                'calc(var(--writing-keyboard-inset, 0px) + env(safe-area-inset-bottom) + 4.5rem)',
            }}
          >
            {(Object.keys(ICONS) as Panel[])
              .filter(panel => insertable || panel !== 'insert')
              .map(panel => {
                const Icon = ICONS[panel];
                return (
                  <Button
                    key={panel}
                    ref={node => {
                      if (node) buttons.current[panel] = node;
                      else delete buttons.current[panel];
                    }}
                    type="button"
                    size="sm"
                    variant={active === panel ? 'default' : 'ghost'}
                    className="min-h-11"
                    aria-expanded={active === panel}
                    aria-controls={id(panel)}
                    aria-haspopup="dialog"
                    onMouseDown={event => event.preventDefault()}
                    onClick={() => (active === panel ? close() : setActive(panel))}
                  >
                    <Icon aria-hidden="true" className="size-4" />
                    {t(`writing.dock.${panel}`)}
                  </Button>
                );
              })}
          </nav>
        )}
      </div>
    </Context.Provider>
  );
}

/** Keep one live instance of every panel through folding and responsive changes. */
export function WritingToolSlot({
  name,
  lng,
  children,
}: {
  name: Panel;
  lng: Language;
  children: ReactNode;
}) {
  const tools = useContext(Context);
  const { t } = useTranslation(lng);
  const panel = useRef<HTMLDivElement>(null);
  const mobile = tools !== null && !tools.desktop;
  const open = tools?.active === name;
  useLayoutEffect(() => {
    if (!mobile || !open) return;
    const selector =
      name === 'lia' ? 'textarea,input,button' : 'button:not(:disabled),select:not(:disabled)';
    panel.current?.querySelector<HTMLElement>(selector)?.focus({ preventScroll: true });
  }, [mobile, open, name]);
  if (!tools) return children;
  return (
    <div
      ref={panel}
      id={tools.id(name)}
      hidden={mobile && !open}
      role={mobile ? 'dialog' : undefined}
      aria-label={mobile ? t(`writing.dock.${name}`) : undefined}
      className={
        mobile
          ? 'fixed inset-x-3 z-40 overflow-y-auto overscroll-contain rounded-xl border bg-card p-3 shadow-xl'
          : name === 'insert'
            ? undefined
            : 'pt-2'
      }
      style={
        mobile
          ? {
              top: 'var(--writing-header-bottom, 0px)',
              maxHeight:
                'min(60svh, calc(var(--writing-visible-bottom, 100dvh) - var(--writing-header-bottom, 0px) - 8rem))',
            }
          : undefined
      }
    >
      {mobile && (
        <div className="mb-3 flex items-center justify-between gap-3 border-b pb-2">
          <span className="flex items-center gap-2 font-medium">
            <ToolIcon name={name} />
            {t(`writing.dock.${name}`)}
          </span>
          <Button
            type="button"
            size="icon"
            variant="ghost"
            aria-label={t('common.close')}
            onClick={() => tools.close()}
          >
            <X aria-hidden="true" />
          </Button>
        </div>
      )}
      {mobile && name === 'format' ? (
        // Two lines of commands, the rest a scroll away: between the panel and the keyboard the
        // text stays in sight (owner, 2026-12-05: « que format n'affiche que deux lignes et que
        // cela soit scrollable »). The room above and below keeps a focus ring whole.
        <div
          data-format-lines=""
          className="max-h-[6.25rem] overflow-y-auto overscroll-contain py-0.5"
        >
          {children}
        </div>
      ) : (
        children
      )}
    </div>
  );
}

function ToolIcon({ name }: { name: Panel }) {
  const Icon = ICONS[name];
  return <Icon className="size-4 text-primary" aria-hidden="true" />;
}
