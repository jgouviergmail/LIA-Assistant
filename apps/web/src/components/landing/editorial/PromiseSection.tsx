import { Compass, Network, ShieldCheck } from '@/lib/icons';
import { initI18next } from '@/i18n';
import { FadeInOnScroll } from '../FadeInOnScroll';

const PROMISES = [
  { key: 'ecosystem', icon: Network },
  { key: 'trust', icon: ShieldCheck },
  { key: 'freedom', icon: Compass },
] as const;

/** The fuller introduction follows the hero, where it can be read at an easy pace. */
export async function PromiseSection({ lng }: { lng: string }) {
  const { t } = await initI18next(lng);

  return (
    <section
      aria-labelledby="landing-promise-title"
      className="landing-section relative isolate overflow-hidden border-y border-border/60 bg-card/70 py-10 sm:py-16"
    >
      <div
        aria-hidden="true"
        className="landing-promise-glow pointer-events-none absolute -right-36 -top-56 size-[30rem] rounded-full bg-primary/5 blur-3xl"
      />
      <div className="relative mx-auto max-w-6xl gutter-page">
        <FadeInOnScroll>
          {/* Centred, as every big title of the page and its subtitle (owner, 2026-12-05). */}
          <div className="text-center">
            <p className="text-sm font-medium text-primary">{t('landing.promise.eyebrow')}</p>
            <h2
              id="landing-promise-title"
              className="mt-4 text-3xl font-bold tracking-tight text-foreground mobile:text-4xl"
            >
              {t('landing.promise.title')}
            </h2>
            <p className="mt-5 leading-7 text-muted-foreground">{t('landing.promise.lead')}</p>
          </div>
        </FadeInOnScroll>

        <div className="mt-8 grid gap-4 md:grid-cols-3">
          {PROMISES.map(({ key, icon: Icon }) => (
            <FadeInOnScroll key={key}>
              <article className="h-full rounded-2xl border border-border/70 bg-background/80 p-5 shadow-sm sm:p-6">
                <div className="flex items-center justify-between">
                  <span className="flex size-11 items-center justify-center rounded-xl bg-primary/10 text-primary">
                    <Icon className="size-5" aria-hidden="true" />
                  </span>
                </div>
                <h3 className="mt-4 text-lg font-semibold tracking-tight text-foreground">
                  {t(`landing.promise.${key}.title`)}
                </h3>
                <p className="mt-3 text-sm leading-6 text-muted-foreground">
                  {t(`landing.promise.${key}.body`)}
                </p>
              </article>
            </FadeInOnScroll>
          ))}
        </div>
      </div>
    </section>
  );
}
