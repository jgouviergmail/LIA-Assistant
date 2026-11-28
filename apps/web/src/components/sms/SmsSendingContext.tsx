'use client';

/**
 * Whether this account can send SMS now, read once by the SMS page (`useSmsSending`) and shared
 * with every answer field, focused message and thread under it: an open thread never asks again.
 * Undefined outside the page (a relationship's section), or before the first read lands.
 */
import { createContext, useContext } from 'react';
import type { SmsSendingStatus } from '@/types/sms';

const SmsSendingContext = createContext<SmsSendingStatus | undefined>(undefined);

export const SmsSendingProvider = SmsSendingContext.Provider;

export function useSmsSendingStatus(): SmsSendingStatus | undefined {
  return useContext(SmsSendingContext);
}
