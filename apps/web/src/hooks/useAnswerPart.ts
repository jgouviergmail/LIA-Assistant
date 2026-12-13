'use client';

import { useEffect, useMemo } from 'react';

import type { z } from '@/lib/zod';
import { peekAnswer, peekItems, reportRefusedAnswer, type AnswerOrigin } from '@/lib/server-answer';

/**
 * Read a part of an answer where a component draws it (ADR-411).
 *
 * The part is parsed during the render, which stays pure, and a refusal is said from
 * an effect, once per refusal: a card that cannot read its piece draws nothing, and
 * the server hears why. A part that is absent is no refusal: most answers carry no card.
 *
 * @param schema - What the page accepts; a constant of its module.
 * @param value - The part as the answer carries it.
 * @param origin - The request the answer belongs to, and the part's reader.
 * @returns The part as the schema shaped it, or null when absent or refused.
 */
export function useAnswerPart<T>(
  schema: z.ZodType<T>,
  value: unknown,
  origin: AnswerOrigin
): T | null {
  const absent = value === undefined || value === null;
  const read = useMemo(() => (absent ? null : peekAnswer(schema, value)), [absent, schema, value]);
  const refused = read !== null && !read.read ? read.code : null;
  const { method, endpoint, part } = origin;
  useEffect(() => {
    if (refused !== null) reportRefusedAnswer({ method, endpoint, part }, refused);
  }, [refused, method, endpoint, part]);
  return read !== null && read.read ? read.data : null;
}

/**
 * Read a list an answer carries item by item, where a component draws it (ADR-411).
 *
 * An item the page cannot read is left out and said, from an effect, once per refusal; the
 * others are drawn. A value that is no list draws nothing and is said; an absent list is
 * no refusal.
 *
 * @param item - What the page accepts of one item; a constant of its module.
 * @param value - The list as the answer carries it.
 * @param origin - The request the answer belongs to, and the list's reader.
 * @returns The items read, in order.
 */
export function useAnswerItems<T>(item: z.ZodType<T>, value: unknown, origin: AnswerOrigin): T[] {
  const read = useMemo(() => peekItems(item, value), [item, value]);
  const { refused } = read;
  const { method, endpoint, part } = origin;
  useEffect(() => {
    if (refused !== null) reportRefusedAnswer({ method, endpoint, part }, refused);
  }, [refused, method, endpoint, part]);
  return read.items;
}
