'use client';

/**
 * useSkillKeys — the keys a person keeps for one skill, or for one plugin
 * (ADR-327 amendment 2026-12-04).
 *
 * One read per scope (`GET /skills/{id}/keys` or `/plugins/{id}/keys`): the
 * keys WITHOUT their values, and the bounds a writer is held to. A write is
 * never optimistic — the server normalises the host and may refuse the name —
 * so the list is read again once it answers, what is on screen staying until
 * then.
 */

import { useCallback } from 'react';

import { useApiMutation } from '@/hooks/useApiMutation';
import { useApiQuery } from '@/hooks/useApiQuery';
import {
  skillKeyPath,
  skillKeyRefusal,
  skillKeysPath,
  type SkillKey,
  type SkillKeyRefusal,
  type SkillKeyScope,
  type SkillKeyWrite,
  type SkillKeysListing,
} from '@/lib/skill-keys';

/** What keeping a key answered: kept, or the server's refusal (null when unnamed). */
export type SaveSkillKeyResult = { ok: true } | { ok: false; refusal: SkillKeyRefusal | null };

export interface UseSkillKeysReturn {
  listing: SkillKeysListing | null;
  /** True only while the first read has nothing to show. */
  loading: boolean;
  /** A re-read while the keys on screen stay. */
  refreshing: boolean;
  loadError: boolean;
  saving: boolean;
  refetch: () => void;
  save: (name: string, write: SkillKeyWrite) => Promise<SaveSkillKeyResult>;
  remove: (name: string) => Promise<boolean>;
}

export function useSkillKeys(scope: SkillKeyScope): UseSkillKeysReturn {
  const query = useApiQuery<SkillKeysListing>(skillKeysPath(scope), {
    componentName: 'useSkillKeys',
  });
  const { mutate: putKey, loading: saving } = useApiMutation<SkillKeyWrite, SkillKey>({
    method: 'PUT',
    componentName: 'useSkillKeys',
  });
  const { mutate: deleteKey } = useApiMutation<undefined, undefined>({
    method: 'DELETE',
    componentName: 'useSkillKeys',
  });
  const { refetch } = query;

  const save = useCallback(
    async (name: string, write: SkillKeyWrite): Promise<SaveSkillKeyResult> => {
      try {
        await putKey(skillKeyPath(scope, name.trim()), write);
      } catch (error) {
        return { ok: false, refusal: skillKeyRefusal(error) };
      }
      void refetch();
      return { ok: true };
    },
    [putKey, refetch, scope]
  );

  const remove = useCallback(
    async (name: string): Promise<boolean> => {
      try {
        await deleteKey(skillKeyPath(scope, name));
      } catch {
        return false;
      }
      void refetch();
      return true;
    },
    [deleteKey, refetch, scope]
  );

  return {
    listing: query.data ?? null,
    loading: query.loading,
    refreshing: query.refreshing,
    loadError: query.error !== null,
    saving,
    refetch: () => void refetch(),
    save,
    remove,
  };
}
