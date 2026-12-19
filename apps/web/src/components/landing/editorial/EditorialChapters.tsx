import { initI18next } from '@/i18n';
import { CHAPTER_ILLUSTRATION_SIZES } from '@/lib/landing/chapter-illustrations';
import { GhostWord } from '../cosmic/GhostWord';
import { CHAPTERS, WORLD_CHAPTER_ANCHOR } from './chapters-data';
import { ChapterIllustration } from './ChapterIllustration';
import { ChapterSection } from './ChapterSection';
import { CompanionFilm } from './CompanionFilm';
import { SecurityDetail } from './SecurityDetail';
import { WorldPlaces } from './WorldPlaces';

/**
 * Each chapter takes its infographic, drawn in the reader's language (owner request 2026-12-05:
 * the owner's pictures replaced the application captures and the product scenes the chapters
 * showed; `lib/landing/chapter-illustrations.ts`), the companion's its film, filmed from the
 * device's own engine (owner request 2026-12-19; `lib/landing/companion-film.ts`).
 *
 * `ghosts` (used by the cosmos landing, default off):
 * each chapter receives its translated GhostWord with alternating drift.
 */
export async function EditorialChapters({
  lng,
  ghosts = false,
}: {
  lng: string;
  ghosts?: boolean;
}) {
  const { t } = await initI18next(lng);

  return (
    // `features` keeps the historical anchor alive (skip link, external links)
    <div id="features" className="scroll-mt-24">
      {CHAPTERS.map((chapter, i) => (
        <ChapterSection
          key={chapter.id}
          t={t}
          chapter={chapter}
          visual={
            chapter.film ? (
              <CompanionFilm
                lng={lng}
                labels={{
                  description: t(`landing.chapters.${chapter.key}.film_description`),
                  play: t('landing.chapters.film_play'),
                  pause: t('landing.chapters.film_pause'),
                  caption: t(`landing.chapters.${chapter.key}.film_caption`),
                }}
              />
            ) : (
              <ChapterIllustration
                id={chapter.id}
                lng={lng}
                alt={t('landing.chapters.illustration_alt', {
                  title: t(`landing.chapters.${chapter.key}.title`),
                })}
                sizes={CHAPTER_ILLUSTRATION_SIZES}
              />
            )
          }
          catalogExtra={
            chapter.id === 'control' ? (
              <SecurityDetail t={t} lng={lng} />
            ) : chapter.id === 'world' ? (
              <WorldPlaces t={t} />
            ) : chapter.id === 'connect' ? (
              <p className="mt-6 text-sm leading-relaxed text-muted-foreground">
                {t('landing.chapters.c6.world_note')}{' '}
                <a
                  href={`#${WORLD_CHAPTER_ANCHOR}`}
                  className="rounded font-medium text-primary underline underline-offset-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  {t('landing.chapters.c6.world_link')}
                </a>
              </p>
            ) : undefined
          }
          ghost={
            ghosts ? (
              <GhostWord
                wordKey={`landing.cosmos.ghost.${chapter.id}`}
                direction={i % 2 === 0 ? 1 : -1}
              />
            ) : undefined
          }
        />
      ))}
    </div>
  );
}
