import type { Metadata } from 'next';

import { GuideHome } from '@/components/user-guide/GuideHome';
import { initI18next, validateLanguage } from '@/i18n';
import { guideHomeView } from '@/lib/user-guide/view';

/** The user guide's home, reached from the help page (docs/technical/USER_GUIDE.md). */

interface GuidePageProps {
  params: Promise<{ lng: string }>;
}

export async function generateMetadata({ params }: GuidePageProps): Promise<Metadata> {
  const { t } = await initI18next((await params).lng);
  return { title: `${t('user_guide.title')} - LIA` };
}

export default async function GuidePage({ params }: GuidePageProps) {
  const lng = validateLanguage((await params).lng);
  const { t } = await initI18next(lng);
  return <GuideHome lng={lng} view={guideHomeView(lng, t)} />;
}
