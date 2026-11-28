'use client';

import { useEffect, useRef, useState } from 'react';

import { focusIsLost } from '@/hooks/useFocusKeeper';

import { Button } from './button';
import { InfoBox } from './info-box';

/** A failed read and its existing refresh door. */
export interface ReadFailureSource {
  error: Error | null;
  refetch: () => Promise<void>;
}

/**
 * Keep the retry control mounted through a read, then hand the keyboard back on recovery — only
 * when the failure took it with it (its Retry held it), never from where the person moved it
 * meanwhile (owner rule 2026-11-26: a refresh never loses the focus, nor steals it).
 */
export function ReadFailure({
  reads,
  message,
  retryLabel,
  onRecovered,
}: {
  reads: readonly ReadFailureSource[];
  message: string;
  retryLabel: string;
  onRecovered: () => void;
}) {
  const [retrying, setRetrying] = useState(false);
  // Whether the failure was on screen at the last settled commit.
  const shown = useRef(false);
  const failed = reads.filter(read => read.error !== null);
  const recovered = !retrying && failed.length === 0;
  useEffect(() => {
    if (retrying) return;
    const wasShown = shown.current;
    shown.current = !recovered;
    // The failure left, by its Retry or by a read of its own: the keyboard it held goes to what
    // recovered.
    if (wasShown && recovered && focusIsLost()) onRecovered();
  }, [retrying, recovered, onRecovered]);
  if (recovered) return null;
  const retry = async () => {
    if (retrying) return;
    setRetrying(true);
    try {
      await Promise.all(failed.map(read => read.refetch()));
    } finally {
      setRetrying(false);
    }
  };
  return (
    <InfoBox variant="error" role="alert" className="space-y-3 bg-card text-sm">
      <p>{message}</p>
      <Button variant="outline" isLoading={retrying} onClick={() => void retry()}>
        {retryLabel}
      </Button>
    </InfoBox>
  );
}
