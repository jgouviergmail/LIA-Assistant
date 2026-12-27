'use client';

/**
 * One theme of the user guide: from what it is good for, to how it is done, to
 * the settings it needs.
 *
 * Everything that names a page or a setting this instance does not offer is left
 * out (`lib/user-guide/offer.ts`); an empty rubric goes with it.
 */

import Link from 'next/link';

import { Button } from '@/components/ui/button';
import { SectionHeader } from '@/components/ui/section-header';
import { useGuideOffer } from '@/hooks/useGuideOffer';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { TextTranslator } from '@/i18n/types';
import { DESTINATION_ICONS } from '@/lib/dashboard-nav-icons';
import {
  CircleHelp,
  Lightbulb,
  ListOrdered,
  MessageSquare,
  SlidersHorizontal,
  Sparkles,
  Star,
  type LucideIcon,
} from '@/lib/icons';
import { SETTINGS_SECTION_ICONS } from '@/lib/settings-section-icons';
import { guideChapter } from '@/lib/user-guide/chapters';
import { guideFaqHref, guidePageHref, guideSettingHref } from '@/lib/user-guide/links';
import { offeredContent, type GuideOffer } from '@/lib/user-guide/offer';
import { guidePageLabelKey } from '@/lib/user-guide/references';
import { typeset } from '@/lib/user-guide/typography';
import type { GuideCaseView, GuideChapterView, GuideStepView } from '@/lib/user-guide/view';
import { GUIDE_CHAPTER_VISUALS } from '@/lib/user-guide/visuals';

import { GuideScene } from './GuideScene';
import { GuideRubrics } from './GuideRubrics';
import { GuideSettings } from './GuideSettings';
import { GuideText } from './GuideText';
import { TryInChat } from './TryInChat';

interface Door {
  key: string;
  href: string;
  icon: LucideIcon;
  label: string;
}

/** Where the theme is lived: its pages, or its first setting when it has none. */
function chapterDoors(
  lng: Language,
  view: GuideChapterView,
  offer: GuideOffer,
  t: TextTranslator
): readonly Door[] {
  const pages = guideChapter(view.id).pages.filter(offer.page);
  if (pages.length > 0) {
    return pages.map(page => ({
      key: page,
      href: guidePageHref(lng, page),
      icon: DESTINATION_ICONS[page],
      label: t(guidePageLabelKey(page)),
    }));
  }
  const setting = view.settings.find(entry => offer.setting(entry.token));
  if (!setting) return [];
  return [
    {
      key: setting.token,
      href: guideSettingHref(lng, setting.token),
      icon: SETTINGS_SECTION_ICONS[setting.token],
      label: setting.title,
    },
  ];
}

function Doors({ doors, t }: { doors: readonly Door[]; t: TextTranslator }) {
  return (
    <div className="flex flex-wrap gap-2.5">
      {doors.map(({ key, href, icon: Icon, label }, rank) => (
        <Button key={key} asChild variant={rank === 0 ? 'default' : 'softPrimary'}>
          <Link href={href} prefetch={false}>
            <Icon aria-hidden="true" />
            {t('user_guide.open', { place: label })}
          </Link>
        </Button>
      ))}
    </div>
  );
}

function CaseCard({ lng, entry }: { lng: Language; entry: GuideCaseView }) {
  const Icon = entry.say ? MessageSquare : Sparkles;
  return (
    <li className="flex min-w-0 flex-col gap-3 rounded-surface border border-border bg-card p-5 shadow-sm">
      <h3 className="flex items-start gap-2.5 font-semibold leading-snug">
        <Icon aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
        <span className="min-w-0">{entry.title}</span>
      </h3>
      {entry.say && (
        <p className="w-fit rounded-lg rounded-tl-none border border-primary/30 bg-primary/10 px-3.5 py-2.5 text-sm leading-snug">
          {typeset(lng, entry.say)}
        </p>
      )}
      <p className="text-sm leading-relaxed text-muted-foreground">
        <GuideText lng={lng} text={entry.then} />
      </p>
      {entry.say && <TryInChat lng={lng} sentence={entry.say} className="mt-auto self-start" />}
    </li>
  );
}

