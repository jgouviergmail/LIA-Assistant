'use client';

import { useRouter, useSearchParams } from 'next/navigation';
import { useEffect } from 'react';

import { SmsWorkspace } from '@/components/sms/SmsWorkspace';
import { LoadingAnnouncement } from '@/components/ui/loading-announcement';
import { Skeleton } from '@/components/ui/skeleton';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useLanguageParam } from '@/hooks/useLanguageParam';
import { workbenchAvailable } from '@/lib/workbench/availability';
import { sectionPath } from '@/lib/workbench/sections';
import { buildLocalizedPath } from '@/utils/i18n-path-utils';

/**
 * The SMS' stable address: every link a notification, a chat card or a bookmark carries
 * (`?message=`, `?to=`) names this route.
 *
 * Since 2026-12-01 (owner) the SMS are a section of « Tools », right after the mailbox:
 * where the instance offers the tools, this address forwards there with what the link
 * carried. Where it offers the SMS and no tools, the page is drawn here, as before.
 */
export default function SmsPage({ params }: { params: Promise<{ lng: string }> }) {
  const lng = useLanguageParam(params);
  const { config } = useAppConfig();
  const router = useRouter();
  const query = useSearchParams().toString();
  const inTools = workbenchAvailable(config);

  useEffect(() => {
    if (!inTools) return;
    const path = buildLocalizedPath(sectionPath('sms'), lng);
    router.replace(query ? `${path}?${query}` : path);
  }, [inTools, lng, query, router]);

  // Until the configuration says where the SMS live, and on the way to « Tools », nothing
  // of them is read here: the page that draws them reads them once.
  if (config === null || inTools) {
    return (
      <div>
        <LoadingAnnouncement />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }
  return <SmsWorkspace lng={lng} />;
}
