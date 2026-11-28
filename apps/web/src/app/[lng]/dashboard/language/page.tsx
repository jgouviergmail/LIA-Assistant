'use client';

import { use } from 'react';
import { LanguageWorkspace } from '@/components/language-quarter/LanguageWorkspace';
import { isLanguage } from '@/i18n/settings';

export default function LanguagePage({ params }: { params: Promise<{ lng: string }> }) {
  const { lng } = use(params);
  return isLanguage(lng) ? <LanguageWorkspace lng={lng} /> : null;
}
