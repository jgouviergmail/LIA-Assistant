'use client';

import {
  createContext,
  useContext,
  useEffect,
  useState,
  useSyncExternalStore,
  type ReactNode,
} from 'react';
import type { CustomSituation } from '@/types/language';
import type { PracticeLanguage } from '@/types/training';

interface Draft {
  /** The practised language last shown. */
  language: PracticeLanguage | null;
  /** The tab last shown. */
  tab: string;
  /** A situation of the person's own, typed for one language and not yet prepared. */
  custom: (CustomSituation & { language: PracticeLanguage }) | null;
  /** The learner's next line, for the session it was typed in. */
  reply: { attempt: string; text: string } | null;
  /** The answers to an exercise set, one per item, for the set they were typed in. */
  drill: { attempt: string; answers: readonly string[] } | null;
}

/** Whether the person typed words the page would lose: blank space is not words. */
function holdsWords(draft: Draft): boolean {
  const typed = [
    draft.custom?.setting,
    draft.custom?.objective,
    draft.reply?.text,
    ...(draft.drill?.answers ?? []),
  ];
  return typed.some(text => Boolean(text?.trim()));
}

/**
 * One private in-memory copy survives navigation until this dashboard owner leaves. The
 * practised language it holds is shown by more than one screen (the workspace, the World's
 * quarter), so whoever shows it hears when it changes.
 */
class LanguageDraftCache {
  private value: Draft = {
    language: null,
    tab: 'practise',
    custom: null,
    reply: null,
    drill: null,
  };
  private listeners = new Set<() => void>();

  read(): Readonly<Draft> {
    return this.value;
  }

  update(change: Partial<Draft>): void {
    const moved = change.language !== undefined && change.language !== this.value.language;
    this.value = { ...this.value, ...change };
    if (moved) for (const listener of this.listeners) listener();
  }

  readonly subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };
}
export type LanguageDraft = LanguageDraftCache;
const DraftContext = createContext<LanguageDraftCache | null>(null);

export function LanguageDraftProvider({ children }: { children: ReactNode }) {
  const [cache] = useState(() => new LanguageDraftCache());
  useEffect(() => {
    // Leaving the page asks first while words typed in the quarter would be lost.
    const guard = (event: BeforeUnloadEvent) => {
      if (!holdsWords(cache.read())) return;
      event.preventDefault();
      event.returnValue = '';
    };
    window.addEventListener('beforeunload', guard);
    return () => window.removeEventListener('beforeunload', guard);
  }, [cache]);
  return <DraftContext.Provider value={cache}>{children}</DraftContext.Provider>;
}

/** The dashboard's draft where there is one; none outside an account's dashboard. */
export function useLanguageDraftIfAny(): LanguageDraftCache | null {
  return useContext(DraftContext);
}

const UNSUBSCRIBED = () => () => undefined;
/**
 * The practised language last chosen, the same on every screen that shows it and followed
 * wherever it is changed; none without a draft.
 */
export function useDraftLanguage(cache: LanguageDraftCache | null): PracticeLanguage | null {
  return useSyncExternalStore(
    cache?.subscribe ?? UNSUBSCRIBED,
    () => cache?.read().language ?? null,
    () => null
  );
}

export function useLanguageDraft() {
  const draft = useContext(DraftContext);
  if (!draft) throw new Error('Language workspace requires an account-scoped dashboard');
  return draft;
}
