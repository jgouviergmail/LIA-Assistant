'use client';

/**
 * « Installer LIA »: the self-hosting guide, in a new tab. Second to « Voir LIA en action » while
 * the demo can be tried, the page's primary way in while it is paused — a page whose only full
 * button is greyed has no way in (seen on the first screenshots of 2026-12-20). It reads the
 * page's one read of the demonstrator (`DemoAvailabilityProvider`), so it costs no request.
 */

import { Button } from '@/components/ui/button';
import { INSTALL_GUIDE_URL } from '@/components/landing/constants';
import { useDemoAvailability } from '@/hooks/useDemoAvailability';
import { Download } from '@/lib/icons';
import { cn } from '@/lib/utils';

export function InstallButton({ label, className }: { label: string; className?: string }) {
  const { state } = useDemoAvailability();
  const primary = state === 'paused';

  return (
    <Button
      asChild
      variant={primary ? 'default' : 'outline'}
      size="lg"
      className={cn('gap-2', className)}
    >
      <a
        href={INSTALL_GUIDE_URL}
        target="_blank"
        rel="noopener noreferrer"
        data-emphasis={primary ? 'primary' : 'secondary'}
      >
        <Download className="size-5" aria-hidden="true" />
        {label}
      </a>
    </Button>
  );
}
