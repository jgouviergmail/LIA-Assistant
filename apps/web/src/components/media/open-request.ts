/**
 * A dialog another part of the page asks a panel to open: a pick of tonight's card opens its
 * broadcast in the TV tab, or its film in the cinema tab; an address naming a broadcast opens
 * it the same way, before anything of it was seen.
 *
 * Each request is numbered: a panel shows the dialog of the request it has not closed yet,
 * derived from it during render, so nothing is copied from a prop into a state. A newer request
 * makes whatever a panel had open give way, in every panel (`use-requested-dialog.ts`).
 */
import type { BroadcastRef, TvBroadcast } from '@/types/media';
import type { FilmPreview } from './CinemaFilmDialog';
import type { WorkRef } from '@/types/media-stream';

/** What the page already holds of a broadcast: a list's copy of it, and its channel's name. */
export interface SeenBroadcast {
  preview: TvBroadcast;
  channelName: string;
}

export type MediaOpenRequest =
  | {
      id: number;
      kind: 'broadcast';
      ref: BroadcastRef;
      /** The pick's copy; `null` for a broadcast an address names, read whole by its dialog. */
      seen: SeenBroadcast | null;
      /** The guide's zone the broadcast's hours are read in, when the asker knows it. */
      zone: string | null;
    }
  | { id: number; kind: 'film'; film: FilmPreview }
  | { id: number; kind: 'work'; ref: WorkRef; country: string | null };
