/**
 * « Et bien plus encore. » — twelve capabilities, one line each, each a door to its chapter of
 * the full presentation (owner's direction of 2026-12-19), so the home stays short and nothing
 * is lost.
 */

import { initI18next } from '@/i18n';
import type { Language } from '@/i18n/settings';
import { LANDING_STATS } from '@/components/landing/constants';
import { WORLD_CHAPTER_ANCHOR } from '@/components/landing/editorial/chapters-data';
import { formatNumber } from '@/lib/format';
import {
  ArrowRight,
  AudioLines,
  Blocks,
  Clapperboard,
  Drama,
  FileText,
  Globe,
  House,
  type LucideIcon,
  PhoneCall,
  RadioSet,
  Smile,
  Video,
  Wrench,
} from '@/lib/icons';
import { buildLocalizedPath } from '@/utils/i18n-path-utils';

/** One capability: its words' key, its icon and the presentation anchor it opens. */
const TILES: readonly { key: string; icon: LucideIcon; anchor: string }[] = [
  { key: 'voice', icon: AudioLines, anchor: 'chapter-act' },
  { key: 'calls', icon: PhoneCall, anchor: 'chapter-control' },
  { key: 'radio', icon: RadioSet, anchor: 'chapter-know' },
  { key: 'meetings', icon: Video, anchor: 'chapter-document' },
  { key: 'errands', icon: Globe, anchor: 'chapter-control' },
  { key: 'documents', icon: FileText, anchor: 'chapter-grow' },
  { key: 'screens', icon: Clapperboard, anchor: 'chapter-inform' },
  { key: 'tools', icon: Wrench, anchor: 'chapter-tools' },
  { key: 'companion', icon: Smile, anchor: 'chapter-companion' },
  { key: 'world', icon: House, anchor: WORLD_CHAPTER_ANCHOR },
  { key: 'practice', icon: Drama, anchor: 'chapter-practice' },
  { key: 'apps', icon: Blocks, anchor: 'integrations' },
];

export async function CapabilityBento({ lng }: { lng: Language | string }) {
  const { t } = await initI18next(lng);
  const lang = lng as Language;
  const presentation = buildLocalizedPath('/presentation', lang);

  return (
    <section aria-labelledby="more-title" className="landing-section py-16 sm:py-24">
      <div className="mx-auto w-full max-w-7xl gutter-page">
        <h2
          id="more-title"
          className="text-center text-3xl font-extrabold tracking-tight text-balance mobile:text-4xl"
        >
          {t('landing.home.more.title')}
        </h2>
        <ul className="mt-10 grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {TILES.map(({ key, icon: Icon, anchor }) => (
            <li key={key}>
              <a
                href={`${presentation}#${anchor}`}
                className="flex h-full gap-3 rounded-2xl border border-border bg-card/70 p-4 transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <Icon className="mt-0.5 size-5 shrink-0 text-primary" aria-hidden="true" />
                <span>
                  <span className="block text-base font-semibold text-foreground">
                    {t(`landing.home.more.tiles.${key}.title`, {
                      count: formatNumber(LANDING_STATS.composioApps, lang),
                    })}
                  </span>
                  <span className="mt-1 block text-sm leading-6 text-muted-foreground">
                    {t(`landing.home.more.tiles.${key}.body`)}
                  </span>
                </span>
              </a>
            </li>
          ))}
        </ul>
        <div className="mt-8 flex justify-center">
          <a
            href={presentation}
            className="inline-flex items-center gap-2 rounded-lg px-3 py-2 text-sm font-semibold text-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            {t('landing.home.more.all')}
            <ArrowRight className="size-4" aria-hidden="true" />
          </a>
        </div>
      </div>
    </section>
  );
}
