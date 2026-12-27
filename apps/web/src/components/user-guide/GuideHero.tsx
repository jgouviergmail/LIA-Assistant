'use client';

/**
 * The welcome of the guide: the reader's own companion, what LIA is in a
 * sentence, a small scene, and the three gestures everything else rests on.
 */

import dynamic from 'next/dynamic';

import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { useLiaGender } from '@/hooks/useLiaGender';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import {
  Footprints,
  LayoutGrid,
  MessageSquare,
  Search,
  ThumbsUp,
  type LucideIcon,
} from '@/lib/icons';
import { GUIDE_FIRST_STEPS_ANCHOR, GUIDE_THEMES_ANCHOR } from '@/lib/user-guide/links';
import type { SceneWords } from '@/lib/user-guide/texts';
import { GUIDE_WELCOME_SCENE } from '@/lib/user-guide/visuals';
import { useEyesWidgetStore } from '@/stores/eyesWidgetStore';

import { GuideScene } from './GuideScene';

// The home page's own miniature, loaded apart: the face's engine is heavy.
const SelectedCompanionPortrait = dynamic(
  () =>
    import('@/components/psyche/SelectedCompanionPortrait').then(
      module => module.SelectedCompanionPortrait
    ),
  { ssr: false }
);

/** Ask, let LIA work, decide: the three gestures of every request. */
const GESTURES: readonly { id: 'ask' | 'work' | 'decide'; icon: LucideIcon }[] = [
  { id: 'ask', icon: MessageSquare },
  { id: 'work', icon: Search },
  { id: 'decide', icon: ThumbsUp },
];

export function GuideHero({ lng, words }: { lng: Language; words: SceneWords }) {
  const { t } = useTranslation(lng);
  const { isMale, mounted } = useLiaGender();
  const styleId = useEyesWidgetStore(state => state.style);
  return (
    <Card className="overflow-hidden">
      <div className="grid gap-8 p-5 sm:p-8 @4xl:grid-cols-2 @4xl:items-center">
        <div className="space-y-5">
          <div className="flex h-16 w-16 items-center justify-center">
            <span className="inline-flex scale-[1.6]">
              <SelectedCompanionPortrait
                styleId={styleId}
                variant={isMale ? 'male' : 'female'}
                expression="neutral"
                animate={mounted}
              />
            </span>
          </div>
          <h2 className="text-2xl font-semibold leading-tight tracking-tight text-balance sm:text-3xl">
            {t('user_guide.hero.title')}
          </h2>
          <p className="max-w-prose text-base leading-relaxed text-muted-foreground">
            {t('user_guide.hero.text')}
          </p>
          <div className="flex flex-wrap gap-3">
            <Button asChild>
              <a href={`#${GUIDE_FIRST_STEPS_ANCHOR}`}>
                <Footprints aria-hidden="true" />
                {t('user_guide.hero.first_steps')}
              </a>
            </Button>
            <Button asChild variant="softPrimary">
              <a href={`#${GUIDE_THEMES_ANCHOR}`}>
                <LayoutGrid aria-hidden="true" />
                {t('user_guide.hero.themes')}
              </a>
            </Button>
          </div>
        </div>
        <GuideScene
          lng={lng}
          scene={GUIDE_WELCOME_SCENE}
          words={words}
          className="min-h-72 @4xl:min-h-80"
        />
      </div>
      <ol className="grid divide-y divide-border border-t border-border @2xl:grid-cols-3 @2xl:divide-x @2xl:divide-y-0">
        {GESTURES.map(({ id, icon: Icon }) => (
          <li key={id} className="flex items-start gap-3.5 p-5 sm:p-6">
            <span className="flex shrink-0 rounded-lg bg-primary/10 p-2">
              <Icon aria-hidden="true" className="h-5 w-5 text-primary" />
            </span>
            <span className="min-w-0">
              <span className="block font-semibold">{t(`user_guide.gestures.${id}.title`)}</span>
              <span className="mt-1 block text-sm leading-relaxed text-muted-foreground">
                {t(`user_guide.gestures.${id}.text`)}
              </span>
            </span>
          </li>
        ))}
      </ol>
    </Card>
  );
}
