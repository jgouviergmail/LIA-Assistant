/**
 * A readable shelf shared by Cinema and Stream. The minimum follows the person's text
 * size, so large text reduces the column count instead of squeezing titles and controls.
 * `min(100%, …)` also allows a single card inside the narrowest zoomed container.
 */
export const POSTER_GRID =
  'grid grid-cols-[repeat(auto-fill,minmax(min(100%,8.5em),1fr))] gap-x-3 gap-y-5 sm:grid-cols-[repeat(auto-fill,minmax(min(100%,10em),1fr))]';
