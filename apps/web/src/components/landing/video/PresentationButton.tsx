'use client';

/** Explicit entry to the complete film; the heavy modal loads only on request. */
import dynamic from 'next/dynamic';
import { Clapperboard } from '@/lib/icons';
import { useEffect, useRef, useState } from 'react';

import { Button } from '@/components/ui/button';
import { useLandingVideoRegistry } from './landing-video-context';

const PresentationDialog = dynamic(() => import('./PresentationDialog'), { ssr: false });

/**
 * How the way to the film reads: `solid` beside the hero's other calls (the original hero),
 * `outline` as one of three equal choices, `quiet` as a link under the hero's two calls — the
 * film is the lightest way in, never the page's primary one.
 */
type PresentationButtonLook = 'solid' | 'outline' | 'quiet';

const LOOKS: Record<
  PresentationButtonLook,
  { variant: 'default' | 'outline' | 'ghost'; size: 'lg' | 'default'; className: string }
> = {
  solid: {
    variant: 'default',
    size: 'lg',
    className: 'gap-2 bg-blue-600 px-5 text-base text-white hover:bg-blue-700',
  },
  outline: { variant: 'outline', size: 'lg', className: 'gap-2' },
  quiet: { variant: 'ghost', size: 'default', className: 'gap-2 text-primary' },
};

export function PresentationButton({
  label,
  look = 'solid',
}: {
  label: string;
  look?: PresentationButtonLook;
}) {
  const style = LOOKS[look];
  const [request, setRequest] = useState<number | null>(null);
  const sequence = useRef(0);
  const setExclusivePlayback = useLandingVideoRegistry()?.setExclusivePlayback;

  useEffect(() => () => setExclusivePlayback?.(false), [setExclusivePlayback]);

  const close = () => {
    setRequest(null);
    setExclusivePlayback?.(false);
  };

  return (
    <>
      <Button
        type="button"
        variant={style.variant}
        size={style.size}
        className={style.className}
        aria-haspopup="dialog"
        data-testid="hero-cta-presentation"
        onClick={() => {
          setExclusivePlayback?.(true);
          setRequest(++sequence.current);
        }}
      >
        <Clapperboard className="size-5" aria-hidden="true" />
        {label}
      </Button>
      {request !== null && <PresentationDialog request={request} onClose={close} />}
    </>
  );
}
