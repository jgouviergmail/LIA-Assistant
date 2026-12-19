'use client';

/**
 * Opening a work from inside a sheet (ADR-401 amendment 2026-12-17): a work a filmography names
 * opens in the sheet of its kind — the current tab's when that tab shows its kind (Cinema: a
 * film; Stream: a film or a series), else the tab that does (a series: Stream; a film seen from
 * the TV guide: Cinema). The page owns it (`MediaPage`): it brings the tab forward and asks the
 * panel, the request replacing whatever sheet was open (`use-requested-dialog.ts`).
 *
 * Without the page (a sheet drawn elsewhere), there is no opener: the works are read, not opened.
 */
import { createContext, useContext } from 'react';

import type { WorkRef } from '@/types/media-stream';

import type { MediaOpenRequest } from './open-request';

/** What the page asks a panel to open, before its number is given. */
export type WorkAsk =
  | Omit<Extract<MediaOpenRequest, { kind: 'film' }>, 'id'>
  | Omit<Extract<MediaOpenRequest, { kind: 'work' }>, 'id'>;

/**
 * @param work - The work a sheet names.
 * @param tab - The tab the person is on.
 * @returns A film in the current tab's sheet when it shows films (Cinema, Stream), else in
 *   Cinema's; a series in Stream's.
 */
export function askFor(work: OpenedWork, tab: 'tv' | 'cinema' | 'stream'): WorkAsk {
  if (work.ref.kind === 'movie' && tab !== 'stream') {
    return {
      kind: 'film',
      film: { tmdb_id: work.ref.tmdb_id, title: work.title, poster_url: work.posterUrl },
    };
  }
  return { kind: 'work', ref: work.ref, country: null };
}

/** A work to open, with what its sheet can show before its own read lands. */
export interface OpenedWork {
  ref: WorkRef;
  title: string;
  posterUrl: string | null;
}

export interface MediaOpener {
  openWork: (work: OpenedWork) => void;
}

export const MediaOpenerContext = createContext<MediaOpener | null>(null);

export function useMediaOpener(): MediaOpener | null {
  return useContext(MediaOpenerContext);
}
