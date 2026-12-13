/**
 * What `useApiQuery` hands a caller that passed `decode`, for a test that fakes that hook.
 *
 * A fake keeps the contract of what it replaces: the answer is read through the caller's
 * schema once, when it arrives, so an unchanged answer keeps its identity across renders;
 * one the schema refuses is a failed read with no data (`AnswerRefused`, ADR-411). A fake
 * that handed the raw answer over would bypass the very check under test.
 */
import { useMemo } from 'react';

import { AnswerRefused, peekAnswer } from '@/lib/server-answer';
import type { z } from '@/lib/zod';

export interface DecodedQuery<T> {
  data: T | undefined;
  error: Error | null;
}

/**
 * The read state of a decoding `useApiQuery` that received `answer` (a hook: call it from
 * the faked `useApiQuery`, which runs inside the caller's render).
 *
 * @param endpoint - The endpoint the caller read.
 * @param answer - What the faked server answered; undefined is no answer yet.
 * @param decode - The schema the caller passed.
 * @returns The decoded data, or the refusal a real read would hold.
 * @throws Error when the caller passed no schema: this fake serves decoding reads only.
 */
export function useDecodedQuery<T>(
  endpoint: string,
  answer: unknown,
  decode: z.ZodType<T> | undefined
): DecodedQuery<T> {
  if (!decode) throw new Error(`useDecodedQuery fakes a read that passes decode (${endpoint})`);
  return useMemo(() => {
    if (answer === undefined) return { data: undefined, error: null };
    const read = peekAnswer(decode, answer);
    return read.read
      ? { data: read.data, error: null }
      : { data: undefined, error: new AnswerRefused('GET', endpoint, read.code) };
  }, [answer, decode, endpoint]);
}
