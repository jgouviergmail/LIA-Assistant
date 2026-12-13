'use client';

import { useState } from 'react';

import { Server } from '@/lib/icons';
import { composioLogo } from '@/lib/composio';
import { cn } from '@/lib/utils';

/**
 * A Composio toolkit's logo, drawn from the vendor's logo host (ADR-413), else the
 * servers' glyph.
 *
 * The vendor serves SVG, which an image runs nothing of; it is asked without a
 * referrer, and only from the one host `composioLogo` accepts. A logo that does not
 * load (the host unreachable, a policy refusing it) leaves the glyph. Decorative: the
 * name beside it carries the name. A product mark is drawn for a light ground, so it
 * stands on a white chip whatever the theme.
 */
export function ComposioLogo({
  url,
  className,
}: {
  url: string | null | undefined;
  className?: string;
}) {
  const src = composioLogo(url);
  const [failed, setFailed] = useState<string | null>(null);
  if (!src || failed === src) {
    return (
      <div aria-hidden="true" className={cn('shrink-0 rounded-lg bg-primary/10 p-2', className)}>
        <Server className="h-4 w-4 text-primary" />
      </div>
    );
  }
  return (
    <div
      aria-hidden="true"
      className={cn(
        'flex size-8 shrink-0 items-center justify-center rounded-lg border bg-white',
        className
      )}
    >
      {/* eslint-disable-next-line @next/next/no-img-element -- a vendor's small SVG mark, no optimizer */}
      <img
        src={src}
        alt=""
        width={24}
        height={24}
        decoding="async"
        loading="lazy"
        referrerPolicy="no-referrer"
        onError={() => setFailed(src)}
        className="size-6 object-contain"
      />
    </div>
  );
}
