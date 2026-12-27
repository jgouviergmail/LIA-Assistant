/**
 * « Face aux autres assistants » — the duel's words read here, on the server, and handed to the
 * living part; the reading day formatted once, in the page's language.
 */

import { initI18next } from '@/i18n';
import type { Language } from '@/i18n/settings';
import { formatSourcesReadOn } from '@/components/landing/comparison/comparison-data';
import { ContenderMark } from '@/components/landing/comparison/ContenderMark';
import { ArrowRight } from '@/lib/icons';
import { buildLocalizedPath } from '@/utils/i18n-path-utils';

import { type DuelColumn, HomeDuel } from './HomeDuel';
import {
  DUEL_CONTENDERS,
  DUEL_NAMES,
  DUEL_QUESTIONS,
  DUEL_SOURCES,
  type DuelQuestion,
  HOME_DUEL_READ_ON,
} from './home-duel-data';

// The duel's ids are the comparison's: `ContenderMark` below takes nothing else.
const ANSWERS = 'landing.home.duel.answers';

export async function DuelSection({ lng }: { lng: Language | string }) {
  const { t } = await initI18next(lng);
  const lang = lng as Language;

  const answersOf = (id: string) =>
    Object.fromEntries(
      DUEL_QUESTIONS.map(question => [question, t(`${ANSWERS}.${id}.${question}`)])
    ) as Record<DuelQuestion, string>;

  const contenders: DuelColumn[] = DUEL_CONTENDERS.map(id => ({
    id,
    name: DUEL_NAMES[id],
    mark: <ContenderMark id={id} size="sm" />,
    answers: answersOf(id),
    // Host and path, so two pages of one site read as two different links.
    sources: DUEL_SOURCES[id].map(href => {
      const url = new URL(href);
      return { label: `${url.host}${url.pathname}`.replace(/\/$/, ''), href };
    }),
  }));

  return (
    <section
      aria-labelledby="duel-title"
      className="landing-section border-y border-border/60 py-16 sm:py-24"
    >
      <div className="mx-auto w-full max-w-7xl gutter-page">
        <h2
          id="duel-title"
          className="text-center text-3xl font-extrabold tracking-tight text-balance mobile:text-4xl"
        >
          {t('landing.home.duel.title')}
        </h2>
        <p className="mt-3 text-center leading-7 text-muted-foreground">
          {t('landing.home.duel.subtitle')}
        </p>
        <div className="mt-10">
          <HomeDuel
            questions={DUEL_QUESTIONS.map(id => ({
              id,
              label: t(`landing.home.duel.questions.${id}`),
            }))}
            lia={answersOf('lia')}
            liaMark={<ContenderMark id="lia" size="sm" />}
            contenders={contenders}
            labels={{
              chooser: t('landing.home.duel.chooser'),
              question: t('landing.home.duel.question_header'),
              sources: t('landing.home.duel.sources', {
                date: formatSourcesReadOn(lang, HOME_DUEL_READ_ON),
              }),
            }}
          />
        </div>
        <div className="mt-6 flex justify-center">
          <a
            href={`${buildLocalizedPath('/presentation', lang)}#comparison`}
            className="inline-flex items-center gap-2 rounded-lg px-3 py-2 text-sm font-semibold text-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            {t('landing.home.duel.details')}
            <ArrowRight className="size-4" aria-hidden="true" />
          </a>
        </div>
      </div>
    </section>
  );
}
