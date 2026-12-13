/**
 * Settings › External access › Integration guide (spec 2026-11-29 §11.2).
 *
 * The guide's text is the repository's, one file per language (`data/guides/external-access.*.md`),
 * read here on the server like the « How » guide; the client part writes in the server's own
 * address. A language without its file falls back to English.
 */

import fs from 'fs';
import path from 'path';

import { ExternalAccessGuide } from '@/components/settings/ExternalAccessGuide';
import { validateLanguage } from '@/i18n';

interface GuidePageProps {
  params: Promise<{ lng: string }>;
}

function loadGuide(lng: string): string {
  const guides = path.join(process.cwd(), 'src', 'data', 'guides');
  const localized = path.join(guides, `external-access.${lng}.md`);
  const fallback = path.join(guides, 'external-access.en.md');
  return fs.readFileSync(fs.existsSync(localized) ? localized : fallback, 'utf-8');
}

export default async function ExternalAccessGuidePage({ params }: GuidePageProps) {
  const { lng: lngParam } = await params;
  const lng = validateLanguage(lngParam);
  return <ExternalAccessGuide lng={lng} content={loadGuide(lng)} />;
}
