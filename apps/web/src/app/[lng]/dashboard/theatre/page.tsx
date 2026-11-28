'use client';

import { use } from 'react';
import { TheatreWorkspace } from '@/components/theatre/TheatreWorkspace';
import { isLanguage } from '@/i18n/settings';

export default function TheatrePage({ params }: { params: Promise<{ lng: string }> }) {
  const { lng } = use(params);
  return isLanguage(lng) ? <TheatreWorkspace lng={lng} /> : null;
}
