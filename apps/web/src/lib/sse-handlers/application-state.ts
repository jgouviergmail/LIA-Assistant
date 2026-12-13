import { CHAT_STREAM } from '@/lib/answer-origins';
import { tryReadPart } from '@/lib/server-answer';
import { applicationStateChangeSchema } from '@/types/application-state';
import type { SSEHandler } from './types';

export const handleApplicationStateChanged: SSEHandler = (chunk, context) => {
  const metadata = chunk.metadata;
  if (!metadata || !('change' in metadata)) return;
  const change = tryReadPart(applicationStateChangeSchema, metadata.change, {
    ...CHAT_STREAM,
    part: 'application_state',
  });
  if (!change) return;
  // Replayed invalidations reread current state; they never replay a mutation.
  context.handleApplicationStateChange?.(change);
};