function Steps({ lng, steps }: { lng: Language; steps: readonly GuideStepView[] }) {
  return (
    <ol className="max-w-2xl">
      {steps.map((step, rank) => (
        <li key={step.title} className="group relative flex gap-4 pb-7 last:pb-0">
          {/* The line that leads to the next step. */}
          <span
            aria-hidden="true"
            className="absolute bottom-1 left-[1.0625rem] top-10 w-0.5 rounded-full bg-primary/20 group-last:hidden"
          />
          <span
            aria-hidden="true"
            className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-primary/30 bg-primary/10 text-sm font-semibold tabular-nums text-primary"
          >
            {rank + 1}
          </span>
          <div className="min-w-0 pt-1.5">
            <h3 className="font-semibold leading-snug">{step.title}</h3>
            <p className="mt-1.5 text-sm leading-relaxed text-muted-foreground">
              <GuideText lng={lng} text={step.text} />
            </p>
          </div>
        </li>
      ))}
    </ol>
  );
}

function Tips({ lng, tips }: { lng: Language; tips: GuideChapterView['tips'] }) {
  return (
    <ul className="grid gap-3 @2xl:grid-cols-2">
      {tips.map((tip, rank) => (
        <li
          key={rank}
          className="flex gap-3 rounded-lg border border-border bg-card p-4 text-sm leading-relaxed"
        >
          <Lightbulb aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
          <span className="min-w-0">
            <GuideText lng={lng} text={tip} />
          </span>
        </li>
      ))}
    </ul>
  );
}

function HelpLinks({ lng, sections }: { lng: Language; sections: GuideChapterView['faq'] }) {
  return (
    <ul className="flex flex-wrap gap-2.5">
      {sections.map(({ section, title }) => (
        <li key={section}>
          <Button asChild variant="softPrimary">
            <Link href={guideFaqHref(lng, section)} prefetch={false}>
              {title}
            </Link>
          </Button>
        </li>
      ))}
    </ul>
  );
}

export interface GuideChapterProps {
  lng: Language;
  view: GuideChapterView;
}

export function GuideChapter({ lng, view }: GuideChapterProps) {
  const { t } = useTranslation(lng);
  const offer = useGuideOffer();
  const { icon, scene } = GUIDE_CHAPTER_VISUALS[view.id];

  const { cases, steps, settings, tips } = offeredContent(view, offer);

  const rubrics = [
    cases.length > 0 && {
      id: 'cases',
      icon: Star,
      title: t('user_guide.chapter.cases'),
      children: (
        <ul className="grid gap-4 @xl:grid-cols-2 @3xl:grid-cols-3">
          {cases.map(entry => (
            <CaseCard key={entry.title} lng={lng} entry={entry} />
          ))}
        </ul>
      ),
    },
    steps.length > 0 && {
      id: 'steps',
      icon: ListOrdered,
      title: t('user_guide.chapter.steps'),
      children: <Steps lng={lng} steps={steps} />,
    },
    settings.length > 0 && {
      id: 'settings',
      icon: SlidersHorizontal,
      title: t('user_guide.chapter.settings'),
      children: <GuideSettings lng={lng} settings={settings} t={t} />,
    },
    tips.length > 0 && {
      id: 'tips',
      icon: Lightbulb,
      title: t('user_guide.chapter.tips'),
      children: <Tips lng={lng} tips={tips} />,
    },
    {
      id: 'questions',
      icon: CircleHelp,
      title: t('user_guide.chapter.faq'),
      description: t('user_guide.chapter.faq_description'),
      children: <HelpLinks lng={lng} sections={view.faq} />,
    },
  ].filter(rubric => rubric !== false);

  return (
    <article>
      <GuideRubrics
        label={t('user_guide.outline')}
        opening={
          <div className="grid gap-6 @3xl:grid-cols-2 @3xl:items-center @3xl:gap-10">
            <div className="space-y-5">
              <SectionHeader level={1} icon={icon} title={view.title} />
              <p className="text-lg leading-relaxed text-muted-foreground">{view.promise}</p>
              <Doors doors={chapterDoors(lng, view, offer, t)} t={t} />
            </div>
            <GuideScene lng={lng} scene={scene} words={view.scene} className="@3xl:min-h-80" />
          </div>
        }
        rubrics={rubrics}
      />
    </article>
  );
}
