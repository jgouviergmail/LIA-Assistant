'use client';

import {
  createContext,
  useContext,
  useState,
  type Dispatch,
  type ReactNode,
  type SetStateAction,
} from 'react';
import { useAuth } from '@/hooks/useAuth';
import { useParams } from 'next/navigation';
import { languageOf } from '@/i18n/settings';

export interface NewsReturnPosition {
  href: string;
  query: string;
  cursors: (string | null)[];
  scroll: number;
  article: string;
}
interface NewsVisitState {
  search: string;
  setSearch: Dispatch<SetStateAction<string>>;
  returned: NewsReturnPosition | null;
  setReturned: Dispatch<SetStateAction<NewsReturnPosition | null>>;
}
const Context = createContext<NewsVisitState | null>(null);

/** Only this account's current visit, kept across reader routes, never persisted to a URL or disk. */
export function NewsVisit({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const lng = languageOf(useParams<{ lng: string }>().lng);
  return <OwnedVisit key={`${user?.id ?? 'signed-out'}:${lng}`}>{children}</OwnedVisit>;
}
function OwnedVisit({ children }: { children: ReactNode }) {
  const [search, setSearch] = useState('');
  const [returned, setReturned] = useState<NewsReturnPosition | null>(null);
  return (
    <Context.Provider value={{ search, setSearch, returned, setReturned }}>
      {children}
    </Context.Provider>
  );
}
export function useNewsVisit(): NewsVisitState {
  const value = useContext(Context);
  if (!value) throw new Error('News reader requires its owned visit');
  return value;
}

export function useNewsReturnHref(): string | undefined {
  return useContext(Context)?.returned?.href;
}
