'use client';

import { z } from '@/lib/zod';
import { useApplicationAccountQuery } from './useApplicationAccountQuery';

const recipientsSchema = z.array(
  z
    .object({
      id: z.string().uuid(),
      // The peer's account: what a share is recorded against (never offered twice).
      peer_id: z.string().uuid(),
      status: z.enum(['pending', 'accepted']),
      peer_display_name: z.string(),
    })
    .passthrough()
);

/** A closed dialog costs nothing; old-account recipient lists are never reused. */
export function useCapabilityRecipients() {
  // Read through its schema where it arrives: a list the page cannot read is the read's failure.
  const query = useApplicationAccountQuery<z.infer<typeof recipientsSchema>>(
    '/peers/connections',
    'CapabilityRecipients',
    true,
    undefined,
    { decode: recipientsSchema }
  );
  return {
    recipients: query.data?.filter(peer => peer.status === 'accepted') ?? [],
    loading: query.loading,
    error: query.error,
  };
}
