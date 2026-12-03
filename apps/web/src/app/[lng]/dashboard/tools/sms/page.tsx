'use client';

import { SmsTool } from '@/components/workbench/sms/SmsTool';
import { useLanguageParam } from '@/hooks/useLanguageParam';

/** `/dashboard/tools/sms`: the SMS a phone forwards, by hand, beside the mailbox. */
export default function ToolsSmsPage({ params }: { params: Promise<{ lng: string }> }) {
  const lng = useLanguageParam(params);
  return <SmsTool lng={lng} />;
}
