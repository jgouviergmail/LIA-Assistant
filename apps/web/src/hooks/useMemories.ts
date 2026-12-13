import { useCallback } from 'react';
import { useApiQuery } from './useApiQuery';
import { useApiMutation } from './useApiMutation';
import { useApplicationAccountQuery } from './useApplicationAccountQuery';
import { useApplicationResourceSync } from './useApplicationResourceSync';
import type { MemoryImportReport } from '@/types/memory-import';

const releaseMemoryOverride = () => {};

/**
 * Memory category types matching backend schema.
 */
export const MEMORY_CATEGORIES = [
  'preference',
  'personal',
  'relationship',
  'event',
  'pattern',
  'sensitivity',
  // ADR-236: standing user instructions the assistant learned — the rules
  // surface HERE so their owner can read, edit and delete every one.
  'procedural',
] as const;

export type MemoryCategory = (typeof MEMORY_CATEGORIES)[number];

/**
 * Memory item from the API.
 */
export interface Memory {
  id: string;
  content: string;
  category: MemoryCategory;
  emotional_weight: number;
  trigger_topic: string;
  usage_nuance: string;
  importance: number;
  created_at?: string;
  updated_at?: string;
  /** Pinned, the memory lasts; a directive is always pinned (ADR-415). */
  pinned?: boolean;
  usage_count?: number;
  last_accessed_at?: string;
  /**
   * When this passing fact fades unless something recalls it before (computed by
   * the API); null for a memory that lasts.
   */
  fades_at?: string | null;
}

/**
 * Memory creation payload.
 */
export interface MemoryCreate {
  content: string;
  category: MemoryCategory;
  emotional_weight?: number;
  trigger_topic?: string;
  usage_nuance?: string;
  importance?: number;
}

/**
 * Memory update payload.
 */
export interface MemoryUpdate {
  content?: string;
  category?: MemoryCategory;
  emotional_weight?: number;
  trigger_topic?: string;
  usage_nuance?: string;
  importance?: number;
}

/**
 * The bounds the API holds a memory's text to, in characters.
 */
export interface MemoryLimits {
  content_min_chars: number;
  content_max_chars: number;
  trigger_topic_max_chars: number;
  usage_nuance_max_chars: number;
  /** Most memories one import of an export takes. */
  import_max_memories: number;
  /** Largest export file one import reads, in kilobytes. */
  import_max_file_kb: number;
}

/**
 * The exact size of each part of the memory screen (ADR-415): the person's rules and
 * directives, the facts that last, the facts that pass.
 */
export interface MemoryPartCounts {
  directives: number;
  lasting: number;
  passing: number;
}

/**
 * Memory list response from API: a page of the memories, the strongest first, with
 * the exact counts of the whole set beside it (ADR-185).
 */
export interface MemoryListResponse {
  items: Memory[];
  /** The exact number of memories the list reads from, whatever the page. */
  total: number;
  by_category: Record<string, number>;
  /** Absent from an API older than this page: a part then states no size. */
  parts?: MemoryPartCounts;
  limits: MemoryLimits;
  /** The length the search over every memory reads; absent from an older API, no search. */
  search_min_chars?: number;
  search_max_chars?: number;
}

/** The part of the memory screen a memory stands in: a directive is always kept. */
export function partOf(memory: Pick<Memory, 'category' | 'pinned'>): keyof MemoryPartCounts {
  if (memory.category === 'procedural') return 'directives';
  return memory.pinned ? 'lasting' : 'passing';
}

type MemoryCounts = Pick<MemoryListResponse, 'total' | 'by_category' | 'parts'>;

/**
 * The counts once ONE memory left a place and took another, `null` being nowhere: a
 * creation, a deletion, a category or a lifetime changed. The counts are the API's
 * exact figures, moved by what the API just confirmed — never recounted from the page,
 * which may be shorter than the set.
 */
function countsAfter(counts: MemoryCounts, from: Memory | null, to: Memory | null): MemoryCounts {
  const by_category = { ...counts.by_category };
  const parts = counts.parts ? { ...counts.parts } : undefined;
  if (from) {
    const left = (by_category[from.category] ?? 0) - 1;
    if (left > 0) by_category[from.category] = left;
    else delete by_category[from.category];
    if (parts) parts[partOf(from)] = Math.max(0, parts[partOf(from)] - 1);
  }
  if (to) {
    by_category[to.category] = (by_category[to.category] ?? 0) + 1;
    if (parts) parts[partOf(to)] += 1;
  }
  const total = Math.max(0, counts.total + (to ? 1 : 0) - (from ? 1 : 0));
  return { total, by_category, parts };
}

