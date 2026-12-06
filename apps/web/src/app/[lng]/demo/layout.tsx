import type { ReactNode } from 'react';

import { ScopedTranslations } from '@/components/ScopedTranslations';
import { validateLanguage } from '@/i18n';

/**
 * Demo interaction labels are not part of the shared public catalogue, nor
 * is the product demonstration it replays from the home page.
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
    <ScopedTranslations lng={lng} scopes={['showroom', 'execution', 'landing.product_demo']}>
      {children}
    </ScopedTranslations>
  );
}
