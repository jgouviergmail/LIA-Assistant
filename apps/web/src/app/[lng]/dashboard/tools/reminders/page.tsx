'use client';

import { RemindersTool } from '@/components/workbench/reminders/RemindersTool';
import { useLanguageParam } from '@/hooks/useLanguageParam';

/** `/dashboard/tools/reminders`: what LIA will remind, by hand, right after the tasks. */
export default function ToolsRemindersPage({ params }: { params: Promise<{ lng: string }> }) {
  const lng = useLanguageParam(params);
  return <RemindersTool lng={lng} />;
}
