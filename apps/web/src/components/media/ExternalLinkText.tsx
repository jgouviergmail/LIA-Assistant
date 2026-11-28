'use client';

/**
 * A link to a page outside LIA: it opens in a new tab and says so to a screen
 * reader (a sighted reader sees the arrow).
 */

import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { ExternalLink } from '@/lib/icons';
import { cn } from '@/lib/utils';

interface ExternalLinkTextProps {
  href: string;
  children: ReactNode;
  /** What a screen reader hears after the words (default: « opens in a new tab »). */
  opensIn?: string;
  className?: string;
}

export function ExternalLinkText({ href, children, opensIn, className }: ExternalLinkTextProps) {
  const { t } = useTranslation();
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className={cn(
        'inline-flex items-center gap-1 text-primary underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring',
        className
      )}
    >
      {children}
      <ExternalLink className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <span className="sr-only">{opensIn ?? t('media.opens_new_tab')}</span>
    </a>
  );
}
