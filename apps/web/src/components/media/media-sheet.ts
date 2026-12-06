/**
 * The frame of a Media detail (a broadcast, a film, a work): the application's centred dialog
 * at every width, wider than a form's from `sm` (owner, 2026-12-05: « fenêtre centrée
 * verticalement » — on a phone it was a sheet rising from the bottom since 2026-11-27).
 * It keeps no padding of its own, so that the picture leading it reaches its edges; the
 * close control then floats on that picture, on a disc of the surface that keeps it legible
 * whatever the picture.
 */
export const MEDIA_SHEET =
  'gap-0 p-0 sm:max-w-2xl [&>button]:bg-background/85 [&>button]:opacity-100 [&>button]:shadow-[var(--lia-shadow-sm)] [&>button]:backdrop-blur';

/** The detail's words, under its picture. */
export const MEDIA_SHEET_BODY = 'space-y-4 p-4 pb-6 sm:p-6';

/** The picture leading a detail: the sheet's whole width, flush with its top. */
export const MEDIA_SHEET_HERO = 'aspect-video w-full';
