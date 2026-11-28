'use client';

import { useCallback } from 'react';
import { useApiMutation } from './useApiMutation';
import { useApiQuery } from './useApiQuery';
import type {
  LanguageCatalog,
  LanguageLearner,
  LanguageLearners,
  LearnerProfileRequest,
  QuarterView,
  ReviewQueue,
} from '@/types/language';
import type { PracticeLanguage } from '@/types/training';

/** The learning store is private: no shared cache ever holds a profile or a notebook. */
const PRIVATE = { cache: 'no-store' as const };

/** Venues, situations, levels and variants: identities only, translated by the interface. */
export function useLanguageCatalog() {
  return useApiQuery<LanguageCatalog>('/language/catalog', { componentName: 'LanguageCatalog' });
}

/** The quarter's signs, keepers and residents as they speak one practised language. */
export function useQuarter(language: PracticeLanguage | null) {
  return useApiQuery<QuarterView>('/language/quarter', {
    componentName: 'LanguageQuarter',
    params: { language: language ?? '' },
    enabled: language !== null,
  });
}

/**
 * What to review now in one language, due entries first: the source of a review conversation,
 * which brings back at most `limit` of them (the workspace publishes the bound).
 */
export function useReviewQueue(language: PracticeLanguage | null, limit: number | null) {
  return useApiQuery<ReviewQueue>('/language/review-queue', {
    componentName: 'LanguageReviewQueue',
    config: PRIVATE,
    params: { language: language ?? '', limit: limit ?? 1 },
    enabled: language !== null && limit !== null,
  });
}

/**
 * Every language the person learns, and the two doors that change one.
 *
 * A door that does not go through never throws: it answers `null` (a save) or `false` (a removal)
 * and keeps the refusal for the screen to say (`refusal`, read by `languageRefusalKey`). Either
 * way the profiles are read again, since a refused change most often met one made elsewhere; the
 * next action forgets the previous refusal.
 */
export function useLanguageLearners() {
  const learners = useApiQuery<LanguageLearners>('/language/learners', {
    componentName: 'LanguageLearners',
    config: PRIVATE,
  });
  const write = useApiMutation<LearnerProfileRequest, LanguageLearner>({
    method: 'PUT',
    componentName: 'LanguageLearnerSave',
    retainResponse: false,
    config: PRIVATE,
  });
  const erase = useApiMutation<{ revision: number }, void>({
    method: 'DELETE',
    componentName: 'LanguageLearnerDelete',
    retainResponse: false,
    config: PRIVATE,
  });
  const { refetch } = learners;
  const { mutate: put, reset: forgetWrite } = write;
  const { mutate: del, reset: forgetErase } = erase;
  const forget = useCallback(() => {
    forgetWrite();
    forgetErase();
  }, [forgetWrite, forgetErase]);
  const save = useCallback(
    async (
      language: PracticeLanguage,
      request: LearnerProfileRequest
    ): Promise<LanguageLearner | null> => {
      forget();
      try {
        return (await put(`/language/learners/${language}`, request)) ?? null;
      } catch {
        return null;
      } finally {
        await refetch();
      }
    },
    [forget, put, refetch]
  );
  const remove = useCallback(
    async (learner: LanguageLearner): Promise<boolean> => {
      forget();
      try {
        await del(`/language/learners/${learner.language}`, { revision: learner.revision });
        return true;
      } catch {
        return false;
      } finally {
        await refetch();
      }
    },
    [del, forget, refetch]
  );
  return {
    learners,
    save,
    remove,
    forget,
    busy: write.loading || erase.loading,
    refusal: write.error ?? erase.error,
  };
}
