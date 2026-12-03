/**
 * Reading a fact-check: which source a document or a gap names, and a claim's blind spots.
 *
 * The server names and qualifies every reference source (`fact_sources`): the screen never
 * keeps a copy of the referential, it looks a key up in what the act carries.
 */

import type { NewsAssistView, NewsFactGap, NewsFactSource } from '@/types/news';

/** The reference source a key names, as the server qualified it; `null` when it named none. */
export function factSourceOf(view: NewsAssistView, key: string): NewsFactSource | null {
  return view.fact_sources?.find(source => source.key === key) ?? null;
}

/** The sources chosen for a claim that gave it nothing, each with its reason, once. */
export function factGapsOf(view: NewsAssistView, claim: number): NewsFactGap[] {
  const seen = new Set<string>();
  return (view.fact?.research.gaps ?? []).filter(gap => {
    const identity = `${gap.source}:${gap.reason}`;
    if (gap.claim !== claim || seen.has(identity)) return false;
    seen.add(identity);
    return true;
  });
}
