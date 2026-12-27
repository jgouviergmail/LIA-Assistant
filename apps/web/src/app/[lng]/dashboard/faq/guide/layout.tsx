import type { ReactNode } from 'react';

import { ScopedTranslations } from '@/components/ScopedTranslations';
import { GuideFrame } from '@/components/user-guide/GuideFrame';
import { validateLanguage } from '@/i18n';
import { guideChapterCards } from '@/lib/user-guide/view';
import '@/styles/user-guide.css';

/** The guide's own labels, and the list of chapters that stays from one to the next. */
export default async function GuideLayout({
  children,
  params,
}: {
  children: ReactNode;
  params: Promise<{ lng: string }>;
}) {
  const lng = validateLanguage((await params).lng);
  return (
    <ScopedTranslations lng={lng} scopes={['user_guide']}>
      <GuideFrame lng={lng} chapters={guideChapterCards(lng)}>
        {children}
      </GuideFrame>
    </ScopedTranslations>
  );
}
