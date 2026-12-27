'use client';

/**
 * The home of the user guide: a search, a welcome, the first steps, the whole
 * application at a glance, then every theme, and two doors for the questions left.
 *
 * A search takes the page over: its answers stand right under the field, and only the
 * two doors stay below them, for what the guide does not answer.
 */

import Link from 'next/link';

import { Button } from '@/components/ui/button';
import { SearchInput } from '@/components/ui/search-input';
import { SectionHeader } from '@/components/ui/section-header';
import { useGuideOffer } from '@/hooks/useGuideOffer';
import { GUIDE_SEARCH_MAX_CHARS, useGuideSearch } from '@/hooks/useGuideSearch';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import {
  ArrowLeft,
  BookOpen,
  CircleHelp,
  Compass,
  Footprints,
  HelpCircle,
  LayoutGrid,
} from '@/lib/icons';
import { GUIDE_FIRST_STEPS_ANCHOR, GUIDE_THEMES_ANCHOR, helpHref } from '@/lib/user-guide/links';
import type { GuideHomeView } from '@/lib/user-guide/view';
import { cn } from '@/lib/utils';

import { GuideFirstSteps } from './GuideFirstSteps';
import { GuideGlance } from './GuideGlance';
import { GuideHero } from './GuideHero';
import { GuideRubrics } from './GuideRubrics';
import { GuideSearchResults } from './GuideSearchResults';
import { GuideThemes } from './GuideThemes';
import { TryInChat } from './TryInChat';

export interface GuideHomeProps {
  lng: Language;
  view: GuideHomeView;
}

export function GuideHome({ lng, view }: GuideHomeProps) {
  const { t } = useTranslation(lng);
  const offer = useGuideOffer();
  const { query, setQuery, found, leaveInAddress } = useGuideSearch(lng, view, offer);

  const tour = [
    {
      id: GUIDE_FIRST_STEPS_ANCHOR,
      icon: Footprints,
      title: t('user_guide.first_steps.title'),
      description: t('user_guide.first_steps.description'),
      children: <GuideFirstSteps lng={lng} steps={view.steps} offer={offer} />,
    },
    {
      id: 'glance',
      icon: Compass,
      title: t('user_guide.glance.title'),
      description: t('user_guide.glance.description'),
      children: <GuideGlance lng={lng} pages={view.pages} offer={offer} />,
    },
    {
      id: GUIDE_THEMES_ANCHOR,
      icon: LayoutGrid,
      title: t('user_guide.themes.title'),
      description: t('user_guide.themes.description'),
      children: <GuideThemes lng={lng} chapters={view.chapters} offer={offer} />,
    },
  ];
  const questions = {
    id: 'questions',
    icon: CircleHelp,
    title: t('user_guide.closing.title'),
    description: t('user_guide.closing.text'),
    children: (
      <div className="flex flex-wrap gap-2.5">
        <TryInChat
          lng={lng}
          sentence={
            found
              ? t('user_guide.closing.about', { query: query.trim() })
              : t('user_guide.closing.question')
          }
          label={t('user_guide.closing.ask')}
          size="default"
        />
        <Button asChild variant="softPrimary">
          <Link href={helpHref(lng)}>
            <HelpCircle aria-hidden="true" />
            {t('user_guide.closing.faq')}
          </Link>
        </Button>
      </div>
    ),
  };

  return (
    <GuideRubrics
      label={t('user_guide.outline')}
      opening={
        <div className="space-y-6">
          <div className="space-y-2">
            <Button asChild variant="ghost" size="sm" className="-ml-2">
              <Link href={helpHref(lng)}>
                <ArrowLeft aria-hidden="true" />
                {t('navigation.faq')}
              </Link>
            </Button>
            <SectionHeader
              level={1}
              icon={BookOpen}
              title={t('user_guide.title')}
              description={t('user_guide.subtitle')}
            />
          </div>
          <div className="max-w-xl">
            <SearchInput
              value={query}
              onSearchChange={setQuery}
              debounceMs={0}
              maxLength={GUIDE_SEARCH_MAX_CHARS}
              placeholder={t('user_guide.search.label')}
              aria-label={t('user_guide.search.label')}
              clearLabel={t('user_guide.search.clear')}
            />
            {/* Always there, so that the count is announced; the empty state shows its own. */}
            <p
              role="status"
              className={cn('mt-2 text-sm text-muted-foreground', !found?.length && 'sr-only')}
            >
              {found && t('user_guide.search.found', { count: found.length })}
            </p>
          </div>
          {found ? (
            <GuideSearchResults
              lng={lng}
              query={query}
              found={found}
              onClear={() => setQuery('')}
              onOpen={leaveInAddress}
            />
          ) : (
            <GuideHero lng={lng} words={view.welcome} />
          )}
        </div>
      }
      rubrics={found ? [questions] : [...tour, questions]}
    />
  );
}
