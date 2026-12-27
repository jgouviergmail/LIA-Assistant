/**
 * « Du matin au soir, elle garde le fil. » — the replayed days, their words read here on the
 * server and handed to the replay, so every sentence is in the page's HTML.
 */

import { initI18next } from '@/i18n';
import { languageOf, type Language } from '@/i18n/settings';
import { formatEuro } from '@/lib/format';

import { DayReplay, type ReplayDay } from './DayReplay';
import { DAY_SPECS } from './day-replay-data';
import { HOME_DAYS_ANCHOR } from './HomeHero';

const MOMENTS = 'landing.home.day.moments';

export async function DaySection({ lng }: { lng: Language | string }) {
  const { t } = await initI18next(lng);
  const list = (key: string) =>
    t(key)
      .split('|')
      .map(item => item.trim())
      .filter(Boolean);

  const days: ReplayDay[] = DAY_SPECS.map(day => ({
    id: day.id,
    label: t(`landing.home.day.days.${day.id}`),
    moments: day.moments.map(spec => ({
      time: t(`${MOMENTS}.${spec.id}.time`),
      kind: spec.kind,
      initiative: spec.initiative,
      caption: t(`${MOMENTS}.${spec.id}.caption`),
      ask: spec.initiative === 'person' ? t(`${MOMENTS}.${spec.id}.ask`) : null,
      answer: t(`${MOMENTS}.${spec.id}.answer`),
      cardTitle: t(`${MOMENTS}.${spec.id}.card_title`),
      cardLines: list(`${MOMENTS}.${spec.id}.card_lines`),
      actions: spec.withActions ? list(`${MOMENTS}.${spec.id}.actions`) : [],
      cost: formatEuro(spec.cost, 3, languageOf(lng)),
    })),
  }));

  return (
    <section
      id={HOME_DAYS_ANCHOR}
      aria-labelledby="everyday-title"
      className="landing-section scroll-mt-24 py-16 sm:py-24"
    >
      <div className="mx-auto w-full max-w-7xl gutter-page">
        <h2
          id="everyday-title"
          className="text-center text-3xl font-extrabold tracking-tight text-balance mobile:text-4xl"
        >
          {t('landing.home.day.title')}
        </h2>
        <p className="mt-3 text-center leading-7 text-muted-foreground">
          {t('landing.home.day.subtitle')}
        </p>
        <div className="mt-10">
          <DayReplay
            days={days}
            labels={{
              play: t('landing.home.day.play'),
              pause: t('landing.home.day.pause'),
              note: t('landing.home.day.note'),
            }}
          />
        </div>
        <p className="mt-8 text-center text-sm font-medium whitespace-pre-line text-pretty text-foreground/90">
          {t('landing.home.day.footer')}
        </p>
      </div>
    </section>
  );
}
