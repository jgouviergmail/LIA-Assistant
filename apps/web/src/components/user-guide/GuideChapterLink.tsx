/** A chapter in a list: its icon, its title, and what the list says of it. */

import Link from 'next/link';
import type { ReactNode } from 'react';

import type { GuideChapterId } from '@/lib/user-guide/chapters';
import { GUIDE_CHAPTER_VISUALS } from '@/lib/user-guide/visuals';

export interface GuideChapterLinkProps {
  chapter: GuideChapterId;
  /** Its page, on one of its rubrics if any. */
  href: string;
  title: ReactNode;
  /** What stands under the title. */
  children: ReactNode;
  /** As the reader leaves for it. */
  onClick?: () => void;
}

export function GuideChapterLink({
  chapter,
  href,
  title,
  children,
  onClick,
}: GuideChapterLinkProps) {
  const Icon = GUIDE_CHAPTER_VISUALS[chapter].icon;
  return (
    <Link
      href={href}
      onClick={onClick}
      className="flex h-full items-start gap-4 rounded-surface border border-border bg-card p-4 shadow-sm transition-colors hover:border-primary/60 hover:bg-accent/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-lg bg-primary/10">
        <Icon aria-hidden="true" className="h-5 w-5 text-primary" />
      </span>
      <span className="min-w-0">
        <span className="block font-semibold leading-snug">{title}</span>
        <span className="mt-1 block text-sm leading-relaxed text-muted-foreground">{children}</span>
      </span>
    </Link>
  );
}
