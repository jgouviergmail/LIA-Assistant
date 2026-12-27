'use client';

/**
 * A scene of the user guide: what the theme looks like in LIA, played once.
 *
 * The stage is a picture (hidden from assistive technologies: the page says in
 * words what it shows). It starts when it comes on screen, each moment entering
 * in its turn, and rests on its last state. A reader who asked for less motion
 * gets that last state at once, and no replay button.
 */

import { useState, type CSSProperties } from 'react';

import { Button } from '@/components/ui/button';
import { useHydrated } from '@/hooks/useHydrated';
import { useSeenOnce } from '@/hooks/useSeenOnce';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { RotateCcw } from '@/lib/icons';
import type { SceneWords } from '@/lib/user-guide/texts';
import type { SceneBeat } from '@/lib/user-guide/visuals';
import { cn } from '@/lib/utils';

import { beatSide, SceneBeatView } from './scene-beats';

export interface GuideSceneProps {
  lng: Language;
  scene: readonly SceneBeat[];
  words: SceneWords;
  className?: string;
}

export function GuideScene({ lng, scene, words, className }: GuideSceneProps) {
  const { t } = useTranslation(lng);
  // The server cannot see the screen: it draws the scene as not started, like the browser does first.
  const hydrated = useHydrated();
  const [stage, seen] = useSeenOnce<HTMLDivElement>();
  // A new key mounts the moments again, which is what replays their animations.
  const [take, setTake] = useState(0);
  return (
    <div
      className={cn(
        'guide-ground relative flex min-w-0 flex-col justify-center overflow-hidden rounded-surface border border-border bg-muted/40 p-4 sm:p-6',
        className
      )}
    >
      <div
        ref={stage}
        aria-hidden="true"
        data-playing={hydrated && seen}
        className="guide-scene mx-auto w-full max-w-lg"
      >
        <div key={take} className="flex flex-col gap-3.5">
          {scene.map((beat, moment) => (
            <div
              key={moment}
              style={{ '--moment': moment } as CSSProperties}
              className={cn('guide-moment flex w-full', beatSide(beat))}
            >
              <SceneBeatView
                beat={beat}
                words={'words' in beat ? (words[beat.words] ?? []) : []}
                t={t}
              />
            </div>
          ))}
        </div>
      </div>
      <Button
        type="button"
        variant="ghost"
        size="sm"
        onClick={() => setTake(previous => previous + 1)}
        className="mt-4 self-center text-muted-foreground motion-reduce:hidden"
      >
        <RotateCcw aria-hidden="true" />
        {t('user_guide.scene.replay')}
      </Button>
    </div>
  );
}
