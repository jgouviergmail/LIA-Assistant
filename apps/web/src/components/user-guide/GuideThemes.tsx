'use client';

/** Every chapter, by family. */

import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { GUIDE_GROUPS } from '@/lib/user-guide/chapters';
import { guideChapterHref, guideGroupAnchor } from '@/lib/user-guide/links';
import { offeredChapters, type GuideOffer } from '@/lib/user-guide/offer';
import type { GuideChapterCard } from '@/lib/user-guide/view';
import { GUIDE_GROUP_ICONS } from '@/lib/user-guide/visuals';

import { GuideChapterLink } from './GuideChapterLink';

export interface GuideThemesProps {
  lng: Language;
  chapters: readonly GuideChapterCard[];
  offer: GuideOffer;
}

export function GuideThemes({ lng, chapters, offer }: GuideThemesProps) {
  const { t } = useTranslation(lng);
  const offered = offeredChapters(chapters, offer);
  return (
    <div className="space-y-8">
      {GUIDE_GROUPS.map(group => {
        const members = offered.filter(chapter => chapter.group === group);
        if (members.length === 0) return null;
        const Icon = GUIDE_GROUP_ICONS[group];
        return (
          <section
            key={group}
            id={guideGroupAnchor(group)}
            aria-labelledby={`${guideGroupAnchor(group)}-title`}
            className="scroll-mt-[calc(6rem+var(--dashboard-bars-h,0px))] space-y-3"
          >
            <div>
              <h3
                id={`${guideGroupAnchor(group)}-title`}
                className="flex items-center gap-2 text-lg font-semibold"
              >
                <Icon aria-hidden="true" className="h-5 w-5 shrink-0 text-primary" />
                {t(`user_guide.groups.${group}.title`)}
              </h3>
              <p className="text-sm text-muted-foreground">
                {t(`user_guide.groups.${group}.text`)}
              </p>
            </div>
            <ul className="grid gap-3 @xl:grid-cols-2 @5xl:grid-cols-3">
              {members.map(({ id, title, promise }) => (
                <li key={id} className="min-w-0">
                  <GuideChapterLink chapter={id} href={guideChapterHref(lng, id)} title={title}>
                    {promise}
                  </GuideChapterLink>
                </li>
              ))}
            </ul>
          </section>
        );
      })}
    </div>
  );
}
