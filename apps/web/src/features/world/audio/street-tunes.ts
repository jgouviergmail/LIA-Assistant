/**
 * The street musician's repertoire in the language quarter (ADR-396): to whoever listens, he plays
 * whole songs everybody knows where the language the quarter speaks is spoken, one after another,
 * each picked at random and never the one he just played (`Soundscape.busk`). Public-domain
 * melodies only, traditional or by composers dead for more than seventy years, arranged and
 * rendered offline by `scripts/world-quarter-audio.py`, which records each one's origin in the
 * sound manifest.
 */
import type { PracticeLanguage } from '@/types/training';
import type { TuneSoundId } from './catalogue';

export const STREET_TUNES = {
  fr: ['tune-frere-jacques', 'tune-au-clair-de-la-lune', 'tune-sur-le-pont-d-avignon'],
  en: ['tune-greensleeves', 'tune-drunken-sailor', 'tune-when-the-saints'],
  es: ['tune-la-cucaracha', 'tune-jarabe-tapatio', 'tune-romance'],
  de: ['tune-ode-an-die-freude', 'tune-fur-elise', 'tune-alle-meine-entchen'],
  it: ['tune-santa-lucia', 'tune-funiculi-funicula', 'tune-la-donna-e-mobile'],
  // Two tunes every Mandarin speaker knows whose melodies are surely in the public domain.
  'zh-CN': ['tune-mo-li-hua', 'tune-song-bie'],
} as const satisfies Readonly<Record<PracticeLanguage, readonly TuneSoundId[]>>;

export type StreetTune = (typeof STREET_TUNES)[PracticeLanguage][number];

/** The tune played next in a language: any of its own, but never the one just played. */
export function nextTune(
  language: PracticeLanguage,
  last: StreetTune | null,
  random: () => number
): StreetTune {
  const repertoire: readonly StreetTune[] = STREET_TUNES[language];
  const choices = repertoire.length > 1 ? repertoire.filter(tune => tune !== last) : repertoire;
  return choices[Math.min(choices.length - 1, Math.floor(random() * choices.length))];
}

/** What the musician plays next, in the language the quarter speaks then, remembering the last. */
export class StreetRepertoire {
  private played: StreetTune | null = null;
  constructor(private readonly random: () => number = Math.random) {}
  next(language: PracticeLanguage): StreetTune {
    this.played = nextTune(language, this.played, this.random);
    return this.played;
  }
}
