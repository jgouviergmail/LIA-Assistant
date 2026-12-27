/**
 * « Les questions qu'on se pose » — the cautious visitor's and the technician's answers, in
 * native disclosures, published as `FAQPage` structured data built from the very same words
 * (search engines and AI assistants read what the page shows, nothing else). Then one line of
 * proofs whose figures the code owns (`LANDING_STATS`).
 */

import { initI18next } from '@/i18n';
import type { Language } from '@/i18n/settings';
import { FAQPageJsonLd } from '@/components/seo/JsonLd';
import {
  AUDIT_REPORT_URL,
  INSTALL_COMMAND,
  INSTALL_GUIDE_URL,
  LANDING_STATS,
} from '@/components/landing/constants';
import { formatNumber } from '@/lib/format';
import { ChevronDown } from '@/lib/icons';

const GITHUB_REPO_URL = 'https://github.com/jgouviergmail/LIA-Assistant';

/** The questions, in the order a visitor asks them. */
const QUESTIONS = ['what', 'chatgpt', 'data', 'cost', 'skills', 'phone', 'install'] as const;

/** The id of the section, for the reading bar. */
export const HOME_QUESTIONS_ANCHOR = 'questions';

export async function HomeQuestions({ lng }: { lng: Language | string }) {
  const { t } = await initI18next(lng);
  const lang = lng as Language;

  const items = QUESTIONS.map(id => ({
    id,
    question: t(`landing.home.faq.items.${id}.q`),
    answer: t(`landing.home.faq.items.${id}.a`),
  }));

  return (
    <section
      id={HOME_QUESTIONS_ANCHOR}
      aria-labelledby="questions-title"
      className="landing-section scroll-mt-24 py-16 sm:py-24"
    >
      <FAQPageJsonLd questions={items.map(({ question, answer }) => ({ question, answer }))} />
      <div className="mx-auto w-full max-w-7xl gutter-page">
        <h2
          id="questions-title"
          className="text-center text-3xl font-extrabold tracking-tight text-balance mobile:text-4xl"
        >
          {t('landing.home.faq.title')}
        </h2>
        <div className="mt-10 flex flex-col gap-3">
          {items.map(({ id, question, answer }) => (
            <details
              key={id}
              className="group rounded-2xl border border-border bg-card/70 [&_summary::-webkit-details-marker]:hidden"
            >
              <summary className="flex cursor-pointer list-none items-center justify-between gap-4 rounded-2xl p-5 text-base font-semibold text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
                {/* `text-pretty`: a question never ends on a lone « ? » (French puts a
                    space before it, and the line may break there). */}
                <span className="text-pretty">{question}</span>
                <ChevronDown
                  className="size-5 shrink-0 text-primary transition-transform group-open:rotate-180"
                  aria-hidden="true"
                />
              </summary>
              <div className="px-5 pb-5">
                <p data-answer className="text-sm leading-6 text-muted-foreground">
                  {answer}
                </p>
                {id === 'install' && (
                  <>
                    <pre className="mt-4 overflow-x-auto rounded-lg border border-border bg-background/80 p-3 text-xs leading-5 text-foreground">
                      <code>{INSTALL_COMMAND}</code>
                    </pre>
                    <a
                      href={INSTALL_GUIDE_URL}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="mt-3 inline-flex text-sm font-semibold text-primary hover:underline"
                    >
                      {t('landing.home.faq.install_guide')}
                    </a>
                  </>
                )}
              </div>
            </details>
          ))}
        </div>
        <p
          data-testid="home-proofs"
          className="mt-8 text-center text-sm leading-6 text-muted-foreground"
        >
          {t('landing.home.faq.proofs', {
            tests: formatNumber(LANDING_STATS.tests, lang),
            releases: formatNumber(LANDING_STATS.releases, lang),
          })}
          {' · '}
          <a
            href={GITHUB_REPO_URL}
            target="_blank"
            rel="noopener noreferrer"
            className="underline underline-offset-2 hover:text-foreground"
          >
            {t('landing.home.faq.proof_code')}
          </a>
          {' · '}
          <a
            href={AUDIT_REPORT_URL}
            target="_blank"
            rel="noopener noreferrer"
            className="underline underline-offset-2 hover:text-foreground"
          >
            {t('landing.home.faq.proof_audit')}
          </a>
        </p>
      </div>
    </section>
  );
}
