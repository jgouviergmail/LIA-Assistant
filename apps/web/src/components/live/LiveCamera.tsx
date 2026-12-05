'use client';

/**
 * The person's camera in a live session (ADR-299 amendment 2026-12-04): the
 * control beside the microphone, and — while it is on — the preview of what LIA
 * sees, with its witness, so a camera is never on without the person seeing it.
 *
 * Offered only where the API published a policy for the session (a model that
 * sees, under a tariff that prices its images). Asleep, the session holds no
 * camera and none is offered. A refusal is told once, by its kind: the person
 * said no (where to allow it), or no camera could be opened.
 */
import { useEffect, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import type { UseLiveSessionReturn } from '@/hooks/useLiveSession';
import { RotateCw, Video } from '@/lib/icons';
import { cn } from '@/lib/utils';
import { useLiveStore } from '@/stores/liveStore';

/** The camera on or off: ONE name, its state said by `aria-pressed`. */
export function CameraControl({ session }: { session: UseLiveSessionReturn }) {
  const { t } = useTranslation();
  const offered = useLiveStore(state => state.video !== null);
  const status = useLiveStore(state => state.status);
  const camera = useLiveStore(state => state.camera.status);
  if (!offered || status === 'standby') return null;
  const on = camera !== 'off';
  const opening = camera === 'starting';
  // Only a live session turns the camera ON; one that is on can always be turned off.
  // Refused and busy are `aria-disabled` with a guard, never `disabled`: the
  // control may hold the keyboard while the camera opens.
  const refused = opening || (!on && status !== 'live');
  const label = t('live.camera.toggle');
  return (
    <Button
      type="button"
      size="sm"
      variant={on ? 'secondary' : 'ghost'}
      onClick={() => {
        if (refused) return;
        void session.toggleCamera();
      }}
      aria-pressed={on}
      aria-busy={opening || undefined}
      aria-disabled={refused || undefined}
      aria-label={label}
      title={label}
      className="min-h-11 min-w-11 aria-disabled:cursor-not-allowed aria-disabled:opacity-60"
    >
      <Video className="h-4 w-4" aria-hidden="true" />
    </Button>
  );
}

/** What LIA sees, while the camera is on: the preview, its witness, the other camera. */
export function LiveCameraPreview({ session }: { session: UseLiveSessionReturn }) {
  const { t } = useTranslation();
  const camera = useLiveStore(state => state.camera);
  const video = useRef<HTMLVideoElement>(null);
  useEffect(() => {
    const element = video.current;
    if (!element) return;
    element.srcObject = camera.stream;
    return () => {
      element.srcObject = null;
    };
  }, [camera.stream]);
  if (camera.status !== 'on' || !camera.stream) return null;
  const switchLabel = t('live.camera.switch');
  return (
    <figure data-testid="live-camera-preview" className="flex items-end gap-2">
      {/* Muted and inline: a preview, never a player (an iPhone opens a video full screen). */}
      <video
        ref={video}
        autoPlay
        muted
        playsInline
        aria-label={t('live.camera.preview')}
        className={cn(
          'h-28 w-auto max-w-[60%] rounded-lg border bg-black object-cover',
          // The front camera is shown as a mirror, the way a person sees themselves.
          camera.facing === 'user' && '-scale-x-100'
        )}
      />
      <figcaption className="flex flex-col items-start gap-1 text-muted-foreground">
        <span className="flex items-center gap-1.5">
          <span
            className="h-2 w-2 shrink-0 rounded-full bg-destructive motion-safe:animate-pulse"
            aria-hidden="true"
          />
          {t('live.camera.on_notice')}
        </span>
        {camera.canSwitch && (
          <Button
            type="button"
            size="sm"
            variant="ghost"
            onClick={() => void session.switchCamera()}
            aria-label={switchLabel}
            title={switchLabel}
            className="min-h-11 min-w-11"
          >
            <RotateCw className="h-4 w-4" aria-hidden="true" />
          </Button>
        )}
      </figcaption>
    </figure>
  );
}

/** A camera that could not be turned on is said once, by its kind. */
export function useCameraRefusalToast(): void {
  const { t } = useTranslation();
  const refusal = useLiveStore(state => state.camera.refusal);
  useEffect(() => {
    if (refusal) toast.error(t(`live.camera.${refusal}`));
  }, [refusal, t]);
}
