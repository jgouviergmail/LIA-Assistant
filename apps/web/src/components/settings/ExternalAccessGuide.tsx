'use client';

/**
 * The integration guide of external access (spec 2026-11-29 §11.2): the guide's text, with what
 * is this instance's written in from the server's own view — the one address a device calls
 * (`rest_url`) and the waits it may ask (`wait_default_seconds`, `wait_max_seconds`). The text is
 * the repository's (`data/guides/external-access.<lng>.md`), read by the page on the server; no
 * secret is ever written into it — the guide says where the key goes, never which one.
 */

import Link from 'next/link';

import { GuideMarkdown } from '@/components/guides/GuideMarkdown';
import { Card } from '@/components/ui/card';
import { SectionHeader } from '@/components/ui/section-header';
import { useApplicationAccountQuery } from '@/hooks/useApplicationAccountQuery';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { ArrowLeft, Smartphone } from '@/lib/icons';
import { settingsSectionHref } from '@/lib/settings-sections';
import type { ExternalAccessView } from '@/types/external-access';

/** Where the instance's own values go in the guide's text. */
const REST_URL_MARK = /\{\{REST_URL\}\}/g;
const WAIT_DEFAULT_MARK = /\{\{WAIT_DEFAULT\}\}/g;
const WAIT_MAX_MARK = /\{\{WAIT_MAX\}\}/g;

/**
 * An address the text may carry. The guide is repository markdown rendered with raw HTML allowed,
 * so a value from the server enters it only in a URL's own characters (an IPv6 host's square
 * brackets included): no quote, backtick, space, `$` or angle bracket can close the code span it
 * lands in, open markup, or be read as a replacement pattern.
 */
const SAFE_ADDRESS = /^https?:\/\/[A-Za-z0-9._\-:[\]]+(\/[A-Za-z0-9._~\-/%]*)?$/;

interface ExternalAccessGuideProps {
  lng: Language;
  content: string;
}

/**
 * The guide's text with this instance's values written in.
 *
 * @param content - The guide's markdown.
 * @param view - The server's view, once it has arrived.
 * @returns The text to render; a mark reads as itself until its value is known and safe: an
 *   address in a URL's own characters, a wait as a whole number.
 */
export function guideForInstance(content: string, view: ExternalAccessView | undefined): string {
  if (!view) return content;
  let text = content;
  if (SAFE_ADDRESS.test(view.rest_url)) text = text.replace(REST_URL_MARK, view.rest_url);
  if (Number.isInteger(view.wait_default_seconds)) {
    text = text.replace(WAIT_DEFAULT_MARK, String(view.wait_default_seconds));
  }
  if (Number.isInteger(view.wait_max_seconds)) {
    text = text.replace(WAIT_MAX_MARK, String(view.wait_max_seconds));
  }
  return text;
}

export function ExternalAccessGuide({ lng, content }: ExternalAccessGuideProps) {
  const { t } = useTranslation(lng);
  const { data } = useApplicationAccountQuery<ExternalAccessView>(
    '/external-access',
    'ExternalAccessGuide'
  );
  return (
    <div className="space-y-6">
      <Link
        href={settingsSectionHref(lng, 'external-access')}
        className="inline-flex items-center gap-2 rounded-lg text-sm font-medium text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <ArrowLeft className="size-4" aria-hidden="true" />
        {t('settings.shell.back')}
      </Link>
      <SectionHeader
        level={1}
        icon={Smartphone}
        title={t('settings.external_access.title')}
        description={t('settings.external_access.guide_link')}
      />
      <Card className="max-w-reading p-4 sm:p-8">
        {/* The guide opens on its first section: no heading margin above it inside the panel. An
            address or a code is one long word: on a phone it breaks where it must, in a sentence
            as in a table's cell, rather than run out of the panel (a code block scrolls, its first
            line not indented by the inline code's padding). */}
        <article className="[&_.guide-body>:first-child]:mt-0 [&_:not(pre)>code]:[overflow-wrap:anywhere] [&_pre>code]:p-0">
          <GuideMarkdown content={guideForInstance(content, data)} />
        </article>
      </Card>
    </div>
  );
}
