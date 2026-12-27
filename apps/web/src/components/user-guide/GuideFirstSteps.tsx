'use client';

/**
 * The first steps of a new account, one tile each.
 *
 * A tile opens the place where the step is done, and its chapter tells more. What
 * is already set says so in the words of the settings (`SettingState`); nothing is
 * stored and nothing is ticked by hand: the home page's checklist does that.
 */

import Link from 'next/link';

import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { DESTINATION_ICONS } from '@/lib/dashboard-nav-icons';
import { ArrowRight } from '@/lib/icons';
import { SETTINGS_SEARCH_META } from '@/lib/settings-search';
import { SETTINGS_SECTION_ICONS } from '@/lib/settings-section-icons';
import { GUIDE_FIRST_STEPS, type GuideFirstStepDefinition } from '@/lib/user-guide/chapters';
import { guideChapterHref, guidePageHref, guideSettingHref } from '@/lib/user-guide/links';
import type { GuideOffer } from '@/lib/user-guide/offer';
import { guidePageLabelKey } from '@/lib/user-guide/references';
import type { GuideFirstStepView } from '@/lib/user-guide/view';

import { GuideText } from './GuideText';
import { SettingState, useSettingStates } from './SettingState';

/** Where a step is done: the page or the setting it opens, under its own name and icon. */
function stepDoor(lng: Language, step: GuideFirstStepDefinition) {
  return step.page !== undefined
    ? {
        href: guidePageHref(lng, step.page),
        icon: DESTINATION_ICONS[step.page],
        labelKey: guidePageLabelKey(step.page),
      }
    : {
        href: guideSettingHref(lng, step.setting),
        icon: SETTINGS_SECTION_ICONS[step.setting],
        labelKey: SETTINGS_SEARCH_META[step.setting].titleKey,
      };
}

function stepIsOffered(step: GuideFirstStepDefinition, offer: GuideOffer): boolean {
  return step.page !== undefined ? offer.page(step.page) : offer.setting(step.setting);
}

export interface GuideFirstStepsProps {
  lng: Language;
  steps: readonly GuideFirstStepView[];
  offer: GuideOffer;
}

export function GuideFirstSteps({ lng, steps, offer }: GuideFirstStepsProps) {
  const { t } = useTranslation(lng);
  const states = useSettingStates();
  const offered = steps.filter(step => stepIsOffered(GUIDE_FIRST_STEPS[step.id], offer));
  return (
    <ol className="grid gap-4 @xl:grid-cols-2 @4xl:grid-cols-3 @6xl:grid-cols-4">
      {offered.map((step, rank) => {
        const definition: GuideFirstStepDefinition = GUIDE_FIRST_STEPS[step.id];
        const door = stepDoor(lng, definition);
        const Icon = door.icon;
        return (
          <li
            key={step.id}
            className="relative flex min-w-0 flex-col rounded-surface border border-border bg-card p-5 shadow-sm transition-colors focus-within:border-primary/60 hover:border-primary/60"
          >
            <div className="flex items-center gap-3">
              <span
                aria-hidden="true"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-primary/30 bg-primary/10 text-sm font-semibold tabular-nums text-primary"
              >
                {rank + 1}
              </span>
              <Icon aria-hidden="true" className="h-5 w-5 shrink-0 text-primary" />
              {definition.setting !== undefined && (
                <span className="ml-auto">
                  <SettingState token={definition.setting} states={states} t={t} />
                </span>
              )}
            </div>
            <h3 className="mt-3.5 font-semibold leading-snug">{step.title}</h3>
            <p className="mt-1.5 text-sm leading-relaxed text-muted-foreground">
              <GuideText lng={lng} text={step.text} />
            </p>
            <div className="mt-auto flex flex-col items-start gap-2 pt-4 text-sm">
              {/* Its hit area is the tile; the links of the text and the chapter's stay above. */}
              <Link
                href={door.href}
                prefetch={false}
                className="inline-flex items-center gap-1.5 rounded-sm font-semibold text-primary after:absolute after:inset-0 after:rounded-surface focus-visible:outline-none focus-visible:after:ring-2 focus-visible:after:ring-ring"
              >
                {t('user_guide.open', { place: t(door.labelKey) })}
                <ArrowRight aria-hidden="true" className="h-4 w-4 shrink-0" />
              </Link>
              <Link
                href={guideChapterHref(lng, definition.chapter)}
                className="relative z-10 rounded-sm text-muted-foreground underline decoration-border underline-offset-4 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                {t('user_guide.first_steps.more')}
                <span className="sr-only">{`: ${step.title}`}</span>
              </Link>
            </div>
          </li>
        );
      })}
    </ol>
  );
}
