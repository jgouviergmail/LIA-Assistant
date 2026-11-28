'use client';

/** A fullscreen, exclusive presentation with native media controls and focus return. */
import { Clapperboard, RotateCcw } from '@/lib/icons';
import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog';
import { RetryButton } from '@/components/ui/retry-button';
import { renditionsFor } from './use-video-playback';
import { useLandingPresentation } from './use-landing-presentation';

const LOADING = 'landing.presentation.film.loading';

/** What stands in the film's place: why it is not there, and the way to read it again. */
function FilmStatus({
  message,
  busy,
  onRetry,
}: {
  message: string;
  busy: boolean;
  onRetry: () => void;
}) {
  const { t } = useTranslation();
  return (
    <div className="max-w-lg px-6 text-center text-white" role="status">
      <p className="text-base leading-relaxed">{t(message)}</p>
      {message !== LOADING && (
        <RetryButton className="mt-5 gap-2" busy={busy} onRetry={onRetry}>
          <RotateCcw className="size-4" aria-hidden="true" />
          {t('common.retry')}
        </RetryButton>
      )}
    </div>
  );
}

export default function PresentationDialog({
  request,
  onClose,
}: {
  request: number;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const [attempt, setAttempt] = useState(0);
  const [failed, setFailed] = useState(false);
  // What the retried failure said: it stays said while the retry reads, its Retry busy under
  // the keyboard, until the answer replaces it (owner rule 2026-11-26).
  const [retried, setRetried] = useState<string | null>(null);
  const state = useLandingPresentation(request + attempt);
  const videoRef = useRef<HTMLVideoElement>(null);

  useEffect(() => {
    const element = videoRef.current;
    return () => element?.pause();
  }, [state.status, attempt]);

  const showError = failed || state.status === 'error';
  const settled = showError
    ? 'landing.presentation.film.error'
    : state.status === 'unavailable'
      ? 'landing.presentation.film.unavailable'
      : LOADING;
  // A retry's read on its way: the failure it answered stays said.
  const said = state.status === 'loading' ? retried : null;
  const message = said ?? settled;

  const retry = () => {
    setRetried(message);
    setFailed(false);
    setAttempt(value => value + 1);
  };

  return (
    <Dialog open onOpenChange={open => !open && onClose()}>
      <DialogContent
        className="inset-0 left-0 top-0 flex h-dvh max-h-none w-screen max-w-none translate-x-0 translate-y-0 flex-col gap-0 overflow-hidden rounded-none border-0 bg-background p-0"
        data-testid="presentation-dialog"
      >
        <header className="shrink-0 border-b px-5 py-4 pr-16 sm:px-8 sm:pr-20">
          <DialogTitle className="flex items-center gap-2 text-lg">
            <Clapperboard className="size-5 text-primary" aria-hidden="true" />
            {t('landing.presentation.film.title')}
          </DialogTitle>
          <DialogDescription className="mt-2 text-sm">
            {t('landing.presentation.film.description')}
          </DialogDescription>
        </header>
        <div className="flex min-h-0 flex-1 items-center justify-center bg-black">
          {state.status === 'ready' && !failed ? (
            <video
              key={attempt}
              ref={videoRef}
              controls
              autoPlay
              playsInline
              preload="metadata"
              poster={state.video.poster}
              className="h-full w-full object-contain"
              aria-label={t('landing.presentation.film.title')}
              onError={() => setFailed(true)}
            >
              {renditionsFor(state.video.renditions, window.innerWidth).map(rendition => (
                <source key={rendition.src} src={rendition.src} type={rendition.type} />
              ))}
            </video>
          ) : (
            <FilmStatus message={message} busy={said !== null} onRetry={retry} />
          )}
        </div>
        {state.status === 'ready' && state.video.aiGenerated && (
          <p className="shrink-0 px-5 py-2 text-center text-xs text-muted-foreground">
            {t('landing.presentation.film.ai_music_note')}
          </p>
        )}
      </DialogContent>
    </Dialog>
  );
}
