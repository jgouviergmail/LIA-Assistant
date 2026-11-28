/**
 * How the cinema's origins are named to the reader.
 *
 * A country is named by the engine in the app's language (`countryName`): no table of
 * country names to keep in six languages. Québec and the parts of the world are no ISO
 * country: their names are the locale's own (`media.cinema.origins.*`).
 */
import { getIntlLocale, type Language } from '@/i18n/settings';
import { CINEMA_ORIGIN_AREAS, CINEMA_ORIGIN_COUNTRIES, type CinemaOrigin } from '@/types/media';
import { countryName } from './format';

type Translate = (key: string) => string;

/** The origins the locale names itself: Québec, and every part of the world. */
const NAMED_BY_LOCALE: ReadonlySet<string> = new Set<string>(['qc', ...CINEMA_ORIGIN_AREAS]);

const ORIGINS: ReadonlySet<string> = new Set<string>([
  ...CINEMA_ORIGIN_COUNTRIES,
  ...CINEMA_ORIGIN_AREAS,
]);

/** Whether a value read from a list or an address is one of the declared origins. */
export function isCinemaOrigin(value: unknown): value is CinemaOrigin {
  return typeof value === 'string' && ORIGINS.has(value);
}

/**
 * An origin's name in the app's language.
 *
 * @param origin - The origin.
 * @param t - The locale's reader.
 * @param lang - The app's language.
 * @returns « États-Unis », « Québec », « Amérique latine »…
 */
export function originLabel(origin: CinemaOrigin, t: Translate, lang: Language): string {
  return NAMED_BY_LOCALE.has(origin)
    ? t(`media.cinema.origins.${origin}`)
    : countryName(origin.toUpperCase(), lang);
}

/**
 * The countries a film comes from, named in the app's language and joined as the language
 * joins a list (« États-Unis et Allemagne »).
 *
 * @param codes - ISO 3166-1 codes, as the film's record gives them.
 * @param lang - The app's language.
 * @returns The names; a code the engine does not know stays a code.
 */
export function countriesText(codes: readonly string[], lang: Language): string {
  const names = codes.map(code => countryName(code, lang));
  try {
    return new Intl.ListFormat(getIntlLocale(lang), {
      style: 'long',
      type: 'conjunction',
    }).format(names);
  } catch {
    return names.join(', ');
  }
}
