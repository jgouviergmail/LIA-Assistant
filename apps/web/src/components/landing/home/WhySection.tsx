/**
 * « Plus une IA te connaît, plus elle doit t'appartenir. » — the home page's thesis (owner's
 * direction of 2026-12-19) and the three pillars that carry it: LIA knows you, answers to you
 * and belongs to you alone. LIA is « un assistant », a neutral term (owner, 2026-12-20): named,
 * never « elle » nor « she ».
 */

import { initI18next } from '@/i18n';
import type { Language } from '@/i18n/settings';
import { Brain, House, type LucideIcon, ShieldCheck } from '@/lib/icons';

const PILLARS: readonly { key: 'knows' | 'accountable' | 'yours'; icon: LucideIcon }[] = [
  { key: 'knows', icon: Brain },
  { key: 'accountable', icon: ShieldCheck },
  { key: 'yours', icon: House },
];

/** The id of the section, for the reading bar and the old anchors. */
export const HOME_WHY_ANCHOR = 'why-lia';

export async function WhySection({ lng }: { lng: Language | string }) {
  const { t } = await initI18next(lng);

  return (
    <section
      id={HOME_WHY_ANCHOR}
      aria-labelledby="why-lia-title"
      className="landing-section scroll-mt-24 border-y border-border/60 py-16 sm:py-24"
    >
      <div className="mx-auto w-full max-w-7xl gutter-page">
        <h2
          id="why-lia-title"
          className="text-center text-3xl font-extrabold tracking-tight text-balance mobile:text-4xl"
        >
          {t('landing.home.why.title')}
        </h2>
        <p className="mt-4 text-center leading-7 whitespace-pre-line text-pretty text-muted-foreground">
          {t('landing.home.why.lede')}
        </p>
        <ul className="mt-10 grid gap-4 md:grid-cols-3">
          {PILLARS.map(({ key, icon: Icon }) => (
            <li key={key} className="rounded-2xl border border-border bg-card/70 p-6">
              <Icon className="size-7 text-primary" aria-hidden="true" />
              <h3 className="mt-4 text-lg font-semibold">{t(`landing.home.why.${key}.title`)}</h3>
              <p className="mt-2 text-sm leading-6 text-muted-foreground">
                {t(`landing.home.why.${key}.body`)}
              </p>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
