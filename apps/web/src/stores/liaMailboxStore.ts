'use client';

/**
 * What a return from Google asks of the mailbox's card (spec 2026-12-23).
 *
 * Connecting LIA's own mailbox ends on the settings page, which reads the outcome from
 * its address and says it once. One outcome is not a message but a QUESTION — the
 * mailbox authorised already holds e-mails — and the card that asks it is mounted
 * further down, after the page cleaned its address. The page leaves the question here;
 * the card answers it and clears it.
 */

import { create } from 'zustand';

interface LiaMailboxStore {
  /** The mailbox authorised already holds e-mails: the person must confirm connecting it. */
  awaitingExistingMailConfirmation: boolean;
}

export const useLiaMailboxStore = create<LiaMailboxStore>(() => ({
  awaitingExistingMailConfirmation: false,
}));

/** Ask the card to confirm connecting a mailbox that already holds e-mails. */
export function askExistingMailConfirmation(): void {
  useLiaMailboxStore.setState({ awaitingExistingMailConfirmation: true });
}

/** The question was answered, either way. */
export function settleExistingMailConfirmation(): void {
  useLiaMailboxStore.setState({ awaitingExistingMailConfirmation: false });
}
