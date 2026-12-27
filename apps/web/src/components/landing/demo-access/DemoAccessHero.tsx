/**
 * The top of the demo page (owner's direction of 2026-12-20): what the demo is, the four things
 * to know before going in, the nine rules and what is on or off folded just below them — all of
 * it BEFORE the button, as the demonstrator's invitation always held — then the button, and why
 * the demo asks for an e-mail address, where a hesitating visitor needs it: beside the button,
 * with the code that erases the address.
 *
 * Rendered on the server; the button and the capability lists are islands reading the page's
 * one read of the demonstrator (`DemoAvailabilityProvider`).
 */

import { initI18next } from '@/i18n';
import type { Language } from '@/i18n/settings';
import { HeroCompanion } from '@/components/landing/home/HeroCompanion';
import { ArrowUpRight, ShieldCheck } from '@/lib/icons';

import { DemoCapabilityDetails } from './DemoCapabilityDetails';
import { DemoOpenButton } from './DemoOpenButton';
import { DEMO_FACTS_COUNT, DEMO_LIMITS } from './demo-limits';

/** The public file that erases every demo account, its address included, each night. */
export const DEMO_PURGE_CODE_URL =
  'https://github.com/jgouviergmail/LIA-Assistant/blob/main/apps/api/src/infrastructure/scheduler/demo_account_purge.py';

const ACCESS = 'showroom.access';
const LIMITS = 'showroom.live_invitation.limits';

export async function DemoAccessHero({ lng }: { lng: Language | string }) {
  const { t } = await initI18next(lng);

  return (
    <section className="landing-section relative z-10 mx-auto grid w-full max-w-6xl items-center gap-10 gutter-page pt-28 pb-16 lg:grid-cols-[minmax(0,1fr)_auto]">
      <div className="flex min-w-0 flex-col gap-6">
        <div className="flex flex-col gap-4">
          <p className="text-sm font-semibold uppercase tracking-wide text-primary">
            {t(`${ACCESS}.kicker`)}
          </p>
          <h1 className="text-4xl mobile:text-5xl font-extrabold tracking-tight">
            {t(`${ACCESS}.title`)}
          </h1>
          <p className="text-lg leading-8 text-muted-foreground">{t(`${ACCESS}.lede`)}</p>
        </div>

        <div className="flex flex-col gap-3">
          <h2 id="demo-good-to-know" className="text-base font-semibold">
            {t(`${ACCESS}.good_to_know`)}
          </h2>
          <ul aria-labelledby="demo-good-to-know" className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {DEMO_LIMITS.slice(0, DEMO_FACTS_COUNT).map(({ key, icon: Icon }) => (
              <li
                key={key}
                className="flex items-center gap-3 rounded-lg border bg-card/60 px-4 py-3 text-sm font-medium"
              >
                <Icon className="size-5 shrink-0 text-primary" aria-hidden="true" />
                {t(`${ACCESS}.facts.${key}`)}
              </li>
            ))}
          </ul>

          <details
            data-testid="demo-rules"
            className="rounded-lg border bg-background/60 px-4 py-3"
          >
            <summary className="cursor-pointer text-sm font-semibold focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
              {t(`${ACCESS}.rules`)}
            </summary>
            <ul className="mt-3 grid grid-cols-1 gap-2.5 sm:grid-cols-2 sm:gap-x-8">
              {DEMO_LIMITS.map(({ key, icon: Icon }) => (
                <li key={key} className="flex items-start gap-2.5 text-sm leading-6">
                  <Icon className="mt-1 size-4 shrink-0 text-primary" aria-hidden="true" />
                  <span>{t(`${LIMITS}.${key}`)}</span>
                </li>
              ))}
            </ul>
          </details>
          <DemoCapabilityDetails summary={t(`${ACCESS}.capabilities`)} />
        </div>

        <DemoOpenButton
          label={t(`${ACCESS}.open`)}
          pausedLabel={t(`${ACCESS}.paused`)}
          newTabLabel={t(`${ACCESS}.new_tab`)}
          pausedNote={t(`${ACCESS}.paused_note`)}
          className="self-start"
        />

        <aside
          aria-labelledby="demo-email"
          className="flex gap-3 rounded-lg border bg-card/60 px-4 py-4"
        >
          <ShieldCheck className="mt-0.5 size-5 shrink-0 text-primary" aria-hidden="true" />
          <div className="flex flex-col gap-1.5">
            <h2 id="demo-email" className="text-sm font-semibold">
              {t(`${ACCESS}.email.title`)}
            </h2>
            <p className="text-sm leading-6 whitespace-pre-line text-pretty text-muted-foreground">
              {t(`${ACCESS}.email.body`)}
            </p>
            <a
              href={DEMO_PURGE_CODE_URL}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 self-start text-sm font-medium text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              {t(`${ACCESS}.email.code_link`)}
              <ArrowUpRight className="size-4" aria-hidden="true" />
            </a>
          </div>
        </aside>
      </div>

      <div className="hidden justify-center lg:flex">
        <HeroCompanion expression="joy" />
      </div>
    </section>
  );
}
