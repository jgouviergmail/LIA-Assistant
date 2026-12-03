'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { useApiMutation, type UseApiMutationOptions } from '@/hooks/useApiMutation';
import { useAuth } from '@/hooks/useAuth';
import {
  useApplicationAccountLifetime,
  type ApplicationAccountLifetime,
} from '@/hooks/useApplicationAccountLifetime';
import { publishApplicationResources } from '@/lib/application-resources';
import type { RequestConfig } from '@/lib/api-client';

/** One click at a time; an obsolete account/unmounted form may never publish a result or hint. */
export function useNewsMutation<Body, Result>(
  method: UseApiMutationOptions['method'],
  invalidate = true
) {
  const { user } = useAuth();
  const { lifetime, isCurrent } = useApplicationAccountLifetime(user?.id);
  const [issuedBy, setIssuedBy] = useState<ApplicationAccountLifetime | null>(null);
  const active = useRef<AbortController | null>(null);
  const mutation = useApiMutation<Body, Result>({
    method,
    componentName: 'News',
    retainResponse: false,
  });
  const { mutate, reset } = mutation;
  useEffect(
    () => () => {
      active.current?.abort();
    },
    [lifetime]
  );
  const run = useCallback(
    async (endpoint: string, body?: Body, config?: RequestConfig) => {
      if (!isCurrent() || active.current) return undefined;
      const request = new AbortController();
      active.current = request;
      setIssuedBy(lifetime);
      try {
        const response = await mutate(endpoint, body, { ...config, signal: request.signal });
        if (!isCurrent() || request.signal.aborted) return undefined;
        if (invalidate && lifetime.ownerId) {
          publishApplicationResources(lifetime.ownerId, new Set(['news']));
        }
        // The envelope distinguishes an acknowledged 204 from a refusal/obsolete response.
        return { value: response };
      } catch {
        // The native mutation owns the error state; a cancelled lifetime displays nothing.
        return undefined;
      } finally {
        if (active.current === request) active.current = null;
      }
    },
    [isCurrent, lifetime, mutate, invalidate]
  );
  return {
    run,
    reset,
    loading: issuedBy === lifetime && mutation.loading,
    error: issuedBy === lifetime ? mutation.error : null,
  };
}
