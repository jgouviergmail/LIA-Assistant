'use client';

/**
 * How many works a page of the Stream catalogue holds: the device's choice (owner,
 * 2026-12-02 — browsing a catalogue by turning short pages is not a way to browse it).
 * The API's own bound is higher; a hundred is the longest page a reader is offered.
 */
import { useDeviceChoice } from '@/hooks/useDeviceChoice';

export const STREAM_PAGE_SIZE_KEY = 'lia_media_stream_page_size';
export const STREAM_PAGE_SIZES = ['20', '40', '60', '100'] as const;
/** The page the API serves when none is asked: the list a first visit sees. */
export const STREAM_PAGE_SIZE_DEFAULT = '40';

export function useStreamPageSize(): {
  size: number;
  sizes: readonly number[];
  choose: (size: number) => void;
} {
  const [choice, setChoice] = useDeviceChoice(
    STREAM_PAGE_SIZE_KEY,
    STREAM_PAGE_SIZES,
    STREAM_PAGE_SIZE_DEFAULT
  );
  return {
    size: Number(choice),
    sizes: STREAM_PAGE_SIZES.map(Number),
    choose: size => {
      const named = STREAM_PAGE_SIZES.find(value => Number(value) === size);
      if (named) setChoice(named);
    },
  };
}
