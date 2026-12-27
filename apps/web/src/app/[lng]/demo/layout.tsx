import type { ReactNode } from 'react';

import { ScopedTranslations } from '@/components/ScopedTranslations';
import { validateLanguage } from '@/i18n';

/**
 * The demo page's one browser reader of a route-scoped subtree: the demonstrator's capability
 * lists (`showroom.live_invitation`). Every other text of the page is rendered on the server.
 */
export default async function DemoLayout({
  children,
  params,
}: {
  children: ReactNode;
  params: Promise<{ lng: string }>;
}) {
  const lng = validateLanguage((await params).lng);
  return (
    <ScopedTranslations lng={lng} scopes={[{ root: 'showroom', keys: ['live_invitation'] }]}>
      {children}
    </ScopedTranslations>
  );
}
