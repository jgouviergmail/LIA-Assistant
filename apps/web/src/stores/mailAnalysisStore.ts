import { create } from 'zustand';

/**
 * The person's channel event saying what their inbox analysis panel shows changed: a read
 * added or took rows, a mail was analysed, failed or found gone (ADR-320). Its name is the
 * API's (`infrastructure/scheduler/mail_analysis_runs.MAIL_ANALYSIS_SIGNAL`).
 */
export const MAIL_ANALYSIS_SIGNAL = 'mail_analysis';

interface MailAnalysisSignalState {
  /** How many times the server said the panel changed: the owning hook compares it. */
  refreshRequests: number;
  /**
   * The panel changed, or the channel was down and may have missed it: read it again. Off
   * the chat the person's channel stays open on every page (`CompanionPresence`, ADR-406),
   * so an open panel always hears it.
   */
  requestRefresh: () => void;
}

/** Ephemeral, never persisted: a counter only ever grows, the hook never clears it. */
export const useMailAnalysisSignalStore = create<MailAnalysisSignalState>(set => ({
  refreshRequests: 0,
  requestRefresh: () => set(state => ({ refreshRequests: state.refreshRequests + 1 })),
}));