/**
 * Category info for UI display.
 */
export interface MemoryCategoryInfo {
  name: string;
  label: string;
  description: string;
  icon: string;
}

/**
 * Get emoji indicator for emotional weight.
 */
export function getEmotionalEmoji(weight: number): string {
  if (weight <= -7) return '🔴'; // Trauma/deep pain
  if (weight <= -3) return '🟠'; // Negative moderate
  if (weight >= 7) return '💚'; // Very positive
  if (weight >= 3) return '🟢'; // Positive
  return '⚪'; // Neutral
}

/**
 * Hook for managing user memories.
 * Uses optimistic updates to prevent focus loss during mutations.
 */
/** The search bounds a list answer published, both or none. */
function searchBoundsOf(
  list: MemoryListResponse | undefined
): { min: number; max: number } | undefined {
  if (list?.search_min_chars === undefined || list.search_max_chars === undefined) return undefined;
  return { min: list.search_min_chars, max: list.search_max_chars };
}

export function useMemories() {
  // Fetch memories
  const {
    ownerId,
    isCurrent,
    data: memoriesData,
    loading,
    error,
    refetch,
    refetchVerified,
    setData,
  } = useApplicationAccountQuery<MemoryListResponse>('/memories', 'useMemories');
  useApplicationResourceSync(ownerId, 'memories', refetch, releaseMemoryOverride);

  // Fetch categories
  const { data: categoriesData } = useApiQuery<{ categories: MemoryCategoryInfo[] }>(
    '/memories/categories',
    {
      componentName: 'useMemories',
      initialData: { categories: [] },
    }
  );

  // Create mutation
  const { mutate: createMutate, loading: creating } = useApiMutation<MemoryCreate, Memory>({
    method: 'POST',
    componentName: 'useMemories',
  });

  // Delete mutation
  const { mutate: deleteMutate, loading: deleting } = useApiMutation({
    method: 'DELETE',
    componentName: 'useMemories',
  });

  // Update mutation, shared by an edit and a pin. Each answers the fields the API
  // decided (the pin a directive keeps, the day a fact now fades): they are the
  // row's truth, merged over what the page assumed.
  const { mutate: updateMutate, loading: updating } = useApiMutation<
    MemoryUpdate | { pinned: boolean },
    Partial<Memory>
  >({
    method: 'PATCH',
    componentName: 'useMemories',
  });

  // Delete all mutation
  const { mutate: deleteAllMutate, loading: deletingAll } = useApiMutation({
    method: 'DELETE',
    componentName: 'useMemories',
  });

  // Import mutation: one export file, sent as it is
  const { mutate: importMutate, loading: importing } = useApiMutation<FormData, MemoryImportReport>(
    {
      method: 'POST',
      componentName: 'useMemories',
    }
  );

  // The page is shorter than the set it reads from: a deletion then frees room on it
  // for memories only the API can name, so the list is read again in place.
  const cut = memoriesData !== undefined && memoriesData.items.length < memoriesData.total;
  const rereadAfterDeletion = useCallback(() => {
    // A re-read that fails leaves the confirmed change on screen: it only refills.
    if (cut) void refetch().catch(() => undefined);
  }, [cut, refetch]);

  /**
   * Create a new memory (optimistic update).
   */
  const createMemory = useCallback(
    async (data: MemoryCreate): Promise<Memory | undefined> => {
      if (!isCurrent()) return;
      const result = await createMutate('/memories', data);
      if (!isCurrent()) return;

      if (result) {
        // Confirmed: the new memory joins the list, and the counts take it.
        setData(prev => {
          if (!prev) return prev;
          return {
            ...prev,
            items: [result, ...prev.items],
            ...countsAfter(prev, null, result),
          };
        });
      }

      return result;
    },
    [createMutate, setData, isCurrent]
  );

  /**
   * Delete a memory (optimistic update).
   */
  const deleteMemory = useCallback(
    async (memoryId: string) => {
      if (!isCurrent()) return;
      await deleteMutate(`/memories/${memoryId}`);
      if (!isCurrent()) return;

      // Confirmed: the memory leaves the list, and the counts let it go. One the page
      // did not list is known by nothing but its deletion: only the total moves.
      setData(prev => {
        if (!prev) return prev;
        const gone = prev.items.find(m => m.id === memoryId);
        return {
          ...prev,
          items: prev.items.filter(m => m.id !== memoryId),
          ...(gone ? countsAfter(prev, gone, null) : { total: Math.max(0, prev.total - 1) }),
        };
      });
      rereadAfterDeletion();
    },
    [deleteMutate, setData, isCurrent, rereadAfterDeletion]
  );

  /**
   * Update a memory (optimistic update).
   */
  const updateMemory = useCallback(
    async (memoryId: string, data: MemoryUpdate) => {
      if (!isCurrent()) return;
      const answer = await updateMutate(`/memories/${memoryId}`, data);
      if (!isCurrent()) return;

      // Confirmed: the row takes the edit, and what the API answered over it; the
      // counts follow it to the category, and the part, it now stands in.
      setData(prev => {
        const before = prev?.items.find(m => m.id === memoryId);
        if (!prev || !before) return prev;
        const after = { ...before, ...data, updated_at: new Date().toISOString(), ...answer };
        return {
          ...prev,
          items: prev.items.map(m => (m.id === memoryId ? after : m)),
          ...countsAfter(prev, before, after),
        };
      });
    },
    [updateMutate, setData, isCurrent]
  );

  /**
   * Delete all memories (optimistic update).
   */
  const deleteAllMemories = useCallback(
    async (preservePinned: boolean = false) => {
      if (!isCurrent()) return;
      const url = preservePinned ? '/memories?preserve_pinned=true' : '/memories';
      await deleteAllMutate(url);
      if (!isCurrent()) return;

      // Confirmed: nothing is left, or what lasts alone — the directives and the
      // pinned facts, whose exact sizes the API had stated.
      setData(prev => {
        if (!prev) return prev;
        const kept = preservePinned ? prev.items.filter(m => m.pinned) : [];
        const by_category: Record<string, number> = {};
        for (const memory of kept) {
          by_category[memory.category] = (by_category[memory.category] ?? 0) + 1;
        }
        const parts = prev.parts && {
          directives: preservePinned ? prev.parts.directives : 0,
          lasting: preservePinned ? prev.parts.lasting : 0,
          passing: 0,
        };
        return {
          ...prev,
          items: kept,
          total: parts ? parts.directives + parts.lasting : kept.length,
          by_category,
          parts,
        };
      });
      rereadAfterDeletion();
    },
    [deleteAllMutate, setData, isCurrent, rereadAfterDeletion]
  );

  /**
   * Import a memories export. The list is read again once the API answered:
   * what was created has identifiers and dates only the API knows. A re-read
   * that fails leaves the list as it was and never turns a done import into
   * a failed one — the report is still the import's.
   */
  const importMemories = useCallback(
    async (file: File): Promise<MemoryImportReport | undefined> => {
      if (!isCurrent()) return;
      const form = new FormData();
      form.append('file', file);
      const report = await importMutate('/memories/import', form);
      if (!isCurrent()) return;
      if (report?.imported) await refetchVerified();
      return report ?? undefined;
    },
    [importMutate, refetchVerified, isCurrent]
  );

  /**
   * Toggle pin state (optimistic update).
   */
  const togglePin = useCallback(
    async (memoryId: string, pinned: boolean) => {
      if (!isCurrent()) return;
      const answer = await updateMutate(`/memories/${memoryId}/pin`, { pinned });
      if (!isCurrent()) return;

      // Confirmed: the row takes the pin, and the day the API says the fact now fades;
      // the counts follow it from one lifetime to the other.
      setData(prev => {
        const before = prev?.items.find(m => m.id === memoryId);
        if (!prev || !before) return prev;
        const after = { ...before, pinned, ...answer };
        return {
          ...prev,
          items: prev.items.map(m => (m.id === memoryId ? after : m)),
          ...countsAfter(prev, before, after),
        };
      });
    },
    [updateMutate, setData, isCurrent]
  );

  return {
    memories: memoriesData?.items ?? [],
    total: memoriesData?.total ?? 0,
    byCategory: memoriesData?.by_category ?? {},
    /** The exact size of each part; undefined until read, or from an older API. */
    parts: memoriesData?.parts,
    limits: memoriesData?.limits,
    /** The length the search over every memory reads, or undefined: no search offered. */
    searchBounds: searchBoundsOf(memoriesData),
    categories: categoriesData?.categories ?? [],
    loading: memoriesData === undefined && loading,
    error,
    creating,
    deleting,
    updating,
    deletingAll,
    importing,
    refetch,
    createMemory,
    deleteMemory,
    updateMemory,
    deleteAllMemories,
    togglePin,
    importMemories,
  };
}
