import { WritingLibrary } from '@/components/writing/WritingLibrary';
import { isLanguage } from '@/i18n/settings';

export default async function WritingPage({ params }: { params: Promise<{ lng: string }> }) {
  const { lng } = await params;
  return isLanguage(lng) ? <WritingLibrary lng={lng} /> : null;
}
