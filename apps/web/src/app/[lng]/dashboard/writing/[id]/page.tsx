import { notFound } from 'next/navigation';
import { WritingWorkspace } from '@/components/writing/WritingWorkspace';
import { isLanguage } from '@/i18n/settings';

export default async function WritingDocumentPage({
  params,
}: {
  params: Promise<{ lng: string; id: string }>;
}) {
  const { lng, id } = await params;
  if (!isLanguage(lng) || !/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i.test(id)) notFound();
  return <WritingWorkspace lng={lng} id={id} />;
}
