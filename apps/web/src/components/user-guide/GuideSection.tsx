/** A rubric of the guide: its heading with its icon, a sentence, its content. */

import type { ReactNode } from 'react';

import { HeadingRule } from '@/components/ui/heading-rule';
import type { LucideIcon } from '@/lib/icons';

export interface GuideSectionProps {
  /** The rubric's anchor, which also names it. */
  id: string;
  icon: LucideIcon;
  title: string;
  description?: string;
  children: ReactNode;
}

export function GuideSection({ id, icon: Icon, title, description, children }: GuideSectionProps) {
  return (
    <section
      id={id}
      aria-labelledby={`${id}-title`}
      className="scroll-mt-[calc(6rem+var(--dashboard-bars-h,0px))] space-y-5"
    >
      <div className="space-y-2">
        <div className="flex items-center gap-3">
          <h2
            id={`${id}-title`}
            className="flex min-w-0 items-center gap-2.5 text-xl font-semibold tracking-tight"
          >
            <Icon aria-hidden="true" className="h-5 w-5 shrink-0 text-primary" />
            {title}
          </h2>
          <HeadingRule />
        </div>
        {description && (
          <p className="max-w-reading text-sm leading-relaxed text-muted-foreground">
            {description}
          </p>
        )}
      </div>
      {children}
    </section>
  );
}
