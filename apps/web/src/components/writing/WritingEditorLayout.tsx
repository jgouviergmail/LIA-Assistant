'use client';

import { type ReactNode } from 'react';
import { WritingTools, WritingToolSlot } from './WritingTools';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';

export function WritingEditorLayout({
  lng,
  document,
  review,
  insertable = true,
}: {
  lng: Language;
  document: ReactNode;
  review: ReactNode;
  insertable?: boolean;
}) {
  const { t } = useTranslation(lng);
  const editor = (
    <section
      key="document"
      aria-label={t('writing.editorRegion')}
      className="min-w-0 space-y-4 rounded-surface border bg-card p-3 sm:p-5 lg:col-start-1 lg:row-start-1"
    >
      {document}
    </section>
  );
  const assistant = (
    <aside
      key="lia"
      aria-label="LIA"
      className="min-w-0 lg:sticky lg:top-[var(--writing-header-bottom,0px)] lg:col-start-2 lg:row-start-1 lg:max-h-[calc(100dvh-var(--writing-header-bottom,0px))] lg:overflow-y-auto lg:overscroll-contain"
    >
      <WritingToolSlot name="lia" lng={lng}>
        {review}
      </WritingToolSlot>
    </aside>
  );

  return (
    <WritingTools lng={lng} insertable={insertable}>
      <div className="grid min-w-0 items-start gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        {editor}
        {assistant}
      </div>
    </WritingTools>
  );
}
