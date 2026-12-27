import type { Metadata } from 'next';
import { redirect } from 'next/navigation';

import { GuideChapter } from '@/components/user-guide/GuideChapter';
import { initI18next, validateLanguage } from '@/i18n';
import { isGuideChapterId } from '@/lib/user-guide/chapters';
import { guideHomeHref } from '@/lib/user-guide/links';
import { guideTexts } from '@/lib/user-guide/texts';
import { guideChapterView } from '@/lib/user-guide/view';

/**
 * One theme of the user guide (docs/technical/USER_GUIDE.md).
 *
 * An address that names no chapter opens the guide: a chapter can be renamed or
 * withdrawn, and an old favourite still lands somewhere useful.
 */

interface GuideChapterPageProps {
  params: Promise<{ lng: string; chapter: string }>;
}

export async function generateMetadata({ params }: GuideChapterPageProps): Promise<Metadata> {
  const { lng, chapter } = await params;
  if (!isGuideChapterId(chapter)) return {};
  return { title: `${guideTexts(validateLanguage(lng)).chapters[chapter].title} - LIA` };
}

export default async function GuideChapterPage({ params }: GuideChapterPageProps) {
  const { lng: lngParam, chapter } = await params;
  const lng = validateLanguage(lngParam);
  if (!isGuideChapterId(chapter)) redirect(guideHomeHref(lng));
  const { t } = await initI18next(lng);
  return <GuideChapter lng={lng} view={guideChapterView(lng, chapter, t)} />;
}
