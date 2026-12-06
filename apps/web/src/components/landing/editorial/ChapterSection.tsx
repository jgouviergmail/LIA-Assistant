import { cn } from '@/lib/utils';
import { ChevronDown, Lightbulb } from '@/lib/icons';
import { FadeInOnScroll } from '../FadeInOnScroll';
import { SCENE_TONES } from '../demo/scene-tones';
import { CatalogDisclosure } from './CatalogDisclosure';
import { FeatureCatalog, type Translate } from './FeatureCatalog';
import type { ChapterConfig } from './chapters-data';

/** Benefit tiles per row from `lg`: a chapter's benefits share one row. */
const BENEFIT_COLUMNS: Readonly<Record<ChapterConfig['benefits'], string>> = {
  3: 'lg:grid-cols-3',
  4: 'lg:grid-cols-4',
};

/** A benefit-led chapter, with its infographic and two optional reading depths. */
export function ChapterSection({
  t,
  chapter,
  visual,
  catalogExtra,
  ghost,
}: {
  t: Translate;
  chapter: ChapterConfig;
  /** The chapter's infographic, as wide as the section. */
  visual: React.ReactNode;
  /** Extra catalog content (e.g. the detailed security blocks under c4). */
  catalogExtra?: React.ReactNode;
  /** Cosmos-only decorative background node (GhostWord); absent on `/`. */
  ghost?: React.ReactNode;
}) {
  const k = (suffix: string, options?: Record<string, unknown>) =>
    t(`landing.chapters.${chapter.key}.${suffix}`, options ?? {});
  const benefitIndexes = Array.from({ length: chapter.benefits }, (_, i) => i + 1);
  const tone = SCENE_TONES[chapter.scene];

  return (
    <section
      id={chapter.anchor}
      aria-labelledby={`${chapter.anchor}-title`}
      className={cn(
        'landing-section scroll-mt-24 py-16 sm:py-24',
        chapter.tinted && 'border-y border-border/60 bg-card'
      )}
    >
      {ghost}
      <div className="mx-auto max-w-6xl gutter-page">
        {/* One column, one reading and keyboard order (owner, 2026-12-05): the title and its
            introduction centred on the whole width, as every big title of the page; the
            infographic under them, as wide, its words drawn in it; then the benefits on one row
            and the explanation. */}
        <FadeInOnScroll className="text-center">
          <p className={cn('text-xs font-medium', tone.text)}>
            {t('landing.chapters.eyebrow')} {chapter.num}
          </p>
          <h2
            id={`${chapter.anchor}-title`}
            className="mt-1.5 text-3xl font-bold tracking-tight mobile:text-4xl"
          >
            {k('title')}
          </h2>
          <p className="mt-4 leading-7 text-muted-foreground">{k('sub')}</p>
        </FadeInOnScroll>
        <div className="mt-8 space-y-8">
          <FadeInOnScroll className="min-w-0">{visual}</FadeInOnScroll>

          <FadeInOnScroll className="min-w-0">
            {/* One tile per benefit (owner, 2026-11-15: « plus lisible »), the
                chapter's tone on a short bar; all on one row from `lg`, an odd
                last tile taking the row of two on a tablet. */}
            <ul className={cn('grid gap-3 sm:grid-cols-2', BENEFIT_COLUMNS[chapter.benefits])}>
              {benefitIndexes.map(i => (
                <li
                  key={i}
                  className="rounded-2xl border border-border bg-background p-4 text-sm leading-relaxed sm:last:odd:col-span-2 lg:last:odd:col-span-1"
                >
                  <span
                    aria-hidden="true"
                    className={cn('mb-3 block h-1 w-8 rounded-full', tone.fill)}
                  />
                  <strong className="block font-semibold">{k(`b${i}_t`)}</strong>
                  <span className="mt-1 block text-muted-foreground">{k(`b${i}_d`)}</span>
                </li>
              ))}
            </ul>
            <details className="group mt-6 border-t border-border pt-4">
              <summary className="flex cursor-pointer list-none items-center gap-2 rounded-md py-2 text-sm font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring [&::-webkit-details-marker]:hidden">
                <Lightbulb className="size-4 shrink-0 text-primary" aria-hidden="true" />
                {t('landing.editorial.mechanism_label')}
                <ChevronDown
                  className="ml-auto size-4 shrink-0 transition-transform group-open:rotate-180"
                  aria-hidden="true"
                />
              </summary>
              <p className="mt-3 text-sm leading-relaxed text-muted-foreground">{k('mechanism')}</p>
              <p className="mt-4 text-xs leading-relaxed text-muted-foreground">
                <strong>{t('landing.editorial.technical_label')}</strong>
                {' : '}
                {k('how')}
              </p>
            </details>
          </FadeInOnScroll>
        </div>

        <CatalogDisclosure
          summary={t('landing.chapters.catalog_label')}
          hint={k('catalog_hint', { count: chapter.catalog.length })}
          anchor={`${chapter.anchor}-detail`}
        >
          <FeatureCatalog t={t} featureKeys={chapter.catalog} />
          {catalogExtra}
        </CatalogDisclosure>
      </div>
    </section>
  );
}
