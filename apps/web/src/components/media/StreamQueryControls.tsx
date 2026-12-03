'use client';

/** Stream's AI search applies the same visible controls as a manual selection. */
import { type ComponentProps, type ReactNode } from 'react';
import type { SearchAnswer } from '@/types/media';
import { StreamChoices } from './StreamChoices';
import { MediaQueryControls } from './ai/MediaQueryControls';

type Props = Omit<ComponentProps<typeof StreamChoices>, 'beside'> & {
  ai?: boolean;
  visible: boolean;
  assist?: ReactNode;
  onSearch: (answer: SearchAnswer, requestId: string) => void;
};

export function StreamQueryControls({ ai, assist, onSearch, visible, ...choices }: Props) {
  return (
    <MediaQueryControls
      ai={ai}
      offered={choices.view !== 'watchlist'}
      visible={visible}
      assist={assist}
      tab="stream"
      country={choices.filters.country}
      onSearch={onSearch}
    >
      {toggle => <StreamChoices {...choices} beside={toggle} />}
    </MediaQueryControls>
  );
}
