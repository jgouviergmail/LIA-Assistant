'use client';

/** One AI disclosure lifecycle for the three Media query bars. */
import { useId, useState, type ReactNode } from 'react';
import type { MediaSearchTab, SearchAnswer } from '@/types/media';
import { AskToggle } from './AskToggle';
import { MediaSearchArea } from './PlainWordsSearch';

export function MediaQueryControls({
  ai = false,
  offered = true,
  visible,
  assist,
  tab,
  country,
  onSearch,
  children,
}: {
  ai?: boolean;
  offered?: boolean;
  visible: boolean;
  assist?: ReactNode;
  tab: MediaSearchTab;
  country?: string;
  onSearch: (answer: SearchAnswer, requestId: string) => void;
  children: (toggle: ReactNode) => ReactNode;
}) {
  const id = useId();
  const [asking, setAsking] = useState(false);
  return (
    <>
      {children(
        ai && offered ? (
          <AskToggle open={asking} controls={id} onToggle={() => setAsking(value => !value)} />
        ) : null
      )}
      <MediaSearchArea
        id={id}
        enabled={ai}
        open={asking && offered}
        visible={visible}
        assist={assist}
        tab={tab}
        country={country}
        onAnswer={onSearch}
      />
    </>
  );
}
