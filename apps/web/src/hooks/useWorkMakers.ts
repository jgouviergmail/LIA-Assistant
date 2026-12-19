'use client';

/**
 * « Films of the director » (ADR-401 amendment 2026-12-17): who made a work and the works they
 * made, read once the person asks — a sheet opened reads nothing of it (ADR-414: a provider read
 * is spent on what a person asks to see).
 */
import { useApiQuery } from '@/hooks/useApiQuery';
import { workMakersSchema, type WorkMakers } from '@/lib/media/makers';
import type { WorkRef } from '@/types/media-stream';

/**
 * @param work - The work: a film or a series on TMDB.
 * @param country - The served country its sheet reads, or null for the person's own.
 * @param asked - Whether the person asked: nothing is read before.
 */
export function useWorkMakers(work: WorkRef, country: string | null, asked: boolean) {
  return useApiQuery<WorkMakers>(`/media/works/${work.kind}/${work.tmdb_id}/makers`, {
    componentName: 'MediaWorkMakers',
    enabled: asked,
    params: country ? { country } : undefined,
    decode: workMakersSchema,
  });
}
