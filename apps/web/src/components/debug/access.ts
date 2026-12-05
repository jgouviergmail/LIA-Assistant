import { ApiError } from '@/lib/api-client';

/** A refused scope or expired lease withdraws access even if another read is healthy. */
export function observationRefused(error: unknown): boolean {
  return error instanceof ApiError && [401, 403, 404, 409].includes(error.status);
}
