/**
 * The Media section's AI (lot H): four clicks, each a POST that may ask a paid model.
 *
 * Nothing here is read on its own: each act is the person's click, its answer carrying what
 * it cost now (`usage`) or saying it was served from what was kept (`held`). A click names its
 * work as the page does — a film by its TMDB id, a broadcast by its channel and its start —
 * and a translation's text is read on the server, never sent from here.
 */
import { useApiMutation } from '@/hooks/useApiMutation';
import type {
  MediaSearchTab,
  MediaWorkRef,
  SearchResponse,
  TonightResponse,
  TranslationResponse,
  WhyResponse,
} from '@/types/media';

export const MEDIA_AI_PATHS = {
  tonight: '/media/ai/tonight',
  search: '/media/ai/search',
  why: '/media/ai/why',
  translate: '/media/ai/translate',
} as const;

export function useTonightForMe() {
  return useApiMutation<Record<string, never>, TonightResponse>({
    method: 'POST',
    componentName: 'MediaAiTonight',
  });
}

export function useMediaSearch() {
  return useApiMutation<{ text: string; tab: MediaSearchTab }, SearchResponse>({
    method: 'POST',
    componentName: 'MediaAiSearch',
  });
}

export function useWhyWatch() {
  return useApiMutation<MediaWorkRef, WhyResponse>({
    method: 'POST',
    componentName: 'MediaAiWhy',
  });
}

export function useTranslateWork() {
  return useApiMutation<MediaWorkRef, TranslationResponse>({
    method: 'POST',
    componentName: 'MediaAiTranslate',
  });
}
