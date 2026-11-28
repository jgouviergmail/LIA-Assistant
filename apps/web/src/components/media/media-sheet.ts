/**
 * The frame of a Media detail (a broadcast, a film): a SHEET on a phone, a dialog from `sm`.
 *
 * On a phone the detail rises from the bottom of the screen, as wide as it, its actions in
 * reach of a thumb; from `sm` it is the application's centred dialog, wider than a form's.
 * It keeps no padding of its own, so that the picture leading it reaches its edges; the
 * close control then floats on that picture, on a disc of the surface that keeps it legible
 * whatever the picture.
 */
export const MEDIA_SHEET =
  'lia-sheet gap-0 p-0 sm:max-w-2xl max-sm:bottom-0 max-sm:left-0 max-sm:top-auto max-sm:max-h-[94dvh] max-sm:w-full max-sm:max-w-none max-sm:translate-x-0 max-sm:translate-y-0 max-sm:rounded-b-none max-sm:border-x-0 max-sm:border-b-0 [&>button]:bg-background/85 [&>button]:opacity-100 [&>button]:shadow-[var(--lia-shadow-sm)] [&>button]:backdrop-blur';

/** The detail's words, under its picture. */
export const MEDIA_SHEET_BODY = 'space-y-4 p-4 pb-6 sm:p-6';

/** The picture leading a detail: the sheet's whole width, flush with its top. */
export const MEDIA_SHEET_HERO = 'aspect-video w-full';
