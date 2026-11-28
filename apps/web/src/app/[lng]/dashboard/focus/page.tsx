'use client';

import { use } from 'react';
import { FocusWorkspace } from '@/components/focus/FocusWorkspace';
import { isLanguage } from '@/i18n/settings';

export default function FocusPage({ params }: { params: Promise<{ lng: string }> }) {
  const { lng } = use(params);
  return isLanguage(lng) ? <FocusWorkspace lng={lng} /> : null;
}
